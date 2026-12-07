"""Train and score the UC8 logistic model for recorded VAERS outcomes."""

import argparse
import hashlib
import json
import platform
from pathlib import Path
from zipfile import ZipFile

import joblib
import matplotlib
import numpy as np
import pandas as pd
import sklearn
import statsmodels
import statsmodels.api as sm
from matplotlib import pyplot as plt
from scipy.special import expit
from scipy.stats import gaussian_kde
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.preprocessing import OneHotEncoder

matplotlib.use("Agg")

CORE_FLAGS = ("HOSPITAL", "L_THREAT", "DISABLE", "DIED")
EXTRA_FLAGS = ("X_STAY", "BIRTH_DEFECT")
RAW_KEYS = ("report_key", "recvdate", "core_outcome_mask")
FEATURES = {
    "age_group": ("31-50", "Nhóm tuổi"),
    "sex": ("F", "Giới tính"),
    "manufacturer": ("PFIZER-BIONTECH", "Hãng vắc xin"),
    "dose": ("1", "Liều"),
    "onset_group": ("0-1", "Ngày khởi phát bệnh"),
    "symptom_group": ("0-2", "Số triệu chứng ghi nhận"),
}
VALUE_NAMES = {"UNKNOWN": "Không rõ", "MULTIPLE": "Nhiều giá trị", "F": "Nữ", "M": "Nam"}


def json_file(path, data):
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


def file_sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def merge_outcomes(cohort, archive_path, expected_sha256):
    if file_sha256(archive_path) != expected_sha256:
        raise ValueError("VAERS archive differs from the registered snapshot checksum.")
    with ZipFile(archive_path) as archive:
        members = [
            name for name in archive.namelist() if Path(name).name.upper() == "2021VAERSDATA.CSV"
        ]
        if len(members) != 1:
            raise ValueError("Expected one 2021VAERSDATA.csv member.")
        with archive.open(members[0]) as source:
            raw = pd.read_csv(
                source,
                encoding="cp1252",
                dtype="string",
                usecols=["VAERS_ID", "RECVDATE", *CORE_FLAGS, *EXTRA_FLAGS],
            )
    raw["report_key"] = pd.to_numeric(raw["VAERS_ID"].str.strip(), errors="coerce")
    raw = raw.loc[raw["report_key"].isin(cohort["report_key"])].copy()
    raw["report_key"] = raw["report_key"].astype("int64")
    raw["recvdate"] = pd.to_datetime(
        raw["RECVDATE"].str.strip(), format="%m/%d/%Y", errors="coerce"
    )
    for flag in (*CORE_FLAGS, *EXTRA_FLAGS):
        raw[flag] = raw[flag].str.strip().str.upper().eq("Y").fillna(False).astype(bool)
    raw["core_outcome_mask"] = sum(
        raw[flag].astype("uint8") * (1 << idx) for idx, flag in enumerate(CORE_FLAGS)
    )
    flags = raw[[*RAW_KEYS, *EXTRA_FLAGS]].drop_duplicates()
    if flags.duplicated(list(RAW_KEYS)).any():
        raise ValueError("Source reports disagree on supplemental flags for a canonical report.")
    merged = cohort.merge(
        flags, on=list(RAW_KEYS), how="left", validate="one_to_one", indicator=True
    )
    unmatched = int(merged["_merge"].ne("both").sum())
    if unmatched:
        raise ValueError(
            f"{unmatched:,} warehouse reports do not match the source ID, date and four flags."
        )
    base = merged["core_outcome_mask"].ne(0)
    supplemental = merged[list(EXTRA_FLAGS)].any(axis=1)
    target = (base | supplemental).astype("int8")
    counts = {
        flag: int(((merged["core_outcome_mask"].to_numpy() >> idx) & 1).sum())
        for idx, flag in enumerate(CORE_FLAGS)
    }
    counts.update({flag: int(merged[flag].sum()) for flag in EXTRA_FLAGS})
    mask = merged["core_outcome_mask"].to_numpy(dtype="uint8")
    for index, flag in enumerate(EXTRA_FLAGS, start=len(CORE_FLAGS)):
        mask |= merged[flag].to_numpy(dtype="uint8") << index
    return mask, {
        "positive": int(target.sum()),
        "core_four_positive": int(base.sum()),
        "positive_from_supplemental_flags_only": int((supplemental & ~base).sum()),
        "flag_counts": counts,
        "source_matched_reports": len(merged),
    }


