-- cobertura: en dw/ todos los días del histórico están cubiertos; el mes es parcial
-- solo si el contexto no lo incluye entero (en BigQuery también 'sin datos').
with population as (
    select date_trunc('month', o.order_date)::date as month_start,
           p.code as province, o.customer_key, o.venta_neta
    from fact_sales_order o
    join dim_channel ch using (channel_key)
    join dim_province p using (province_key)
    where o.es_venta
      and cast(o.order_date as date) between $start_date and $end_date
      and (len($channels) = 0 or list_contains($channels, ch.code))
      and (len($provinces) = 0 or list_contains($provinces, p.code))
)
select case when grouping(month_start) = 0 then 'month'
            when grouping(province) = 0 then 'province' else 'total' end as level,
       month_start, province,
       count(*) as pedidos,
       coalesce(sum(venta_neta), 0)::decimal(18, 2) as ventas_ars,
       sum(venta_neta) / nullif(count(*), 0) as ticket_promedio_ars,
       count(distinct nullif(customer_key, -1)) as clientes_compradores,
       case when grouping(month_start) = 0 then
           case when month_start >= $start_date and last_day(month_start) <= $end_date
                then 'completa' else 'parcial' end end as cobertura
from population
group by grouping sets ((), (month_start), (province))
order by level, month_start, province
