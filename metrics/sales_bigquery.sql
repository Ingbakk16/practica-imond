with population as (
    select cast(date_trunc(date(o.order_date), month) as date) as month_start,
           p.code as province, o.customer_key, o.venta_neta
    from `{project}.ecobottle_analytics.fact_sales_order` o
    join `{project}.ecobottle_analytics.dim_channel` ch using (channel_key)
    join `{project}.ecobottle_analytics.dim_province` p using (province_key)
    where o.es_venta
      and date(o.order_date) between @start_date and @end_date
      and (array_length(@channels) = 0 or ch.code in unnest(@channels))
      and (array_length(@provinces) = 0 or p.code in unnest(@provinces))
)
select case when grouping(month_start) = 0 then 'month'
            when grouping(province) = 0 then 'province' else 'total' end as level,
       month_start, province,
       count(*) as pedidos,
       cast(coalesce(sum(venta_neta), 0) as numeric) as ventas_ars,
       safe_divide(cast(sum(venta_neta) as float64), count(*)) as ticket_promedio_ars,
       count(distinct nullif(customer_key, -1)) as clientes_compradores
from population
group by grouping sets ((), (month_start), (province))
order by level, month_start, province
