"""Fit and compare GPU clustering pipelines on VAERS report term sets."""

import argparse
import csv
import hashlib
import json
import os
from collections import Counter
from pathlib import Path
from time import perf_counter

import cupy as cp
import joblib
import numpy as np
from cuml import __version__ as cuml_version
from cuml.cluster import HDBSCAN
from cuml.manifold import UMAP
from cupyx.scipy.sparse import csr_matrix
from sklearn.feature_extraction.text import TfidfTransformer
from sklearn.metrics import adjusted_rand_score
from sklearn.metrics.cluster import contingency_matrix
from sklearn.preprocessing import MultiLabelBinarizer, normalize

UNASSIGNED = -1
INSUFFICIENT = -2

# Conservative exclusions for the symptom pilot. Results such as increased heart
# rate or decreased platelet count retain their own terms.
NON_SYMPTOM_TERMS = {
    "no adverse event",
    "off label use",
    "underdose",
    "overdose",
    "immunisation",
    "vaccination error",
    "drug ineffective",
    "vaccine positive rechallenge",
    "expired product administered",
    "extra dose administered",
    "incorrect dose administered",
    "wrong product administered",
    "incorrect product formulation administered",
    "electrocardiogram",
    "acoustic stimulation tests",
    "magnetic resonance imaging",
    "ultrasound scan",
    "ultrasound doppler",
    "blood pressure measurement",
    "body temperature",
    "heart rate",
    "sars-cov-2 test",
}
NON_SYMPTOM_PREFIXES = (
    "product administration error",
    "product use issue",
    "product storage error",
    "product preparation issue",
    "product administered to patient",
    "syringe issue",
    "device connection issue",
)


def excluded_term(term):
    name = term.casefold()
    return name in NON_SYMPTOM_TERMS or name.startswith(NON_SYMPTOM_PREFIXES)


def embed(matrix, seed, dimensions, min_dist=0.0):
    reducer = UMAP(
        n_neighbors=30,
        n_components=dimensions,
        min_dist=min_dist,
        metric="cosine",
        random_state=seed,
        output_type="cupy",
    )
    return reducer, reducer.fit_transform(csr_matrix(matrix))


def fit(embedding, method, minimum_size, minimum_samples):
    model = HDBSCAN(
        min_cluster_size=minimum_size,
        min_samples=minimum_samples,
        cluster_selection_method=method,
        prediction_data=True,
        output_type="cupy",
    )
    model.fit(embedding)
    return model, cp.asnumpy(model.labels_)


def coherence(matrix, labels, seed):
    rng = np.random.default_rng(seed)
    pairs = []
    for label in np.unique(labels[labels >= 0]):
        indices = np.flatnonzero(labels == label)
        left = rng.choice(indices, 100)
        offset = rng.integers(1, len(indices), size=100)
        right = indices[(np.searchsorted(indices, left) + offset) % len(indices)]
        pairs.extend(np.asarray(matrix[left].multiply(matrix[right]).sum(axis=1)).ravel())
    left = rng.integers(0, matrix.shape[0], 10_000)
    right = (left + rng.integers(1, matrix.shape[0], 10_000)) % matrix.shape[0]
    random_similarity = float(matrix[left].multiply(matrix[right]).sum() / len(left))
    return {
        "within_cluster_cosine": float(np.mean(pairs)) if pairs else None,
        "random_pair_cosine": random_similarity,
    }


def macro_jaccard(labels, repeat):
    overlap = contingency_matrix(labels, repeat)
    union = overlap.sum(axis=1, keepdims=True) + overlap.sum(axis=0, keepdims=True) - overlap
    actual_labels, repeat_labels = np.unique(labels), np.unique(repeat)
    matrix = (overlap / union)[actual_labels >= 0, :][:, repeat_labels >= 0]
    if not matrix.size:
        return 0.0
    return float((matrix.max(axis=1).mean() + matrix.max(axis=0).mean()) / 2)


