"""Trang "Tổng quan dữ liệu" (`/eda` của quản trị, tab Tổng quan của bác sĩ): cùng phép đo, cùng kỳ và cùng dạng
biểu đồ với dashboard. Kỳ này là tháng đủ gần nhất, kỳ trước là tháng liền trước.

Ba phần tương ứng ba tab của trang:

- Tổng quan: số báo cáo theo tháng (một đường liền qua hai kỳ), thẻ số, cơ cấu tuổi/giới/hãng.
- Triệu chứng: slope chart thứ hạng top triệu chứng, đồ thị mạng cặp đồng xuất hiện.
- Kết cục: dumbbell tỷ lệ từng cờ kết cục trên toàn bộ báo cáo.

Mỗi phép đo kèm trạng thái dịch chuyển như dải "Ổn định / Cần xem" trên web: PSI > 0,12 với
tối thiểu 200 báo cáo ở mỗi kỳ (ngưỡng thử nghiệm, chưa hiệu chỉnh). SQL đọc core bằng role
`analyst` qua `analysis.shift_data`, độc lập với API, nên có thể lệch nhỏ với web ở các nhóm biên.
Đây là số báo cáo VAERS, không phải tỷ lệ mắc hay bằng chứng nhân quả.
"""

from __future__ import annotations

from itertools import combinations
from math import cos, pi, sin, sqrt

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from analysis.notebook_utils import FIGURES_DIR, TABLES_DIR
from analysis.shift_data import load_sql_snapshots, resolve_sql_windows

EPSILON = 0.12
MIN_N = 200
TOP = 10
SLOPE_TOP = 5

# Màu trùng với theme sáng của dashboard (web/src/styles.css).
CURRENT = "#2a78d6"
DECREASE = "#eb6834"
PREVIOUS = "#c3c2b7"
MUTED = "#8a897f"
GRID = "#e4e3dc"
CATEGORICAL = ["#2a78d6", "#eb6834", "#5b3fa0", "#8a897f", "#e4e3dc"]

AGE_ORDER = ["5-11", "12-15", "16-18", "19-30", "31-50", "51-65", "66+", "UNKNOWN"]
SEX_LABEL = {"F": "Nữ", "M": "Nam", "UNKNOWN": "Không rõ"}
MANUFACTURERS = ["PFIZER-BIONTECH", "MODERNA", "JANSSEN"]
MANUFACTURER_LABEL = {"MULTIPLE": "Nhiều hãng", "OTHER": "Hãng khác", "UNKNOWN": "Không rõ"}
OUTCOME_LABEL = {
    "hospital": "Nhập viện",
    "er_visit": "Cấp cứu",
    "life_threatening": "Đe dọa tính mạng",
    "disability": "Khuyết tật",
    "death": "Tử vong",
}
SERIOUS = ["hospital", "life_threatening", "disability", "death"]
DIMENSION_LABEL = {"age_group": "Nhóm tuổi", "sex": "Giới tính", "manufacturer": "Hãng"}


# ---------------------------------------------------------------- dữ liệu và PSI


def load_periods(months: int = 1) -> tuple[dict, pd.DataFrame, pd.DataFrame]:
    """Kỳ trước và kỳ này theo quy tắc của trang Tổng quan dữ liệu (tháng đủ gần nhất so với tháng liền trước)."""
    windows = resolve_sql_windows(months=months)
    previous, current, _ = load_sql_snapshots(windows, top_n=TOP)
    for frame in (previous, current):
        frame["manufacturer"] = frame["manufacturer"].map(_manufacturer_bucket)
    return windows, previous, current


def _manufacturer_bucket(value: str) -> str:
    key = str(value).upper().replace("\\", "-").replace("/", "-")
    if key.startswith("PFIZER"):
        return "PFIZER-BIONTECH"
    if key in MANUFACTURERS or key in ("MULTIPLE", "UNKNOWN"):
        return key
    return "OTHER"


def psi(reference: list[float], current: list[float]) -> float | None:
    """Cùng công thức với `api/services/eda.py::psi`."""
    if not any(reference) or not any(current):
        return None
    ref = np.clip(np.asarray(reference, dtype=float), 1e-6, None)
    cur = np.clip(np.asarray(current, dtype=float), 1e-6, None)
    ref, cur = ref / ref.sum(), cur / cur.sum()
    return float(np.sum((cur - ref) * np.log(cur / ref)))


