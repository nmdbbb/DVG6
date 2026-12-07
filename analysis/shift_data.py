"""Tải hai kỳ báo cáo (kỳ trước, kỳ này) cho các notebook so sánh kỳ, kèm dữ liệu mô phỏng để chạy không cần DB.

Kỳ được chọn theo đúng quy tắc của dashboard (`api/routers/explore.py::_default_range`/`_periods`):
kỳ này là `months` tháng đủ gần nhất tính từ ngày nhận lớn nhất, kỳ trước là ngần ấy tháng liền trước.
SQL của notebook đọc core bằng role `analyst`, độc lập với API.
"""

import hashlib

import numpy as np
import pandas as pd

SYMPTOMS = [
    "Headache",
    "Fatigue",
    "Pyrexia",
    "Nausea",
    "Dizziness",
    "Pain",
    "Chills",
    "Injection site pain",
]
AGE_GROUPS = ["5-11", "12-15", "16-18", "19-30", "31-50", "51-65", "66+", "UNKNOWN"]
SEXES = ["F", "M", "UNKNOWN"]
MANUFACTURERS = ["PFIZER", "MODERNA", "JANSSEN"]
OUTCOMES = ["hospital", "er_visit", "life_threatening", "disability", "death"]


def _new_rows(rng, ids, shifted=False):
    n = len(ids)
    age_p = (
        [0.035, 0.025, 0.025, 0.18, 0.30, 0.25, 0.16, 0.025]
        if shifted
        else [0.04, 0.035, 0.035, 0.21, 0.31, 0.22, 0.12, 0.03]
    )
    mfr_p = [0.40, 0.50, 0.10] if shifted else [0.48, 0.45, 0.07]
    d = {
        "report_id": ids,
        "age_group": rng.choice(AGE_GROUPS, n, p=age_p),
        "sex": rng.choice(SEXES, n, p=[0.64, 0.34, 0.02]),
        "manufacturer": rng.choice(MANUFACTURERS, n, p=mfr_p),
        "dose_series": rng.choice(["1", "2", "3+", "UNKNOWN"], n, p=[0.15, 0.48, 0.30, 0.07]),
        "onset_delay_days": np.clip(
            rng.gamma(2.1 if shifted else 2.5, 2.0 if shifted else 1.6, n), 0, 30
        ),
    }
    symptom_p = [0.34, 0.40, 0.22, 0.14, 0.12, 0.18, 0.10, 0.24]
    if shifted:
        symptom_p = [0.36, 0.54, 0.34, 0.15, 0.13, 0.19, 0.16, 0.25]
    for symptom, prob in zip(SYMPTOMS, symptom_p, strict=True):
        d[f"symptom__{symptom}"] = rng.binomial(1, prob, n)
    outcome_p = [0.055, 0.08, 0.025, 0.02, 0.008]
    if shifted:
        outcome_p = [0.10, 0.11, 0.035, 0.025, 0.01]
    for outcome, prob in zip(OUTCOMES, outcome_p, strict=True):
        d[outcome] = rng.binomial(1, prob, n)
    product_map = {
        "PFIZER": "COMIRNATY",
        "MODERNA": "SPIKEVAX",
        "JANSSEN": "JANSSEN COVID-19 VACCINE",
    }
    d["product_list"] = [[product_map[value]] for value in d["manufacturer"]]
    d["manufacturer_list"] = [[value] for value in d["manufacturer"]]
    d["dose_series_list"] = [[value] for value in d["dose_series"]]
    date_start = "2026-07-01" if shifted else "2026-04-01"
    d["recvdate"] = pd.Timestamp(date_start) + pd.to_timedelta(rng.integers(0, 90, n), unit="D")
    return pd.DataFrame(d)


