# Frontend EDA distribution-shift prototypes

These notebooks are aligned one-to-one with the current frontend EDA notebooks. They can read the local PostgreSQL warehouse through the existing read-only `analyst` connection, or use deterministic synthetic records for a no-database demo.

| Prototype | Frontend EDA | Shift tested |
|---|---|---|
| `00_overview_shift.ipynb` | `frontend/01_eda_overview.ipynb` | Computes PSI warnings for age, sex, and manufacturer composition; displays warning state and category-share changes, not PSI values |
| `01_frequency_shift.ipynb` | `frontend/02_eda_frequency.ipynb` | PSI for symptom presence within a selected manufacturer; denominator is report–manufacturer records; includes contributor and source-lineage cells |
| `09_onset_timing_shift.ipynb` | `frontend/09_onset_timing.ipynb` | Per-symptom onset-delay PSI warnings; one row per symptom overlays baseline/current percentage histograms with shared bins; includes report and source lineage |
| `10_outcome_shift.ipynb` | `frontend/10_outcomes_by_symptom.ipynb` | PSI for each outcome flag among reports containing a selected symptom; includes contributor and source lineage |
| `11_cooccurrence_shift.ipynb` | `frontend/11_symptom_cooccurrence.ipynb` | PSI for report-level joint presence of each symptom pair; includes pair contributors and source lineage |
| `12_group_shift.ipynb` | `frontend/12_symptom_by_group.ipynb` | Select one categorical variable; each of the top 10 symptom rows overlays baseline/current histograms of subgroup symptom rates; PSI triggers warnings per symptom |

For A12, the prototype compares the distribution of subgroup symptom-report percentages P(symptom | group category) across categories, separately for each top 10 symptom. PSI is computed on the normalized vector of these conditional rates to trigger warnings. Multi-valued product/manufacturer/dose fields use distinct report-category pairs; categories outside the top values are combined into OTHER.

## Warning versus visualization

PSI (or the notebook-specific shift statistic) is calculated for threshold evaluation and warning generation, not used as a chart value. The A0 overview displays warning state without exposing the raw PSI value. For A1, pair the manufacturer-segmented horizontal report-frequency bars (current window) with a diverging bar chart of total distinct-report count changes (current minus baseline), centered at zero. Other frontend bar charts use diverging bars for signed changes. Keep warning status and the applicable threshold/sample-size rule in the results; raw PSI is available only where needed to explain a warning. A12 plots the distribution of subgroup symptom rates with overlaid baseline/current histograms; PSI remains a warning statistic, not a plotted series. A9 keeps baseline/current histograms as a direct view of onset-timing changes.

## SQL mode

SQL is the default (`DATA_MODE = "sql"` in each notebook). Start the local PostgreSQL service, apply migrations, ingest VAERS and run `make transform`. Ensure `DVG6/.env` has `ANALYST_PASSWORD` for the local analyst role. The connection uses `analysis/notebook_utils.py`; it does not put database credentials in notebook files. If using another database host, update the shared connection helper rather than pasting a password into the notebook.

By default, each EDA compares two adjacent, complete calendar windows of three months, derived from the maximum `recvdate` in `core.fct_report`. Set `TARGET_YEAR` or `PERIOD_MONTHS` in the first code cell to change the cohort/window. This is **report-time cohort shift**: it compares reports received in different periods from the currently active cleaned core. It does not by itself reconstruct how an earlier published result changed after a new ingestion.

Each shift notebook now ends with an integrated lineage section. It displays sample report rows contributing to baseline/current distributions, including report ID, source row hash, source batch and metric-specific values. SQL mode links those IDs to `analytics.v_vaers_snapshot_changes`, filtered by relevant VAERS source tables. Demo mode compares row hashes and relevant values between its snapshots. The source-snapshot revision list is supporting traceability: current prototypes compare `recvdate` cohorts, while the lineage view compares ZIP snapshots, so the revision list is not automatically an additive decomposition of PSI. A production explanation still requires persisted metric snapshots and contributor-level reconciliation.

## Demo mode and interpretation

Set `DATA_MODE = "demo"` in the notebook's setup cell to use `prototype_data.py`; no database is needed. The integrated lineage section appears below the shift chart/table in that same notebook. Thresholds and minimum sample sizes are illustrative only, not calibrated or suitable for clinical/production warnings. Warnings use a distribution-shift statistic plus a minimum sample check. Charts display the observed changes (signed deltas for bars); PSI is shown in tables for warning interpretation, not as a bar chart.

A9 uses one panel per selected symptom, with baseline and current histograms normalized within that symptom-window. A report that lists multiple symptoms appears in more than one panel; the report-level onset date is not symptom-specific. The production frontend notebook is unchanged.

A10 replaces the outcome heatmap in this prototype with one binary histogram row per outcome flag, overlaying baseline/current shares for reports with the selected symptom. The frontend notebook remains unchanged.

All values are report-level VAERS-like examples. They are not incidence, patient risk, causal evidence, or diagnosis. Onset date is at report level and cannot be assigned to a specific symptom when a report lists multiple symptoms.
