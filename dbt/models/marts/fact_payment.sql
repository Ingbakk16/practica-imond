select
    p.payment_id, p.order_id, o.date_key as order_date_key, d.date_key as paid_date_key,
    o.channel_key, o.customer_key, o.store_key, o.province_key,
    p.method, p.status, p.amount, p.paid_at, p.transaction_ref,
    datetime_diff(p.paid_at, o.order_date, second) as payment_delay_seconds
from {{ ref('stg_payment') }} as p
join {{ ref('fact_sales_order') }} as o on o.order_id = p.order_id
left join {{ ref('dim_date') }} as d on d.date_value = date(p.paid_at)
