-- The keyword layer as written by `coffee-review keywords`: one row per
-- review, text field and keyword. The text itself is never in it.
select
    slug,
    field::varchar as field,
    keyword,
    kind::varchar as kind
from {{ source('keywords', 'review_keywords') }}
