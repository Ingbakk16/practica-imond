-- Ventas de pedidos por contexto. Mismo contrato que metrics/sales.sql.
-- Solo cuentan los días publicables (kpi_covered_days).
with population as (
    select c.context_id,
           cast(date_trunc(date(o.order_date), month) as date) as month_start,
           p.code as province, o.customer_key, o.venta_neta
    from {{ ref('kpi_contexts') }} c
    join {{ ref('fact_sales_order') }} o
      on date(o.order_date) between c.start_date and c.end_date
    join {{ ref('kpi_covered_days') }} d on d.date_value = date(o.order_date)
    join {{ ref('dim_channel') }} ch on ch.channel_key = o.channel_key
    join {{ ref('dim_province') }} p on p.province_key = o.province_key
    where o.es_venta
      and (array_length(c.channel_codes) = 0 or ch.code in unnest(c.channel_codes))
      and (array_length(c.province_codes) = 0 or p.code in unnest(c.province_codes))
), grouped as (
    select context_id,
           case when grouping(month_start) = 0 then 'month'
                when grouping(province) = 0 then 'province' else 'total' end as level,
           month_start, province,
           count(*) as pedidos,
           cast(sum(venta_neta) as numeric) as ventas_ars,
           safe_divide(cast(sum(venta_neta) as float64), count(*)) as ticket_promedio_ars,
           count(distinct nullif(customer_key, -1)) as clientes_compradores
    from population
    group by grouping sets ((context_id), (context_id, month_start), (context_id, province))
)
select g.context_id, g.level, g.month_start, g.province, g.pedidos, g.ventas_ars,
       g.ticket_promedio_ars, g.clientes_compradores, m.cobertura
from grouped g
left join {{ ref('kpi_months') }} m
  on g.level = 'month' and m.context_id = g.context_id and m.month_start = g.month_start
where g.level <> 'total'
union all
-- Meses del contexto sin días publicables: KPI NULL, no cero.
select m.context_id, 'month' as level, m.month_start, cast(null as string) as province,
       cast(null as int64) as pedidos, cast(null as numeric) as ventas_ars,
       cast(null as float64) as ticket_promedio_ars, cast(null as int64) as clientes_compradores,
       m.cobertura
from {{ ref('kpi_months') }} m
where m.cobertura = 'sin datos'
union all
-- Un total por contexto aunque no haya pedidos: conteos cero y ticket NULL.
select c.context_id, 'total' as level, cast(null as date) as month_start,
       cast(null as string) as province,
       coalesce(g.pedidos, 0) as pedidos,
       coalesce(g.ventas_ars, cast(0 as numeric)) as ventas_ars,
       g.ticket_promedio_ars,
       coalesce(g.clientes_compradores, 0) as clientes_compradores,
       cast(null as string) as cobertura
from {{ ref('kpi_contexts') }} c
left join grouped g on g.context_id = c.context_id and g.level = 'total'
