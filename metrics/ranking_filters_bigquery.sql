select 'channel' as filter_name, value
from unnest(@channels) value
where not exists (
    select 1 from `{project}.ecobottle_analytics.dim_channel` ch where ch.code = value
)
union all
select 'province' as filter_name, value
from unnest(@provinces) value
where not exists (
    select 1 from `{project}.ecobottle_analytics.dim_province` p where p.code = value
)
union all
select 'product' as filter_name, cast(value as string) as value
from unnest(@products) value
where not exists (
    select 1 from `{project}.ecobottle_analytics.dim_product` pr where pr.product_id = value
)
order by filter_name, value