def evaluate(full, partial, binary, args, subset, method, minimum_samples):
    start = perf_counter()
    model, labels = fit(full, method, args.minimum_size, minimum_samples)
    _, repeat = fit(partial, method, args.minimum_size, minimum_samples)
    main_subset = labels[subset]
    joint = (main_subset >= 0) & (repeat >= 0)
    jointly_assigned_ari = (
        float(adjusted_rand_score(main_subset[joint], repeat[joint]))
        if len(np.unique(main_subset[joint])) > 1 and len(np.unique(repeat[joint])) > 1
        else None
    )
    counts = Counter(int(label) for label in labels if label >= 0)
    assigned = int((labels >= 0).sum())
    largest = max(counts.values(), default=0)
    return (
        model,
        labels,
        {
            "method": method,
            "min_samples": minimum_samples,
            "clusters": len(counts),
            "assigned": assigned,
            "unassigned": int((labels == UNASSIGNED).sum()),
            "largest_cluster": largest,
            "largest_share_of_assigned": largest / assigned if assigned else 0.0,
            "coverage": assigned / len(labels),
            "subsample_reports": len(subset),
            "ari_including_unassigned": float(adjusted_rand_score(main_subset, repeat)),
            "ari_jointly_assigned": jointly_assigned_ari,
            "macro_cluster_jaccard": macro_jaccard(main_subset, repeat),
            "jointly_assigned": int(joint.sum()),
            **coherence(binary, labels, args.seed),
            "seconds": round(perf_counter() - start, 2),
        },
    )