def period_features(frame):
    result = frame[["age_group", "sex", "manufacturer", "dose"]].astype("string").fillna("UNKNOWN")
    for column in result:
        result[column] = result[column].str.strip().str.upper().replace("", "UNKNOWN")
    result["sex"] = result["sex"].where(result["sex"].isin(["F", "M"]), "UNKNOWN")
    days = pd.to_numeric(frame["onset_days"], errors="coerce")
    result["onset_group"] = (
        pd.cut(days, bins=[-1, 1, 7, 30, 365], labels=["0-1", "2-7", "8-30", "31-365"])
        .astype("string")
        .fillna("UNKNOWN")
    )
    count = pd.to_numeric(frame["symptom_count"], errors="coerce")
    # A zero after removing explicit outcomes can reveal that a report contained
    # only outcome terms. Keep it in the common low-count reference group.
    result["symptom_group"] = (
        pd.cut(count, bins=[-1, 2, 5, 9, np.inf], labels=["0-2", "3-5", "6-9", "10+"])
        .astype("string")
        .fillna("0-2")
    )
    return result[list(FEATURES)]


CATEGORICAL = ("age_group", "sex", "manufacturer", "dose")
# Biến số đo được trước khi chia nhóm; giới hạn trên trùng quy tắc đặt UNKNOWN của period_features.
NUMERIC = {"onset_days": 365, "symptom_count": None}
DENSITY_GRID = 160
KDE_SAMPLE = 50_000


def train_density(cohort, y, seed=0):
    """Mật độ của từng biến đầu vào trên tập train, tách theo nhãn nghiêm trọng.

    Biến số dùng Gaussian KDE (băng thông Scott, phản xạ tại 0 để không rò mật độ sang giá trị âm).
    Biến phân loại dùng tỷ lệ từng nhóm trong mỗi nhãn. Bác sĩ dùng để đặt báo cáo đang chấm vào phân bố train.
    """
    y = np.asarray(y, dtype=bool)
    rng = np.random.default_rng(seed)
    labels = {"serious": y, "other": ~y}
    groups = period_features(cohort)
    features = {}
    for column in CATEGORICAL:
        values = groups[column].to_numpy(dtype=object)
        categories = sorted(set(values.tolist()))
        features[column] = {
            "kind": "categorical",
            "categories": categories,
            **{
                name: [float((values[mask] == c).mean()) if mask.any() else 0.0 for c in categories]
                for name, mask in labels.items()
            },
        }
    for column, cap in NUMERIC.items():
        values = pd.to_numeric(cohort[column], errors="coerce").to_numpy(dtype=float)
        keep = (
            np.isfinite(values) & (values >= 0) & (values <= (cap if cap is not None else np.inf))
        )
        top = max(float(np.quantile(values[keep], 0.99)), 1.0)
        grid = np.linspace(0, top, DENSITY_GRID)
        entry = {"kind": "kde", "x": np.round(grid, 4).tolist()}
        for name, mask in labels.items():
            sample = values[keep & mask]
            if len(sample) > KDE_SAMPLE:
                sample = rng.choice(sample, KDE_SAMPLE, replace=False)
            if len(sample) < 2 or np.ptp(sample) == 0:
                entry[name] = [0.0] * len(grid)
                continue
            kde = gaussian_kde(sample)
            entry[name] = np.round(kde(grid) + kde(-grid), 8).tolist()
        entry["missing"] = {
            name: float((~keep & mask).sum() / max(mask.sum(), 1)) for name, mask in labels.items()
        }
        features[column] = entry
    return {
        "reports": int(len(y)),
        "serious": int(y.sum()),
        "bandwidth": "scott",
        "features": features,
    }


def supported_categories(frame, train):
    levels = {}
    for column, (reference, _) in FEATURES.items():
        observed = frame.loc[train, column].value_counts()
        if reference not in observed.index:
            raise ValueError(f"Reference {reference!r} unavailable in train for {column}.")
        levels[column] = sorted(observed.index.tolist())
    return levels


