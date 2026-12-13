-- A keyword is listed once per review and text field.
select slug, field, keyword, count(*) as copies
from {{ ref('review_keywords') }}
group by slug, field, keyword
having count(*) > 1
