"""Build a bounded symptom-profile sample from published analytics marts and score it."""

from __future__ import annotations

import pandas as pd
from sqlalchemy import Connection, text

from analysis.noise_scoring import score_symptom_profiles


def build_noise_review(
    conn: Connection,
    *,
    sample_size: int = 5_000,
    min_prevalence_pct: float = 0.5,
    max_symptoms: int = 100,
    k: int = 10,
) -> dict:
    """Score a deterministic sample; returned flags are review candidates, not failures."""
    total_reports = int(
        conn.execute(text("select count(*) from analytics.mart_report")).scalar_one()
    )
    prevalence_rows = (
        conn.execute(
            text(
                """
            select symptom, count(*)::bigint as report_count,
                   100.0 * count(*) / nullif(:total_reports, 0) as prevalence_pct
            from analytics.mart_report_symptom
            group by symptom
            having 100.0 * count(*) / nullif(:total_reports, 0) >= :min_prevalence_pct
            order by report_count desc, symptom
            limit :max_symptoms
            """
            ),
            {
                "total_reports": total_reports,
                "min_prevalence_pct": min_prevalence_pct,
                "max_symptoms": max_symptoms,
            },
        )
        .mappings()
        .all()
    )
    symptoms = [str(row["symptom"]) for row in prevalence_rows]
    if not symptoms:
        raise ValueError("Không có triệu chứng nào đạt ngưỡng prevalence đã chọn.")

    sample_keys = [
        int(row[0])
        for row in conn.execute(
            text(
                """
                select report_key
                from analytics.mart_report
                order by md5(report_key::text)
                limit :sample_size
                """
            ),
            {"sample_size": sample_size},
        ).all()
    ]
    if len(sample_keys) < 2:
        raise ValueError("Cần ít nhất hai báo cáo trong analytics.mart_report.")

    symptom_rows = conn.execute(
        text(
            """
            select report_key, symptom
            from analytics.mart_report_symptom
                where report_key = any(cast(:report_keys as bigint[]))
              and symptom = any(cast(:symptoms as text[]))
            """
        ),
        {"report_keys": sample_keys, "symptoms": symptoms},
    ).all()

    matrix = pd.DataFrame(0, index=sample_keys, columns=symptoms, dtype="uint8")
    for report_key, symptom in symptom_rows:
        key = int(report_key)
        if key in matrix.index and symptom in matrix.columns:
            matrix.at[key, symptom] = 1
    profiles = matrix.rename_axis("report_key").reset_index()
    scored = score_symptom_profiles(profiles, symptoms, k=k)

    scored["review_reason"] = scored.apply(
        lambda row: (
            "k-NN + mẫu hiếm"
            if row["knn_review_top_1pct"] and row["pattern_review_top_1pct"]
            else "k-NN" if row["knn_review_top_1pct"] else "Mẫu hiếm"
        ),
        axis=1,
    )
    scored = scored.sort_values("knn_hamming_score", ascending=False).reset_index(drop=True)

    return {
        "status": "success",
        "completed_at": None,
        "settings": {
            "sample_size_requested": sample_size,
            "sample_size_used": len(sample_keys),
            "min_prevalence_pct": min_prevalence_pct,
            "max_symptoms": max_symptoms,
            "symptoms_used": len(symptoms),
            "k": min(k, len(sample_keys) - 1),
            "review_percentile": 99,
        },
        "summary": {
            "warehouse_reports": total_reports,
            "knn_candidates": int(scored["knn_review_top_1pct"].sum()),
            "rare_pattern_candidates": int(scored["pattern_review_top_1pct"].sum()),
            "overlap_candidates": int(
                (scored["knn_review_top_1pct"] & scored["pattern_review_top_1pct"]).sum()
            ),
            "unique_candidates": int(
                (scored["knn_review_top_1pct"] | scored["pattern_review_top_1pct"]).sum()
            ),
        },
        "symptoms": [dict(row) for row in prevalence_rows],
        "points": [
            {
                "report_key": str(row.report_key),
                "n_selected_symptoms": int(row.n_selected_symptoms),
                "knn_hamming_score": float(row.knn_hamming_score),
                "rare_pattern_score": float(row.rare_pattern_score),
                "rarest_pattern_in_report": row.rarest_pattern_in_report,
                "rarest_pattern_sample_support": int(row.rarest_pattern_sample_support),
                "knn_review": bool(row.knn_review_top_1pct),
                "pattern_review": bool(row.pattern_review_top_1pct),
                "is_flagged": bool(row.knn_review_top_1pct or row.pattern_review_top_1pct),
                "review_reason": row.review_reason,
            }
            for row in scored.itertuples(index=False)
        ],
        "notice": "Điểm bất thường chỉ gợi ý rà soát. Chúng không phải lỗi quality đã xác nhận và không tự sửa hoặc loại báo cáo.",
    }


