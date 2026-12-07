"""Train lại UC8 trên một khoảng ngày của kho (quản trị viên chọn), nhãn từ bốn cờ nghiêm trọng của kho.

Cùng đặc trưng, nhóm tham chiếu và cách chọn ngưỡng với `uc8_logistic.fit_model`; khác ở nguồn nhãn (kho chỉ có
HOSPITAL, L_THREAT, DISABLE, DIED) và mốc chia tập: 60% / 20% / 20% đầu-giữa-cuối theo ngày nhận trong khoảng.
Kết quả là ứng viên `<version>.joblib` + `<version>.meta.json`; EDA tĩnh của tập train (mật độ từng trường theo
kết cục, tỷ lệ nhóm) nằm trong khóa `density` và đi cùng gói trọng số khi công bố.
"""

from __future__ import annotations

import hashlib
import json
import platform
from datetime import UTC, datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
import statsmodels
import statsmodels.api as sm
from scipy.special import expit
from sklearn.preprocessing import OneHotEncoder

from analysis.uc8_logistic import (
    CORE_FLAGS,
    FEATURES,
    align_categories,
    evaluate,
    file_sha256,
    operating_threshold,
    period_features,
    read_cohort,
    score,
    supported_categories,
    train_density,
)

MIN_REPORTS = 500


def _profile(aligned: pd.DataFrame) -> dict:
    """Tỷ lệ từng nhóm (đúng nhóm mô hình dùng) trên tập train: mốc so sánh để đo lệch phân phối."""
    return {
        column: {str(k): float(v) for k, v in aligned[column].value_counts(normalize=True).items()}
        for column in FEATURES
    }


def fit_from_warehouse(cohort_csv: Path, model_dir: Path, start: str, end: str) -> dict:
    cohort = read_cohort(cohort_csv)
    if len(cohort) < MIN_REPORTS:
        raise ValueError(
            f"Khoảng đã chọn chỉ có {len(cohort):,} báo cáo; cần ít nhất {MIN_REPORTS:,}."
        )
    if cohort["report_key"].duplicated().any() or cohort["recvdate"].isna().any():
        raise ValueError("Cohort phải có mỗi báo cáo một dòng và ngày nhận hợp lệ.")
    y = cohort["core_outcome_mask"].ne(0).to_numpy(dtype="int8")
    dates = cohort["recvdate"]
    validation_from = dates.quantile(0.6).normalize()
    test_from = dates.quantile(0.8).normalize()
    splits = {
        "train": dates.lt(validation_from),
        "validation": dates.ge(validation_from) & dates.lt(test_from),
        "test": dates.ge(test_from),
    }
    for name, mask in splits.items():
        if len(np.unique(y[mask.to_numpy()])) != 2:
            raise ValueError(f"Tập {name} chỉ có một loại nhãn; hãy chọn khoảng ngày rộng hơn.")

    features = period_features(cohort)
    train = splits["train"].to_numpy()
    levels = supported_categories(features, splits["train"])
    aligned, unseen = align_categories(features, levels)
    encoder = OneHotEncoder(
        categories=[levels[column] for column in FEATURES],
        drop=[reference for reference, _ in FEATURES.values()],
        sparse_output=False,
        handle_unknown="error",
    )
    encoder.fit(aligned.loc[train])
    design = encoder.transform(aligned)
    x_train = sm.add_constant(design[train], has_constant="add")
    if np.linalg.matrix_rank(x_train.T @ x_train) != x_train.shape[1]:
        raise ValueError("Đặc trưng trên tập train bị cộng tuyến; hãy chọn khoảng ngày rộng hơn.")
    result = sm.GLM(y[train], x_train, family=sm.families.Binomial()).fit(cov_type="HC0")
    if not result.converged or not np.isfinite(result.params).all():
        raise ValueError("Logistic regression không hội tụ trên khoảng đã chọn.")
    scores = expit(result.params[0] + design @ result.params[1:])
    validation = splits["validation"].to_numpy()
    threshold = operating_threshold(y[validation], scores[validation])
    metrics = {}
    for name, mask in splits.items():
        m = mask.to_numpy()
        metrics[name] = {
            "first_received": dates[mask].min().date().isoformat(),
            "last_received": dates[mask].max().date().isoformat(),
            **evaluate(y[m], scores[m], threshold),
        }

    identity = [
        "warehouse",
        file_sha256(cohort_csv),
        list(FEATURES),
        levels,
        np.round(result.params, 12).tolist(),
    ]
    version = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:16]
    versions = {
        "python": platform.python_version(),
        "sklearn": sklearn.__version__,
        "statsmodels": statsmodels.__version__,
        "pandas": pd.__version__,
    }
    density = train_density(cohort.loc[train], y[train])
    density["profile"] = _profile(aligned.loc[train])
    bundle = {
        "version": version,
        "levels": levels,
        "encoder": encoder,
        "coefficients": result.params.copy(),
        "threshold": threshold,
        "inputs": list(FEATURES),
        "versions": versions,
        "density": density,
    }
    model_dir.mkdir(parents=True, exist_ok=True)
    path = model_dir / f"{version}.joblib"
    joblib.dump(bundle, path)
    reproduced = score(joblib.load(path), cohort.loc[splits["test"]])
    np.testing.assert_allclose(
        reproduced["serious_flag_score"], scores[splits["test"].to_numpy()], atol=1e-12, rtol=0
    )
    meta = {
        "kind": "uc8",
        "version": version,
        "trained_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "source": "warehouse",
        "window": {"start": start, "end": end},
        "label": {"definition": list(CORE_FLAGS), "positive": int(y.sum())},
        "reports": len(cohort),
        "threshold": threshold,
        "splits": metrics,
        "unseen_levels": unseen,
        "versions": versions,
    }
    (model_dir / f"{version}.meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    return meta
