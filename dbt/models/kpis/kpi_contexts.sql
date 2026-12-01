-- Catálogo del dashboard (seed generado desde metrics/contextos.json).
-- Listas separadas por '|'; vacío o NULL significa todos. end_date es el fin efectivo:
-- el declarado recortado a la última fecha publicable (datos_hasta); end_declarado NULL
-- significa «hasta la última fecha validada». Si el período aún no tiene datos,
-- end_date queda antes de start_date y el contexto está vacío.
with coverage as (
    select max(date_value) as datos_hasta from {{ ref('kpi_covered_days') }}
)
select
    c.context_id, c.orden, c.label, c.periodo, c.canal, c.provincia, c.start_date,
    greatest(least(coalesce(c.end_date, v.datos_hasta), v.datos_hasta),
             date_sub(c.start_date, interval 1 day)) as end_date,
    c.end_date as end_declarado, v.datos_hasta, c.top_n, c.visible,
    array(select value from unnest(split(coalesce(c.channels, ''), '|')) as value
          where value <> '') as channel_codes,
    array(select value from unnest(split(coalesce(c.provinces, ''), '|')) as value
          where value <> '') as province_codes,
    array(select cast(value as int64) from unnest(split(coalesce(cast(c.products as string), ''), '|')) as value
          where value <> '') as product_ids
from {{ ref('kpi_context_catalog') }} as c
cross join coverage as v
