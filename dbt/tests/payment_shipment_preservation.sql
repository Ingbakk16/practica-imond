{% for entity, id_column, attributes, dates, duration in [
    ('payment', 'payment_id', ['order_id', 'method', 'status', 'amount', 'paid_at', 'transaction_ref'],
     [('paid_at', 'paid_date_key')], 'datetime_diff(r.paid_at, o.order_date, second)'),
    ('shipment', 'shipment_id', ['order_id', 'carrier', 'tracking_number', 'status', 'shipped_at', 'delivered_at'],
     [('shipped_at', 'shipped_date_key'), ('delivered_at', 'delivered_date_key')],
     'datetime_diff(r.delivered_at, r.shipped_at, second)')
] %}
select '{{ entity }}' as issue, coalesce(r.{{ id_column }}, f.{{ id_column }}) as source_id
from {{ ref('stg_' ~ entity) }} as r
full outer join {{ ref('fact_' ~ entity) }} as f using ({{ id_column }})
left join {{ ref('fact_sales_order') }} as o on o.order_id = r.order_id
{% for timestamp, key in dates %}
left join {{ ref('dim_date') }} as d{{ loop.index }} on d{{ loop.index }}.date_value = date(r.{{ timestamp }})
{% endfor %}
where r.{{ id_column }} is null or f.{{ id_column }} is null or o.order_id is null
{% for attribute in attributes %}
   or f.{{ attribute }} is distinct from r.{{ attribute }}
{% endfor %}
   or f.order_date_key is distinct from o.date_key
{% for dimension in ['channel_key', 'customer_key', 'store_key', 'province_key'] %}
   or f.{{ dimension }} is distinct from o.{{ dimension }}
{% endfor %}
{% for timestamp, key in dates %}
   or f.{{ key }} is distinct from d{{ loop.index }}.date_key
   or (r.{{ timestamp }} is not null and d{{ loop.index }}.date_key is null)
{% endfor %}
   or f.{{ 'payment_delay_seconds' if entity == 'payment' else 'delivery_seconds' }}
      is distinct from {{ duration }}
{% if not loop.last %}union all{% endif %}
{% endfor %}
