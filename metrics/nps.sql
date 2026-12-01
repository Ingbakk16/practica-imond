-- cobertura: en dw/ todos los días del histórico están cubiertos; el mes es parcial
-- solo si el contexto no lo incluye entero (en BigQuery también 'sin datos').
with population as (
    select date_trunc('month', n.responded_at)::date as month_start, n.score
    from fact_nps_response n
    join dim_channel ch using (channel_key)
    where cast(n.responded_at as date) between $start_date and $end_date
      and (len($channels) = 0 or list_contains($channels, ch.code))
)
select case when grouping(month_start) = 1 then 'total' else 'month' end as level,
       month_start,
       count(*) as respuestas,
       count(*) filter (where score >= 9) as promotores,
       count(*) filter (where score between 7 and 8) as pasivos,
       count(*) filter (where score <= 6) as detractores,
       100.0 * (count(*) filter (where score >= 9)
           - count(*) filter (where score <= 6)) / nullif(count(*), 0) as nps,
       case when grouping(month_start) = 0 then
           case when month_start >= $start_date and last_day(month_start) <= $end_date
                then 'completa' else 'parcial' end end as cobertura
from population
group by grouping sets ((), (month_start))
order by level, month_start
