-- A price that wasn't converted has no real-dollar figures.
select slug
from {{ ref('reviews') }}
where price_conversion <> 'converted'
  and (price_usd_real is not null or price_per_100g_real is not null)