def _hash_row(row):
    cols = ["report_id", "age_group", "sex", "manufacturer", "dose_series", "onset_delay_days"]
    cols += [f"symptom__{s}" for s in SYMPTOMS] + OUTCOMES
    payload = "|".join(str(row[c]) for c in cols)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def make_snapshots(seed=20261202, n_baseline=2200, n_new=130, n_removed=45):
    rng = np.random.default_rng(seed)
    base = _new_rows(rng, [f"R{i:05d}" for i in range(n_baseline)], shifted=False)
    cur = base.copy()
    # Source revisions deliberately alter a portion of previously seen reports.
    candidates = cur.index[cur["symptom__Fatigue"].eq(0)].to_numpy()
    fatigue_idx = rng.choice(candidates, min(115, len(candidates)), replace=False)
    cur.loc[fatigue_idx, "symptom__Fatigue"] = 1
    candidates = cur.index[cur["symptom__Pyrexia"].eq(0)].to_numpy()
    fever_idx = rng.choice(candidates, min(70, len(candidates)), replace=False)
    cur.loc[fever_idx, "symptom__Pyrexia"] = 1
    delay_idx = rng.choice(cur.index.to_numpy(), 180, replace=False)
    cur.loc[delay_idx, "onset_delay_days"] = np.minimum(
        cur.loc[delay_idx, "onset_delay_days"] + rng.uniform(0.5, 2.5, len(delay_idx)), 30
    )
    fatigue_reports = cur.index[cur["symptom__Fatigue"].eq(1)].to_numpy()
    hospital_idx = rng.choice(fatigue_reports, 18, replace=False)
    cur.loc[hospital_idx, "hospital"] = 1
    removed_idx = rng.choice(cur.index.to_numpy(), n_removed, replace=False)
    cur = cur.drop(index=removed_idx).reset_index(drop=True)
    new = _new_rows(rng, [f"R{i:05d}" for i in range(n_baseline, n_baseline + n_new)], shifted=True)
    cur = pd.concat([cur, new], ignore_index=True)
    base["source_batch_id"] = "batch_baseline_demo"
    cur["source_batch_id"] = "batch_current_demo"
    base["source_row_hash"] = base.apply(_hash_row, axis=1)
    cur["source_row_hash"] = cur.apply(_hash_row, axis=1)
    return base, cur


def psi(reference, observed, categories, epsilon=1e-6):
    ref = (
        reference.value_counts(normalize=True)
        .reindex(categories, fill_value=0)
        .to_numpy(dtype=float)
    )
    cur = (
        observed.value_counts(normalize=True)
        .reindex(categories, fill_value=0)
        .to_numpy(dtype=float)
    )
    ref = np.clip(ref, epsilon, None)
    cur = np.clip(cur, epsilon, None)
    ref /= ref.sum()
    cur /= cur.sum()
    return float(np.sum((cur - ref) * np.log(cur / ref)))


def psi_binary(reference, observed):
    return psi(reference.astype(str), observed.astype(str), ["0", "1"])


def _sql_query(query, params=None):
    """Use the project's shared local, read-only analyst connection helper."""
    import sys
    from pathlib import Path

    candidates = [Path.cwd(), *Path.cwd().parents]
    project = next(
        (
            root
            for root in candidates
            if (root / "Makefile").is_file() and (root / "analysis/notebook_utils.py").is_file()
        ),
        None,
    )
    if project is None:
        raise FileNotFoundError(
            "Open the notebook from inside the DVG6 project so analysis/notebook_utils.py can be found."
        )
    sys.path.insert(0, str(project))
    from analysis.notebook_utils import connect

    with connect() as connection:
        with connection.cursor() as cursor:
            cursor.execute(query, params)
            rows = cursor.fetchall()
            columns = [description.name for description in cursor.description]
    return pd.DataFrame(rows, columns=columns)


