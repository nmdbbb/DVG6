"""Report-level noise/anomaly scores for binary VAERS symptom profiles."""

from __future__ import annotations

from itertools import combinations

import numpy as np
import pandas as pd
from sklearn.neighbors import NearestNeighbors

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


def score_symptom_profiles(
    profiles: pd.DataFrame,
    symptoms: list[str],
    *,
    k: int = 10,
) -> pd.DataFrame:
    """Score reports by normalized Hamming k-NN distance and rare symptom pairs."""
    if k < 1:
        raise ValueError("k phải từ 1 trở lên.")
    if len(profiles) < 2:
        raise ValueError("Cần ít nhất hai report để tính k-NN.")

    x = profiles[symptoms].to_numpy(dtype=np.uint8)
    n_reports = len(x)
    n_neighbors = min(k + 1, n_reports)
    nn = NearestNeighbors(n_neighbors=n_neighbors, metric="hamming", algorithm="brute", n_jobs=-1)
    nn.fit(x)
    distances, indices = nn.kneighbors(x)
    knn_scores = np.empty(n_reports, dtype=float)
    actual_k = min(k, n_reports - 1)
    for row in range(n_reports):
        non_self = distances[row][indices[row] != row]
        knn_scores[row] = float(non_self[:actual_k].mean())

    symptom_counts = x.sum(axis=0).astype(int)
    integer_x = x.astype(np.int32)
    pair_counts = integer_x.T @ integer_x
    pair_scores = np.zeros(n_reports, dtype=float)
    rarest_pattern = []
    rarest_pattern_support = []
    for row in x:
        present = np.flatnonzero(row)
        if len(present) >= 2:
            pairs = list(combinations(present.tolist(), 2))
            supports = np.array([pair_counts[left, right] for left, right in pairs], dtype=float)
            probabilities = (supports + 1.0) / (n_reports + 1.0)
            surprisals = -np.log(probabilities)
            chosen = int(np.argmax(surprisals))
            pair_scores[len(rarest_pattern)] = float(surprisals.mean())
            left, right = pairs[chosen]
            rarest_pattern.append(f"{symptoms[left]} + {symptoms[right]}")
            rarest_pattern_support.append(int(supports[chosen]))
        elif len(present) == 1:
            item = int(present[0])
            probability = (symptom_counts[item] + 1.0) / (n_reports + 1.0)
            pair_scores[len(rarest_pattern)] = float(-np.log(probability))
            rarest_pattern.append(symptoms[item])
            rarest_pattern_support.append(int(symptom_counts[item]))
        else:
            pair_scores[len(rarest_pattern)] = 0.0
            rarest_pattern.append("NO_SYMPTOM")
            rarest_pattern_support.append(0)

    result = profiles[["report_key"]].copy().reset_index(drop=True)
    result["n_selected_symptoms"] = x.sum(axis=1)
    result["knn_hamming_score"] = knn_scores
    result["rare_pattern_score"] = pair_scores
    result["rarest_pattern_in_report"] = rarest_pattern
    result["rarest_pattern_sample_support"] = rarest_pattern_support
    result["knn_review_top_1pct"] = result["knn_hamming_score"] >= result["knn_hamming_score"].quantile(0.99)
    result["pattern_review_top_1pct"] = result["rare_pattern_score"] >= result["rare_pattern_score"].quantile(0.99)
    return result.sort_values("knn_hamming_score", ascending=False).reset_index(drop=True)
