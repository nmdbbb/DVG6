"""Attach contributor and source-lineage previews to each distribution-shift notebook."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
NOTEBOOKS = ROOT / "analysis" / "notebooks" / "prototype"


def make_cell(kind: str, source: str) -> dict:
    cell = {
        "cell_type": kind,
        "id": uuid.uuid4().hex[:8],
        "metadata": {},
        "source": source.splitlines(keepends=True),
    }
    if kind == "code":
        cell.update(execution_count=None, outputs=[])
    return cell


COMMON = """from prototype_data import integrated_lineage_preview

lineage_contributors, lineage_source_changes = integrated_lineage_preview(
    lineage_baseline,
    lineage_current,
    data_mode=DATA_MODE,
    year=(WINDOWS.get("target_year") if WINDOWS else None),
    metric_columns=LINEAGE_METRIC_COLUMNS,
    source_tables=LINEAGE_SOURCE_TABLES,
    source_baseline=locals().get("lineage_source_baseline", base),
    source_current=locals().get("lineage_source_current", current),
    limit=200,
)
print("Report rows contributing to baseline/current distributions (sample):")
display(lineage_contributors)
if DATA_MODE == "sql":
    if lineage_source_changes.empty:
        print("No changed source rows matched these cohort report IDs in the latest complete snapshot comparison.")
    else:
        print("Matched raw-source revisions for these reports (supporting lineage; not an additive PSI decomposition):")
        display(lineage_source_changes)
else:
    print("Demo source-level revisions between the two snapshots:")
    display(lineage_source_changes)
"""

CONFIG = {
    "00_overview_shift.ipynb": """lineage_baseline, lineage_current = base.copy(), current.copy()
LINEAGE_METRIC_COLUMNS = ["age_group", "sex", "manufacturer"]
LINEAGE_SOURCE_TABLES = ["vaers_data", "vaers_vax"]
""" + COMMON,
    "01_frequency_shift.ipynb": """lineage_symptom = summary.sort_values("psi", ascending=False).iloc[0]["symptom"]
lineage_column = f"symptom__{lineage_symptom}"
lineage_baseline = base_mfr.loc[base_mfr.manufacturer.eq(SELECTED_MANUFACTURER)].copy()
lineage_current = current_mfr.loc[current_mfr.manufacturer.eq(SELECTED_MANUFACTURER)].copy()
LINEAGE_METRIC_COLUMNS = ["manufacturer", lineage_column]
LINEAGE_SOURCE_TABLES = ["vaers_data", "vaers_vax", "vaers_symptoms"]
""" + COMMON,
    "09_onset_timing_shift.ipynb": """lineage_baseline = base.loc[base.onset_delay_days.notna()].copy()
lineage_current = current.loc[current.onset_delay_days.notna()].copy()
LINEAGE_METRIC_COLUMNS = ["onset_delay_days"]
LINEAGE_SOURCE_TABLES = ["vaers_data", "vaers_symptoms"]
if SELECTED_SYMPTOM:
    lineage_column = f"symptom__{SELECTED_SYMPTOM}"
    lineage_baseline = lineage_baseline.loc[lineage_baseline[lineage_column].eq(1)]
    lineage_current = lineage_current.loc[lineage_current[lineage_column].eq(1)]
    LINEAGE_METRIC_COLUMNS.append(lineage_column)
""" + COMMON,
    "10_outcome_shift.ipynb": """lineage_outcome = outcome_shift.sort_values("psi", ascending=False).iloc[0]["outcome_flag"]
lineage_column = f"symptom__{SELECTED_SYMPTOM}"
lineage_baseline = base.loc[base[lineage_column].eq(1)].copy()
lineage_current = current.loc[current[lineage_column].eq(1)].copy()
LINEAGE_METRIC_COLUMNS = [lineage_column, lineage_outcome]
LINEAGE_SOURCE_TABLES = ["vaers_data", "vaers_symptoms"]
""" + COMMON,
    "11_cooccurrence_shift.ipynb": """top_pair = pairs.iloc[0]
lineage_a, lineage_b = top_pair["symptom_a"], top_pair["symptom_b"]
lineage_baseline, lineage_current = base.copy(), current.copy()
lineage_baseline["pair_present"] = (lineage_baseline[f"symptom__{lineage_a}"].eq(1) & lineage_baseline[f"symptom__{lineage_b}"].eq(1)).astype(int)
lineage_current["pair_present"] = (lineage_current[f"symptom__{lineage_a}"].eq(1) & lineage_current[f"symptom__{lineage_b}"].eq(1)).astype(int)
LINEAGE_METRIC_COLUMNS = [f"symptom__{lineage_a}", f"symptom__{lineage_b}", "pair_present"]
LINEAGE_SOURCE_TABLES = ["vaers_symptoms"]
""" + COMMON,
    "12_group_shift.ipynb": """selected_row = symptom_shift.dropna(subset=["psi"]).iloc[0]
selected_symptom = selected_row["symptom"]
detail = conditional_probabilities.loc[conditional_probabilities.symptom.eq(selected_symptom)].copy()
detail["abs_delta_pp"] = detail.delta_pp.abs()
selected_group = detail.sort_values("abs_delta_pp", ascending=False).iloc[0]["group_value"]
symptom_column = f"symptom__{selected_symptom}"
lineage_baseline = base.loc[base[symptom_column].eq(1)].copy()
lineage_current = current.loc[current[symptom_column].eq(1)].copy()
lineage_baseline = lineage_baseline.merge(base_groups.loc[base_groups.group_value.eq(selected_group)], on="report_id", how="inner")
lineage_current = lineage_current.merge(current_groups.loc[current_groups.group_value.eq(selected_group)], on="report_id", how="inner")
LINEAGE_METRIC_COLUMNS = [symptom_column, "group_value"]
LINEAGE_SOURCE_TABLES = ["vaers_data", "vaers_vax", "vaers_symptoms"]
lineage_source_baseline = base.copy()
lineage_source_current = current.copy()
""" + COMMON,
}


for filename, source in CONFIG.items():
    path = NOTEBOOKS / filename
    notebook = json.loads(path.read_text(encoding="utf-8"))
    if any(cell.get("metadata", {}).get("tags") == ["integrated-lineage"] for cell in notebook["cells"]):
        notebook["cells"] = [cell for cell in notebook["cells"] if cell.get("metadata", {}).get("tags") != ["integrated-lineage"]]
        notebook["cells"] = [
            cell for cell in notebook["cells"]
            if not (cell.get("cell_type") == "markdown" and "## Report contributors and source lineage" in "".join(cell.get("source", [])))
        ]
    notebook["cells"].append(make_cell(
        "markdown",
        "## Report contributors and source lineage\n\nThis section is integrated into the shift analysis. It shows a sample of report rows contributing to each comparison window, then links those report IDs to changed source rows when snapshot lineage is available. The source-snapshot revision list is supporting context; recvdate-window PSI is not automatically decomposed into those source changes.",
    ))
    code_cell = make_cell("code", source)
    code_cell["metadata"]["tags"] = ["integrated-lineage"]
    notebook["cells"].append(code_cell)
    path.write_text(json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(path.name)
