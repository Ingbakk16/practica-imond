-- cobertura: en dw/ todos los días del histórico están cubiertos; el mes es parcial
-- solo si el contexto no lo incluye entero (en BigQuery también 'sin datos').
with population as (
    select date_trunc('month', started_at)::date as month_start,
           customer_key, duration_seconds
    from fact_web_session
    where cast(started_at as date) between $start_date and $end_date
)
select case when grouping(month_start) = 1 then 'total' else 'month' end as level,
       month_start,
       count(*) as sesiones,
       count(*) filter (where customer_key = -1) as sesiones_anonimas,
       count(distinct nullif(customer_key, -1)) as usuarios_identificados_activos,
       -- Consigna: distintos identificados + sesiones anónimas (no son personas únicas).
       count(distinct nullif(customer_key, -1)) + count(*) filter (where customer_key = -1) as usuarios_activos,
       count(duration_seconds) as sesiones_con_duracion,
       avg(duration_seconds) as duracion_media_segundos,
       case when grouping(month_start) = 0 then
           case when month_start >= $start_date and last_day(month_start) <= $end_date
                then 'completa' else 'parcial' end end as cobertura
from population
group by grouping sets ((), (month_start))
order by level, month_start
