-- Catálogo de contextos del dashboard (seed generado desde metrics/contextos.json).
-- Listas separadas por '|'; vacío o NULL significa todos.
select
    context_id, orden, label, periodo, canal, provincia, start_date, end_date, top_n,
    array(select value from unnest(split(coalesce(channels, ''), '|')) as value
          where value <> '') as channel_codes,
    array(select value from unnest(split(coalesce(provinces, ''), '|')) as value
          where value <> '') as province_codes,
    array(select cast(value as int64) from unnest(split(coalesce(cast(products as string), ''), '|')) as value
          where value <> '') as product_ids
from {{ ref('kpi_context_catalog') }}