def resolve_sql_windows(year=None, months=1):
    """Chọn hai kỳ liền nhau gồm các tháng đủ, cùng quy tắc với dashboard.

    Tháng chứa ngày nhận lớn nhất chỉ được tính khi ngày đó là ngày cuối tháng (tháng đủ).
    Trang "Tổng quan dữ liệu" (quản trị và tab Tổng quan của bác sĩ) dùng `months=1`: tháng đủ gần nhất so với
    tháng liền trước (`/explore/period?months=1`).
    """
    query = "SELECT max(recvdate) AS max_recvdate FROM core.fct_report WHERE recvdate IS NOT NULL"
    params = None
    if year is not None:
        query += " AND extract(year FROM recvdate)::int = %s"
        params = [int(year)]
    result = _sql_query(query, params)
    maximum = result.loc[0, "max_recvdate"] if not result.empty else None
    if pd.isna(maximum):
        raise RuntimeError("core.fct_report has no dated reports for the selected year.")
    maximum = pd.Timestamp(maximum)
    month_start = maximum.replace(day=1)
    last_full = month_start if maximum.is_month_end else month_start - pd.DateOffset(months=1)
    current_start = (last_full - pd.DateOffset(months=months - 1)).date()
    current_end = (last_full + pd.offsets.MonthEnd(0)).date()
    baseline_start = (last_full - pd.DateOffset(months=2 * months - 1)).date()
    baseline_end = current_start - pd.Timedelta(days=1)
    return {
        "baseline_start": baseline_start,
        "baseline_end": baseline_end,
        "current_start": current_start,
        "current_end": current_end,
        "target_year": year,
        "period_months": months,
    }


