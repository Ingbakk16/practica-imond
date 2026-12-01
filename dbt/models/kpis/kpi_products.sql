-- Ventas de líneas por contexto (sin IVA ni envío). Producto filtra solo esta familia.
-- Solo cuentan los días publicables (kpi_covered_days).
with population as (
    select c.context_id,
           cast(date_trunc(date(o.order_date), month) as date) as month_start,
           pr.product_id, pr.name as producto, i.venta_neta, i.quantity
    from {{ ref('kpi_contexts') }} c
    join {{ ref('fact_sales_order') }} o
      on date(o.order_date) between c.start_date and c.end_date
    join {{ ref('kpi_covered_days') }} d on d.date_value = date(o.order_date)
    join {{ ref('fact_sales_order_item') }} i on i.order_id = o.order_id
    join {{ ref('dim_channel') }} ch on ch.channel_key = o.channel_key
    join {{ ref('dim_province') }} p on p.province_key = o.province_key
    join {{ ref('dim_product') }} pr on pr.product_key = i.product_key
    where i.es_venta and o.es_venta
      and (array_length(c.channel_codes) = 0 or ch.code in unnest(c.channel_codes))
      and (array_length(c.province_codes) = 0 or p.code in unnest(c.province_codes))
      and (array_length(c.product_ids) = 0 or pr.product_id in unnest(c.product_ids))
), grouped as (
    select context_id,
           case when grouping(month_start) = 0 and grouping(product_id) = 0 then 'month_product'
                when grouping(month_start) = 0 then 'month'
                when grouping(product_id) = 0 then 'product' else 'total' end as level,
           month_start, product_id, producto,
           cast(sum(venta_neta) as numeric) as ventas_producto_ars,
           cast(sum(quantity) as int64) as unidades_vendidas
    from population
    group by grouping sets ((context_id), (context_id, month_start),
                            (context_id, product_id, producto),
                            (context_id, month_start, product_id, producto))
)
select g.*, m.cobertura
from grouped g
left join {{ ref('kpi_months') }} m
  on g.level in ('month', 'month_product') and m.context_id = g.context_id
 and m.month_start = g.month_start
where g.level <> 'total'
union all
-- Meses sin días publicables: KPI NULL, no cero; uno por mes y uno por producto del
-- alcance para que la serie del producto elegido también muestre el hueco.
select m.context_id, 'month' as level, m.month_start,
       cast(null as int64) as product_id, cast(null as string) as producto,
       cast(null as numeric) as ventas_producto_ars, cast(null as int64) as unidades_vendidas,
       m.cobertura
from {{ ref('kpi_months') }} m
where m.cobertura = 'sin datos'
union all
select m.context_id, 'month_product' as level, m.month_start, pr.product_id, pr.name as producto,
       cast(null as numeric) as ventas_producto_ars, cast(null as int64) as unidades_vendidas,
       m.cobertura
from {{ ref('kpi_months') }} m
join {{ ref('kpi_contexts') }} c on c.context_id = m.context_id
join {{ ref('dim_product') }} pr
  on array_length(c.product_ids) = 0 or pr.product_id in unnest(c.product_ids)
where m.cobertura = 'sin datos'
union all
select c.context_id, 'total' as level, cast(null as date) as month_start,
       cast(null as int64) as product_id, cast(null as string) as producto,
       coalesce(g.ventas_producto_ars, cast(0 as numeric)) as ventas_producto_ars,
       coalesce(g.unidades_vendidas, 0) as unidades_vendidas,
       cast(null as string) as cobertura
from {{ ref('kpi_contexts') }} c
left join grouped g on g.context_id = c.context_id and g.level = 'total'
