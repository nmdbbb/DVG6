"""Internal cuML inference for trusted symptom clustering bundles (models/clusters/<version>.joblib)."""

from __future__ import annotations

import hmac
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Annotated

import cupy as cp
import joblib
from cuml.cluster.hdbscan import approximate_predict
from cupyx.scipy.sparse import csr_matrix
from fastapi import FastAPI, Header, HTTPException, Request
from pydantic import BaseModel
from sklearn.preprocessing import normalize

from api import model_store
from api.schemas.symptom_clusters import ClusterPrediction, ClusterWorkerRequest

MINIMUM_TERMS = 2
UNASSIGNED = -1
VERSION = re.compile(r"[0-9a-f]{16}")


class FittedClustering:
    def __init__(self, path: Path):
        # This file is provisioned by the operator from a trusted training run.
        bundle = joblib.load(path)
        self.version = bundle["version"]
        self.encoder = bundle["encoder"]
        self.vocabulary = {str(term).casefold(): str(term) for term in self.encoder.classes_}
        self.tfidf = bundle["tfidf"]
        self.reducer = bundle["reducer"]
        self.clusterer = bundle["clusterer"]
        self.cluster_ids = bundle["cluster_ids"]
        self.inference_lock = Lock()

    def predict(self, request: ClusterWorkerRequest) -> ClusterPrediction:
        unique = {term.casefold(): term for term in request.terms}
        matched = sorted(self.vocabulary[key] for key in unique if key in self.vocabulary)
        ignored = sorted(term for key, term in unique.items() if key not in self.vocabulary)
        result = {"version": self.version, "matched_terms": matched, "ignored_terms": ignored}
        if len(matched) < MINIMUM_TERMS:
            return ClusterPrediction(**result, status="insufficient_terms")

        if not self.inference_lock.acquire(blocking=False):
            raise HTTPException(503, "Worker phân cụm đang xử lý yêu cầu khác.")
        try:
            matrix = self.encoder.transform([matched]).astype("float32")
            matrix = self.tfidf.transform(matrix) if self.tfidf is not None else normalize(matrix)
            embedding = self.reducer.transform(csr_matrix(matrix))
            labels, strengths = approximate_predict(self.clusterer, embedding)
            label = int(cp.asnumpy(labels)[0])
            if label == UNASSIGNED:
                return ClusterPrediction(**result, status="unassigned")

            return ClusterPrediction(
                **result,
                status="assigned",
                cluster_number=int(self.cluster_ids[label]),
                membership_strength=float(cp.asnumpy(strengths)[0]),
            )
        finally:
            self.inference_lock.release()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    token = os.environ.get("VAERS_CLUSTER_WORKER_TOKEN")
    if not token or len(token) < 32:
        raise RuntimeError("VAERS_CLUSTER_WORKER_TOKEN must contain at least 32 characters.")
    app.state.token = token.encode()
    app.state.model_dir = Path(os.environ["VAERS_CLUSTER_MODEL_DIR"]).resolve(strict=True)
    yield


@lru_cache(maxsize=2)
def _load(path: Path, mtime_ns: int) -> FittedClustering:
    return FittedClustering(path)


def _model(model_dir: Path, version: str) -> FittedClustering:
    """Nạp trọng số của đúng phiên bản API đang phục vụ; quản trị viên công bố cặp <version>.json + .joblib."""
    if not VERSION.fullmatch(version):
        raise HTTPException(422, "Phiên bản phân cụm không hợp lệ.")
    try:
        path = (model_dir / f"{version}.joblib").resolve(strict=True)
        model = _load(path, path.stat().st_mtime_ns)
    except FileNotFoundError:
        raise HTTPException(
            409, "Worker chưa có trọng số của phiên bản phân cụm đang phục vụ."
        ) from None
    if model.version != version:
        raise HTTPException(409, "Phiên bản worker không khớp kết quả phân cụm trên dashboard.")
    return model


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.post("/predict", response_model=ClusterPrediction)
def predict(
    request: Request,
    body: ClusterWorkerRequest,
    authorization: Annotated[str | None, Header()] = None,
):
    expected = b"Bearer " + request.app.state.token
    if not hmac.compare_digest((authorization or "").encode(), expected):
        raise HTTPException(401, "Cần xác thực worker.")
    return _model(request.app.state.model_dir, body.version).predict(body)


class TrainRequest(BaseModel):
    job: str


_train_lock = Lock()


