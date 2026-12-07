"""Generate the thin, reproducible Jupyter entry points for analysis workflows."""

from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOTEBOOK_DIR = ROOT / "analysis" / "notebooks"
sys.path.insert(0, str(ROOT))

# Notebook được tổ chức theo trang web dùng kết quả của nó:
#   admin_eda/        trang Tổng quan dữ liệu (/eda của quản trị viên, tab Tổng quan của bác sĩ)
#   models/           Mô hình hỗ trợ › EDA mô hình (/models/eda)
#   data_processing/  trang Xử lý dữ liệu (rà soát nhiễu, độ nhạy): sinh bởi create_noise_detection_notebook.py
#   doctor/           tab Phân tích và Tổng quan của trang bác sĩ (/doctor)
# Tên workflow cũ (khóa) -> tên notebook trong doctor/, theo nhãn câu hỏi trên trang bác sĩ.
DOCTOR_NOTEBOOKS = {
    "01_eda_overview.ipynb": "A00_tong_quan.ipynb",
    "02_eda_frequency.ipynb": "A01_so_bao_cao_theo_bien_co.ipynb",
    "02_age_sex_heatmap.ipynb": "A02_ty_trong_theo_tuoi_gioi.ipynb",
    "03_correlation_all_symptoms.ipynb": "A03_lien_he_thong_ke.ipynb",
    "04_clustering.ipynb": "A04_cum_trieu_chung_theo_tuoi.ipynb",
    "05_arm.ipynb": "A05_luat_ket_hop.ipynb",
    "06_som.ipynb": "A06_ban_do_som.ipynb",
    "07_bipartite.ipynb": "A07_bien_co_theo_di_ung.ipynb",
    "08_cleaning_impact.ipynb": "A08_phan_bo_do_tuoi.ipynb",
    "09_onset_timing.ipynb": "A09_thoi_gian_khoi_phat.ipynb",
    "10_outcomes_by_symptom.ipynb": "A10_ket_cuc.ipynb",
    "11_symptom_cooccurrence.ipynb": "A11_cap_trieu_chung.ipynb",
    "12_symptom_by_group.ipynb": "A12_ty_trong_theo_nhom.ipynb",
}
DOCTOR_DIR = NOTEBOOK_DIR / "doctor"
ADMIN_DIR = NOTEBOOK_DIR / "admin_eda"
MODEL_DIR = NOTEBOOK_DIR / "models"
for folder in (DOCTOR_DIR, ADMIN_DIR, MODEL_DIR):
    folder.mkdir(parents=True, exist_ok=True)

# Ô do script sinh mang tag này. Khi sinh lại, chỉ các ô có tag bị thay; các ô không tag
# (phần "So với kỳ trước" viết tay trong A00, A01, A09–A12) được giữ nguyên phía sau.
GENERATED = "generated"

SETUP = """import sys
from pathlib import Path

project_dir = Path.cwd().resolve()
while not (project_dir / "Makefile").is_file() and project_dir != project_dir.parent:
    project_dir = project_dir.parent
if not (project_dir / "Makefile").is_file():
    raise FileNotFoundError("Không tìm thấy thư mục gốc DVG6")
sys.path.insert(0, str(project_dir))

from IPython.display import display
from analysis.notebook_utils import FIGURES_DIR, TABLES_DIR
"""

# Phần "Kỳ đang xem" của trang bác sĩ: chỉ báo cáo nhận trong kỳ (mặc định tháng đủ gần nhất).
# Đặt PERIOD_MONTHS = None để phân tích toàn bộ core như bản notebook cũ.
DOCTOR_PERIOD = """
from analysis.notebook_utils import set_report_period
from analysis.shift_data import resolve_sql_windows

PERIOD_MONTHS = 1
if PERIOD_MONTHS:
    WINDOWS = resolve_sql_windows(months=PERIOD_MONTHS)
    set_report_period(WINDOWS["current_start"], WINDOWS["current_end"])
    print(f"Kỳ đang xem: {WINDOWS['current_start']} – {WINDOWS['current_end']}")
else:
    set_report_period(None)
"""

