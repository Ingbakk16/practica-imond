-- NPS por contexto. Aplican fecha y canal; provincia/producto no filtran respuestas.
-- Solo días publicables con encuestas: los lotes diarios no traen NPS (cobertura_nps).
with population as (
    select c.context_id,
           cast(date_trunc(date(n.responded_at), month) as date) as month_start, n.score
    from {{ ref('kpi_contexts') }} c
    join {{ ref('fact_nps_response') }} n
      on date(n.responded_at) between c.start_date and c.end_date
    join {{ ref('kpi_covered_days') }} d on d.date_value = date(n.responded_at) and d.incluye_nps
    join {{ ref('dim_channel') }} ch on ch.channel_key = n.channel_key
    where array_length(c.channel_codes) = 0 or ch.code in unnest(c.channel_codes)
), grouped as (
    select context_id,
           case when grouping(month_start) = 1 then 'total' else 'month' end as level,
           month_start,
           count(*) as respuestas,
           count(case when score >= 9 then 1 end) as promotores,
           count(case when score between 7 and 8 then 1 end) as pasivos,
           count(case when score <= 6 then 1 end) as detractores,
           safe_divide(100.0 * cast(
               count(case when score >= 9 then 1 end) - count(case when score <= 6 then 1 end)
               as float64), count(*)) as nps
    from population
    group by grouping sets ((context_id), (context_id, month_start))
)
select g.*, m.cobertura_nps as cobertura
from grouped g
left join {{ ref('kpi_months') }} m on m.context_id = g.context_id and m.month_start = g.month_start
where g.level <> 'total'
union all
-- Meses sin encuestas publicables: KPI NULL, no cero.
select m.context_id, 'month' as level, m.month_start,
       cast(null as int64) as respuestas, cast(null as int64) as promotores,
       cast(null as int64) as pasivos, cast(null as int64) as detractores,
       cast(null as float64) as nps, m.cobertura_nps as cobertura
from {{ ref('kpi_months') }} m
where m.cobertura_nps = 'sin datos'
union all
select c.context_id, 'total' as level, cast(null as date) as month_start,
       coalesce(g.respuestas, 0) as respuestas,
       coalesce(g.promotores, 0) as promotores,
       coalesce(g.pasivos, 0) as pasivos,
       coalesce(g.detractores, 0) as detractores,
       g.nps,
       cast(null as string) as cobertura
from {{ ref('kpi_contexts') }} c
left join grouped g on g.context_id = c.context_id and g.level = 'total'
