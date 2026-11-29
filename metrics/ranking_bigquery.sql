with sales as (
    select cast(date_trunc(date(o.order_date), month) as date) as month_start,
           pr.product_id, pr.name as producto,
           cast(sum(i.venta_neta) as numeric) as ventas_producto_ars
    from `{project}.ecobottle_analytics.fact_sales_order_item` i
    join `{project}.ecobottle_analytics.fact_sales_order` o using (order_id)
    join `{project}.ecobottle_analytics.dim_channel` ch on ch.channel_key = o.channel_key
    join `{project}.ecobottle_analytics.dim_province` p on p.province_key = o.province_key
    join `{project}.ecobottle_analytics.dim_product` pr on pr.product_key = i.product_key
    where i.es_venta and o.es_venta
      and date(o.order_date) between @start_date and @end_date
      and (array_length(@channels) = 0 or ch.code in unnest(@channels))
      and (array_length(@provinces) = 0 or p.code in unnest(@provinces))
    group by month_start, pr.product_id, pr.name
    having sum(i.quantity) > 0
), ranked as (
    select *, row_number() over (
        partition by month_start order by ventas_producto_ars desc, product_id
    ) as posicion
    from sales
)
select *, array_length(@products) > 0 and product_id in unnest(@products) as destacado
from ranked
where posicion <= @top_n
order by month_start, posicion