def binary_psi(n0: int, d0: int, n1: int, d1: int) -> float | None:
    if min(d0, d1) == 0:
        return None
    p0, p1 = n0 / d0, n1 / d1
    return psi([p0, 1 - p0], [p1, 1 - p1])


def shift_state(value: float | None, n_previous: int, n_current: int) -> str:
    """Nhãn trạng thái giống dải cảnh báo trên web."""
    if min(n_previous, n_current) < MIN_N:
        return "Chưa đủ mẫu"
    if value is None:
        return "Chưa so sánh được"
    return "Cần xem" if value > EPSILON else "Ổn định"


def _pct(n: int, total: int) -> float:
    return 100 * n / total if total else float("nan")


def _save(fig, name: str) -> None:
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGURES_DIR / name, dpi=180, bbox_inches="tight")


def _save_table(frame: pd.DataFrame, name: str) -> None:
    TABLES_DIR.mkdir(parents=True, exist_ok=True)
    frame.to_csv(TABLES_DIR / name, index=False)


def _style(ax) -> None:
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.spines["left"].set_color(GRID)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=MUTED)


# ---------------------------------------------------------------- Tổng quan


def overview(
    windows: dict, previous: pd.DataFrame, current: pd.DataFrame
) -> dict[str, pd.DataFrame]:
    """Tab Tổng quan: thẻ số, đường theo tháng, cơ cấu tuổi (tháp), giới và hãng (cột chồng 100%)."""
    n0, n1 = len(previous), len(current)
    serious = lambda frame: int(frame[SERIOUS].any(axis=1).sum())  # noqa: E731
    cards = pd.DataFrame(
        [
            {
                "chỉ số": "Báo cáo",
                "kỳ trước": n0,
                "kỳ này": n1,
                "thay đổi %": round(100 * (n1 - n0) / n0, 1) if n0 else None,
            },
            {
                "chỉ số": "Nghiêm trọng (%)",
                "kỳ trước": round(_pct(serious(previous), n0), 1),
                "kỳ này": round(_pct(serious(current), n1), 1),
                "thay đổi %": None,
            },
        ]
    )

    monthly = _monthly(previous, current)
    _plot_monthly(monthly)

    composition, status = [], []
    for dimension in ("age_group", "sex", "manufacturer"):
        table = _composition(previous, current, dimension)
        composition.append(table)
        value = psi(table["prev_pct"].tolist(), table["cur_pct"].tolist())
        status.append(
            {
                "phép đo": DIMENSION_LABEL[dimension],
                "n kỳ trước": n0,
                "n kỳ này": n1,
                "psi": value,
                "trạng thái": shift_state(value, n0, n1),
            }
        )
    composition = pd.concat(composition, ignore_index=True)
    _plot_pyramid(
        composition[composition["dimension"] == "age_group"],
        "Cơ cấu theo nhóm tuổi",
        "admin_eda_age_pyramid.png",
    )
    _plot_stacked(composition[composition["dimension"] != "age_group"])

    status = pd.DataFrame(status)
    _save_table(monthly, "admin_eda_monthly.csv")
    _save_table(composition, "admin_eda_composition.csv")
    period = pd.DataFrame(
        [
            {"kỳ": "Kỳ trước", "từ": windows["baseline_start"], "đến": windows["baseline_end"]},
            {"kỳ": "Kỳ này", "từ": windows["current_start"], "đến": windows["current_end"]},
        ]
    )
    return {
        "period": period,
        "cards": cards,
        "shift_status": status,
        "monthly": monthly,
        "composition": composition,
    }


def _monthly(previous: pd.DataFrame, current: pd.DataFrame) -> pd.DataFrame:
    frames = []
    for name, frame in (("Kỳ trước", previous), ("Kỳ này", current)):
        counts = frame["recvdate"].dt.to_period("M").value_counts().sort_index()
        frames.append(
            pd.DataFrame(
                {"period": name, "month": counts.index.astype(str), "reports": counts.values}
            )
        )
    return pd.concat(frames, ignore_index=True)


