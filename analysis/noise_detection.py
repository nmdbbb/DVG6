"""Report-level noise/anomaly scores for binary VAERS symptom profiles."""

from __future__ import annotations

import pandas as pd

from analysis.notebook_utils import query_df
from analysis.noise_scoring import score_symptom_profiles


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
