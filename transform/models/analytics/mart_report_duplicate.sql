{{ config(
    materialized='table',
    indexes=[
        {'columns': ['report_key'], 'unique': True},
        {'columns': ['kept_report_key']},
        {'columns': ['recvdate']},
    ],
    post_hook='analyze {{ this }}',
) }}
-- mart_report_duplicate. Grain: một dòng cho mỗi báo cáo hợp lệ bị loại vì trùng lặp (core.report_duplicate_map).
-- core.fct_report = core.fct_report_raw trừ các báo cáo này, nên: số báo cáo hợp lệ = mart_report + mart_report_duplicate.
-- Theo rule_version = 1, báo cáo trùng có cùng nhóm tuổi, giới, ngày tiêm, hãng vắc xin và tập triệu chứng với
-- báo cáo được giữ (kept_report_key). Dùng để giải thích vì sao số báo cáo trong một kỳ khác số báo cáo hợp lệ nhận được.

select
    r.report_key,
    m.kept_vaers_id::bigint as kept_report_key,
    r.recvdate,
    r.batch_id,
    m.rule_version
from {{ ref('report_duplicate_map') }} as m
join {{ ref('fct_report_raw') }} as r on r.vaers_id = m.vaers_id