def _plot_monthly(monthly: pd.DataFrame) -> None:
    """Một trục thời gian liền: kỳ trước nét đứt xám nối sang kỳ này nét liền màu."""
    months = monthly["month"].tolist()
    x = {m: i for i, m in enumerate(months)}
    prev = monthly[monthly["period"] == "Kỳ trước"]
    cur = monthly[monthly["period"] == "Kỳ này"]
    fig, ax = plt.subplots(figsize=(9, 3.4), layout="constrained")
    ax.plot(
        [x[m] for m in prev["month"]],
        prev["reports"],
        color=PREVIOUS,
        linestyle="--",
        marker="o",
        linewidth=2,
        label="Kỳ trước",
    )
    # Kỳ này bắt đầu từ điểm cuối kỳ trước để đường không bị đứt.
    xs = ([x[prev["month"].iloc[-1]]] if len(prev) else []) + [x[m] for m in cur["month"]]
    ys = ([prev["reports"].iloc[-1]] if len(prev) else []) + cur["reports"].tolist()
    ax.plot(
        xs,
        ys,
        color=CURRENT,
        marker="o",
        linewidth=2.5,
        markevery=list(range(1 if len(prev) else 0, len(xs))),
        label="Kỳ này",
    )
    ax.set_xticks(range(len(months)), [pd.Period(m).strftime("%m/%Y") for m in months])
    ax.set_ylim(bottom=0)
    ax.set_title("Theo tháng", loc="left", fontweight="bold")
    ax.legend(frameon=False, loc="upper left")
    _style(ax)
    _save(fig, "admin_eda_monthly.png")
    plt.show()


def _label(dimension: str, key: str) -> str:
    if dimension == "sex":
        return SEX_LABEL.get(key, key)
    if dimension == "manufacturer":
        return MANUFACTURER_LABEL.get(key, key)
    return "Không rõ" if key == "UNKNOWN" else key


def _composition(previous: pd.DataFrame, current: pd.DataFrame, dimension: str) -> pd.DataFrame:
    a = previous[dimension].fillna("UNKNOWN").value_counts()
    b = current[dimension].fillna("UNKNOWN").value_counts()
    keys = sorted(set(a.index) | set(b.index))
    if dimension == "age_group":
        keys = [k for k in AGE_ORDER if k in keys] + [k for k in keys if k not in AGE_ORDER]
    else:
        keys = sorted(keys, key=lambda k: -b.get(k, 0))
    rows = [
        {
            "dimension": dimension,
            "key": k,
            "label": _label(dimension, k),
            "prev_n": int(a.get(k, 0)),
            "cur_n": int(b.get(k, 0)),
            "prev_pct": _pct(int(a.get(k, 0)), len(previous)),
            "cur_pct": _pct(int(b.get(k, 0)), len(current)),
        }
        for k in keys
    ]
    table = pd.DataFrame(rows)
    table["delta_pp"] = table["cur_pct"] - table["prev_pct"]
    return table


def _plot_pyramid(table: pd.DataFrame, title: str, filename: str) -> None:
    """Tháp hai kỳ: kỳ trước bên trái, kỳ này bên phải, cùng thang %."""
    y = np.arange(len(table))
    fig, ax = plt.subplots(figsize=(8, 0.42 * len(table) + 1.4), layout="constrained")
    ax.barh(y, -table["prev_pct"], color=PREVIOUS, height=0.6, label="Kỳ trước")
    ax.barh(y, table["cur_pct"], color=CURRENT, height=0.6, label="Kỳ này")
    for i, (a, b) in enumerate(zip(table["prev_pct"], table["cur_pct"], strict=True)):
        ax.text(-a, i, f"{a:.1f}% ", ha="right", va="center", fontsize=9, color=MUTED)
        ax.text(b, i, f" {b:.1f}%", ha="left", va="center", fontsize=9)
    limit = 1.25 * max(table["prev_pct"].max(), table["cur_pct"].max())
    ax.set_xlim(-limit, limit)
    ax.set_yticks(y, table["label"])
    ax.invert_yaxis()
    ax.xaxis.set_major_formatter(lambda v, _: f"{abs(v):.0f}%")
    ax.axvline(0, color=GRID, linewidth=1)
    ax.set_title(title, loc="left", fontweight="bold")
    ax.legend(frameon=False, ncol=2, loc="lower right")
    _style(ax)
    _save(fig, filename)
    plt.show()


