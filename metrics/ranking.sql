with sales as (
    select date_trunc('month', o.order_date)::date as month_start,
           pr.product_id, pr.name as producto,
           sum(i.venta_neta)::decimal(18, 2) as ventas_producto_ars
    from fact_sales_order_item i
    join fact_sales_order o using (order_id)
    join dim_channel ch on ch.channel_key = o.channel_key
    join dim_province p on p.province_key = o.province_key
    join dim_product pr on pr.product_key = i.product_key
    where i.es_venta and o.es_venta
      and cast(o.order_date as date) between $start_date and $end_date
      and (len($channels) = 0 or list_contains($channels, ch.code))
      and (len($provinces) = 0 or list_contains($provinces, p.code))
    group by month_start, pr.product_id, pr.name
    having sum(i.quantity) > 0
), ranked as (
    select *, row_number() over (
        partition by month_start order by ventas_producto_ars desc, product_id
    ) as posicion
    from sales
)
select *, len($products) > 0 and list_contains($products, product_id) as destacado
from ranked
where posicion <= $top_n
order by month_start, posicion
