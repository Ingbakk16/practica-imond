-- Sesiones por contexto. Solo aplica la fecha: canal/provincia/producto no filtran sesiones.
-- Solo cuentan los días publicables (kpi_covered_days).
with population as (
    select c.context_id,
           cast(date_trunc(date(s.started_at), month) as date) as month_start,
           s.customer_key, s.duration_seconds
    from {{ ref('kpi_contexts') }} c
    join {{ ref('fact_web_session') }} s
      on date(s.started_at) between c.start_date and c.end_date
    join {{ ref('kpi_covered_days') }} d on d.date_value = date(s.started_at)
), grouped as (
    select context_id,
           case when grouping(month_start) = 1 then 'total' else 'month' end as level,
           month_start,
           count(*) as sesiones,
           count(case when customer_key = -1 then 1 end) as sesiones_anonimas,
           count(distinct nullif(customer_key, -1)) as usuarios_identificados_activos,
           -- Consigna: distintos identificados + sesiones anónimas (no son personas únicas).
           count(distinct nullif(customer_key, -1))
               + count(case when customer_key = -1 then 1 end) as usuarios_activos,
           count(duration_seconds) as sesiones_con_duracion,
           avg(duration_seconds) as duracion_media_segundos
    from population
    group by grouping sets ((context_id), (context_id, month_start))
)
select g.*, m.cobertura
from grouped g
left join {{ ref('kpi_months') }} m on m.context_id = g.context_id and m.month_start = g.month_start
where g.level <> 'total'
union all
-- Meses del contexto sin días publicables: KPI NULL, no cero.
select m.context_id, 'month' as level, m.month_start,
       cast(null as int64) as sesiones, cast(null as int64) as sesiones_anonimas,
       cast(null as int64) as usuarios_identificados_activos, cast(null as int64) as usuarios_activos,
       cast(null as int64) as sesiones_con_duracion, cast(null as float64) as duracion_media_segundos,
       m.cobertura
from {{ ref('kpi_months') }} m
where m.cobertura = 'sin datos'
union all
select c.context_id, 'total' as level, cast(null as date) as month_start,
       coalesce(g.sesiones, 0) as sesiones,
       coalesce(g.sesiones_anonimas, 0) as sesiones_anonimas,
       coalesce(g.usuarios_identificados_activos, 0) as usuarios_identificados_activos,
       coalesce(g.usuarios_activos, 0) as usuarios_activos,
       coalesce(g.sesiones_con_duracion, 0) as sesiones_con_duracion,
       g.duracion_media_segundos,
       cast(null as string) as cobertura
from {{ ref('kpi_contexts') }} c
left join grouped g on g.context_id = c.context_id and g.level = 'total'
