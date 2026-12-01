-- cobertura: en dw/ todos los días del histórico están cubiertos; el mes es parcial
-- solo si el contexto no lo incluye entero (en BigQuery también 'sin datos').
with population as (
    select date_trunc('month', o.order_date)::date as month_start,
           pr.product_id, pr.name as producto, i.venta_neta, i.quantity
    from fact_sales_order_item i
    join fact_sales_order o using (order_id)
    join dim_channel ch on ch.channel_key = o.channel_key
    join dim_province p on p.province_key = o.province_key
    join dim_product pr on pr.product_key = i.product_key
    where i.es_venta and o.es_venta
      and cast(o.order_date as date) between $start_date and $end_date
      and (len($channels) = 0 or list_contains($channels, ch.code))
      and (len($provinces) = 0 or list_contains($provinces, p.code))
      and (len($products) = 0 or list_contains($products, pr.product_id))
)
select case when grouping(month_start) = 0 and grouping(product_id) = 0 then 'month_product'
            when grouping(month_start) = 0 then 'month'
            when grouping(product_id) = 0 then 'product' else 'total' end as level,
       month_start, product_id, producto,
       coalesce(sum(venta_neta), 0)::decimal(18, 2) as ventas_producto_ars,
       coalesce(sum(quantity), 0)::bigint as unidades_vendidas,
       case when grouping(month_start) = 0 then
           case when month_start >= $start_date and last_day(month_start) <= $end_date
                then 'completa' else 'parcial' end end as cobertura
from population
group by grouping sets ((), (month_start), (product_id, producto),
                        (month_start, product_id, producto))
order by level, month_start, product_id
