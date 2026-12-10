-- One row per roaster, summarised from reviews: a convenience for the
-- dashboard, not a dimension reviews depend on.
select
    roaster,
    mode(roaster_country) as roaster_country,
    count(*)::integer as reviews,
    avg(rating)::double as mean_rating,
    median(rating)::double as median_rating,
    median(price_per_100g_real) filter (
        where price_conversion = 'converted'
    )::double as median_price_per_100g_real,
    min(review_month) as first_review_month,
    max(review_month) as last_review_month
from {{ ref('reviews') }}
group by roaster
