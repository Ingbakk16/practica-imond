-- Falla si un contexto no tiene exactamente un total por familia, si hay niveles
-- inesperados o si el ranking repite posiciones/excede top N.
with totals as (
    select 'sales' as family, context_id from {{ ref('kpi_sales') }} where level = 'total'
    union all select 'sessions', context_id from {{ ref('kpi_sessions') }} where level = 'total'
    union all select 'nps', context_id from {{ ref('kpi_nps') }} where level = 'total'
    union all select 'products', context_id from {{ ref('kpi_products') }} where level = 'total'
), families as (
    select family from unnest(['sales', 'sessions', 'nps', 'products']) as family
), expected as (
    select f.family, c.context_id from families f cross join {{ ref('kpi_contexts') }} c
)
select 'missing_or_duplicated_total' as failure, e.family, e.context_id
from expected e left join totals t using (family, context_id)
group by e.family, e.context_id
having count(t.context_id) <> 1
union all
select 'unexpected_level', 'sales', context_id from {{ ref('kpi_sales') }}
where level not in ('total', 'month', 'province')
union all
select 'unexpected_level', 'sessions', context_id from {{ ref('kpi_sessions') }}
where level not in ('total', 'month')
union all
select 'unexpected_level', 'nps', context_id from {{ ref('kpi_nps') }}
where level not in ('total', 'month')
union all
select 'unexpected_level', 'products', context_id from {{ ref('kpi_products') }}
where level not in ('total', 'month', 'product', 'month_product')
union all
select 'ranking_position', 'ranking', r.context_id
from {{ ref('kpi_ranking') }} r join {{ ref('kpi_contexts') }} c using (context_id)
group by r.context_id, r.month_start, c.top_n
having count(*) <> count(distinct r.posicion) or max(r.posicion) > c.top_n
union all
-- Ningún contexto con datos termina después de la última fecha publicable (un contexto
-- vacío queda con end_date = start_date - 1).
select 'end_after_coverage', 'contexts', context_id from {{ ref('kpi_contexts') }}
where end_date > datos_hasta and end_date >= start_date
union all
-- Meses sin cobertura: KPI NULL (nunca cero) y cobertura solo en filas mensuales.
select 'uncovered_month_has_values', 'sales', context_id from {{ ref('kpi_sales') }}
where cobertura = 'sin datos' and (pedidos is not null or ventas_ars is not null)
union all
select 'uncovered_month_has_values', 'sessions', context_id from {{ ref('kpi_sessions') }}
where cobertura = 'sin datos' and sesiones is not null
union all
select 'uncovered_month_has_values', 'nps', context_id from {{ ref('kpi_nps') }}
where cobertura = 'sin datos' and respuestas is not null
union all
select 'uncovered_month_has_values', 'products', context_id from {{ ref('kpi_products') }}
where cobertura = 'sin datos' and ventas_producto_ars is not null
union all
select 'coverage_outside_month_rows', 'sales', context_id from {{ ref('kpi_sales') }}
where (level = 'month') = (cobertura is null)
