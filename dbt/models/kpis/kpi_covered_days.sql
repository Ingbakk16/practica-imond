-- Días publicables: el rango del histórico original más cada lote diario cargado
-- (complete) y conciliado (daily_validations con la misma huella). Un lote cargado
-- pero no validado, o reprocesado con otra huella, no llega a los KPI.
-- Los lotes diarios no incluyen encuestas: solo el histórico cubre NPS.
select day as date_value, 'historico' as origen, cast(null as string) as batch_id,
       cast(null as string) as fingerprint, true as incluye_nps
from unnest(generate_date_array(date '2024-01-01', date '2025-09-30')) as day
union all
select distinct cast(b.batch_id as date) as date_value, 'lote' as origen, b.batch_id,
       b.fingerprint, false as incluye_nps
from {{ source('ops', 'daily_batches') }} as b
join {{ source('ops', 'daily_validations') }} as v
  on v.batch_id = b.batch_id and v.fingerprint = b.fingerprint
where b.status = 'complete' and cast(b.batch_id as date) > date '2025-09-30'
