select 'customer_attributes' as issue, customer_key as record_id
from {{ ref('dim_customer') }}
where not (
    (customer_key = -1 and customer_id is null and email is null
     and last_name is null and status is null and created_at is null)
    or
    (customer_key > 0 and customer_id is not null and email is not null
     and last_name is not null and status is not null and created_at is not null)
)
   or (email is not null and length(trim(email)) = 0)
union all
select 'store_attributes', store_key
from {{ ref('dim_store') }}
where not (
    (store_key = -1 and store_id is null and address_id is null
     and city is null and province_code is null)
    or
    (store_key > 0 and store_id is not null and address_id is not null
     and city is not null and province_code is not null)
)
union all
select 'positive_quantity', order_item_id
from {{ ref('fact_sales_order_item') }}
where quantity <= 0
union all
select 'session_duration', session_id
from {{ ref('fact_web_session') }}
where duration_seconds < 0
