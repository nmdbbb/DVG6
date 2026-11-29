-- mart_report_symptom phải có đúng một dòng cho mỗi (report_key, symptom_key), và mỗi symptom_key chỉ có một tên.
-- Trả về dòng vi phạm; không có dòng nào là đạt.

select report_key::text as violation, count(*) as n
from {{ ref('mart_report_symptom') }}
group by report_key, symptom_key
having count(*) > 1

union all

select symptom_key::text, count(distinct symptom)
from {{ ref('mart_report_symptom') }}
group by symptom_key
having count(distinct symptom) > 1