WORKFLOWS = [
    (
        "01_eda_overview.ipynb",
        "EDA tổng quan VAERS",
        "Kiểm tra các relation core, quy mô bảng, độ đầy đủ của thuộc tính báo cáo, phân bố nhân khẩu học và xu hướng theo thời gian trong phạm vi đang có ở core.",
        "run_overview",
    ),
    (
        "02_eda_frequency.ipynb",
        "A1 — Tần suất tổng của triệu chứng",
        "Count distinct reports for the top 10 symptoms overall; optionally display counts split by Pfizer-BioNTech, Moderna, and Janssen.",
        "run_a1",
    ),
    (
        "02_age_sex_heatmap.ipynb",
        "A2 — Heatmap triệu chứng theo nhóm tuổi và giới",
        "Describe report percentages for the top 10 symptoms, including COVID-19-related entries when ranked in the top 10, by age and sex; exclude UNKNOWN demographic groups.",
        "run_a2",
    ),
    (
        "03_correlation_all_symptoms.ipynb",
        "A3 — Kiểm định độc lập giữa các biến phân loại",
        "Use chi-square and Cramer's V to test overall independence against profiles formed from the top 10 symptoms, including COVID-19-related entries when ranked in the top 10.",
        "run_a3",
    ),
    (
        "04_clustering.ipynb",
        "A4 — Phân cụm triệu chứng theo nhóm tuổi",
        "Cluster age profiles for the 10 most reported symptoms, including COVID-19-related entries when ranked in the top 10.",
        "run_a4",
    ),
    (
        "05_arm.ipynb",
        "A5 — Association rule mining",
        "Mine rules from up to 10 common symptoms, including COVID-19-related entries when ranked in the top 10; support=0.01, confidence=0.50, lift>1.",
        "run_a5",
    ),
    (
        "06_som.ipynb",
        "A6 — SOM trên ma trận báo cáo × triệu chứng",
        "Train SOM on up to 10 common symptoms, including COVID-19-related entries when ranked in the top 10, using at most 10,000 reports.",
        "run_a6",
    ),
    (
        "07_bipartite.ipynb",
        "A7 — Liên kết dị ứng và hãng với triệu chứng",
        "Build allergen/manufacturer edges for the top 10 symptoms, including COVID-19-related entries when ranked in the top 10.",
        "run_a7",
    ),
    (
        "08_cleaning_impact.ipynb",
        "A8 — Phân bố độ tuổi theo triệu chứng",
        "Compare age distributions by top 10 symptoms, including COVID-19-related entries when ranked in the top 10; exclude missing ages and ages outside 0?120.",
        "run_a8",
    ),
    (
        "09_onset_timing.ipynb",
        "A9 — Thời gian từ tiêm đến khởi phát",
        "So sánh thời gian từ ngày tiêm đến ngày khởi phát ở cấp báo cáo. Mặc định hiển thị box plot top 5 triệu chứng; có thể chọn một triệu chứng để thêm histogram.",
        "run_a9",
    ),
    (
        "10_outcomes_by_symptom.ipynb",
        "A10 — Cờ kết quả nghiêm trọng theo triệu chứng",
        "Hiển thị số báo cáo và phần trăm báo cáo có cờ nhập viện, cấp cứu, đe dọa tính mạng, khuyết tật hoặc tử vong theo top triệu chứng.",
        "run_a10",
    ),
    (
        "11_symptom_cooccurrence.ipynb",
        "A11 — Đồng xuất hiện của các triệu chứng",
        "Đo mức độ hai triệu chứng cùng được ghi trong một báo cáo bằng số báo cáo, support, xác suất có điều kiện và lift.",
        "run_a11",
    ),
    (
        "12_symptom_by_group.ipynb",
        "A12: Symptom percentages by one variable",
        "Show the top 10 symptoms across one selected variable: product, manufacturer, dose series, age group, sex, or report year.",
        "run_a12",
    ),
]

if {row[0] for row in WORKFLOWS} != set(DOCTOR_NOTEBOOKS):
    raise RuntimeError("Mỗi workflow phải có đúng một notebook trong doctor/")


