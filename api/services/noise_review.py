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
    total_reports = int(conn.execute(text("select count(*) from analytics.mart_report")).scalar_one())
    prevalence_rows = conn.execute(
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
    ).mappings().all()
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
        lambda row: "k-NN + mẫu hiếm"
        if row["knn_review_top_1pct"] and row["pattern_review_top_1pct"]
        else "k-NN"
        if row["knn_review_top_1pct"]
        else "Mẫu hiếm",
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
            "overlap_candidates": int((scored["knn_review_top_1pct"] & scored["pattern_review_top_1pct"]).sum()),
            "unique_candidates": int((scored["knn_review_top_1pct"] | scored["pattern_review_top_1pct"]).sum()),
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
