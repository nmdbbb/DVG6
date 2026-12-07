"""Pure report-level scoring for binary symptom profiles.

This module has no database or notebook side effects so it can be shared by
the notebooks and the administrator API.
"""

from __future__ import annotations

from itertools import combinations

import numpy as np
import pandas as pd
from sklearn.neighbors import NearestNeighbors


def score_symptom_profiles(
    profiles: pd.DataFrame,
    symptoms: list[str],
    *,
    k: int = 10,
) -> pd.DataFrame:
    """Score reports by normalized Hamming k-NN distance and rare symptom patterns."""
    if k < 1:
        raise ValueError("k phải từ 1 trở lên.")
    if len(profiles) < 2:
        raise ValueError("Cần ít nhất hai report để tính k-NN.")
    if not symptoms:
        raise ValueError("Cần ít nhất một triệu chứng để tính điểm.")

    x = profiles[symptoms].to_numpy(dtype=np.uint8)
    n_reports = len(x)
    n_neighbors = min(k + 1, n_reports)
    nn = NearestNeighbors(n_neighbors=n_neighbors, metric="hamming", algorithm="brute", n_jobs=-1)
    nn.fit(x)
    distances, indices = nn.kneighbors(x)
    actual_k = min(k, n_reports - 1)
    knn_scores = np.empty(n_reports, dtype=float)
    for row in range(n_reports):
        non_self = distances[row][indices[row] != row]
        knn_scores[row] = float(non_self[:actual_k].mean())

    symptom_counts = x.sum(axis=0).astype(int)
    pair_counts = x.astype(np.int32).T @ x.astype(np.int32)
    pattern_scores: list[float] = []
    rarest_pattern: list[str] = []
    rarest_support: list[int] = []
    for row in x:
        present = np.flatnonzero(row)
        if len(present) >= 2:
            pairs = list(combinations(present.tolist(), 2))
            supports = np.array([pair_counts[a, b] for a, b in pairs], dtype=float)
            surprisals = -np.log((supports + 1.0) / (n_reports + 1.0))
            rarest = int(np.argmax(surprisals))
            pattern_scores.append(float(surprisals.mean()))
            left, right = pairs[rarest]
            rarest_pattern.append(f"{symptoms[left]} + {symptoms[right]}")
            rarest_support.append(int(supports[rarest]))
        elif len(present) == 1:
            item = int(present[0])
            pattern_scores.append(float(-np.log((symptom_counts[item] + 1.0) / (n_reports + 1.0))))
            rarest_pattern.append(symptoms[item])
            rarest_support.append(int(symptom_counts[item]))
        else:
            pattern_scores.append(0.0)
            rarest_pattern.append("NO_SYMPTOM")
            rarest_support.append(0)

    result = profiles[["report_key"]].copy().reset_index(drop=True)
    result["n_selected_symptoms"] = x.sum(axis=1)
    result["knn_hamming_score"] = knn_scores
    result["rare_pattern_score"] = pattern_scores
    result["rarest_pattern_in_report"] = rarest_pattern
    result["rarest_pattern_sample_support"] = rarest_support
    result["knn_review_top_1pct"] = result["knn_hamming_score"] >= result[
        "knn_hamming_score"
    ].quantile(0.99)
    result["pattern_review_top_1pct"] = result["rare_pattern_score"] >= result[
        "rare_pattern_score"
    ].quantile(0.99)
    return result.sort_values("knn_hamming_score", ascending=False).reset_index(drop=True)
