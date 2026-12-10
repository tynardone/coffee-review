-- One row per green-coffee review.
select * from {{ ref('stg_green_reviews') }}
