"""Produce the versioned UC8 snapshot read by the doctor dashboard."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from analysis.uc8_logistic import (
    CORE_FLAGS,
    EXTRA_FLAGS,
    FEATURES,
    file_sha256,
    json_file,
    merge_outcomes,
    period_features,
    read_cohort,
    score,
)

GROUPS = ("age_group", "sex", "manufacturer")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cohort", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    metrics_file = args.run / "metrics.json"
    metrics = json.loads(metrics_file.read_text())
    bundle = joblib.load(args.run / "model.joblib")
    inputs = metrics["provenance"]
    version = metrics["version"]
    if file_sha256(args.cohort) != inputs["cohort_sha256"] or bundle["version"] != version:
        raise ValueError("UC8 model, source cohort and metrics must refer to the same run.")
    cohort = read_cohort(args.cohort).sort_values("report_key").reset_index(drop=True)
    if cohort["report_key"].duplicated().any():
        raise ValueError("Expected one canonical row per report.")
    mask, audit = merge_outcomes(cohort, args.source, inputs["source_archive_sha256"])
    if any(metrics["target"][key] != value for key, value in audit.items()):
        raise ValueError("The observed flags do not match the training run.")
    scored = score(bundle, cohort)
    predicted = scored["predicted_serious_flag"].to_numpy(dtype=bool)
    test = metrics["splits"]["test"]
    days = cohort["recvdate"].to_numpy(dtype="datetime64[D]")
    held = (days >= np.datetime64(test["first_received"])) & (
        days <= np.datetime64(test["last_received"])
    )
    actual = mask != 0
    confusion = {
        "tp": int((held & actual & predicted).sum()),
        "fp": int((held & ~actual & predicted).sum()),
        "tn": int((held & ~actual & ~predicted).sum()),
        "fn": int((held & actual & ~predicted).sum()),
    }
    if confusion != test["confusion_matrix"]:
        raise ValueError("Published predictions do not reproduce the held-out confusion matrix.")

    features = period_features(cohort)
    codes, labels = {}, {}
    for group in FEATURES:
        category = pd.Categorical(features[group])
        codes[group] = category.codes.astype("uint8")
        labels[group] = category.categories.tolist()
    meta = {
        "version": version,
        "model": "Logistic Regression",
        "threshold": bundle["threshold"],
        "source_batches": sorted(
            {str(row["batch_id"]) for row in inputs["cohort_export"]["source_batches"]}
        ),
        "start": str(days.min()),
        "end": str(days.max()),
        "reports": len(cohort),
        "outcomes": [*CORE_FLAGS, *EXTRA_FLAGS],
        "groups": {key: labels[key] for key in GROUPS},
        "monitor_features": labels,
        "trained_at": datetime.fromtimestamp(metrics_file.stat().st_mtime, UTC).isoformat(),
        "provenance": inputs,
        "target": metrics["target"],
        "splits": metrics["splits"],
        "odds_ratios": pd.read_csv(args.run / "odds_ratios.csv").to_dict("records"),
    }
    args.output.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        args.output / f"{version}.npz",
        report_key=cohort["report_key"].to_numpy(dtype="int64"),
        day=days,
        outcome_mask=mask,
        predicted=predicted,
        score=scored["serious_flag_score"].to_numpy(),
        **codes,
    )
    json_file(args.output / f"{version}.json", meta)
    print(f"Verified {len(cohort):,} reports and held-out predictions for UC8 {version}")


if __name__ == "__main__":
    main()
