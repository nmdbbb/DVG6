"""Vietnamese lookup questions over the same read-only tools as the VAERS dashboard."""

import json
import re
import unicodedata

from api.chat.loop import ChatResult, disclaimer_footer
from api.chat.tools import OUTCOME_VI, execute
from api.schemas.auth import Role

SYMPTOMS = {
    "Pyrexia": ("sốt",),
    "Headache": ("đau đầu", "nhức đầu"),
    "Fatigue": ("mệt mỏi",),
    "Chills": ("ớn lạnh", "rét run"),
    "Dizziness": ("chóng mặt",),
    "Injection site pain": ("đau tại chỗ tiêm", "đau chỗ tiêm"),
    "Nausea": ("buồn nôn",),
    "Myalgia": ("đau cơ",),
    "Arthralgia": ("đau khớp",),
    "Dyspnoea": ("khó thở",),
    "Rash": ("phát ban",),
    "Pruritus": ("ngứa",),
    "Vomiting": ("nôn",),
    "Diarrhoea": ("tiêu chảy",),
}

MANUFACTURERS = {
    "PFIZER-BIONTECH": ("pfizer", "biontech"),
    "MODERNA": ("moderna",),
    "JANSSEN": ("janssen", "johnson"),
}

OUTCOMES = {
    "hospitalized": "nhap vien",
    "er_visit": "cap cuu",
    "life_threatening": "de doa tinh mang",
    "disability": "khuyet tat",
    "death": "tu vong",
    "serious": "nghiem trong",
}

HELP = (
    "Bạn có thể hỏi số báo cáo của một triệu chứng, thời gian khởi phát, triệu chứng đi cùng, "
    "kết cục như nhập viện, hoặc triệu chứng được báo cáo nhiều nhất theo hãng vắc xin. "
    "Ví dụ: “Trong các báo cáo ghi nhận sốt, bao nhiêu báo cáo có nhập viện?” "
    "Với triệu chứng khác, hãy đặt tên MedDRA tiếng Anh trong ngoặc kép."
)
YEAR = {"recv_from": "2021-01-01", "recv_to": "2021-12-31"}


def fold(value: str) -> str:
    value = unicodedata.normalize("NFD", value.casefold().replace("đ", "d"))
    return "".join(c for c in value if unicodedata.category(c) != "Mn")


def mentioned(text: str, term: str) -> bool:
    return bool(re.search(r"(?<!\w)" + re.escape(fold(term)) + r"(?!\w)", text))


