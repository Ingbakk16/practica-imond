-- Sesiones por contexto. Solo aplica la fecha: canal/provincia/producto no filtran sesiones.
with population as (
    select c.context_id,
           cast(date_trunc(date(s.started_at), month) as date) as month_start,
           s.customer_key, s.duration_seconds
    from {{ ref('kpi_contexts') }} c
    join {{ ref('fact_web_session') }} s
      on date(s.started_at) between c.start_date and c.end_date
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
select * from grouped where level <> 'total'
union all
select c.context_id, 'total' as level, cast(null as date) as month_start,
       coalesce(g.sesiones, 0) as sesiones,
       coalesce(g.sesiones_anonimas, 0) as sesiones_anonimas,
       coalesce(g.usuarios_identificados_activos, 0) as usuarios_identificados_activos,
       coalesce(g.usuarios_activos, 0) as usuarios_activos,
       coalesce(g.sesiones_con_duracion, 0) as sesiones_con_duracion,
       g.duracion_media_segundos
from {{ ref('kpi_contexts') }} c
left join grouped g on g.context_id = c.context_id and g.level = 'total'
