"""Shape the latest quality run into the five dashboard quality dimensions."""

from __future__ import annotations

from decimal import Decimal


RULE_DIMENSIONS = {
    "dim_entity_pk_unique_not_null": "integrity",
    "fct_main_no_orphan_entity": "integrity",
    "fct_main_grain_unique": "integrity",
    "raw_to_core_row_reconciliation": "consistency",
    "fct_main_not_empty": "integrity",
    "fct_main_null_rate_measure": "completeness",
    "fct_main_unknown_entity_rate": "validity",
    "fct_main_event_date_in_range": "validity",
    "fct_main_measure_outlier_rate": "validity",
    "latest_batch_freshness_days": "timeliness",
    "vaers_symptoms_unpivot_reconciliation": "consistency",
    "fct_report_dedup_reconciliation": "consistency",
    "fct_report_symptom_distinct_reports_le_fct_report": "consistency",
}

RULE_TABLES = {
    "dim_entity_pk_unique_not_null": "core.dim_entity",
    "fct_main_no_orphan_entity": "core.fct_main",
    "raw_to_core_row_reconciliation": "raw.source_demo_records",
    "fct_main_grain_unique": "core.fct_main",
    "fct_main_not_empty": "core.fct_main",
    "fct_main_null_rate_measure": "core.fct_main",
    "fct_main_unknown_entity_rate": "core.fct_main",
    "fct_main_event_date_in_range": "core.fct_main",
    "fct_main_measure_outlier_rate": "core.fct_main",
    "vaers_symptoms_unpivot_reconciliation": "raw.vaers_symptoms",
    "fct_report_dedup_reconciliation": "core.fct_report_raw",
    "fct_report_symptom_distinct_reports_le_fct_report": "core.fct_report",
}

RATE_RULES = {
    "raw_to_core_row_reconciliation",
    "fct_main_null_rate_measure",
    "fct_main_unknown_entity_rate",
    "fct_main_measure_outlier_rate",
}


def dimension_for_check(check_name: str, check_source: str) -> str | None:
    """Classify rule and dbt test names without hiding unclassified checks."""
    if check_source == "rules":
        return RULE_DIMENSIONS.get(check_name)

    name = check_name.removeprefix("dbt:")
    if name.startswith("accepted_values_") or name.startswith("test_penicillin_"):
        return "validity"
    if name.startswith("relationships_"):
        return "consistency"
    if name.startswith(("not_null_", "unique_", "assert_mart_report_symptom_grain")):
        return "integrity"
    return None


def assessed_table_for_check(check_name: str, check_source: str, available_tables: list[str]) -> str | None:
    if check_source == "rules":
        return RULE_TABLES.get(check_name)

    name = check_name.removeprefix("dbt:")
    matches = [table for table in available_tables if table.split(".", 1)[-1] in name]
    return max(matches, key=len) if matches else None


def score_checks(checks: list[dict], dimension: str) -> float | None:
    selected = [check for check in checks if check.get("dimension") == dimension]
    if not selected:
        return None
    return 100 * sum(1 for check in selected if check["passed"]) / len(selected)


def add_check_detail(check: dict, table_rows: dict[str, int]) -> dict:
    """Derive a denominator-based rate where meaningful and label its basis."""
    table = check.get("assessed_table")
    denominator = table_rows.get(table) if table else None
    observed = check.get("observed_value")
    if observed is not None:
        observed = Decimal(str(observed))
    violation_pct = None
    basis = "unavailable"

    if check["check_name"] == "latest_batch_freshness_days":
        basis = "timeliness age in days"
    elif check["check_name"] == "fct_main_not_empty":
        # This is a table-level existence assertion, not a row-level violation count.
        basis = "table-level constraint; row violation percentage is not applicable"
    elif observed is not None and check["check_name"] in RATE_RULES:
        violation_pct = float(max(Decimal(0), min(Decimal(1), observed)) * 100)
        basis = "observed rate from quality rule"
    elif observed is not None and denominator and denominator > 0:
        violation_pct = float(max(Decimal(0), min(Decimal(1), observed / Decimal(denominator))) * 100)
        basis = "observed count divided by profiled table rows"
        if check["check_name"] in {
            "raw_to_core_row_reconciliation",
            "vaers_symptoms_unpivot_reconciliation",
            "fct_report_dedup_reconciliation",
            "fct_report_symptom_distinct_reports_le_fct_report",
        }:
            basis = "aggregate discrepancy divided by profiled table rows"

    check["assessed_count"] = denominator
    check["violation_pct"] = violation_pct
    check["violation_basis"] = basis
    return check
