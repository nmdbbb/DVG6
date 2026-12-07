"""Cố tình làm hỏng dữ liệu để chứng minh quality là cổng chặn (nghiệm thu M3).

Chèn vào core.fct_report_symptom một dòng trỏ tới report_key không tồn tại trong fct_report.
Không cần bảng nào có sẵn dữ liệu, nên chạy được cả trên CI (VAERS rỗng). Sau đó:
    make quality     -> exit 1 (dbt relationships fct_report_symptom -> fct_report fail)
    make transform   -> dbt dựng lại fct_report_symptom, dòng hỏng biến mất
    make quality     -> xanh trở lại
"""

from __future__ import annotations

import typer

from common.db import connect


def main() -> None:
    with connect("etl_writer") as conn:
        conn.execute(
            "insert into core.fct_report_symptom (report_key, symptom_key) values (-999999, -1)"
        )
        conn.commit()
    typer.secho(
        "Đã chèn 1 dòng mồ côi vào core.fct_report_symptom. "
        "Chạy `make quality` để thấy pipeline bị chặn.",
        fg="yellow",
    )


if __name__ == "__main__":
    typer.run(main)
