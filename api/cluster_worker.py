"""Internal cuML inference process for a trusted, fitted symptom clustering artifact."""

from __future__ import annotations

import hmac
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock
from typing import Annotated

import cupy as cp
import joblib
from cuml.cluster.hdbscan import approximate_predict
from cupyx.scipy.sparse import csr_matrix
from fastapi import FastAPI, Header, HTTPException, Request
from sklearn.preprocessing import normalize

from api.schemas.symptom_clusters import ClusterPrediction, ClusterWorkerRequest

MINIMUM_TERMS = 2
UNASSIGNED = -1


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
        if request.version != self.version:
            raise HTTPException(409, "Phiên bản worker không khớp kết quả phân cụm trên dashboard.")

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
    app.state.model = FittedClustering(Path(os.environ["VAERS_CLUSTER_MODEL_PATH"]))
    yield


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
    return request.app.state.model.predict(body)
