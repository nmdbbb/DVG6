"""Report-level noise/anomaly scores for binary VAERS symptom profiles."""

from __future__ import annotations

import pandas as pd

from analysis.noise_scoring import score_symptom_profiles  # noqa: F401 (notebook import từ đây)
from analysis.notebook_utils import query_df


def load_symptom_profiles(
    *,
    sample_size: int = 5_000,
    min_prevalence_pct: float = 0.5,
    max_symptoms: int = 100,
) -> tuple[pd.DataFrame, list[str], pd.DataFrame]:
    """Load a deterministic report sample and symptoms meeting prevalence threshold.

    Prevalence is calculated over all reports in ``core.fct_report``; the sample
    only limits the report-by-symptom matrix used for local scoring.
    """
    if sample_size < 2:
        raise ValueError("sample_size phải từ 2 trở lên để tính k-NN.")
    if not 0 <= min_prevalence_pct <= 100:
        raise ValueError("min_prevalence_pct phải nằm trong [0, 100].")
    if max_symptoms < 1:
        raise ValueError("max_symptoms phải từ 1 trở lên.")

    prevalence = query_df(
        """
        SELECT ds.symptom_name,
               COUNT(DISTINCT fs.report_key)::bigint AS report_count,
               100.0 * COUNT(DISTINCT fs.report_key)
                   / NULLIF((SELECT COUNT(*) FROM core.fct_report), 0) AS prevalence_pct
        FROM core.fct_report_symptom fs
        JOIN core.dim_symptom ds ON ds.symptom_key = fs.symptom_key
        WHERE fs.symptom_key <> -1
        GROUP BY ds.symptom_name
        HAVING 100.0 * COUNT(DISTINCT fs.report_key)
                   / NULLIF((SELECT COUNT(*) FROM core.fct_report), 0) >= %s
        ORDER BY report_count DESC, ds.symptom_name
        LIMIT %s
        """,
        [min_prevalence_pct, max_symptoms],
    ).to_pandas()
    symptoms = prevalence["symptom_name"].astype(str).tolist()
    if not symptoms:
        raise ValueError("Không có triệu chứng nào đạt prevalence threshold đã chọn.")

    long = query_df(
        """
        WITH sampled_reports AS (
            SELECT report_key
            FROM core.fct_report
            ORDER BY md5(report_key::text)
            LIMIT %s
        )
        SELECT sr.report_key, ds.symptom_name
        FROM sampled_reports sr
        LEFT JOIN core.fct_report_symptom fs
          ON fs.report_key = sr.report_key AND fs.symptom_key <> -1
        LEFT JOIN core.dim_symptom ds
          ON ds.symptom_key = fs.symptom_key AND ds.symptom_name = ANY(%s)
        GROUP BY sr.report_key, ds.symptom_name
        ORDER BY sr.report_key, ds.symptom_name
        """,
        [sample_size, symptoms],
    ).to_pandas()
    report_keys = sorted(long["report_key"].unique().tolist())
    selected = long.dropna(subset=["symptom_name"])
    if selected.empty:
        matrix = pd.DataFrame(0, index=report_keys, columns=symptoms, dtype="uint8")
    else:
        matrix = (
            selected.assign(present=1)
            .pivot(index="report_key", columns="symptom_name", values="present")
            .reindex(index=report_keys, columns=symptoms)
            .fillna(0)
            .astype("uint8")
        )
    profiles = matrix.reset_index()
    return profiles, symptoms, prevalence


def report_sensitivity(
    report_key: int, flagged_keys: list[int], rarest_pattern: str | None
) -> pd.DataFrame:
    """Độ nhạy của một báo cáo: số báo cáo của từng triệu chứng nó chứa (và cặp hiếm nhất) ở ba mức.

    Cùng định nghĩa với panel "Độ nhạy" của trang Xử lý dữ liệu (`api/services/noise_review.py`):
    giữ tất cả, bỏ báo cáo này, bỏ mọi báo cáo gắn cờ. Đếm trên toàn bộ core, không chỉ mẫu chấm điểm.
    Không xóa gì khỏi kho.
    """
    keys = [int(k) for k in flagged_keys]
    total = query_df("SELECT count(*)::bigint AS n FROM core.fct_report").to_pandas()["n"].iloc[0]
    flagged_total = (
        query_df(
            "SELECT count(*)::bigint AS n FROM core.fct_report WHERE report_key = ANY(%s)", [keys]
        )
        .to_pandas()["n"]
        .iloc[0]
    )
    symptoms = query_df(
        """
        WITH own AS (
            SELECT DISTINCT fs.symptom_key FROM core.fct_report_symptom fs
            WHERE fs.report_key = %s AND fs.symptom_key <> -1
        )
        SELECT ds.symptom_name AS label,
               count(DISTINCT fs.report_key)::bigint AS all_reports,
               count(DISTINCT fs.report_key) FILTER (WHERE fs.report_key = ANY(%s))::bigint AS flagged_reports
        FROM core.fct_report_symptom fs
        JOIN own USING (symptom_key)
        JOIN core.dim_symptom ds ON ds.symptom_key = fs.symptom_key
        GROUP BY ds.symptom_name
        """,
        [int(report_key), keys],
    ).to_pandas()
    rows = [
        {"label": r.label, "all": int(r.all_reports), "flagged": int(r.flagged_reports)}
        for r in symptoms.itertuples()
    ]
    parts = (rarest_pattern or "").split(" + ")
    if len(parts) == 2:
        pair = (
            query_df(
                """
            WITH both_symptoms AS (
                SELECT fs.report_key FROM core.fct_report_symptom fs
                JOIN core.dim_symptom ds USING (symptom_key) WHERE ds.symptom_name = %s
                INTERSECT
                SELECT fs.report_key FROM core.fct_report_symptom fs
                JOIN core.dim_symptom ds USING (symptom_key) WHERE ds.symptom_name = %s
            )
            SELECT count(*)::bigint AS all_reports,
                   count(*) FILTER (WHERE report_key = ANY(%s))::bigint AS flagged_reports
            FROM both_symptoms
            """,
                [parts[0], parts[1], keys],
            )
            .to_pandas()
            .iloc[0]
        )
        if int(pair["all_reports"]):
            rows.insert(
                0,
                {
                    "label": f"{parts[0]} + {parts[1]}",
                    "all": int(pair["all_reports"]),
                    "flagged": int(pair["flagged_reports"]),
                },
            )
    rows.append({"label": "Tổng báo cáo", "all": int(total), "flagged": int(flagged_total)})
    table = pd.DataFrame(rows)
    # Báo cáo đang xét chứa mọi triệu chứng/cặp được đo, nên bỏ nó đi thì mỗi số giảm 1.
    table["bỏ báo cáo này"] = table["all"] - 1
    table[f"bỏ {int(flagged_total)} gắn cờ"] = table["all"] - table["flagged"]
    table["đổi tương đối khi bỏ gắn cờ (%)"] = 100 * table["flagged"] / table["all"]
    return table.rename(columns={"label": "chỉ số", "all": "tất cả"}).drop(columns=["flagged"])