def build_report_sensitivity(
    conn: Connection,
    report_key: int,
    flagged_keys: list[int],
    rarest_pattern: str | None,
) -> dict:
    """Compare the metrics one report takes part in: all reports, without it, without every flagged report.

    Metrics are the report counts of each of its symptoms and of its rarest symptom pair, over the
    whole analytics mart (not the scoring sample). Nothing is removed from the warehouse.
    """
    total = int(conn.execute(text("select count(*) from analytics.mart_report")).scalar_one())
    flagged_in_mart = int(
        conn.execute(
            text(
                "select count(*) from analytics.mart_report where report_key = any(cast(:keys as bigint[]))"
            ),
            {"keys": flagged_keys},
        ).scalar_one()
    )
    in_report = conn.execute(
        text("select exists(select 1 from analytics.mart_report where report_key = :k)"),
        {"k": report_key},
    ).scalar_one()
    if not in_report:
        raise LookupError("Không tìm thấy báo cáo trong dữ liệu analytics hiện tại.")

    symptom_rows = (
        conn.execute(
            text(
                """
            with own as (
                select distinct symptom from analytics.mart_report_symptom where report_key = :k
            )
            select s.symptom,
                   count(distinct s.report_key) as all_reports,
                   count(distinct s.report_key)
                       filter (where s.report_key = any(cast(:keys as bigint[]))) as flagged_reports
            from analytics.mart_report_symptom s
            join own using (symptom)
            group by s.symptom
            """
            ),
            {"k": report_key, "keys": flagged_keys},
        )
        .mappings()
        .all()
    )
    is_flagged = report_key in set(flagged_keys)

    def measure(label: str, all_reports: int, flagged_reports: int) -> dict:
        return {
            "label": label,
            "all": all_reports,
            # The report itself contains every measured symptom/pair, so dropping it removes one.
            "without_report": all_reports - 1,
            "without_flagged": all_reports - flagged_reports,
        }

    symptoms = [
        measure(r["symptom"], int(r["all_reports"]), int(r["flagged_reports"]))
        for r in symptom_rows
    ]

    pair = None
    parts = (rarest_pattern or "").split(" + ")
    if len(parts) == 2:
        row = (
            conn.execute(
                text(
                    """
                with both_symptoms as (
                    select report_key from analytics.mart_report_symptom where symptom = :a
                    intersect
                    select report_key from analytics.mart_report_symptom where symptom = :b
                )
                select count(*) as all_reports,
                       count(*) filter (where report_key = any(cast(:keys as bigint[]))) as flagged_reports
                from both_symptoms
                """
                ),
                {"a": parts[0], "b": parts[1], "keys": flagged_keys},
            )
            .mappings()
            .one()
        )
        if int(row["all_reports"]):
            pair = measure(
                f"{parts[0]} + {parts[1]}", int(row["all_reports"]), int(row["flagged_reports"])
            )

    return {
        "report_key": str(report_key),
        "is_flagged": is_flagged,
        "total": {
            "all": total,
            "without_report": total - 1,
            "without_flagged": total - flagged_in_mart,
        },
        "flagged_reports": flagged_in_mart,
        "symptoms": symptoms,
        "pair": pair,
    }
