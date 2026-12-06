"""FastAPI app. Tài liệu OpenAPI: http://localhost:8000/docs (web/ sinh type từ /openapi.json)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from pydantic import BaseModel
from sqlalchemy import Connection, text

from api import dataset_release, model_store, warmup
from api.deps import engine, get_conn
from api.routers import (
    admin,
    analysis,
    auth,
    catalog,
    chat,
    craft,
    dataset_releases,
    doctor,
    doctor_analytics,
    doctor_monitoring,
    eda,
    explore,
    ingestion,
    meta,
    models,
    processing,
    publishing,
    review,
    surveillance,
)
from api.services import model_jobs


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Làm nóng cache Khám phá ở luồng nền: startup không phải chờ."""
    started = warmup.start()
    model_jobs.recover()
    yield
    if started:
        started[1].set()


app = FastAPI(
    lifespan=lifespan,
    title="QTDL Warehouse API",
    version="0.1.0",
    description="Đọc schema analytics và meta. Mọi response bọc trong {data, meta}.",
)

dataset_release.install(engine)
app.add_middleware(dataset_release.DatasetReleaseMiddleware, engine=engine)
app.add_middleware(model_store.ModelVersionMiddleware)

app.include_router(auth.router)
app.include_router(dataset_releases.router)
app.include_router(dataset_releases.model_router)
app.include_router(meta.router)
app.include_router(ingestion.router)
app.include_router(processing.router)
app.include_router(publishing.router)
app.include_router(catalog.router)
app.include_router(explore.router)
app.include_router(eda.router)
app.include_router(analysis.router)
app.include_router(doctor.router)
app.include_router(surveillance.router)
app.include_router(doctor_analytics.router)
app.include_router(doctor_monitoring.router)
app.include_router(review.router)
app.include_router(admin.router)
app.include_router(models.router)
app.include_router(chat.router)
app.include_router(craft.router)


class Health(BaseModel):
    status: str
    database: str
    schema_version: str | None


@app.get("/health", response_model=Health, tags=["health"])
def health(conn: Connection = Depends(get_conn)):
    version = conn.execute(text("select max(version) from meta.schema_version")).scalar()
    return {"status": "ok", "database": "ok", "schema_version": version}
