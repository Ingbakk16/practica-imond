with population as (
    select cast(date_trunc(date(o.order_date), month) as date) as month_start,
           pr.product_id, pr.name as producto, i.venta_neta, i.quantity
    from `{project}.ecobottle_analytics.fact_sales_order_item` i
    join `{project}.ecobottle_analytics.fact_sales_order` o using (order_id)
    join `{project}.ecobottle_analytics.dim_channel` ch on ch.channel_key = o.channel_key
    join `{project}.ecobottle_analytics.dim_province` p on p.province_key = o.province_key
    join `{project}.ecobottle_analytics.dim_product` pr on pr.product_key = i.product_key
    where i.es_venta and o.es_venta
      and date(o.order_date) between @start_date and @end_date
      and (array_length(@channels) = 0 or ch.code in unnest(@channels))
      and (array_length(@provinces) = 0 or p.code in unnest(@provinces))
      and (array_length(@products) = 0 or pr.product_id in unnest(@products))
)
select case when grouping(month_start) = 0 and grouping(product_id) = 0 then 'month_product'
            when grouping(month_start) = 0 then 'month'
            when grouping(product_id) = 0 then 'product' else 'total' end as level,
       month_start, product_id, producto,
       cast(coalesce(sum(venta_neta), 0) as numeric) as ventas_producto_ars,
       cast(coalesce(sum(quantity), 0) as int64) as unidades_vendidas
from population
group by grouping sets ((), (month_start), (product_id, producto),
                        (month_start, product_id, producto))
order by level, month_start, product_id