def _plot_stacked(table: pd.DataFrame) -> None:
    """Cột chồng 100% cho giới và hãng: mỗi kỳ một thanh; nhóm không rõ luôn màu xám."""
    dims = ["sex", "manufacturer"]
    fig, axes = plt.subplots(len(dims), 1, figsize=(9, 2.3 * len(dims)), layout="constrained")
    for ax, dimension in zip(axes, dims, strict=True):
        part = table[table["dimension"] == dimension]
        left = np.zeros(2)
        palette = iter(CATEGORICAL)
        for _, row in part.iterrows():
            color = PREVIOUS if row["key"] == "UNKNOWN" else next(palette)
            values = np.array([row["prev_pct"], row["cur_pct"]])
            ax.barh(
                [0, 1],
                values,
                left=left,
                color=color,
                edgecolor="white",
                label=row["label"],
                height=0.55,
            )
            for i, v in enumerate(values):
                if v >= 6:
                    ax.text(
                        left[i] + v / 2,
                        i,
                        f"{v:.0f}%",
                        ha="center",
                        va="center",
                        color="white",
                        fontsize=9,
                    )
            left += values
        ax.set_yticks([0, 1], ["Kỳ trước", "Kỳ này"])
        ax.invert_yaxis()
        ax.set_xlim(0, 100)
        ax.xaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
        ax.set_title(
            f"Cơ cấu theo {DIMENSION_LABEL[dimension].lower()}", loc="left", fontweight="bold"
        )
        ax.legend(
            frameon=False, ncol=len(part), loc="lower left", bbox_to_anchor=(0, 1.08), fontsize=9
        )
        _style(ax)
    _save(fig, "admin_eda_sex_manufacturer.png")
    plt.show()


# ---------------------------------------------------------------- Kết cục


