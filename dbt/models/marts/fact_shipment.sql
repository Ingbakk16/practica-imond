select
    s.shipment_id, s.order_id, o.date_key as order_date_key,
    shipped.date_key as shipped_date_key, delivered.date_key as delivered_date_key,
    o.channel_key, o.customer_key, o.store_key, o.province_key,
    s.carrier, s.tracking_number, s.status, s.shipped_at, s.delivered_at,
    datetime_diff(s.delivered_at, s.shipped_at, second) as delivery_seconds
from {{ ref('stg_shipment') }} as s
join {{ ref('fact_sales_order') }} as o on o.order_id = s.order_id
left join {{ ref('dim_date') }} as shipped on shipped.date_value = date(s.shipped_at)
left join {{ ref('dim_date') }} as delivered on delivered.date_value = date(s.delivered_at)
