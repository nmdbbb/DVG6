"""Generate a notebook for Hamming k-NN and rare-pattern noise review."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Trang Xử lý dữ liệu của quản trị viên: rà soát nhiễu và độ nhạy của báo cáo gắn cờ.
OUT = ROOT / "analysis" / "notebooks" / "data_processing" / "00_nhieu_va_do_nhay.ipynb"
OUT.parent.mkdir(parents=True, exist_ok=True)


def cell(kind: str, source: str) -> dict:
    value = {
        "cell_type": kind,
        "id": uuid.uuid4().hex[:8],
        "metadata": {},
        "source": source.splitlines(keepends=True),
    }
    if kind == "code":
        value.update(execution_count=None, outputs=[])
    return value


cells = [
    cell(
        "markdown",
        """# Phát hiện report bất thường trong hồ sơ triệu chứng

Notebook này thay bước topic modeling bằng hai cách xếp hạng report cần xem xét:

1. **Hamming k-NN:** khoảng cách trung bình tới k report gần nhất trên vector triệu chứng nhị phân. Điểm cao nghĩa là hồ sơ triệu chứng ít giống các report lân cận trong mẫu.
2. **Rare-pattern scoring:** surprisal trung bình của các cặp triệu chứng cùng xuất hiện trong report. Điểm cao nghĩa là có các cặp hiếm trong mẫu.

Đây là tín hiệu rà soát, không kết luận report sai hoặc nhiễu thật. Không tự động xóa report. Dữ liệu core hiện giới hạn theo điều kiện đã định nghĩa trong transform (COVID-19 có triệu chứng).""",
    ),
    cell(
        "markdown",
        """## 1. Cấu hình và tải hồ sơ report

Prevalence threshold chọn các triệu chứng phổ biến trên toàn bộ `core.fct_report`; ma trận chấm điểm chỉ lấy một mẫu deterministic để giới hạn thời gian/RAM. Tăng `SAMPLE_SIZE` khi máy đủ tài nguyên. Hamming được chuẩn hóa trên số feature nên nằm trong [0, 1]. Rare-pattern score phụ thuộc vào sample và tập triệu chứng được chọn.""",
    ),
    cell(
        "code",
        """from pathlib import Path
import sys

project_dir = Path.cwd().resolve()
while not (project_dir / "Makefile").is_file() and project_dir != project_dir.parent:
    project_dir = project_dir.parent
if not (project_dir / "Makefile").is_file():
    raise FileNotFoundError("Mở notebook từ bên trong repo DVG6 để tìm project root.")
sys.path.insert(0, str(project_dir))

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns
from IPython.display import display
from analysis.notebook_utils import FIGURES_DIR, TABLES_DIR
from analysis.noise_detection import load_symptom_profiles, report_sensitivity, score_symptom_profiles
""",
    ),
    cell(
        "code",
        """SAMPLE_SIZE = 5_000
MIN_PREVALENCE_PCT = 0.5
MAX_SYMPTOMS = 100
K_NEIGHBORS = 10

profiles, symptoms, prevalence = load_symptom_profiles(
    sample_size=SAMPLE_SIZE,
    min_prevalence_pct=MIN_PREVALENCE_PCT,
    max_symptoms=MAX_SYMPTOMS,
)
print(f"Sample reports: {len(profiles):,}; symptoms: {len(symptoms)}; k: {K_NEIGHBORS}")
display(prevalence.head(30))
scores = score_symptom_profiles(profiles, symptoms, k=K_NEIGHBORS)
display(scores.head(25))""",
    ),
    cell(
        "markdown",
        """## 2. Xem phân bố điểm và report cần rà soát

Đường đứt nét đánh dấu percentile 99 trong sample, chỉ là ngưỡng review ban đầu. Xem riêng hai score vì chúng phát hiện các dạng khác nhau. `rarest_pattern_in_report` cho biết cặp (hoặc triệu chứng đơn) hiếm nhất tìm thấy; support là số report trong sample có pattern đó.""",
    ),
    cell(
        "code",
        """fig, axes = plt.subplots(1, 2, figsize=(13, 4))
sns.histplot(scores["knn_hamming_score"], bins=40, ax=axes[0], color="#4C78A8")
axes[0].axvline(scores["knn_hamming_score"].quantile(0.99), color="crimson", linestyle="--", label="99th percentile")
axes[0].set(title="Hamming k-NN distance", xlabel="Mean distance to nearest neighbors", ylabel="Reports")
axes[0].legend()
sns.histplot(scores["rare_pattern_score"], bins=40, ax=axes[1], color="#F58518")
axes[1].axvline(scores["rare_pattern_score"].quantile(0.99), color="crimson", linestyle="--", label="99th percentile")
axes[1].set(title="Rare-pattern surprisal", xlabel="Mean negative log pair support", ylabel="Reports")
axes[1].legend()
plt.tight_layout()
FIGURES_DIR.mkdir(parents=True, exist_ok=True)
fig.savefig(FIGURES_DIR / "00_noise_detection_scores.png", dpi=180, bbox_inches="tight")
plt.show()

