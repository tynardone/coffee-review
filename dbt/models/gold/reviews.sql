-- One row per roasted review: the table the dashboard reads.
select * from {{ ref('stg_roasted_reviews') }}