def _term_profile(sample: Path, artifact: dict) -> dict:
    """EDA tĩnh của mẫu train: tỷ lệ báo cáo có từng thuật ngữ của mô hình, tỷ lệ báo cáo thiếu thuật ngữ."""
    vocabulary = set(artifact["feature_terms"])
    with sample.open(encoding="utf-8") as source:
        next(source)
        reports = [set(json.loads(line)[2]) for line in source]
    counts: dict[str, int] = {}
    for terms in reports:
        for term in terms & vocabulary:
            counts[term] = counts.get(term, 0) + 1
    n = max(len(reports), 1)
    labels = [row[1] for row in artifact["assignments"]]
    return {
        "reports": len(reports),
        "term_share": {term: count / n for term, count in sorted(counts.items())},
        "insufficient_share": sum(1 for x in labels if x == -2) / n,
        "unassigned_share": sum(1 for x in labels if x == -1) / n,
    }


@app.post("/train")
def train(
    request: Request,
    body: TrainRequest,
    authorization: Annotated[str | None, Header()] = None,
):
    """Chạy analysis/symptom_clusters.py trên mẫu API đã xuất vào models/jobs/<job>/ và lưu thành ứng viên."""
    if not hmac.compare_digest(
        (authorization or "").encode(), b"Bearer " + request.app.state.token
    ):
        raise HTTPException(401, "Cần xác thực worker.")
    if not model_store.JOB_ID.fullmatch(body.job):
        raise HTTPException(422, "Mã job không hợp lệ.")
    model_dir = request.app.state.model_dir
    root = model_dir.parent
    folder = model_store.jobs_dir(root) / body.job
    job = model_store.read_json(folder / "job.json")
    if not job or job.get("kind") != "clusters":
        raise HTTPException(404, "Không tìm thấy job phân cụm.")
    if not _train_lock.acquire(blocking=False):
        raise HTTPException(409, "Worker phân cụm đang train một job khác.")
    try:
        meta = _train_job(model_dir, folder, job)
        model_store.finish_job(body.job, root, state="succeeded", version=meta["version"])
        return meta
    except Exception as exc:
        detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
        model_store.finish_job(body.job, root, state="failed", error=str(detail))
        raise
    finally:
        _train_lock.release()


def _train_job(model_dir: Path, folder: Path, job: dict) -> dict:
    root = model_dir.parent
    sample = folder / "sample.jsonl"
    with sample.open(encoding="utf-8") as source:
        n = sum(1 for _ in source) - 1
    # Mẫu nhỏ cần cụm nhỏ hơn mặc định (60 báo cáo, thuật ngữ xuất hiện ≥ 10 lần).
    minimum_size = max(10, min(60, n // 100))
    minimum_samples = max(5, min(20, minimum_size // 3))
    minimum_terms = max(3, min(10, n // 1000))
    run = folder / "run"
    with (folder / "train.log").open("w", encoding="utf-8") as log:
        done = subprocess.run(
            [
                sys.executable,
                "analysis/symptom_clusters.py",
                str(sample),
                str(run),
                "--minimum-size",
                str(minimum_size),
                "--minimum-samples",
                str(minimum_samples),
                "--minimum-term-reports",
                str(minimum_terms),
            ],
            cwd=root.parent,
            stdout=log,
            stderr=subprocess.STDOUT,
            check=False,
        )
    if done.returncode != 0:
        tail = (folder / "train.log").read_text(encoding="utf-8").strip().splitlines()[-3:]
        raise HTTPException(422, "Train phân cụm lỗi: " + " | ".join(tail))
    artifact = json.loads((run / "pilot.json").read_text(encoding="utf-8"))
    version = artifact["version"]
    model_store.pin_current("clusters", root)
    shutil.copyfile(run / "model.joblib", model_dir / f"{version}.joblib")
    shutil.copyfile(run / "pilot.json", model_dir / f"{version}.json")
    metrics = artifact["metrics"][artifact["config"]["selected_run"]]
    meta = {
        "kind": "clusters",
        "version": version,
        "trained_at": model_store.now(),
        "source": "warehouse",
        "window": {"start": job["start"], "end": job["end"]},
        "reports": n,
        "population": artifact["sample"]["population"],
        "representation": artifact["config"]["candidate"],
        "terms": len(artifact["feature_terms"]),
        "clusters": metrics["clusters"],
        "coverage": metrics["coverage"],
        "stability": metrics["macro_cluster_jaccard"],
        "config": {
            k: artifact["config"][k]
            for k in ("min_cluster_size", "min_samples", "min_term_reports")
        },
        "profile": _term_profile(sample, artifact),
    }
    model_store.write_json(model_dir / f"{version}.meta.json", meta)
    return meta
