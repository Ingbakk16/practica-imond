-- Ranking mensual top N por contexto. Producto solo destaca; no elimina competidores.
-- Solo cuentan los días publicables; los meses sin datos no tienen ranking.
with sales as (
    select c.context_id,
           cast(date_trunc(date(o.order_date), month) as date) as month_start,
           pr.product_id, pr.name as producto,
           cast(sum(i.venta_neta) as numeric) as ventas_producto_ars
    from {{ ref('kpi_contexts') }} c
    join {{ ref('fact_sales_order') }} o
      on date(o.order_date) between c.start_date and c.end_date
    join {{ ref('kpi_covered_days') }} d on d.date_value = date(o.order_date)
    join {{ ref('fact_sales_order_item') }} i on i.order_id = o.order_id
    join {{ ref('dim_channel') }} ch on ch.channel_key = o.channel_key
    join {{ ref('dim_province') }} p on p.province_key = o.province_key
    join {{ ref('dim_product') }} pr on pr.product_key = i.product_key
    where i.es_venta and o.es_venta
      and (array_length(c.channel_codes) = 0 or ch.code in unnest(c.channel_codes))
      and (array_length(c.province_codes) = 0 or p.code in unnest(c.province_codes))
    group by c.context_id, month_start, pr.product_id, pr.name
    having sum(i.quantity) > 0
), ranked as (
    select *, row_number() over (
        partition by context_id, month_start order by ventas_producto_ars desc, product_id
    ) as posicion
    from sales
)
select r.context_id, r.month_start, r.product_id, r.producto, r.ventas_producto_ars,
       r.posicion,
       array_length(c.product_ids) > 0 and r.product_id in unnest(c.product_ids) as destacado
from ranked r
join {{ ref('kpi_contexts') }} c on c.context_id = r.context_id
where r.posicion <= c.top_n