def outcomes(previous: pd.DataFrame, current: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Tab Kết cục: tỷ lệ báo cáo có từng cờ trên toàn bộ báo cáo (cờ không loại trừ nhau)."""
    n0, n1 = len(previous), len(current)
    rows = []
    for key, label in OUTCOME_LABEL.items():
        a, b = int(previous[key].sum()), int(current[key].sum())
        value = binary_psi(a, n0, b, n1)
        rows.append(
            {
                "kết cục": label,
                "prev_n": a,
                "cur_n": b,
                "prev_pct": _pct(a, n0),
                "cur_pct": _pct(b, n1),
                "psi": value,
                "trạng thái": shift_state(value, n0, n1),
            }
        )
    table = pd.DataFrame(rows)
    table["delta_pp"] = table["cur_pct"] - table["prev_pct"]
    _plot_dumbbell(table)
    _save_table(table, "admin_eda_outcomes.csv")
    return {"outcomes": table}


def _plot_dumbbell(table: pd.DataFrame) -> None:
    """Hai chấm mỗi hàng (xám = kỳ trước, màu = kỳ này); đoạn xanh khi tăng, cam khi giảm."""
    y = np.arange(len(table))
    fig, ax = plt.subplots(figsize=(8, 0.55 * len(table) + 1.3), layout="constrained")
    for i, row in table.iterrows():
        a, b = row["prev_pct"], row["cur_pct"]
        color = CURRENT if b > a else DECREASE if b < a else PREVIOUS
        ax.plot([a, b], [i, i], color=color, linewidth=4, alpha=0.6, zorder=1)
        ax.text(
            a,
            i,
            f"{a:.1f}%  " if a <= b else f"  {a:.1f}%",
            ha="right" if a <= b else "left",
            va="center",
            fontsize=9,
            color=MUTED,
        )
        ax.text(
            b,
            i,
            f"  {b:.1f}%" if b >= a else f"{b:.1f}%  ",
            ha="left" if b >= a else "right",
            va="center",
            fontsize=9,
            fontweight="bold",
        )
    ax.scatter(table["prev_pct"], y, s=70, color=PREVIOUS, zorder=2, label="Kỳ trước")
    ax.scatter(table["cur_pct"], y, s=90, color=CURRENT, zorder=3, label="Kỳ này")
    ax.set_yticks(y, table["kết cục"])
    ax.invert_yaxis()
    ax.set_xlim(0, np.ceil(1.15 * max(table["prev_pct"].max(), table["cur_pct"].max())))
    ax.xaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
    ax.set_title("Kết cục", loc="left", fontweight="bold")
    ax.legend(frameon=False, ncol=2, loc="lower right")
    _style(ax)
    _save(fig, "admin_eda_outcomes_dumbbell.png")
    plt.show()


# ---------------------------------------------------------------- Triệu chứng


def _symptom_counts(frame: pd.DataFrame) -> pd.Series:
    return pd.Series([s for terms in frame["symptoms"] for s in set(terms)]).value_counts()


def _ranked(counts: pd.Series, n: int) -> list[str]:
    """Số báo cáo giảm dần, cùng số thì theo tên (như `Cohorts.terms` của API)."""
    ordered = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return [k for k, _ in ordered[:n]]


def top_symptoms(previous: pd.DataFrame, current: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Tab Triệu chứng: slope chart top 5, bảng top 10 kỳ này cùng triệu chứng rời top 10 kỳ trước."""
    n0, n1 = len(previous), len(current)
    c0, c1 = _symptom_counts(previous), _symptom_counts(current)
    top_now, top_before = _ranked(c1, TOP), _ranked(c0, TOP)
    keys = top_now + [k for k in top_before if k not in top_now]
    rows = []
    for k in keys:
        a, b = int(c0.get(k, 0)), int(c1.get(k, 0))
        value = binary_psi(a, n0, b, n1)
        rows.append(
            {
                "triệu chứng": k,
                "nhóm": "top kỳ này" if k in top_now else "rời top",
                "prev_n": a,
                "cur_n": b,
                "prev_pct": _pct(a, n0),
                "cur_pct": _pct(b, n1),
                "psi": value,
                "trạng thái": shift_state(value, n0, n1) if k in top_now else "",
            }
        )
    table = pd.DataFrame(rows)
    table["delta_pp"] = table["cur_pct"] - table["prev_pct"]
    _plot_slope(table, _ranked(c0, SLOPE_TOP), top_now[:SLOPE_TOP])
    _save_table(table, "admin_eda_top_symptoms.csv")
    return {"top_symptoms": table}


def _plot_slope(table: pd.DataFrame, before: list[str], after: list[str]) -> None:
    """Slope chart thứ hạng. Vào hoặc rời top: nét đứt nối với vùng "Ngoài top" (xếp theo %, không phải hạng thật)."""
    rows = table.set_index("triệu chứng")
    items = [k for k in rows.index if k in before or k in after]
    out_start, out_step = SLOPE_TOP + 0.9, 0.55

    def outside(top: list[str], column: str) -> dict[str, float]:
        rest = sorted((k for k in items if k not in top), key=lambda k: -rows.loc[k, column])
        return {k: out_start + i * out_step for i, k in enumerate(rest)}

    out_before, out_after = outside(before, "prev_pct"), outside(after, "cur_pct")
    bottom = out_start + max(0, len(out_before) - 1, len(out_after) - 1) * out_step
    fig, ax = plt.subplots(figsize=(9, 0.55 * bottom + 1.2), layout="constrained")
    for k in items:
        a = before.index(k) + 1 if k in before else out_before[k]
        b = after.index(k) + 1 if k in after else out_after[k]
        moved = k not in before or k not in after
        color = (
            CURRENT
            if k not in before
            else (
                DECREASE
                if k not in after
                else (CURRENT if b < a else DECREASE if b > a else PREVIOUS)
            )
        )
        ax.plot(
            [0, 1],
            [a, b],
            color=color,
            linestyle="--" if moved else "-",
            linewidth=1.5 if moved else 2.5,
            alpha=0.6 if moved else 1,
            marker="o",
            markersize=4 if moved else 6,
        )
        p, c = rows.loc[k, "prev_pct"], rows.loc[k, "cur_pct"]
        ax.text(
            -0.03,
            a,
            f"{k}  {p:.1f}%",
            ha="right",
            va="center",
            fontsize=9,
            color="black" if k in before else color,
        )
        ax.text(
            1.03,
            b,
            f"{c:.1f}%  {k}",
            ha="left",
            va="center",
            fontsize=9,
            color="black" if k in after else color,
        )
    ax.axhline(
        SLOPE_TOP + 0.5,
        color=MUTED,
        linestyle="--",
        linewidth=1,
        xmin=-0.6,
        xmax=1.6,
        clip_on=False,
    )
    ax.text(-0.75, SLOPE_TOP + 0.4, f"Ngoài top {SLOPE_TOP}", fontsize=9, color=MUTED, va="bottom")
    ax.set_xlim(-0.05, 1.05)
    ax.set_ylim(bottom + 0.4, 0.5)
    ax.set_xticks([0, 1], ["Kỳ trước", "Kỳ này"], fontweight="bold")
    ax.xaxis.tick_top()
    ax.set_yticks([])
    for side in ax.spines.values():
        side.set_visible(False)
    ax.set_title("Top triệu chứng", loc="left", fontweight="bold", x=-0.75, pad=24)
    _save(fig, "admin_eda_top_symptoms_slope.png")
    plt.show()


def cooccurrence(previous: pd.DataFrame, current: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Đồ thị mạng cặp triệu chứng trong top 10 kỳ này; chỉ vẽ cặp có báo cáo ở ít nhất một kỳ."""
    n0, n1 = len(previous), len(current)
    terms = sorted(_ranked(_symptom_counts(current), TOP))

    def pair_counts(frame: pd.DataFrame) -> dict[tuple[str, str], int]:
        counts: dict[tuple[str, str], int] = {}
        for symptoms in frame["symptoms"]:
            present = sorted(set(symptoms) & set(terms))
            for pair in combinations(present, 2):
                counts[pair] = counts.get(pair, 0) + 1
        return counts

    p0, p1 = pair_counts(previous), pair_counts(current)
    rows = []
    for a, b in combinations(terms, 2):
        x, y = p0.get((a, b), 0), p1.get((a, b), 0)
        value = binary_psi(x, n0, y, n1)
        rows.append(
            {
                "cặp": f"{a} + {b}",
                "a": a,
                "b": b,
                "prev_n": x,
                "cur_n": y,
                "prev_pct": _pct(x, n0),
                "cur_pct": _pct(y, n1),
                "psi": value,
                "trạng thái": shift_state(value, n0, n1),
            }
        )
    table = pd.DataFrame(rows)
    table["delta_pp"] = table["cur_pct"] - table["prev_pct"]
    _plot_network(table, _symptom_counts(current), n1)
    _save_table(table, "admin_eda_cooccurrence.csv")
    nonzero = table[(table["prev_n"] > 0) | (table["cur_n"] > 0)]
    return {"pairs": nonzero.sort_values("cur_pct", ascending=False), "all_pairs": table}


def _plot_network(table: pd.DataFrame, counts: pd.Series, n1: int) -> None:
    """Nút = triệu chứng (cỡ theo % kỳ này), cạnh dày theo % kỳ này; xanh tăng, cam giảm, nét đứt khi chỉ có ở một kỳ."""
    edges = table[(table["prev_n"] > 0) | (table["cur_n"] > 0)]
    if edges.empty:
        print("Không có cặp nào trong top triệu chứng.")
        return
    nodes = list(dict.fromkeys([*edges["a"], *edges["b"]]))
    n = len(nodes)
    # Cùng bố cục vòng tròn của ECharts: nút i ở góc (i + 0,5)·360°/n.
    pos = {
        k: (cos(2 * pi * (i + 0.5) / n), -sin(2 * pi * (i + 0.5) / n)) for i, k in enumerate(nodes)
    }
    max_edge = max(edges["cur_pct"].max(), edges["prev_pct"].max())
    max_node = max(_pct(int(counts.get(k, 0)), n1) for k in nodes) or 1
    fig, ax = plt.subplots(figsize=(8, 6.5), layout="constrained")
    for _, e in edges.iterrows():
        once = not e["prev_n"] or not e["cur_n"]
        color = (
            CURRENT
            if e["cur_pct"] > e["prev_pct"]
            else DECREASE if e["cur_pct"] < e["prev_pct"] else PREVIOUS
        )
        width = 1 + 9 * max(e["cur_pct"], e["prev_pct"] if once else 0) / max_edge
        (x1, y1), (x2, y2) = pos[e["a"]], pos[e["b"]]
        ax.plot(
            [x1, x2],
            [y1, y2],
            color=color,
            linewidth=width,
            linestyle="--" if once else "-",
            alpha=0.7 if once else 0.9,
            zorder=1,
        )
    for k, (x, y) in pos.items():
        size = _pct(int(counts.get(k, 0)), n1)
        ax.scatter(
            [x],
            [y],
            s=(14 + 30 * sqrt(size / max_node)) ** 2,
            color="white",
            edgecolor=MUTED,
            linewidth=1.5,
            zorder=2,
        )
        ax.text(x * 1.18, y * 1.18, k, ha="left" if x >= 0 else "right", va="center", fontsize=9)
    ax.set_xlim(-2, 2)
    ax.set_ylim(-1.4, 1.4)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title("Cặp đồng xuất hiện", loc="left", fontweight="bold")
    fig.text(
        0.5,
        0.02,
        "━ tăng (xanh)   ━ giảm (cam)   ┅ chỉ có ở một kỳ\nNét dày = % kỳ này",
        ha="center",
        fontsize=9,
        color=MUTED,
    )
    _save(fig, "admin_eda_cooccurrence_network.png")
    plt.show()
