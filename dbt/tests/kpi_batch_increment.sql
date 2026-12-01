-- El acumulado avanza exactamente con los lotes validados: «Histórico» − «Corte original»
-- y «2026» deben igualar los pedidos y ventas de esos lotes (sin duplicar ni omitir).
with totals as (
    select c.periodo, s.pedidos, s.ventas_ars
    from {{ ref('kpi_contexts') }} c
    join {{ ref('kpi_sales') }} s on s.context_id = c.context_id and s.level = 'total'
    where c.canal = 'Todos' and c.provincia = 'Todas'
      and c.periodo in ('Histórico', '2026', 'Corte original')
), batches as (
    select count(*) as pedidos, coalesce(sum(o.venta_neta), 0) as ventas_ars,
           countif(extract(year from d.date_value) = 2026) as pedidos_2026,
           coalesce(sum(case when extract(year from d.date_value) = 2026 then o.venta_neta end), 0)
               as ventas_2026
    from {{ ref('fact_sales_order') }} o
    join {{ ref('kpi_covered_days') }} d on d.date_value = date(o.order_date)
    where o.es_venta and d.origen = 'lote'
)
select 'historico' as control
from totals h, totals o, batches b
where h.periodo = 'Histórico' and o.periodo = 'Corte original'
  and (h.pedidos <> o.pedidos + b.pedidos or h.ventas_ars <> o.ventas_ars + b.ventas_ars)
union all
select '2026'
from totals y, batches b
where y.periodo = '2026' and (y.pedidos <> b.pedidos_2026 or y.ventas_ars <> b.ventas_2026)