def align_categories(frame, levels):
    aligned = frame.copy()
    unseen = {}
    for column, (reference, _) in FEATURES.items():
        known = aligned[column].isin(levels[column])
        unseen[column] = int((~known).sum())
        fallback = "UNKNOWN" if "UNKNOWN" in levels[column] else reference
        aligned[column] = aligned[column].where(known, fallback)
    return aligned, unseen


def operating_threshold(y, scores):
    precision, recall, thresholds = precision_recall_curve(y, scores)
    total = precision[:-1] + recall[:-1]
    f1 = np.divide(
        2 * precision[:-1] * recall[:-1], total, where=total > 0, out=np.zeros_like(total)
    )
    return float(thresholds[int(f1.argmax())])


def evaluate(y, scores, threshold):
    predicted = scores >= threshold
    tn, fp, fn, tp = map(int, confusion_matrix(y, predicted, labels=[0, 1]).ravel())
    return {
        "reports": len(y),
        "positive": int(y.sum()),
        "prevalence": float(y.mean()),
        "average_precision": float(average_precision_score(y, scores)),
        "roc_auc": float(roc_auc_score(y, scores)),
        "precision": float(precision_score(y, predicted, zero_division=0)),
        "recall": float(recall_score(y, predicted, zero_division=0)),
        "f1": float(f1_score(y, predicted, zero_division=0)),
        "brier": float(brier_score_loss(y, scores)),
        "mean_estimated_probability": float(scores.mean()),
        "confusion_matrix": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
    }


def odds_table(encoder, fit, aligned_train, y_train):
    interval = fit.conf_int()
    rows = []
    index = 1
    for column, categories, drop in zip(
        FEATURES, encoder.categories_, encoder.drop_idx_, strict=True
    ):
        reference = categories[int(drop)]
        for category in categories:
            if category == reference:
                continue
            in_level = aligned_train[column].eq(category).to_numpy(dtype=bool)
            rows.append(
                {
                    "feature": column,
                    "category": category,
                    "reference": reference,
                    "train_reports": int(in_level.sum()),
                    "train_positive": int(y_train[in_level].sum()),
                    "log_odds": fit.params[index],
                    "odds_ratio": np.exp(fit.params[index]),
                    "ci95_low": np.exp(interval[index, 0]),
                    "ci95_high": np.exp(interval[index, 1]),
                }
            )
            index += 1
    return pd.DataFrame(rows)


def figures(odds, y, scores, path):
    # Keep every coefficient in the CSV and plot supported levels for easier reading.
    shown = odds.loc[odds["train_reports"].ge(200) & odds["train_positive"].ge(10)].reset_index(
        drop=True
    )
    fig, ax = plt.subplots(figsize=(10, max(4.5, 0.34 * len(shown) + 2)), layout="constrained")
    y_pos = np.arange(len(shown))
    labels = [
        f"{FEATURES[row.feature][1]} · {VALUE_NAMES.get(row.category, row.category)}"
        f" / {VALUE_NAMES.get(row.reference, row.reference)}"
        for row in shown.itertuples()
    ]
    estimate = shown["odds_ratio"].to_numpy()
    ax.errorbar(
        estimate,
        y_pos,
        xerr=[estimate - shown["ci95_low"], shown["ci95_high"] - estimate],
        fmt="o",
        capsize=3,
        color="#205e92",
    )
    ax.set(
        yticks=y_pos,
        yticklabels=labels,
        xscale="log",
        xlabel="Odds ratio hiệu chỉnh (KTC 95%, thang log)",
        title="UC8 · Đặc điểm liên quan đến báo cáo có cờ nghiêm trọng",
    )
    ax.axvline(1, linestyle="--", linewidth=1, color="#64748b")
    ax.invert_yaxis()
    ax.grid(axis="x", alpha=0.23)
    fig.savefig(path / "odds_ratios.png", dpi=165)
    plt.close(fig)

    precision, recall, _ = precision_recall_curve(y, scores)
    fig, ax = plt.subplots(figsize=(6.6, 4.3), layout="constrained")
    ax.step(recall, precision, where="post", color="#205e92", label="Logistic Regression")
    ax.axhline(y.mean(), linestyle="--", color="#64748b", label="Tỷ lệ nhãn dương trong tập test")
    ax.set(
        xlim=(0, 1),
        ylim=(0, 1),
        xlabel="Recall",
        ylabel="Precision",
        title="UC8 · Precision–Recall trên tập test",
    )
    ax.legend(frameon=False)
    ax.grid(alpha=0.2)
    fig.savefig(path / "precision_recall.png", dpi=165)
    plt.close(fig)


