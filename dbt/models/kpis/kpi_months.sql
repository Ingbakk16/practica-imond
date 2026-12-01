-- Meses de cada contexto con su cobertura: completa (todos los días del mes publicables
-- y dentro del contexto), parcial o «sin datos». Los meses sin datos se informan con
-- KPI NULL, nunca con cero. cobertura_nps usa solo días con encuestas (histórico).
with months as (
    select c.context_id, c.start_date, c.end_date, month_start
    from {{ ref('kpi_contexts') }} as c,
         unnest(generate_date_array(date_trunc(c.start_date, month),
                                    date_trunc(c.end_date, month), interval 1 month)) as month_start
    where c.end_date >= c.start_date
), counted as (
    select m.context_id, m.month_start,
           extract(day from last_day(m.month_start)) as dias_mes,
           count(d.date_value) as dias_cubiertos,
           count(case when d.incluye_nps then d.date_value end) as dias_cubiertos_nps
    from months as m
    left join {{ ref('kpi_covered_days') }} as d
      on d.date_value between greatest(m.month_start, m.start_date)
                          and least(last_day(m.month_start), m.end_date)
    group by m.context_id, m.month_start
)
select context_id, month_start, dias_mes, dias_cubiertos, dias_cubiertos_nps,
       case when dias_cubiertos = 0 then 'sin datos'
            when dias_cubiertos = dias_mes then 'completa' else 'parcial' end as cobertura,
       case when dias_cubiertos_nps = 0 then 'sin datos'
            when dias_cubiertos_nps = dias_mes then 'completa' else 'parcial' end as cobertura_nps
from counted