def export_review_tables(output, reports, assignments, feature_terms):
    by_cluster = {}
    baseline = Counter()
    for report, assigned in zip(reports, assignments, strict=True):
        baseline.update(set(report[2]))
        if assigned[1] > 0:
            by_cluster.setdefault(assigned[1], []).append((report, assigned[4]))
    with (
        (output / "clusters.csv").open("w", newline="") as summary,
        (output / "review_sample.csv").open("w", newline="") as sample,
    ):
        writer, cases = csv.writer(summary), csv.writer(sample)
        writer.writerow(["cluster", "reports", "term", "in_cluster", "in_sample", "lift"])
        cases.writerow(
            ["cluster", "position", "report_key", "received", "membership_strength", "terms"]
        )
        for number, members in sorted(by_cluster.items()):
            counts = Counter(term for report, _ in members for term in set(report[2]))
            minimum = max(3, (len(members) + 19) // 20)
            top = sorted(
                (term for term, n in counts.items() if n >= minimum and term in feature_terms),
                key=lambda term: (-counts[term] ** 2 / baseline[term], -counts[term], term),
            )[:8]
            for term in top:
                lift = (counts[term] / len(members)) / (baseline[term] / len(reports))
                writer.writerow(
                    [number, len(members), term, counts[term], baseline[term], round(lift, 3)]
                )
            ranked = sorted(members, key=lambda item: (-item[1], item[0][0]))
            for kind, examples in (("core", ranked[:3]), ("boundary", ranked[-2:])):
                for (key, received, terms), strength in examples:
                    cases.writerow([number, kind, key, received, strength, " | ".join(terms)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--dimensions", type=int, default=15)
    parser.add_argument("--minimum-size", type=int, default=60)
    parser.add_argument("--minimum-samples", type=int, default=20)
    parser.add_argument("--minimum-term-reports", type=int, default=10)
    args = parser.parse_args()
    print(
        f"cuML {cuml_version}, CUDA_VISIBLE_DEVICES={os.environ.get('CUDA_VISIBLE_DEVICES')}",
        flush=True,
    )
    with args.sample.open() as source:
        meta = json.loads(next(source))
        reports = [json.loads(line) for line in source]

    term_frequency = Counter(term for _, _, terms in reports for term in set(terms))
    exclusions = sorted(term for term in term_frequency if excluded_term(term))
    terms = sorted(
        term
        for term, count in term_frequency.items()
        if count >= args.minimum_term_reports and not excluded_term(term)
    )
    vocab = set(terms)
    encoder = MultiLabelBinarizer(classes=terms, sparse_output=True)
    features = encoder.fit_transform(
        [[t for t in values if t in vocab] for _, _, values in reports]
    ).astype(np.float32)
    # Require at least two retained terms for a co-reporting profile.
    eligible = np.flatnonzero(features.getnnz(axis=1) >= 2)
    if len(eligible) < max(100, args.minimum_size * 2):
        parser.error("Too few reports with at least two retained terms.")
    raw = features[eligible]
    binary = normalize(raw)
    tfidf = TfidfTransformer()
    weighted = tfidf.fit_transform(raw)
    rng = np.random.default_rng(args.seed + 1)
    subset = np.sort(rng.choice(len(eligible), int(len(eligible) * 0.8), replace=False))
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    metrics = {}
    candidates = {}
    for name, matrix in (("binary", binary), ("tfidf", weighted)):
        print(f"Fitting {name} on {len(eligible)} reports and {len(terms)} terms", flush=True)
        reducer, full = embed(matrix, args.seed, args.dimensions)
        _, partial = embed(matrix[subset], args.seed + 1, args.dimensions)
        for method in ("eom", "leaf"):
            for minimum_samples in sorted(
                {args.minimum_samples, max(2, args.minimum_samples // 2)}
            ):
                key = f"{name}-{method}-{minimum_samples}"
                model, labels, metrics[key] = evaluate(
                    full,
                    partial,
                    binary,
                    args,
                    subset,
                    method,
                    minimum_samples,
                )
                candidates[key] = name, reducer, model, labels
                print(json.dumps({key: metrics[key]}, ensure_ascii=False), flush=True)

    viable = [
        key
        for key, values in metrics.items()
        if values["clusters"] > 1 and values["ari_jointly_assigned"] is not None
    ]
    balanced = [
        key
        for key in viable
        if metrics[key]["coverage"] >= 0.40 and metrics[key]["largest_share_of_assigned"] <= 0.70
    ]
    if not viable:
        (output / "metrics.json").write_text(json.dumps(metrics, indent=2))
        raise SystemExit("Neither representation yielded a usable multi-cluster pilot.")
    winner = max(
        balanced or viable,
        key=lambda key: (
            metrics[key]["macro_cluster_jaccard"],
            metrics[key]["ari_including_unassigned"],
            key,
        ),
    )
    selected, reducer, model, labels = candidates[winner]
    strengths = cp.asnumpy(model.probabilities_)
    _, view = embed(weighted if selected == "tfidf" else binary, args.seed, 2, min_dist=0.15)
    coordinates = cp.asnumpy(view)
    label_counts = Counter(int(label) for label in labels if label >= 0)
    ids = {label: index for index, (label, _) in enumerate(label_counts.most_common(), 1)}
    result = [[key, INSUFFICIENT, None, None, None] for key, _, _ in reports]
    for i, original in enumerate(eligible):
        x, y = coordinates[i]
        result[original][1:] = [
            ids.get(int(labels[i]), UNASSIGNED),
            round(float(x), 4),
            round(float(y), 4),
            round(float(strengths[i]), 4),
        ]
    config = {
        "seed": args.seed,
        "dimensions": args.dimensions,
        "min_cluster_size": args.minimum_size,
        "min_samples": metrics[winner]["min_samples"],
        "selection_method": metrics[winner]["method"],
        "min_term_reports": args.minimum_term_reports,
        "cuml_version": cuml_version,
        "gpu": os.environ.get("VAERS_CLUSTER_GPU"),
        "gpu_uuid": os.environ.get("CUDA_VISIBLE_DEVICES"),
        "candidate": selected,
        "selected_run": winner,
        "passed_balance_screen": bool(balanced),
        "terms": len(terms),
        "feature_policy": "clinical-terms-v1",
        "excluded_terms": exclusions,
    }
    version_input = json.dumps(
        [meta, config, terms, result], allow_nan=False, separators=(",", ":")
    )
    version = hashlib.sha256(version_input.encode()).hexdigest()[:16]
    artifact = {
        "version": version,
        "sample": meta,
        "config": config,
        "metrics": metrics,
        "feature_terms": terms,
        "assignments": result,
    }
    joblib.dump(
        {
            "encoder": encoder,
            "tfidf": tfidf if selected == "tfidf" else None,
            "reducer": reducer,
            "clusterer": model,
            "cluster_ids": ids,
            "version": version,
        },
        output / "model.joblib",
    )
    (output / "metrics.json").write_text(
        json.dumps(
            {
                "sample": meta,
                "config": config,
                "version": version,
                "sampled": len(reports),
                "eligible": len(eligible),
                "metrics": metrics,
            },
            indent=2,
        )
    )
    export_review_tables(output, reports, result, vocab)
    (output / "pilot.json").write_text(json.dumps(artifact, allow_nan=False, separators=(",", ":")))
    print(f"Saved pilot {version} using {selected}", flush=True)


if __name__ == "__main__":
    main()
