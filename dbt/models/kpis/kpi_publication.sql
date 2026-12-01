-- Una fila: hasta qué fecha llegan los KPI y qué lotes validados incluyen.
-- publication_id/published_at/etiqueta se agregan al publicar en ecobottle_bi.
select max(date_value) as datos_hasta,
       max(case when incluye_nps then date_value end) as datos_nps_hasta,
       count(batch_id) as lotes_validados,
       min(case when origen = 'lote' then date_value end) as primer_lote,
       max(case when origen = 'lote' then date_value end) as ultimo_lote,
       to_hex(sha256(string_agg(case when origen = 'lote' then concat(batch_id, ':', fingerprint) end,
                                ',' order by batch_id))) as huella_lotes
from {{ ref('kpi_covered_days') }}