def read_cohort(path):
    return pd.read_csv(
        path,
        dtype={"age_group": "string", "sex": "string", "manufacturer": "string", "dose": "string"},
        parse_dates=["recvdate"],
    )


def fit_model(args):
    cohort = read_cohort(args.cohort)
    if cohort["report_key"].duplicated().any() or cohort["recvdate"].isna().any():
        raise ValueError("The cohort must contain unique reports with valid received dates.")
    print(f"Loaded {len(cohort):,} canonical reports.", flush=True)
    outcome_mask, audit = merge_outcomes(cohort, args.source, args.sha256)
    y = (outcome_mask != 0).astype("int8")
    dates = cohort["recvdate"]
    validation_from = pd.Timestamp(args.validation_from)
    test_from = pd.Timestamp(args.test_from)
    splits = {
        "train": dates.lt(validation_from),
        "validation": dates.ge(validation_from) & dates.lt(test_from),
        "test": dates.ge(test_from),
    }
    for name, mask in splits.items():
        if len(np.unique(y[mask])) != 2:
            raise ValueError(f"{name} must contain both labels. Check temporal cutoffs.")
        print(f"{name}: {int(mask.sum()):,} reports, {int(y[mask].sum()):,} positive", flush=True)

    features = period_features(cohort)
    train = splits["train"]
    levels = supported_categories(features, train)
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
        raise ValueError("Training features are collinear.")
    result = sm.GLM(y[train], x_train, family=sm.families.Binomial()).fit(cov_type="HC0")
    if not result.converged or not np.isfinite(result.conf_int()).all():
        raise ValueError("Logistic fit or coefficient intervals did not converge.")
    scores = expit(result.params[0] + design @ result.params[1:])
    validation = splits["validation"]
    threshold = operating_threshold(y[validation], scores[validation])
    metrics = {
        name: {
            "first_received": dates[mask].min().date().isoformat(),
            "last_received": dates[mask].max().date().isoformat(),
            **evaluate(y[mask], scores[mask], threshold),
        }
        for name, mask in splits.items()
    }
    provenance = {
        "cohort_sha256": file_sha256(args.cohort),
        "source_archive_sha256": args.sha256,
        "cohort_export": json.loads(args.export_metadata.read_text(encoding="utf-8")),
    }
    identity = [
        provenance,
        list(FEATURES),
        levels,
        args.validation_from,
        args.test_from,
        np.round(result.params, 12).tolist(),
    ]
    version = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:16]
    args.output.mkdir(parents=True, exist_ok=True)
    odd_ratios = odds_table(encoder, result, aligned.loc[train], y[train])
    odd_ratios.to_csv(args.output / "odds_ratios.csv", index=False)
    test = splits["test"]
    report = {
        "version": version,
        "model": "Logistic Regression (binomial GLM with logit link)",
        "provenance": provenance,
        "threshold": threshold,
        "threshold_source": "Maximum F1 on temporal validation",
        "target": {
            "definition": list((*CORE_FLAGS, *EXTRA_FLAGS)),
            "negative": "none of the six flags recorded as Y",
            **audit,
        },
        "label_checks": {
            "removed_outcome_terms": int(cohort["removed_term_count"].sum()),
            "reports_with_removed_terms": int(cohort["removed_term_count"].gt(0).sum()),
            "reports_without_retained_terms": int(cohort["symptom_count"].eq(0).sum()),
            "zero_policy": "Included in the 0–2 reference bin",
        },
        "onset_checks": {
            "onset_after_received_set_unknown": int(cohort["onset_after_received"].sum()),
            "onset_over_365_days_set_unknown": int(cohort["onset_days"].gt(365).sum()),
        },
        "features": {
            column: {
                "reference": reference,
                "levels_in_train": levels[column],
                "unseen_levels": unseen[column],
            }
            for column, (reference, _) in FEATURES.items()
        },
        "coefficient_ci": "95% Wald, HC0 robust covariance, train",
        "splits": metrics,
        "versions": {
            "python": platform.python_version(),
            "sklearn": sklearn.__version__,
            "statsmodels": statsmodels.__version__,
            "pandas": pd.__version__,
        },
    }
    json_file(args.output / "metrics.json", report)
    figures(odd_ratios, y[test], scores[test], args.output)
    bundle = {
        "version": version,
        "levels": levels,
        "encoder": encoder,
        "coefficients": result.params.copy(),
        "threshold": threshold,
        "inputs": list(FEATURES),
        "versions": report["versions"],
        "density": train_density(cohort.loc[train], np.asarray(y)[train.to_numpy()]),
    }
    joblib.dump(bundle, args.output / "model.joblib")
    # Verify that saved coefficients and preprocessing reproduce the held-out scores.
    saved = joblib.load(args.output / "model.joblib")
    reproduced = score(saved, cohort.loc[test])
    np.testing.assert_allclose(reproduced["serious_flag_score"], scores[test], atol=1e-12, rtol=0)
    print(
        json.dumps(
            {"version": version, "threshold": threshold, "target": audit, "test": metrics["test"]},
            ensure_ascii=False,
        ),
        flush=True,
    )


