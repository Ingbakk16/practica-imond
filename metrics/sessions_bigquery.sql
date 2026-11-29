with population as (
    select cast(date_trunc(date(started_at), month) as date) as month_start,
           customer_key, duration_seconds
    from `{project}.ecobottle_analytics.fact_web_session`
    where date(started_at) between @start_date and @end_date
)
select case when grouping(month_start) = 1 then 'total' else 'month' end as level,
       month_start,
       count(*) as sesiones,
       count(case when customer_key = -1 then 1 end) as sesiones_anonimas,
       count(distinct nullif(customer_key, -1)) as usuarios_identificados_activos,
       -- Consigna: distintos identificados + sesiones anónimas (no son personas únicas).
       count(distinct nullif(customer_key, -1)) + count(case when customer_key = -1 then 1 end) as usuarios_activos,
       count(duration_seconds) as sesiones_con_duracion,
       avg(duration_seconds) as duracion_media_segundos
from population
group by grouping sets ((), (month_start))
order by level, month_start