def load_sql_snapshots(windows, top_n=10):
    """Load two recvdate cohorts from the current cleaned core star schema."""
    query = """
    WITH symptom_rollup AS (
        SELECT fs.report_key,
               array_agg(DISTINCT ds.symptom_name ORDER BY ds.symptom_name) AS symptoms
        FROM core.fct_report_symptom AS fs
        JOIN core.dim_symptom AS ds ON ds.symptom_key = fs.symptom_key
        WHERE fs.symptom_key <> -1
        GROUP BY fs.report_key
    ), vaccine_rollup AS (
        SELECT fv.report_key,
               array_agg(DISTINCT dv.vax_manu ORDER BY dv.vax_manu)
                   FILTER (WHERE fv.vaccine_key <> -1) AS manufacturer_list,
               array_agg(DISTINCT dv.vax_name ORDER BY dv.vax_name)
                   FILTER (WHERE fv.vaccine_key <> -1) AS product_list,
               array_agg(DISTINCT fv.dose_series ORDER BY fv.dose_series)
                   FILTER (WHERE fv.dose_series IS NOT NULL) AS dose_series_list
        FROM core.fct_report_vaccine AS fv
        JOIN core.dim_vaccine AS dv ON dv.vaccine_key = fv.vaccine_key
        GROUP BY fv.report_key
    )
    SELECT r.report_key::text AS report_id,
           r.recvdate,
           r.age_yrs,
           COALESCE(ag.age_group_label, 'UNKNOWN') AS age_group,
           COALESCE(NULLIF(sx.sex_code, 'U'), 'UNKNOWN') AS sex,
           r.numdays::double precision AS onset_delay_days,
           r.hospital::int AS hospital,
           r.er_visit::int AS er_visit,
           r.life_threatening::int AS life_threatening,
           r.disabled::int AS disability,
           r.died::int AS death,
           COALESCE(sr.symptoms, ARRAY[]::text[]) AS symptoms,
           COALESCE(vr.manufacturer_list, ARRAY['UNKNOWN']::text[]) AS manufacturer_list,
           COALESCE(vr.product_list, ARRAY['UNKNOWN']::text[]) AS product_list,
           COALESCE(vr.dose_series_list, ARRAY['UNKNOWN']::text[]) AS dose_series_list,
           r.source_row_hash,
           r.batch_id::text AS source_batch_id
    FROM core.fct_report AS r
    LEFT JOIN core.dim_age_group AS ag ON ag.age_group_key = r.age_group_key
    LEFT JOIN core.dim_sex AS sx ON sx.sex_key = r.sex_key
    LEFT JOIN symptom_rollup AS sr ON sr.report_key = r.report_key
    LEFT JOIN vaccine_rollup AS vr ON vr.report_key = r.report_key
    WHERE r.recvdate BETWEEN %s AND %s
      AND (%s::integer IS NULL OR extract(year FROM r.recvdate)::int = %s::integer)
    ORDER BY r.recvdate, r.report_key
    """
    start = windows["baseline_start"]
    end = windows["current_end"]
    year = windows["target_year"]
    data = _sql_query(query, [start, end, year, year])
    if data.empty:
        raise RuntimeError("No core reports found in the selected comparison windows.")
    data["recvdate"] = pd.to_datetime(data["recvdate"])
    data["symptoms"] = data["symptoms"].apply(lambda value: list(value or []))
    data["manufacturer_list"] = data["manufacturer_list"].apply(
        lambda value: list(value or ["UNKNOWN"])
    )
    data["product_list"] = data["product_list"].apply(lambda value: list(value or ["UNKNOWN"]))
    data["dose_series_list"] = data["dose_series_list"].apply(
        lambda value: list(value or ["UNKNOWN"])
    )
    data["manufacturer"] = data["manufacturer_list"].apply(
        lambda values: values[0] if len(values) == 1 else "MULTIPLE"
    )
    data["dose_series"] = data["dose_series_list"].apply(
        lambda values: values[0] if len(values) == 1 else "MULTIPLE"
    )
    baseline_mask = data["recvdate"].between(
        pd.Timestamp(windows["baseline_start"]), pd.Timestamp(windows["baseline_end"])
    )
    current_mask = data["recvdate"].between(
        pd.Timestamp(windows["current_start"]), pd.Timestamp(windows["current_end"])
    )
    baseline = data.loc[baseline_mask].copy().reset_index(drop=True)
    current = data.loc[current_mask].copy().reset_index(drop=True)
    if baseline.empty or current.empty:
        raise RuntimeError("One comparison window is empty; adjust year or period length.")
    symptom_counts = pd.Series(
        [name for terms in current["symptoms"] for name in terms]
    ).value_counts()
    selected_symptoms = symptom_counts.head(top_n).index.tolist()
    for frame in (baseline, current):
        terms = frame["symptoms"].apply(set)
        for symptom in selected_symptoms:
            frame[f"symptom__{symptom}"] = terms.apply(lambda values, s=symptom: int(s in values))
    return baseline, current, selected_symptoms


def expand_manufacturer(reports):
    """Return report–manufacturer grain for EDA that compares manufacturers."""
    if "manufacturer_list" not in reports.columns:
        return reports.copy()
    expanded = reports.drop(columns=["manufacturer"], errors="ignore").copy()
    return (
        expanded.explode("manufacturer_list")
        .rename(columns={"manufacturer_list": "manufacturer"})
        .dropna(subset=["manufacturer"])
        .drop_duplicates(["report_id", "manufacturer"])
    )


def load_sql_snapshot_changes(year, limit=1000, report_ids=None, source_tables=None):
    """Read raw-source changes, optionally scoped to reports and source connectors."""
    return _sql_query(
        """
        SELECT source_name, source_table, dataset_year,
               previous_snapshot_id, current_snapshot_id,
               previous_snapshot_as_of, current_snapshot_as_of,
               previous_batch_id, current_batch_id, vaers_id,
               source_record_key, identity_method, change_type, change_reason,
               previous_source_row_hash, current_source_row_hash, changed_fields
        FROM analytics.v_vaers_snapshot_changes
        WHERE dataset_year = %s
          AND (%s::text[] IS NULL OR vaers_id = ANY(%s::text[]))
          AND (%s::text[] IS NULL OR source_table = ANY(%s::text[]))
        ORDER BY source_name, change_type, vaers_id NULLS LAST, source_record_key
        LIMIT %s
    """,
        [int(year), report_ids, report_ids, source_tables, source_tables, int(limit)],
    )


