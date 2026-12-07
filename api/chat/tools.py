"""Công cụ (tool) mà LLM được phép gọi. LLM KHÔNG sinh SQL: mỗi công cụ gọi đúng hàm endpoint đã có trong
api/routers/* (cùng truy vấn, cùng cache, cùng mô hình Pydantic) với tham số đã kiểm tra bằng Pydantic.

Phân quyền theo vai trò: `tools_for(role)` quyết định danh sách gửi cho LLM, và `execute()` kiểm tra lại vai trò
của token trước khi chạy (LLM có thể bịa tên công cụ).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import Connection
from sqlalchemy.exc import SQLAlchemyError

from api.chat.numfmt import collect_numbers
from api.deps import engine
from api.routers import admin, analysis, doctor, explore, meta
from api.schemas.auth import Role
from api.schemas.explore import GroupDim
from api.services.query import Filters

DOCTOR_SOURCE_LABEL = "VAERS 2021 (báo cáo tự nguyện)"
MAX_ROWS_FOR_LLM = 30

Manufacturer = Literal["PFIZER-BIONTECH", "MODERNA", "JANSSEN", "OTHER", "UNKNOWN"]
Sex = Literal["F", "M", "UNKNOWN / UNSPECIFIED"]


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


SYMPTOM_HINT = (
    "Tên triệu chứng chuẩn bằng tiếng Anh (MedDRA), khớp chính xác, ví dụ Headache, Pyrexia (sốt), "
    "Fatigue. Không chắc tên thì gọi list_dimension_values với dim=symptom."
)


class FilterArgs(_Args):
    manufacturer: Manufacturer | None = Field(None, description="Hãng vắc xin.")
    age_group: str | None = Field(
        None, max_length=20, description="Nhóm tuổi đúng như list_dimension_values(age_group)."
    )
    sex: Sex | None = Field(None, description="Giới tính: F, M hoặc 'UNKNOWN / UNSPECIFIED'.")
    symptom: str | None = Field(None, max_length=300, description=SYMPTOM_HINT)
    recv_from: date | None = Field(None, description="Ngày VAERS nhận báo cáo từ (YYYY-MM-DD).")
    recv_to: date | None = Field(None, description="Ngày VAERS nhận báo cáo đến (YYYY-MM-DD).")

    def filters(self) -> Filters:
        if self.recv_from and self.recv_to and self.recv_from > self.recv_to:
            raise ValueError("recv_from phải nhỏ hơn hoặc bằng recv_to.")
        return Filters(
            recv_from=self.recv_from,
            recv_to=self.recv_to,
            manufacturer=self.manufacturer,
            age_group=self.age_group,
            sex=self.sex,
            symptom=self.symptom,
        )


class SymptomProfileArgs(_Args):
    symptom: str = Field(min_length=1, max_length=300, description=SYMPTOM_HINT)
    manufacturer: Manufacturer | None = Field(None, description="Hãng vắc xin (tùy chọn).")
    age_group: str | None = Field(None, max_length=20, description="Nhóm tuổi (tùy chọn).")
    sex: Sex | None = Field(None, description="Giới tính (tùy chọn).")


class SymptomFrequencyArgs(FilterArgs):
    top_n: int = Field(8, ge=1, le=15, description="Số triệu chứng hàng đầu.")


class OutcomesArgs(FilterArgs):
    top_n: int = Field(5, ge=1, le=10, description="Số triệu chứng hàng đầu.")
    onset_min_days: int | None = Field(None, ge=0, description="Khởi phát tối thiểu (ngày).")
    onset_max_days: int | None = Field(None, ge=0, description="Khởi phát tối đa (ngày).")


class CooccurrenceArgs(FilterArgs):
    top_n: int = Field(6, ge=2, le=10, description="Số triệu chứng hàng đầu.")
    metric: Literal["count", "lift"] = Field("count", description="Số báo cáo hay lift.")


class ByGroupArgs(FilterArgs):
    x: GroupDim = Field("age_group", description="Chiều nhóm thứ nhất.")
    y: GroupDim = Field("sex", description="Chiều nhóm thứ hai, khác x.")
    top_n: int = Field(3, ge=1, le=5, description="Số triệu chứng hàng đầu.")

    @model_validator(mode="after")
    def _distinct(self) -> ByGroupArgs:
        if self.x == self.y:
            raise ValueError("x và y phải khác nhau.")
        return self


class DimensionArgs(_Args):
    dim: explore.Dimension = Field(description="Dimension cần liệt kê giá trị.")
    q: str | None = Field(None, max_length=100, description="Chuỗi con để lọc giá trị.")
    limit: int = Field(15, ge=1, le=50, description="Số giá trị tối đa.")


class AssociationArgs(_Args):
    kind: Literal["association", "rules"] = Field(
        "association",
        description="association = kiểm định chi-square, Cramér's V; rules = luật kết hợp giữa triệu chứng.",
    )
    limit: int = Field(10, ge=1, le=20, description="Số luật tối đa (chỉ khi kind=rules).")


class NoArgs(_Args):
    pass


class RecentBatchesArgs(_Args):
    limit: int = Field(5, ge=1, le=20, description="Số lô gần nhất.")


class QualityArgs(_Args):
    status: Literal["all", "failed", "passed"] = Field("failed", description="Lọc kết quả check.")


class ChangeDriversArgs(_Args):
    by: Literal["age_group", "sex"] = Field("age_group", description="Nhóm giải thích.")
    symptom: str | None = Field(None, max_length=300, description=SYMPTOM_HINT)
    current_from: date | None = Field(None, description="Kỳ này từ (recvdate, YYYY-MM-DD).")
    current_to: date | None = Field(None, description="Kỳ này đến (recvdate).")
    previous_from: date | None = Field(None, description="Kỳ so sánh từ (recvdate).")
    previous_to: date | None = Field(None, description="Kỳ so sánh đến (recvdate).")


class ModelShiftArgs(_Args):
    model_version: str | None = Field(
        None, max_length=200, description="Mặc định: mô hình đang chạy."
    )


# ----------------------------------------------------------------------------- handlers


def _h_symptom_profile(conn: Connection, a: SymptomProfileArgs) -> dict:
    return doctor.symptom_profile(
        a.symptom, a.manufacturer, a.age_group, a.sex, "manufacturer", conn
    )


def _h_symptom_frequency(conn: Connection, a: SymptomFrequencyArgs) -> dict:
    return explore.symptom_frequency(a.top_n, a.filters(), conn)


def _h_onset(conn: Connection, a: FilterArgs) -> dict:
    return explore.onset(a.filters(), conn)


def _h_outcomes(conn: Connection, a: OutcomesArgs) -> dict:
    return explore.outcomes(a.top_n, a.onset_min_days, a.onset_max_days, a.filters(), conn)


def _h_cooccurrence(conn: Connection, a: CooccurrenceArgs) -> dict:
    return explore.cooccurrence(a.top_n, a.metric, a.filters(), conn)


def _h_by_group(conn: Connection, a: ByGroupArgs) -> dict:
    return explore.by_group(a.x, a.y, a.top_n, a.filters(), conn)


def _h_summary(conn: Connection, a: FilterArgs) -> dict:
    return explore.summary(a.filters(), conn)


def _h_dimension(conn: Connection, a: DimensionArgs) -> dict:
    return explore.dimension_values(a.dim, a.q, a.limit, conn)


def _h_association(conn: Connection, a: AssociationArgs) -> dict:
    if a.kind == "rules":
        return analysis.rules(None, None, a.limit, conn)
    return analysis.association(conn)


def _h_admin_summary(conn: Connection, a: NoArgs) -> dict:
    return admin.summary(conn)


def _h_batches(conn: Connection, a: RecentBatchesArgs) -> dict:
    return admin.batches(a.limit, conn)


def _h_quality(conn: Connection, a: QualityArgs) -> dict:
    return meta.quality(a.status, None, conn)


def _h_change_drivers(conn: Connection, a: ChangeDriversArgs) -> dict:
    dates = (a.current_from, a.current_to, a.previous_from, a.previous_to)
    if any(d is None for d in dates):
        if any(d is not None for d in dates):
            raise ValueError(
                "Cần đủ cả bốn ngày của hai kỳ, hoặc bỏ trống cả bốn để dùng kỳ mặc định."
            )
        per = explore.period(Filters(), conn)["data"]
        if not (per["current"]["start"] and per["previous"]["start"]):
            raise ValueError("Chưa có dữ liệu để xác định kỳ mặc định.")
        dates = (
            per["current"]["start"],
            per["current"]["end"],
            per["previous"]["start"],
            per["previous"]["end"],
        )
    w = admin.get_window(*dates)
    return admin.changes("report_count", "drivers", a.by, a.symptom, w, conn)


def _h_model_shift(conn: Connection, a: ModelShiftArgs) -> dict:
    return admin.model_shift(a.model_version, conn)


# ----------------------------------------------------------------------------- registry

VAERS_REPORT_TOOLS = frozenset(
    {
        "get_symptom_profile",
        "get_symptom_frequency",
        "get_onset",
        "get_outcomes",
        "get_cooccurrence",
        "get_symptom_by_group",
        "get_explore_summary",
        "get_change_drivers",
    }
)
ROLES_ALL = frozenset({"doctor", "admin"})
ROLES_ADMIN = frozenset({"admin"})


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args_model: type[BaseModel]
    roles: frozenset[str]
    run: Callable[[Connection, Any], dict]

    def spec(self) -> dict:
        schema = _clean_schema(self.args_model.model_json_schema())
        return {"name": self.name, "description": self.description, "parameters": schema}


def _clean_schema(schema: dict) -> dict:
    """Bỏ "title" (nhiễu cho LLM) và additionalProperties; giữ type/enum/description/default."""
    out: Any = schema
    if isinstance(schema, dict):
        out = {
            k: _clean_schema(v)
            for k, v in schema.items()
            if k not in ("title", "additionalProperties")
        }
    elif isinstance(schema, list):
        out = [_clean_schema(v) for v in schema]
    return out


_TOOLS = [
    Tool(
        "get_symptom_profile",
        "Hồ sơ MỘT triệu chứng sau tiêm: số báo cáo n, % mỗi mức nghiêm trọng (nhập viện, cấp cứu, đe dọa tính mạng, "
        "khuyết tật, tử vong, và 'nghiêm trọng'), thời gian khởi phát (trung vị, Q1, Q3, % trong 7 ngày đầu), mức phổ biến "
        "theo hãng, 5 triệu chứng hay được báo cáo cùng (co_reported). CHỈ nhận symptom, manufacturer, age_group, sex. Dùng cho câu hỏi 'bao nhiêu % báo cáo X có nhập viện', "
        "'triệu chứng nào hay đi cùng X', 'X thường xuất hiện sau mấy ngày' (khởi phát của MỘT triệu chứng, kể cả theo hãng). Đây là công cụ mặc định khi "
        "câu hỏi nói về một triệu chứng cụ thể. Có thể lọc theo hãng (vd Moderna = MODERNA).",
        SymptomProfileArgs,
        ROLES_ALL,
        _h_symptom_profile,
    ),
    Tool(
        "get_symptom_frequency",
        "Các triệu chứng được báo cáo nhiều nhất và % theo từng hãng vắc xin (Pfizer, Moderna, Janssen).",
        SymptomFrequencyArgs,
        ROLES_ALL,
        _h_symptom_frequency,
    ),
    Tool(
        "get_onset",
        "So sánh thời gian từ tiêm đến khởi phát giữa 5 triệu chứng nhiều báo cáo nhất. KHÔNG dùng cho câu hỏi về một "
        "triệu chứng cụ thể (dùng get_symptom_profile).",
        FilterArgs,
        ROLES_ALL,
        _h_onset,
    ),
    Tool(
        "get_outcomes",
        "So sánh kết cục (nhập viện, cấp cứu, đe dọa tính mạng, khuyết tật, tử vong) giữa các triệu chứng hàng đầu. "
        "Hỏi về MỘT triệu chứng cụ thể thì dùng get_symptom_profile.",
        OutcomesArgs,
        ROLES_ALL,
        _h_outcomes,
    ),
    Tool(
        "get_cooccurrence",
        "Ma trận đồng xuất hiện giữa các triệu chứng hàng đầu nói chung. Hỏi 'triệu chứng nào hay đi cùng X' thì dùng "
        "get_symptom_profile, không dùng công cụ này.",
        CooccurrenceArgs,
        ROLES_ALL,
        _h_cooccurrence,
    ),
    Tool(
        "get_symptom_by_group",
        "% báo cáo có triệu chứng theo hai chiều nhóm (tuổi x giới, hãng x liều, ...).",
        ByGroupArgs,
        ROLES_ALL,
        _h_by_group,
    ),
    Tool(
        "get_explore_summary",
        "Tổng quan một kỳ: số báo cáo và số báo cáo nghiêm trọng (có thể lọc theo hãng, tuổi, giới, triệu chứng).",
        FilterArgs,
        ROLES_ALL,
        _h_summary,
    ),
    Tool(
        "list_dimension_values",
        "Liệt kê giá trị hợp lệ của một chiều (symptom, manufacturer, product, age_group, sex, report_year, outcome) "
        "kèm số báo cáo. Dùng để tìm đúng tên triệu chứng tiếng Anh (tham số q, ví dụ q='head').",
        DimensionArgs,
        ROLES_ALL,
        _h_dimension,
    ),
    Tool(
        "get_association_results",
        "Kết quả phân tích thống kê đã có sẵn: kiểm định chi-square độc lập (Cramér's V) giữa hồ sơ triệu chứng và "
        "các biến phân loại, hoặc luật kết hợp giữa các triệu chứng.",
        AssociationArgs,
        ROLES_ALL,
        _h_association,
    ),
    Tool(
        "get_admin_summary",
        "Tóm tắt vận hành: lô nạp gần nhất, cổng chất lượng, dòng chảy raw -> core (bị loại do trùng lặp, ngoài phạm vi), "
        "mô hình đang chạy.",
        NoArgs,
        ROLES_ADMIN,
        _h_admin_summary,
    ),
    Tool(
        "get_recent_batches",
        "Các lô nạp dữ liệu gần nhất: nguồn, trạng thái, thời gian, số dòng, thông báo lỗi, lô thất bại đã nạp lại hay chưa.",
        RecentBatchesArgs,
        ROLES_ADMIN,
        _h_batches,
    ),
    Tool(
        "get_quality_checks",
        "Kết quả kiểm tra chất lượng dữ liệu của lần chạy gần nhất (mặc định chỉ check không đạt; danh sách rỗng nghĩa là "
        "mọi check đều đạt).",
        QualityArgs,
        ROLES_ADMIN,
        _h_quality,
    ),
    Tool(
        "get_change_drivers",
        "Giải thích vì sao số báo cáo thay đổi giữa hai kỳ (mặc định: 6 tháng gần nhất so với 6 tháng liền trước), "
        "tách theo nhóm tuổi hoặc giới tính; các phần cộng lại bằng chênh lệch.",
        ChangeDriversArgs,
        ROLES_ADMIN,
        _h_change_drivers,
    ),
    Tool(
        "get_model_shift",
        "Độ lệch phân phối (PSI) của các đặc trưng mô hình dự báo đang chạy so với baseline, kèm cảnh báo.",
        ModelShiftArgs,
        ROLES_ADMIN,
        _h_model_shift,
    ),
]
REGISTRY: dict[str, Tool] = {t.name: t for t in _TOOLS}


def tools_for(role: Role) -> list[dict]:
    """Danh sách tool (schema) gửi cho LLM theo vai trò trong token."""
    return [t.spec() for t in _TOOLS if role in t.roles]


# ----------------------------------------------------------------------------- execution


@dataclass
class ToolOutcome:
    content: str  # JSON đưa lại cho LLM
    record: dict  # {name, args, source, as_of, n} trả cho client
    ok: bool
    ints: frozenset[int] = frozenset()  # số trong kết quả, để chuẩn hóa cách viết số ở câu trả lời
    floats: frozenset[str] = frozenset()


def _round(v: Any) -> Any:
    if isinstance(v, float):
        return round(v, 3)
    if isinstance(v, dict):
        return {k: _round(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_round(x) for x in v]
    return v


def _shrink(name: str, data: Any) -> Any:
    """Giảm kích thước dữ liệu đưa cho LLM (ngữ cảnh 8k): bỏ histogram, ma trận đồng xuất hiện chỉ giữ cặp lớn."""
    if name == "get_symptom_profile" and isinstance(data, dict):
        onset = {k: v for k, v in data["onset"].items() if k != "histogram"}
        return {**data, "onset": onset}
    if name == "get_cooccurrence" and isinstance(data, dict):
        cells = [c for c in data["cells"] if c["x"] != c["y"]]
        cells.sort(key=lambda c: (c["value"] is None, -(c["value"] or 0)))
        return {**data, "cells": cells[:20]}
    return data


def _cap(v: Any, notes: list[str]) -> Any:
    if isinstance(v, list):
        if len(v) > MAX_ROWS_FOR_LLM:
            notes.append(f"chỉ hiển thị {MAX_ROWS_FOR_LLM} trên {len(v)} dòng")
            v = v[:MAX_ROWS_FOR_LLM]
        return [_cap(x, notes) for x in v]
    if isinstance(v, dict):
        return {k: _cap(x, notes) for k, x in v.items()}
    return v


def _vi_int(n: int | float) -> str:
    return f"{int(round(n)):,}".replace(",", ".")


def _vi_signed(n: int) -> str:
    return "0" if n == 0 else ("+" if n > 0 else "−") + _vi_int(abs(n))


def _vi_dec(v: float, digits: int) -> str:
    return f"{v:.{digits}f}".replace(".", ",")


def _vi_pct(p: float | None) -> str:
    return "không xác định" if p is None else f"{p:.1f}".replace(".", ",") + "%"


OUTCOME_VI = {
    "hospitalized": "Nhập viện",
    "er_visit": "Cấp cứu",
    "life_threatening": "Đe dọa tính mạng",
    "disability": "Khuyết tật",
    "death": "Tử vong",
}


def _digest_cooccurrence(data: dict) -> list[str]:
    total = data["total_reports"]
    size = {x["symptom"]: x["n_reports"] for x in data["symptoms"]}
    lines, seen = [], set()
    for c in sorted(data["cells"], key=lambda c: -c["co_reports"]):
        if c["x"] == c["y"] or frozenset((c["x"], c["y"])) in seen:
            continue
        seen.add(frozenset((c["x"], c["y"])))
        lift = f", lift {_vi_dec(c['lift'], 2)}" if c["lift"] is not None else ""
        lines.append(
            f"{c['x']} và {c['y']}: {_vi_int(c['co_reports'])} báo cáo có cả hai, trên tổng {_vi_int(total)} báo cáo "
            f"({_vi_pct(100 * c['co_reports'] / total)}); {_vi_pct(100 * c['co_reports'] / size[c['x']])} "
            f"báo cáo {c['x']} có thêm {c['y']}{lift}."
        )
    return lines[:15]


def _ts(v: str | None) -> str:
    return "—" if not v else v[:16].replace("T", " ") + " UTC"


def _digest_batch(b: dict) -> str:
    text = (
        f"Lô {str(b['batch_id'])[:8]} nguồn {b['source_name']} ({b['source_mode']}): {b['status']}; "
        f"bắt đầu nạp {_ts(b['started_at'])}, kết thúc {_ts(b['finished_at'])}; "
        f"lấy về {_vi_int(b['rows_fetched']) if b['rows_fetched'] is not None else 'không ghi nhận'} dòng, "
        f"mới vào raw {_vi_int(b['new_rows']) if b['new_rows'] is not None else 'không ghi nhận'}, "
        f"trùng bỏ qua {_vi_int(b['duplicates_skipped']) if b['duplicates_skipped'] is not None else 'không ghi nhận'}. "
        f"Lỗi: {b['error_message'] or 'không có'}."
    )
    if b["status"] == "failed" and b.get("reloaded_at"):
        text += f" Đã nạp lại thành công lúc {_ts(b['reloaded_at'])}."
    return text


def _digest_admin_summary(d: dict) -> list[str]:
    lines = []
    if b := d.get("latest_batch"):
        lines.append(
            f"Lô gần nhất: nguồn {b['source_name']} ({b['source_mode']}), {b['status']}, "
            f"bắt đầu nạp {_ts(b['started_at'])}, kết thúc {_ts(b['finished_at'])}. Dùng get_recent_batches để xem số dòng và lỗi."
        )
    if q := d.get("quality"):
        lines.append(
            f"Cổng chất lượng lúc {_ts(q['ran_at'])}: {q['n_passed']} trên {q['n_checks']} check đạt; "
            f"{q['n_error_failed']} lỗi, {q['n_warning_failed']} cảnh báo; {'ĐẠT' if q['passed'] else 'KHÔNG ĐẠT'}."
        )
    r = d["reports"]
    if r["raw_rows"]:
        lines.append(
            f"Dòng chảy báo cáo trên {_vi_int(r['raw_rows'])} dòng raw: còn lại trong core {_vi_int(r['core_reports'])} "
            f"({_vi_pct(r['pct_core'])}); loại do trùng lặp {_vi_int(r['deduplicated'])} ({_vi_pct(r['pct_deduplicated'])}); "
            f"ngoài phạm vi {_vi_int(r['out_of_scope'] or 0)} ({_vi_pct(r['pct_out_of_scope'])}, lọc theo phạm vi, không phải dữ liệu xấu)."
        )
    m = d["model"]
    lines.append(
        f"Mô hình đang chạy: {m['active_model_version'] or 'chưa có'}; {m['shift_alerts']} đặc trưng có cảnh báo lệch phân phối."
    )
    return lines


def _digest(name: str, data: Any) -> list[str]:
    """Các câu số liệu viết sẵn (n, mẫu số, %) do SERVER tính từ chính kết quả công cụ, để LLM trích nguyên văn."""
    if name == "get_cooccurrence" and isinstance(data, dict):
        return _digest_cooccurrence(data)
    if name == "get_outcomes" and isinstance(data, list):
        return [
            f"{c['symptom']} - {OUTCOME_VI[c['outcome']]}: {_vi_int(c['n_reports'])} trên "
            f"{_vi_int(c['denominator'])} báo cáo có triệu chứng ({_vi_pct(c['pct'])})."
            for c in data
        ]
    if name == "get_symptom_frequency" and isinstance(data, list):
        return [
            f"{c['symptom']} - {c['manufacturer']}: {_vi_int(c['n_reports'])} trên {_vi_int(c['denominator'])} "
            f"báo cáo của hãng ({_vi_pct(c['pct'])})."
            for c in data
        ]
    if name == "get_symptom_by_group" and isinstance(data, list):
        return [
            f"{c['symptom']} - {c['group_x']} / {c['group_y']}: {_vi_int(c['symptom_reports'])} trên "
            f"{_vi_int(c['group_reports'])} báo cáo của nhóm ({_vi_pct(c['pct'])})."
            for c in data
        ]
    if name == "get_recent_batches" and isinstance(data, list):
        return [_digest_batch(b) for b in data]
    if name == "get_admin_summary" and isinstance(data, dict):
        return _digest_admin_summary(data)
    if name == "get_quality_checks" and isinstance(data, list):
        if not data:
            return [
                "Không có check nào thuộc nhóm đã chọn (nếu hỏi check không đạt: mọi check đều đạt)."
            ]
        return [
            f"{c['check_name']}: {'đạt' if c['passed'] else 'KHÔNG ĐẠT'} (mức {c['severity']})"
            + (f"; {c['message']}" if c.get("message") else "")
            for c in data
        ]
    if name == "get_model_shift" and isinstance(data, list):
        if not data:
            return [
                "Chưa có dữ liệu theo dõi độ lệch phân phối (chưa có mô hình đang chạy hoặc chưa tính PSI)."
            ]
        alerts = [r for r in data if r["alert"]]
        lines = [f"{len(alerts)} trên {len(data)} đặc trưng có cảnh báo lệch phân phối."]
        lines += [
            f"{r['feature']}: PSI {_vi_dec(r['psi'], 3)}, {'CẢNH BÁO' if r['alert'] else 'bình thường'}."
            for r in data
        ]
        return lines
    if name == "get_change_drivers" and isinstance(data, dict):
        cur, prev = data["current"], data["previous"]
        lines = [
            f"Kỳ này {cur['start']} đến {cur['end']}: {_vi_int(cur['n'])} báo cáo; kỳ so sánh {prev['start']} đến "
            f"{prev['end']}: {_vi_int(prev['n'])} báo cáo (theo ngày VAERS nhận, recvdate). "
            f"Thay đổi tổng: {_vi_signed(data['delta'])} báo cáo."
        ]
        for p_ in data["parts"]:
            lines.append(
                f"{p_['label']}: kỳ so sánh {_vi_int(p_['previous'] or 0)} → kỳ này {_vi_int(p_['current'] or 0)}, "
                f"đóng góp {_vi_signed(p_['delta'])} báo cáo."
            )
        return lines
    if name == "get_explore_summary" and isinstance(data, dict):
        p_ = data["period"]
        return [
            f"Kỳ {p_['start']} đến {p_['end']} (ngày VAERS nhận báo cáo): {_vi_int(data['reports'])} báo cáo; "
            f"nghiêm trọng {_vi_int(data['serious_reports'])} trên {_vi_int(data['reports'])} "
            f"({_vi_pct(data['serious_pct'])}); nhập viện {_vi_int(data['hospitalized'])}, "
            f"cấp cứu {_vi_int(data['er_visit'])}, đe dọa tính mạng {_vi_int(data['life_threatening'])}, "
            f"khuyết tật {_vi_int(data['disability'])}, tử vong {_vi_int(data['death'])}."
        ]
    if name != "get_symptom_profile" or not isinstance(data, dict):
        return []
    n = data["n"]
    if not n:
        return [f"Không có báo cáo nào có triệu chứng {data['symptom']} theo bộ lọc này."]
    lines = [f"Số báo cáo có triệu chứng {data['symptom']} (theo bộ lọc): {_vi_int(n)}."]
    if data.get("small_sample"):
        lines.append(f"Mẫu nhỏ (n dưới {data['small_sample_threshold']}), kết quả không ổn định.")
    for f in data["severity"]["flags"]:
        lines.append(
            f"{OUTCOME_VI[f['outcome']]}: {_vi_int(f['n_reports'])} trên {_vi_int(f['denominator'])} "
            f"báo cáo ({_vi_pct(f['pct'])})."
        )
    s_ = data["severity"]["serious"]
    lines.append(
        f"Nghiêm trọng (nhập viện hoặc đe dọa tính mạng hoặc khuyết tật hoặc tử vong; cấp cứu không tính): "
        f"{_vi_int(s_['n_reports'])} trên {_vi_int(s_['denominator'])} báo cáo ({_vi_pct(s_['pct'])})."
    )
    o = data["onset"]
    if o["n_valid"]:
        lines.append(
            f"Khởi phát (ngày từ tiêm đến triệu chứng), tính trên {_vi_int(o['n_valid'])} báo cáo có ngày hợp lệ: "
            f"trung vị {_vi_dec(o['median_days'], 1)} ngày (Q1 {_vi_dec(o['q1_days'], 1)}, Q3 {_vi_dec(o['q3_days'], 1)}); "
            f"{_vi_pct(o['pct_within_7d'])} trong 7 ngày đầu ({_vi_int(o['n_within_7d'])} báo cáo)."
        )
    for c in data["co_reported"]:
        lines.append(
            f"Hay được báo cáo cùng: {c['symptom']} trong {_vi_int(c['n_reports'])} trên {_vi_int(n)} báo cáo "
            f"({_vi_pct(c['pct'])}), lift {_vi_dec(c['lift'], 2)}."
            if c["lift"] is not None
            else f"Hay được báo cáo cùng: {c['symptom']} trong {_vi_int(c['n_reports'])} trên {_vi_int(n)} báo cáo "
            f"({_vi_pct(c['pct'])})."
        )
    return lines


_N_KEYS = ("n", "reports", "total_reports", "cohort_reports", "raw_rows")
_ITEM_N_KEYS = ("denominator", "group_reports", "report_count", "cohort_reports", "n_reports")


def _n_of(data: Any, row_count: int | None) -> int | None:
    """n để hiển thị ở "Dữ liệu đã dùng": số báo cáo (mẫu số) nếu xác định được, không thì số dòng."""
    if isinstance(data, dict):
        for k in _N_KEYS:
            if isinstance(data.get(k), int):
                return data[k]
        if isinstance(data.get("reports"), dict) and isinstance(
            data["reports"].get("raw_rows"), int
        ):
            return data["reports"]["raw_rows"]
        if isinstance(data.get("current"), dict) and isinstance(data["current"].get("n"), int):
            return data["current"]["n"]
    if isinstance(data, list):
        best = [
            i[k]
            for i in data
            if isinstance(i, dict)
            for k in _ITEM_N_KEYS
            if isinstance(i.get(k), int)
        ]
        if best:
            return max(best)
    return row_count


def execute(role: Role, name: str, raw_args: dict, *, serial_query: bool = False) -> ToolOutcome:
    """Chạy một tool. Kiểm tra lại vai trò ở đây, không tin danh sách đã gửi cho LLM."""
    record = {"name": name, "args": raw_args, "source": None, "as_of": None, "n": None}
    tool = REGISTRY.get(name)
    if tool is None or role not in tool.roles:
        return _error(record, "Công cụ không tồn tại hoặc bạn không có quyền dùng công cụ này.")
    try:
        args = tool.args_model.model_validate(raw_args)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc']) or 'args'}: {e['msg']}" for e in exc.errors()
        )
        return _error(record, f"Tham số không hợp lệ: {problems}")
    record["args"] = args.model_dump(mode="json", exclude_none=True)
    try:
        with engine.connect() as conn:
            if serial_query:
                # Use a serial plan when the local PostgreSQL container has a small /dev/shm.
                conn.exec_driver_sql("SET LOCAL max_parallel_workers_per_gather = 0")
            env = tool.run(conn, args)
    except HTTPException as exc:
        return _error(record, f"Yêu cầu không hợp lệ: {exc.detail}")
    except ValueError as exc:
        return _error(record, f"Tham số không hợp lệ: {exc}")
    except SQLAlchemyError:
        return _error(record, "Không đọc được dữ liệu lúc này.")

    data, meta_ = env["data"], env["meta"]
    notes: list[str] = []
    payload = _cap(_round(jsonable_encoder(_shrink(name, data))), notes)
    as_of = meta_["as_of"].isoformat() if meta_.get("as_of") else None
    wrapper: dict[str, Any] = {"as_of": as_of, "du_lieu": payload}
    if role == "admin":
        wrapper["source"] = meta_["source"]
    try:
        digest = _digest(name, jsonable_encoder(data))
    except (KeyError, TypeError, ZeroDivisionError, ValueError):
        digest = []  # dữ liệu rỗng/thiếu trường: bỏ phần tóm tắt, LLM vẫn có `du_lieu`
    if digest:
        wrapper["tom_tat"] = digest
    if notes:
        wrapper["luu_y"] = "; ".join(sorted(set(notes)))
    if not payload:
        wrapper["luu_y"] = "Danh sách rỗng: không có dòng nào khớp yêu cầu."
    record.update(
        source=meta_["source"] if role == "admin" else DOCTOR_SOURCE_LABEL,
        as_of=as_of,
        n=_n_of(jsonable_encoder(data), meta_.get("row_count")),
    )
    ints, floats = collect_numbers(payload)
    return ToolOutcome(
        json.dumps(wrapper, ensure_ascii=False), record, True, frozenset(ints), frozenset(floats)
    )


def _error(record: dict, message: str) -> ToolOutcome:
    return ToolOutcome(json.dumps({"loi": message}, ensure_ascii=False), record, False)