def score(bundle, frame):
    aligned, _ = align_categories(period_features(frame), bundle["levels"])
    values = bundle["encoder"].transform(aligned)
    coefficients = bundle["coefficients"]
    scores = expit(coefficients[0] + values @ coefficients[1:])
    return pd.DataFrame(
        {
            "serious_flag_score": scores,
            "predicted_serious_flag": (scores >= bundle["threshold"]).astype(int),
        },
        index=frame.index,
    )


def add_density(args):
    """Bổ sung mật độ tập train cho một gói trọng số đã có, không huấn luyện lại (giữ nguyên hệ số và phiên bản)."""
    bundle = joblib.load(args.model)
    cohort = read_cohort(args.cohort)
    outcome_mask, _ = merge_outcomes(cohort, args.source, args.sha256)
    y = np.asarray(outcome_mask != 0)
    train = cohort["recvdate"].lt(pd.Timestamp(args.validation_from))
    levels = supported_categories(period_features(cohort), train)
    if levels != bundle["levels"]:
        raise ValueError(
            "Cohort/validation cutoff does not reproduce the bundle's training levels."
        )
    bundle["density"] = train_density(cohort.loc[train], y[train.to_numpy()])
    joblib.dump(bundle, args.model)
    print(
        json.dumps({"version": bundle["version"], "train_reports": bundle["density"]["reports"]}),
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    fit = sub.add_parser("fit")
    fit.add_argument("cohort", type=Path)
    fit.add_argument("source", type=Path)
    fit.add_argument("output", type=Path)
    fit.add_argument("--sha256", required=True)
    fit.add_argument("--export-metadata", type=Path, required=True)
    fit.add_argument("--validation-from", default="2021-07-01")
    fit.add_argument("--test-from", default="2021-10-01")
    density = sub.add_parser("density", help="Add train-set densities to an existing model.joblib")
    density.add_argument("model", type=Path)
    density.add_argument("cohort", type=Path)
    density.add_argument("source", type=Path)
    density.add_argument("--sha256", required=True)
    density.add_argument("--validation-from", default="2021-07-01")
    predict = sub.add_parser("predict")
    predict.add_argument("model", type=Path)
    predict.add_argument("input", type=Path)
    predict.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.command == "fit":
        fit_model(args)
    elif args.command == "density":
        add_density(args)
    else:
        model = joblib.load(args.model)
        score(model, pd.read_csv(args.input, dtype={"dose": "string"})).to_csv(
            args.output, index=False
        )


if __name__ == "__main__":
    main()
