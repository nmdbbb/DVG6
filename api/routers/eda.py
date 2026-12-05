"""Real-data comparison endpoint for the dashboard EDA tabs."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import Connection, text

from api.deps import get_conn, require_role
from api.routers.explore import _periods
from api.schemas.common import Envelope, envelope
from api.schemas.eda import Eda, EdaComparison, EdaGroup
from api.schemas.eda_extra import ExtraAnalysis, ExtraEda
from api.services import eda, eda_extra
from api.services.query import Filters, get_filters, run_cached

router = APIRouter(
    prefix="/explore",
    tags=["explore"],
    dependencies=[Depends(require_role("doctor", "admin"))],
)


def _compare(conn: Connection, f: Filters, workflow: Eda, group: EdaGroup) -> EdaComparison:
    if any(d and not 1900 <= d.year <= 2100 for d in (f.recv_from, f.recv_to)):
        raise HTTPException(422, "Ngày nhận báo cáo phải nằm trong khoảng 1900–2100.")
    periods = _periods(conn, f, default_months=3)
    if not periods:
        return EdaComparison(
            current={"start": None, "end": None},
            previous=None,
            current_reports=0,
            previous_reports=None,
            sections=[],
            split=[],
        )
    core = eda.Cohorts(conn, f, periods, workflow)
    split = []
    if workflow == "A1":
        sections, split = eda.frequency(core)
    elif workflow == "A12":
        sections = eda.by_group(core, group)
    else:
        compute = {
            "A0": eda.overview,
            "A9": eda.onset,
            "A10": eda.outcomes,
            "A11": eda.cooccurrence,
        }
        sections = compute[workflow](core)
    return EdaComparison(
        current={"start": periods["cur_from"], "end": periods["cur_to"]},
        previous=(
            {"start": periods["prev_from"], "end": periods["prev_to"]}
            if core.has_reference
            else None
        ),
        current_reports=core.totals["current"],
        previous_reports=core.totals["previous"] if core.has_reference else None,
        sections=sections,
        split=split,
    )


def _prepare(conn: Connection) -> None:
    conn.execute(text("set transaction isolation level repeatable read, read only"))
    conn.execute(text("set local max_parallel_workers_per_gather = 0"))


@router.get("/eda-comparison/{workflow}", response_model=Envelope[EdaComparison])
def compare(
    workflow: Eda,
    group: EdaGroup = "age_group",
    f: Filters = Depends(get_filters),
    conn: Connection = Depends(get_conn),
):
    _prepare(conn)
    rows, as_of = run_cached(
        conn,
        "eda-comparison",
        f,
        {"eda": workflow, "group": group},
        lambda: _compare(conn, f, workflow, group),
    )
    return envelope(rows, "analytics.mart_report", as_of)


@router.get("/eda-method/{workflow}", response_model=Envelope[ExtraAnalysis])
def method(
    workflow: ExtraEda,
    f: Filters = Depends(get_filters),
    conn: Connection = Depends(get_conn),
):
    _prepare(conn)

    def compute() -> ExtraAnalysis:
        if any(d and not 1900 <= d.year <= 2100 for d in (f.recv_from, f.recv_to)):
            raise HTTPException(422, "Ngày nhận báo cáo phải nằm trong khoảng 1900–2100.")
        periods = _periods(conn, f, default_months=3)
        if not periods:
            return ExtraAnalysis(
                current={"start": None, "end": None},
                previous=None,
                current_reports=0,
                previous_reports=None,
            )
        cohort = eda.Cohorts(
            conn, f, periods, "A0" if workflow in ("A3", "A6", "noise") else workflow
        )
        output = ExtraAnalysis(
            current={"start": periods["cur_from"], "end": periods["cur_to"]},
            previous=(
                {"start": periods["prev_from"], "end": periods["prev_to"]}
                if cohort.has_reference
                else None
            ),
            current_reports=cohort.totals["current"],
            previous_reports=cohort.totals["previous"] if cohort.has_reference else None,
        )
        eda_extra.ANALYSES[workflow](cohort, output)
        return output

    data, as_of = run_cached(conn, "eda-method", f, {"eda": workflow}, compute)
    source = (
        "analytics.mart_report, analytics.mart_report_allergen"
        if workflow == "A7"
        else "analytics.mart_report"
    )
    return envelope(data, source, as_of)
