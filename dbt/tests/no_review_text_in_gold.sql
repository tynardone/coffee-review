-- The review text is coffeereview.com's writing and must never reach gold
-- (and so the public dashboard). Any such column fails this test.
-- depends_on: {{ ref('reviews') }}
-- depends_on: {{ ref('green_reviews') }}
-- depends_on: {{ ref('review_keywords') }}
select table_name, column_name
from information_schema.columns
where column_name in ('blind_assessment', 'notes', 'bottom_line')
