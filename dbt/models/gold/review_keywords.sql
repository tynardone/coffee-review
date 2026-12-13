select slug, field, keyword, kind
from {{ ref('stg_review_keywords') }}