def count(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def decimal(value: float) -> str:
    return f"{value:.1f}".replace(".", ",")


def profile_answer(data: dict, text: str) -> str:
    name, n = data["symptom"], data["n"]
    if not n:
        return f"Không có báo cáo ghi nhận {name} trong nhóm đã chọn."
    if any(
        mentioned(text, q)
        for q in ("hay đi cùng", "đồng xuất hiện", "đi kèm", "kèm theo", "co-occurrence")
    ):
        lines = [
            f"- {r['symptom']}: {count(r['n_reports'])} trên {count(n)} báo cáo."
            for r in data["co_reported"]
        ]
        return f"Triệu chứng thường được báo cáo cùng {name}:\n" + (
            "\n".join(lines) or "Chưa có dữ liệu."
        )
    if any(
        mentioned(text, q) for q in ("khởi phát", "mấy ngày", "bao lâu", "sau mấy ngày", "onset")
    ):
        onset = data["onset"]
        if not onset["n_valid"]:
            return f"Chưa có ngày khởi phát hợp lệ cho {name} trong nhóm đã chọn."
        return (
            f"Thời gian từ tiêm đến khởi phát được ghi nhận cho {name} có trung vị "
            f"{decimal(onset['median_days'])} ngày. Có {count(onset['n_valid'])} trên "
            f"{count(n)} báo cáo ghi nhận {name} có ngày hợp lệ."
        )
    requested = {key for key, term in OUTCOMES.items() if mentioned(text, term)}
    if requested:
        results = {item["outcome"]: item for item in data["severity"]["flags"]}
        results["serious"] = data["severity"]["serious"]
        labels = OUTCOME_VI | {"serious": "Nghiêm trọng"}
        return "\n".join(
            f"{labels[key]}: {count(results[key]['n_reports'])} trên {count(n)} báo cáo ghi nhận "
            f"{name} ({decimal(results[key]['pct'])}%)."
            for key in OUTCOMES
            if key in requested
        )
    denominator = data["context_reports"]
    share = f" ({decimal(100 * n / denominator)}%)" if denominator else ""
    return f"Có {count(n)} trên {count(denominator)} báo cáo ghi nhận {name}{share}."


def answer_vaers(role: Role, message: str) -> ChatResult:
    text = fold(message)
    if re.search(r"\b(?:19\d{2}|20(?!21)\d{2})\b", text):
        return ChatResult("Kho VAERS đang phục vụ các báo cáo được tiếp nhận trong năm 2021.")
    if re.search(
        r"\b(?:thang\s*\d{1,2}|quy\s*\d|\d{1,2}/\d{1,2}|quy dau|quy cuoi|nua nam|cuoi nam|dau nam|thang nay|nam nay|nam ngoai|hom nay|nhom tuoi|lieu\s*\d|\d+\s*tuoi)\b",
        text,
    ):
        return ChatResult(
            "Câu hỏi này có bộ lọc chi tiết. Hãy dùng trang Khám phá hoặc Tra cứu triệu chứng để chọn đúng phạm vi."
        )
    if any(
        mentioned(text, q)
        for q in (
            "chẩn đoán",
            "điều trị",
            "uống thuốc",
            "nên làm gì",
            "có nên tiêm",
            "nguy cơ cá nhân",
            "gây ra",
            "tỷ lệ mắc",
            "xác suất mắc",
        )
    ):
        return ChatResult("Chế độ này tra cứu số liệu báo cáo VAERS. " + HELP)
    names = [
        name
        for name, aliases in SYMPTOMS.items()
        if any(mentioned(text, q) for q in (name, *aliases))
    ]
    if (
        mentioned(text, "buồn nôn")
        and "Vomiting" in names
        and not re.search(r"\bnon\b", text.replace("buon non", ""))
    ):
        names.remove("Vomiting")
    manufacturers = [
        name for name, aliases in MANUFACTURERS.items() if any(mentioned(text, q) for q in aliases)
    ]
    if len(names) > 1 or len(manufacturers) > 1:
        return ChatResult(
            "Hãy hỏi từng triệu chứng hoặc từng hãng. Có thể dùng trang Khám phá để xem nhiều nhóm."
        )
    args = {"manufacturer": manufacturers[0]} if manufacturers else {}
    sex = [
        code
        for code, terms in (("F", ("nữ", "female")), ("M", ("nam", "male")))
        if any(
            re.search(r"(?<!\w)" + term + r"(?!\w|\s+\d{4}\b)", message.casefold())
            for term in terms
        )
    ]
    if len(sex) > 1:
        return ChatResult("Hãy hỏi từng nhóm giới tính hoặc dùng trang Khám phá để so sánh.")
    if sex:
        args["sex"] = sex[0]
    quoted = re.findall(r'["“]([^"”]{1,100})["”]', message)
    if not names and len(quoted) == 1:
        label = quoted[0].strip()
        check = execute(role, "list_dimension_values", {"dim": "symptom", "q": label, "limit": 15})
        if check.ok:
            values = json.loads(check.content).get("du_lieu", [])
            names = [v["value"] for v in values if v["value"].casefold() == label.casefold()]
        if not names:
            return ChatResult(f"Không tìm được tên MedDRA khớp với “{label}”. " + HELP)
    if names:
        tool = "get_symptom_profile"
        args["symptom"] = names[0]
    elif any(
        mentioned(text, q) for q in ("nhiều nhất", "phổ biến nhất", "hàng đầu", "thường gặp nhất")
    ):
        tool = "get_symptom_frequency"
        args |= YEAR | {"top_n": 5}
    elif re.search(r"(?:tong|bao nhieu|so luong).{0,30}bao cao", text) and not any(
        mentioned(text, q) for q in ("triệu chứng", "ghi nhận", "có biểu hiện")
    ):
        tool = "get_explore_summary"
        args |= YEAR
    else:
        return ChatResult(HELP)
    result = execute(role, tool, args, serial_query=True)
    if not result.ok:
        return ChatResult(
            "Chưa đọc được dữ liệu phù hợp. Hãy thử lại hoặc kiểm tra bộ lọc ở trang Khám phá."
        )
    payload = json.loads(result.content)
    data = payload["du_lieu"]
    if tool == "get_symptom_profile":
        answer = profile_answer(data, text)
        if data.get("small_sample") and data["n"]:
            answer += f"\nNhóm có ít báo cáo (n dưới {data['small_sample_threshold']})."
    elif tool == "get_symptom_frequency":
        groups = {}
        for row in sorted(data, key=lambda r: -r["n_reports"]):
            groups.setdefault(row["manufacturer"], []).append(row)
        answer = (
            "\n".join(
                f"{brand}: "
                + "; ".join(
                    f"{row['symptom']} ({count(row['n_reports'])} báo cáo)" for row in rows[:5]
                )
                for brand, rows in groups.items()
            )
            or "Không có số liệu theo bộ lọc này."
        )
    else:
        answer = "\n".join(payload.get("tom_tat", [])) or "Không có số liệu theo bộ lọc này."
    context = [args.get("manufacturer"), {"F": "Nữ", "M": "Nam"}.get(args.get("sex", ""))]
    if any(context):
        answer = "Bộ lọc: " + ", ".join(s for s in context if s) + ".\n" + answer
    return ChatResult(answer + disclaimer_footer(role, [result.record]), [result.record])