def write_notebook(path: Path, notebook: dict) -> None:
    """Ghi notebook; giữ lại các ô không do script sinh (không có tag) của bản cũ, đặt sau phần sinh."""
    if path.exists():
        old = json.loads(path.read_text(encoding="utf-8"))
        kept = [c for c in old["cells"] if GENERATED not in c.get("metadata", {}).get("tags", [])]
        notebook["cells"].extend(kept)
    path.write_text(json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def make_cell(kind: str, text: str) -> dict:
    cell = {
        "cell_type": kind,
        "id": uuid.uuid4().hex[:8],
        "metadata": {"tags": [GENERATED]},
        "source": text.splitlines(keepends=True),
    }
    if kind == "code":
        cell.update(execution_count=None, outputs=[])
    return cell


for filename, title, description, workflow in WORKFLOWS:
    module_function = workflow
    notebook = {
        "cells": [
            make_cell(
                "markdown",
                f"# {title}\n\n{description}\n\n"
                "Notebook chỉ đọc PostgreSQL bằng role analyst. Chạy Restart Kernel and Run All "
                "để tái tạo. Kết quả CSV và hình được lưu vào analysis/reports.",
            ),
            make_cell(
                "markdown",
                "## Thiết lập và điều kiện dữ liệu\n\n"
                "Cài dependency một lần bằng lệnh py -m pip install -r "
                "analysis/requirements.txt. Notebook kết nối PostgreSQL local qua "
                "ANALYST_PASSWORD trong DVG6/.env. Nếu thiếu bảng hoặc bảng rỗng, workflow "
                "sẽ nêu điều kiện cần xử lý.",
            ),
            make_cell("code", SETUP + DOCTOR_PERIOD),
            make_cell(
                "code",
                f"from analysis.eda_workflows import {module_function}\n"
                f"results = {module_function}()\n"
                "for result_name, result_frame in results.items():\n"
                "    print(result_name)\n"
                "    display(result_frame)",
            ),
        ],
        "metadata": {
            "dvg6": {"page": "doctor", "workflow": workflow},
            "kernelspec": {
                "display_name": "Python 3",
                "language": "python",
                "name": "python3",
            },
            "language_info": {"name": "python", "version": "3.11"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    if filename == "08_cleaning_impact.ipynb":
        notebook["cells"].insert(
            1,
            make_cell(
                "markdown",
                "## Cách đọc box plot\n\n"
                "Đường giữa hộp là median; hai cạnh hộp là Q1 và Q3; whisker kéo đến các giá trị gần nhất nằm trong phạm vi 1.5 × IQR. "
                "Điểm ngoại lệ bị ẩn khỏi hình để dễ đọc, nhưng min/max vẫn có trong bảng CSV. "
                "Mỗi hàng là phân bố tuổi của các báo cáo riêng biệt có triệu chứng đó; một báo cáo có thể xuất hiện ở nhiều hàng triệu chứng.",
            ),
        )
    if filename == "02_eda_frequency.ipynb":
        notebook["cells"][0] = make_cell(
            "markdown",
            "# A1 — Tần suất tổng của triệu chứng\n\n"
            "Mặc định, biểu đồ hiển thị số báo cáo duy nhất có từng triệu chứng trong toàn bộ dữ liệu. "
            "Có thể bật `SPLIT_BY_MANUFACTURER` để xem các phần theo Pfizer-BioNTech, Moderna và Janssen.\n\n"
            "Lưu ý: một báo cáo có thể liệt kê nhiều hãng; khi chia theo hãng, báo cáo đó có thể xuất hiện ở nhiều phần. "
            "Vì vậy tổng các phần hãng có thể lớn hơn số báo cáo duy nhất toàn bộ. Đây là số báo cáo VAERS, không phải tỷ lệ nguy cơ sau tiêm.",
        )
        notebook["cells"][3] = make_cell(
            "code",
            "# False: tần suất tổng. True: chia cột theo 3 hãng được chọn.\n"
            "SPLIT_BY_MANUFACTURER = False\n\n"
            "from analysis.eda_workflows import run_a1\n"
            "from IPython.display import Image\n"
            "results = run_a1(split_by_manufacturer=SPLIT_BY_MANUFACTURER)\n"
            "for result_name, result_frame in results.items():\n"
            "    print(result_name)\n"
            "    display(result_frame)\n"
            'plot_name = ("01_frequency_by_manufacturer.png" if SPLIT_BY_MANUFACTURER '
            'else "01_frequency_total.png")\n'
            "display(Image(filename=str(FIGURES_DIR / plot_name)))",
        )
    if filename == "09_onset_timing.ipynb":
        notebook["cells"][0] = make_cell(
            "markdown",
            "# A9 — Thời gian từ tiêm đến khởi phát\n\n"
            "Đo số ngày từ VAX_DATE đến ONSET_DATE ở cấp báo cáo. Mặc định chỉ tạo box plot top 5 triệu chứng. "
            "Nếu nhập một triệu chứng cụ thể ở ô cấu hình, workflow tạo thêm histogram cho triệu chứng đó.\n\n"
            "Lưu ý: VAERS không cho biết ngày khởi phát riêng cho từng symptom trong một báo cáo nhiều triệu chứng. "
            "Kết quả mô tả báo cáo VAERS, không phải thời gian khởi phát của quần thể hay quan hệ nhân quả.",
        )
        notebook["cells"][1] = make_cell(
            "markdown",
            "## Cách chọn chế độ\n\n"
            "Đặt `selected_symptom = None` để chỉ xem box plot top 5. Nhập tên symptom chuẩn, ví dụ `Headache`, "
            "để xem box plot top 5 và histogram riêng. Các ngày thiếu, không hợp lệ hoặc onset trước ngày tiêm bị loại.",
        )
        notebook["cells"][3] = make_cell(
            "code",
            "# None: chỉ box plot top 5. Ví dụ: selected_symptom = 'Headache'\n"
            "selected_symptom = None\n"
            "\n"
            "from analysis.eda_workflows import run_a9\n"
            "results = run_a9(selected_symptom=selected_symptom)\n"
            "for result_name, result_frame in results.items():\n"
            "    print(result_name)\n"
            "    display(result_frame)",
        )
    if filename == "10_outcomes_by_symptom.ipynb":
        notebook["cells"][0] = make_cell(
            "markdown",
            "# A10 — Cờ kết quả nghiêm trọng theo triệu chứng\n\n"
            "Heatmap biểu diễn phần trăm báo cáo có ghi cờ kết quả trong các báo cáo chứa từng triệu chứng. "
            "Mỗi ô cũng ghi số báo cáo có cờ / mẫu số báo cáo của triệu chứng. Các cờ có thể chồng lấp.\n\n"
            "Heatmap title states all vaccines when no vaccine filter is set; otherwise it displays the vaccine keyword used for a partial match.\n\n"
            "Đây là tỷ lệ trong tập báo cáo VAERS đang lọc, không phải nguy cơ trên người được tiêm hay kết luận nhân quả. "
            "Các cờ là thông tin được ghi trên báo cáo và có thể chưa được xác minh độc lập. Trong core, giá trị không phải Y (kể cả thiếu) thành false, nên mẫu số có thể gồm báo cáo không ghi rõ outcome.",
        )
        notebook["cells"][1] = make_cell(
            "markdown",
            "## Bộ lọc tùy chọn\n\n"
            "Nhập một phần tên sản phẩm trong `dim_vaccine.vax_name`, nhãn nhóm tuổi theo `dim_age_group`, "
            "và/hoặc khoảng `numdays` (ngày từ tiêm đến khởi phát). Để trống/đặt `None` để không lọc theo thuộc tính đó. "
            "Để `selected_symptom = None` xem top N theo cohort sau lọc; nhập symptom cụ thể để xem riêng triệu chứng đó, kể cả khi không nằm trong top N.",
        )
        notebook["cells"][3] = make_cell(
            "code",
            "from analysis.notebook_utils import query_df\n"
            "\n"
            "# Xem các giá trị có thể dùng trong bộ lọc\n"
            "display(query_df(\"SELECT DISTINCT dv.vax_name FROM core.dim_vaccine dv JOIN core.fct_report_vaccine rv ON rv.vaccine_key = dv.vaccine_key WHERE dv.vax_name <> 'UNKNOWN' ORDER BY 1\"))\n"
            'display(query_df("SELECT age_group_label FROM core.dim_age_group ORDER BY sort_order"))\n'
            "\n"
            "vaccine_name = None  # từ khóa một phần, ví dụ: 'PFIZER'\n"
            "age_group = None     # ví dụ: '19-30'\n"
            "onset_min_days = None\n"
            "onset_max_days = None\n"
            "selected_symptom = None  # None: top N; enter a specific symptom\n"
            "top_n = 10\n"
            "\n"
            "from analysis.eda_workflows import run_a10\n"
            "results = run_a10(\n"
            "    vaccine_name=vaccine_name,\n"
            "    age_group=age_group,\n"
            "    onset_min_days=onset_min_days,\n"
            "    onset_max_days=onset_max_days,\n"
            "    selected_symptom=selected_symptom,\n"
            "    top_n=top_n,\n"
            ")\n"
            "for result_name, result_frame in results.items():\n"
            "    print(result_name)\n"
            "    display(result_frame)",
        )
    if filename == "11_symptom_cooccurrence.ipynb":
        notebook["cells"][0] = make_cell(
            "markdown",
            "# A11 — Các triệu chứng cùng xuất hiện\n\n"
            "Hai heatmap cho biết số báo cáo VAERS chứa đồng thời từng cặp triệu chứng và lift của cặp đó. "
            "Bảng CSV ghi số cặp báo cáo, support, P(B|A), P(A|B) và lift.\n\n"
            "Mỗi đơn vị là một báo cáo duy nhất. Đây là đồng đề cập trong báo cáo, không chứng minh triệu chứng này gây ra triệu chứng kia. "
            "Vì mỗi báo cáo có thể chứa nhiều triệu chứng, các xác suất có điều kiện không cần cộng thành 100%.",
        )
        notebook["cells"][1] = make_cell(
            "markdown",
            "## Tham số\n\n"
            "`top_n` chọn nhóm triệu chứng phổ biến nhất dùng trong hai heatmap. `min_pair_reports` chỉ lọc bảng cặp CSV; "
            "heatmap vẫn hiển thị toàn bộ nhóm đã chọn. Support lấy tổng số báo cáo phân biệt trong core làm mẫu số. "
            "Lift lớn hơn 1 nghĩa là cặp được ghi cùng nhau nhiều hơn mức kỳ vọng nếu độc lập trong tập báo cáo này.",
        )
        notebook["cells"][3] = make_cell(
            "code",
            "top_n = 10\n"
            "min_pair_reports = 1\n\n"
            "from analysis.eda_workflows import run_a11\n"
            "results = run_a11(top_n=top_n, min_pair_reports=min_pair_reports)\n"
            "for result_name, result_frame in results.items():\n"
            "    print(result_name)\n"
            "    display(result_frame)",
        )
    if filename == "12_symptom_by_group.ipynb":
        notebook["cells"][0] = make_cell(
            "markdown",
            "# A12: Symptom percentages by one grouping variable\n\n"
            "The heatmap shows the top 10 symptoms across one selected variable. Each cell shows the percentage of reports in that group containing the symptom and the distinct-report numerator / denominator.\n\n"
            "These are VAERS report percentages, not risk among vaccinated people. Product, manufacturer, and dose-series groups can overlap when one report lists multiple vaccines.",
        )
        notebook["cells"][1] = make_cell(
            "markdown",
            "## Select one variable\n\n"
            "Choose one of `product`, `manufacturer`, `dose_series`, `age_group`, `sex`, or `report_year`. The notebook defaults to the top 10 symptoms and retains UNKNOWN as a separate group when present.",
        )
        notebook["cells"][3] = make_cell(
            "code",
            "group_by = 'age_group'  # product, manufacturer, dose_series, age_group, sex, report_year\n"
            "top_n = 10\n\n"
            "from analysis.eda_workflows import run_a12\n"
            "results = run_a12(group_by=group_by, top_n=top_n)\n"
            "for result_name, result_frame in results.items():\n"
            "    print(result_name)\n"
            "    display(result_frame)\n"
            "from IPython.display import Image\n"
            "display(Image(filename=str(FIGURES_DIR / '12_symptom_percentage_by_group.png')))",
        )
    write_notebook(DOCTOR_DIR / DOCTOR_NOTEBOOKS[filename], notebook)


ADMIN_SETUP = (
    SETUP
    + """from analysis import admin_eda

windows, previous, current = admin_eda.load_periods(months=1)
print(f"Kỳ trước {windows['baseline_start']} – {windows['baseline_end']}: {len(previous):,} báo cáo")
print(f"Kỳ này   {windows['current_start']} – {windows['current_end']}: {len(current):,} báo cáo")
"""
)

ADMIN_NOTE = (
    "Cùng kỳ và cùng phép đo với trang **Tổng quan dữ liệu** (`/eda` của quản trị viên và tab Tổng quan của bác sĩ): "
    'kỳ này là tháng đủ gần nhất, kỳ trước là tháng liền trước. Trạng thái dịch chuyển giống dải "Ổn định / Cần xem" trên web: '
    "PSI > 0,12 với tối thiểu 200 báo cáo mỗi kỳ (ngưỡng thử nghiệm). SQL đọc core bằng role `analyst`, "
    "độc lập với API. Đây là số báo cáo VAERS, không phải tỷ lệ mắc."
)

ADMIN_NOTEBOOKS = [
    (
        "01_tong_quan.ipynb",
        "Tổng quan",
        "Thẻ số (báo cáo, nghiêm trọng), số báo cáo theo tháng nối liền hai kỳ, cơ cấu nhóm tuổi (tháp hai kỳ), "
        "giới tính và hãng (cột chồng 100%).",
        "results = admin_eda.overview(windows, previous, current)\n"
        "for name in ('period', 'cards', 'shift_status', 'composition'):\n"
        "    print(name)\n"
        "    display(results[name])",
    ),
    (
        "02_trieu_chung.ipynb",
        "Triệu chứng",
        "Slope chart thứ hạng top 5 triệu chứng giữa hai kỳ (nét đứt khi vào hoặc rời top) và đồ thị mạng "
        "cặp đồng xuất hiện trong top 10 kỳ này (xanh tăng, cam giảm, nét đứt khi cặp chỉ có ở một kỳ).",
        "symptoms = admin_eda.top_symptoms(previous, current)\n"
        "display(symptoms['top_symptoms'])\n"
        "pairs = admin_eda.cooccurrence(previous, current)\n"
        "display(pairs['pairs'])",
    ),
    (
        "03_ket_cuc.ipynb",
        "Kết cục",
        "Dumbbell tỷ lệ báo cáo có từng cờ kết cục trên toàn bộ báo cáo của mỗi kỳ. Các cờ không loại trừ nhau.",
        "results = admin_eda.outcomes(previous, current)\n" "display(results['outcomes'])",
    ),
]

for filename, title, description, code in ADMIN_NOTEBOOKS:
    notebook = {
        "cells": [
            make_cell(
                "markdown", f"# Tổng quan dữ liệu — {title}\n\n{description}\n\n{ADMIN_NOTE}"
            ),
            make_cell("code", ADMIN_SETUP),
            make_cell("code", code),
        ],
        "metadata": {
            "dvg6": {"page": "admin_eda", "tab": title},
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python", "version": "3.11"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    (ADMIN_DIR / filename).write_text(
        json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )

MODEL_CELLS = [
    (
        "markdown",
        "# EDA mô hình\n\n"
        "Tái lập trang **Mô hình hỗ trợ › EDA mô hình** (`/models/eda`): so bản mô hình đang công bố với dữ liệu "
        "mới trong một khoảng ngày nhận. Code trong `analysis/model_eda.py`, cùng phép đo và ngưỡng với "
        "`api/services/model_drift.py`; đọc kho bằng role `analyst` và đọc tệp mô hình trong `models/`.\n\n"
        "Cần thêm `statsmodels`, `scikit-learn` cùng bản lúc train (1.7.2) để mở tệp `.joblib`.",
    ),
    (
        "code",
        SETUP
        + """from analysis import model_eda

# Mặc định như trang web: từ đầu tháng thứ hai trước tháng mới nhất tới ngày nhận lớn nhất.
START, END = model_eda.default_window()
print(f"Khoảng dữ liệu mới: {START} – {END}")
""",
    ),
    (
        "markdown",
        "## Kết cục nghiêm trọng (UC8)\n\n"
        "Điểm mô hình là P(cờ nghiêm trọng | các trường). Trên tập train, với mọi nhóm của mỗi trường, tỷ lệ thực tế "
        "bằng điểm trung bình (kỳ vọng). Trên dữ liệu mới, nhóm nào có thực tế lệch kỳ vọng nghĩa là quan hệ giữa "
        "trường đó và cờ nghiêm trọng đã đổi.\n\n"
        "- Mức lệch: trung bình |thực tế − kỳ vọng| theo số báo cáo (điểm %). Kiểm định chi-bình phương trên các nhóm "
        "(phương sai Σp(1−p)); tỷ lệ chung dùng kiểm định z hai phía.\n"
        "- **Cần train lại**: p < 0,01 và lệch ≥ 5 điểm. **Cần xem**: p < 0,05 và lệch ≥ 2 điểm.\n"
        "- PSI của phân phối đầu vào (so với `profile` của tập train) chỉ để tham khảo, không tạo cảnh báo.",
    ),
    (
        "code",
        """uc8 = model_eda.uc8_drift(START, END)
print(f"Bản {uc8['version']} · train {uc8['trained']} · {uc8['reports']:,} báo cáo · {uc8['status']}")
print(f"Thực tế {uc8['observed_rate']:.1%} so với kỳ vọng {uc8['expected_rate']:.1%} (p = {uc8['p_value']:.2g})")
display(uc8['conditional'])
model_eda.plot_uc8(uc8)
display(uc8['inputs'])""",
    ),
    (
        "markdown",
        "## Cụm triệu chứng\n\n"
        "So phân phối thuật ngữ của mô hình (đã chuẩn hóa tổng bằng 1) giữa mẫu train và khoảng mới bằng PSI: "
        "≥ 0,1 **cần xem**, ≥ 0,25 **cần train lại**. Train lại cả khi tỷ lệ báo cáo thiếu thuật ngữ "
        "(< 2 thuật ngữ của mô hình, không gán được cụm) tăng ≥ 10 điểm %.",
    ),
    (
        "code",
        """try:
    clusters = model_eda.clusters_drift(START, END)
except FileNotFoundError as error:  # chưa công bố bản phân cụm nào
    print(error)
else:
    print(f"Bản {clusters['version']} · {clusters['reports']:,} báo cáo · PSI {clusters['psi']:.3f} · {clusters['status']}")
    print(f"Thiếu thuật ngữ: train {clusters['train_insufficient_share']:.0%} → "
          f"{clusters['current_insufficient_share']:.0%}")
    display(clusters['terms'])
    model_eda.plot_clusters(clusters)""",
    ),
]
(MODEL_DIR / "01_eda_mo_hinh.ipynb").write_text(
    json.dumps(
        {
            "cells": [make_cell(kind, text) for kind, text in MODEL_CELLS],
            "metadata": {
                "dvg6": {"page": "models_eda"},
                "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                "language_info": {"name": "python", "version": "3.11"},
            },
            "nbformat": 4,
            "nbformat_minor": 5,
        },
        ensure_ascii=False,
        indent=1,
    )
    + "\n",
    encoding="utf-8",
)

print(
    f"Generated {len(WORKFLOWS)} doctor notebooks in {DOCTOR_DIR} and {len(ADMIN_NOTEBOOKS)} in {ADMIN_DIR}"
)