review = scores.loc[
    scores["knn_review_top_1pct"] | scores["pattern_review_top_1pct"]
].sort_values(["knn_hamming_score", "rare_pattern_score"], ascending=False)
display(review.head(100))""",
    ),
    cell(
        "markdown",
        """## 3. So sánh hai cách xếp hạng

Điểm số có thể không đồng thuận: một report có thể gần một nhóm lớn theo Hamming nhưng chứa một cặp triệu chứng hiếm; hoặc report có tổ hợp phổ biến nhưng nằm xa các report gần nhất. Rà các report bị cả hai phương pháp đánh dấu trước, sau đó xem riêng từng phương pháp.""",
    ),
    cell(
        "code",
        """fig, ax = plt.subplots(figsize=(7, 6))
both_flagged = scores["knn_review_top_1pct"] & scores["pattern_review_top_1pct"]
sns.scatterplot(data=scores, x="knn_hamming_score", y="rare_pattern_score", hue=both_flagged, palette={False: "#9ECAE1", True: "#D62728"}, alpha=0.65, s=24, ax=ax)
ax.set_title("Red points are flagged by both methods")
ax.set_xlabel("Hamming k-NN score (higher = more isolated)")
ax.set_ylabel("Rare-pattern score (higher = rarer symptom pairs)")
plt.tight_layout()
plt.show()""",
    ),
    cell(
        "markdown",
        """## 4. Độ nhạy của một báo cáo gắn cờ

Giống panel "Độ nhạy" khi bấm một báo cáo gắn cờ trên trang Xử lý dữ liệu: số báo cáo của từng triệu chứng mà báo cáo đó chứa (và cặp hiếm nhất), ở ba mức: giữ tất cả, bỏ báo cáo này, bỏ mọi báo cáo gắn cờ. Đếm trên toàn bộ core. Đổi tương đối từ 5% trở lên là đủ lớn để làm lệch chỉ số phân tích. Không xóa gì khỏi kho.""",
    ),
    cell(
        "code",
        """flagged = scores.loc[scores["knn_review_top_1pct"] | scores["pattern_review_top_1pct"]]
print(f"Báo cáo gắn cờ: {len(flagged):,} / {len(scores):,} ({100 * len(flagged) / len(scores):.1f}%)")
REPORT_KEY = int(flagged["report_key"].iloc[0])  # đổi thành report_key muốn xem
pattern = scores.set_index("report_key").loc[REPORT_KEY, "rarest_pattern_in_report"]
sensitivity = report_sensitivity(REPORT_KEY, flagged["report_key"].astype(int).tolist(), pattern)
print(f"Báo cáo {REPORT_KEY} · cặp hiếm nhất: {pattern}")
display(sensitivity)""",
    ),
    cell(
        "markdown",
        """## 5. Lưu kết quả để rà soát

CSV gồm report key, hai score, cờ top-1% theo từng score và pattern hiếm nhất. Percentile không phải quyết định xóa/lọc; hãy xem bản ghi nguồn và ngữ cảnh. Không diễn giải score thành mức độ nghiêm trọng hoặc nguy cơ lâm sàng.""",
    ),
    cell(
        "code",
        """TABLES_DIR.mkdir(parents=True, exist_ok=True)
scores.to_csv(TABLES_DIR / "00_noise_detection_scores.csv", index=False)
prevalence.to_csv(TABLES_DIR / "00_noise_detection_symptom_prevalence.csv", index=False)
print(f"Saved scores and symptom prevalence under {TABLES_DIR}")""",
    ),
    cell(
        "markdown",
        """## Giới hạn

- Hamming tính bất đồng trên toàn bộ feature nhị phân; nhiều triệu chứng vắng mặt có thể chiếm ưu thế.
- Rare-pattern score dựa trên đồng xuất hiện cặp triệu chứng trong sample, không phải quy tắc y khoa; cặp mới/hiếm vẫn có thể hợp lệ.
- Hai score phụ thuộc sample, prevalence threshold và `MAX_SYMPTOMS`. Lưu cấu hình khi so sánh các lần chạy.
- Báo cáo VAERS là báo cáo tự nguyện; điểm bất thường không xác nhận lỗi dữ liệu hay quan hệ nhân quả.
- Đây là prototype hỗ trợ review. Không tự động loại report hoặc dùng để quyết định chăm sóc bệnh nhân.""",
    ),
]

notebook = {
    "cells": cells,
    "metadata": {
        "dvg6": {
            "page": "data_processing",
            "title": "Noise detection using Hamming k-NN and rare patterns",
            "tags": ["noise-detection", "hamming", "rare-pattern"],
        },
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python", "version": "3.11"},
    },
    "nbformat": 4,
    "nbformat_minor": 5,
}
OUT.write_text(json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
print(f"Created {OUT}")