def integrated_lineage_preview(
    baseline,
    current,
    *,
    data_mode,
    year=None,
    metric_columns=None,
    source_tables=None,
    source_baseline=None,
    source_current=None,
    limit=200,
):
    """Return cohort contributors and matching source-snapshot changes for a shift notebook.

    The contributor table explains which report rows form each period's denominator and
    metric values. The source-change table links those IDs to snapshot lineage when available.
    In SQL mode these are separate axes (recvdate cohorts vs ZIP snapshot revisions), so source
    revisions are supporting lineage, not an additive decomposition of PSI.
    """
    metric_columns = list(metric_columns or [])
    base = baseline.copy()
    cur = current.copy()
    ids = set(base.get("report_id", pd.Series(dtype=str)).astype(str))
    ids.update(cur.get("report_id", pd.Series(dtype=str)).astype(str))
    base["cohort"] = "baseline"
    cur["cohort"] = "current"
    available = [
        "cohort",
        "report_id",
        "recvdate",
        "source_row_hash",
        "source_batch_id",
        *[column for column in metric_columns if column in base.columns or column in cur.columns],
    ]
    contributors = pd.concat(
        [base.reindex(columns=available), cur.reindex(columns=available)], ignore_index=True
    )
    contributors = (
        contributors.drop_duplicates().groupby("cohort", group_keys=False).head(max(1, limit // 2))
    )

    if str(data_mode).lower() == "sql":
        if year is None:
            dates = pd.to_datetime(cur.get("recvdate"), errors="coerce").dropna()
            if dates.empty:
                return contributors, pd.DataFrame()
            year = int(dates.max().year)
        changes = load_sql_snapshot_changes(
            year,
            limit=limit,
            report_ids=sorted(ids) if ids else None,
            source_tables=source_tables,
        )
        return contributors, changes

    source_base = source_baseline.copy() if source_baseline is not None else base
    source_cur = source_current.copy() if source_current is not None else cur
    left = (
        source_base.drop_duplicates("report_id").set_index("report_id")
        if "report_id" in source_base
        else pd.DataFrame()
    )
    right = (
        source_cur.drop_duplicates("report_id").set_index("report_id")
        if "report_id" in source_cur
        else pd.DataFrame()
    )
    records = []
    for report_id in sorted(ids):
        before_exists = report_id in left.index
        after_exists = report_id in right.index
        before = left.loc[report_id] if before_exists else None
        after = right.loc[report_id] if after_exists else None
        changed_fields = []
        for column in metric_columns:
            if (
                before_exists
                and after_exists
                and column in left.columns
                and column in right.columns
            ):
                a, b = before[column], after[column]
                if pd.isna(a) and pd.isna(b):
                    continue
                if a != b:
                    changed_fields.append(column)
        hash_changed = (
            before_exists
            and after_exists
            and before.get("source_row_hash") != after.get("source_row_hash")
        )
        if before_exists and after_exists and not hash_changed and not changed_fields:
            continue
        change_type = "NEW" if not before_exists else "REMOVED" if not after_exists else "UPDATED"
        records.append(
            {
                "source_name": "synthetic_demo",
                "source_table": ",".join(source_tables or []),
                "dataset_year": year,
                "vaers_id": report_id,
                "change_type": change_type,
                "changed_fields": changed_fields
                or (["record_membership"] if change_type != "UPDATED" else []),
                "previous_source_row_hash": (
                    before.get("source_row_hash") if before_exists else None
                ),
                "current_source_row_hash": after.get("source_row_hash") if after_exists else None,
                "previous_batch_id": before.get("source_batch_id") if before_exists else None,
                "current_batch_id": after.get("source_batch_id") if after_exists else None,
            }
        )
    return contributors, pd.DataFrame(records).head(limit)
