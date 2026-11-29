-- Ventas de líneas por contexto (sin IVA ni envío). Producto filtra solo esta familia.
with population as (
    select c.context_id,
           cast(date_trunc(date(o.order_date), month) as date) as month_start,
           pr.product_id, pr.name as producto, i.venta_neta, i.quantity
    from {{ ref('kpi_contexts') }} c
    join {{ ref('fact_sales_order') }} o
      on date(o.order_date) between c.start_date and c.end_date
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
select * from grouped where level <> 'total'
union all
select c.context_id, 'total' as level, cast(null as date) as month_start,
       cast(null as int64) as product_id, cast(null as string) as producto,
       coalesce(g.ventas_producto_ars, cast(0 as numeric)) as ventas_producto_ars,
       coalesce(g.unidades_vendidas, 0) as unidades_vendidas
from {{ ref('kpi_contexts') }} c
left join grouped g on g.context_id = c.context_id and g.level = 'total'
