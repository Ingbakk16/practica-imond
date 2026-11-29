with population as (
    select cast(date_trunc(date(n.responded_at), month) as date) as month_start, n.score
    from `{project}.ecobottle_analytics.fact_nps_response` n
    join `{project}.ecobottle_analytics.dim_channel` ch using (channel_key)
    where date(n.responded_at) between @start_date and @end_date
      and (array_length(@channels) = 0 or ch.code in unnest(@channels))
)
select case when grouping(month_start) = 1 then 'total' else 'month' end as level,
       month_start,
       count(*) as respuestas,
       count(case when score >= 9 then 1 end) as promotores,
       count(case when score between 7 and 8 then 1 end) as pasivos,
       count(case when score <= 6 then 1 end) as detractores,
       safe_divide(100.0 * cast(
           count(case when score >= 9 then 1 end) - count(case when score <= 6 then 1 end)
           as float64), count(*)) as nps
from population
group by grouping sets ((), (month_start))
order by level, month_start
