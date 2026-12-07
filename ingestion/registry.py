"""Map tên nguồn -> class connector. Thêm nguồn mới: import class và thêm một dòng vào SOURCES."""

from __future__ import annotations

from ingestion.base import Connector
from ingestion.sources.openfda import OpenFDA
from ingestion.sources.source_demo import SourceDemo
from ingestion.sources.vaers import VaersData, VaersSymptoms, VaersVax

SOURCES: dict[str, type[Connector]] = {
    OpenFDA.name: OpenFDA,
    SourceDemo.name: SourceDemo,
    VaersData.name: VaersData,
    VaersSymptoms.name: VaersSymptoms,
    VaersVax.name: VaersVax,
}

# Chỉ là fixture cho CI (docs/sources.md): vẫn gọi được bằng `run --source source_demo`,
# nhưng không nằm trong `run-all` nên không lọt vào warehouse thật.
CI_FIXTURE_SOURCES: frozenset[str] = frozenset({SourceDemo.name})

PRODUCT_SOURCES: list[str] = sorted(name for name in SOURCES if name not in CI_FIXTURE_SOURCES)


def get(name: str) -> Connector:
    try:
        return SOURCES[name]()
    except KeyError:
        raise SystemExit(f"Không có nguồn '{name}'. Có: {', '.join(sorted(SOURCES))}") from None
