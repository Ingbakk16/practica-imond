# Contrato de KPIs y filtros — versión 1

Los KPIs se calculan en código versionado, no en la herramienta de BI.
`calculate_metrics.py` ejecuta las consultas de `metrics/` sobre los CSV del DW
en DuckDB en memoria. No reconstruye el warehouse ni modifica `raw/` o `dw/`.

**Estado:** implementación local, consultas parametrizadas BigQuery y tablas
dbt `kpi_*` por contexto para todas las familias del dashboard, con paridad
offline y validación real en BigQuery de las tablas `kpi_*` (ver
[Validación](#validación)). Power BI importa esas tablas desde BigQuery.
Las reglas siguientes son decisiones de implementación, revisables con el
docente. La integración anterior con Looker Studio se retiró.
Las consultas parametrizadas de `cloud/metricas.py` y
`cloud/ranking_mensual.py` no se ejecutaron en BigQuery real; el dashboard
usa las tablas `kpi_*`.

## Ejecutar

Con las dependencias de `requirements.txt` instaladas:

```bash
python calculate_metrics.py --out metrics-output/historico
python calculate_metrics.py --start 2024-01-01 --end 2024-01-31 --channel ONLINE --province BA --province CBA --product 2 --top-n 5 --out metrics-output/enero-online
python -m unittest discover -s tests -v
```

La fuente predeterminada es `dw/`: snapshot histórico, no una consulta en vivo.
`--dw <carpeta>` permite usar otra exportación del mismo esquema. No inferimos
que una carpeta alternativa contenga solo histórico: su alcance debe documentarse
al utilizarla. Los resultados incluyen hashes de los siete archivos utilizados.
Los hechos de pagos/envíos y sus consultas operativas no forman parte de esta
primera capa de indicadores del dashboard.

Fechas inclusivas en formato ISO, con predeterminados 2024-01-01 y 2025-09-30.
Se usa la fecha de negocio local conservada en los timestamps del DW; no se
convierten nuevamente a UTC. Los rangos pueden ser parciales o no tener eventos.
Repetir `--channel`, `--province` o `--product` equivale a seleccionar su unión;
entre dimensiones se aplica intersección. Omitir una dimensión significa todos.
Canal/provincia usan sus códigos (`ONLINE`, `BA`, `CBA`, etc.); producto usa
`product_id`, no la clave sustituta. Valores desconocidos se rechazan.

Cada ejecución exporta **un contexto completo** a una carpeta nueva o vacía.
No sobrescribe resultados existentes ni permite salida solapada con las fuentes.
Para recalcular, usar otra carpeta. No concatenar filas de distintos contextos
para obtener una selección nueva: ejecutar el cálculo para esa selección.

## Definiciones

| Indicador | Regla | Fecha / población |
|---|---|---|
| Ventas ARS | Suma de `venta_neta` de pedidos | Pedido; solo `es_venta` (`PAID`/`FULFILLED`), incluye IVA y envío |
| Pedidos vendidos | Una fila por pedido válido | Misma población de ventas |
| Ticket promedio ARS | Ventas / pedidos | Mismos filtros; `NULL` sin pedidos |
| Clientes compradores | Distinto de `customer_key`, excluyendo `-1` | Clientes con pedido válido en el período |
| Usuarios identificados activos | Distinto de `customer_key`, excluyendo `-1` | Al menos una sesión iniciada en el período; no exige compra ni estado `A` |
| Usuarios activos (consigna) | Usuarios identificados activos + sesiones anónimas | Fórmula de la consigna: `COUNT(DISTINCT customer_id)` o `session_id` si es anónimo. Sobreestima personas: cada sesión anónima cuenta como un usuario |
| Sesiones | Conteo de sesiones | Inicio de sesión; incluye anónimas |
| Sesiones anónimas | Sesiones con clave de cliente `-1` | No equivale a personas únicas |
| Sesiones con duración | Conteo de duraciones no nulas | Incluye duración cero |
| Duración media (segundos) | Media de duraciones conocidas | Excluye cierres nulos; `NULL` sin duraciones |
| Ventas por producto ARS | Suma de `venta_neta` de líneas vendidas | Pedido; sin IVA ni envío |
| Unidades vendidas | Suma de cantidades de líneas vendidas | Misma población de producto |
| Respuestas NPS | Conteo de respuestas | Respuesta; incluye respuestas anónimas |
| Promotores / pasivos / detractores | Scores 9–10 / 7–8 / 0–6 | Misma población NPS |
| NPS | `100 × (promotores − detractores) / respuestas` | `NULL` sin respuestas; escala −100 a 100, no porcentaje |
| Posición mensual | `ROW_NUMBER` por año/mes, ventas de líneas DESC y `product_id` ASC | Después de fecha/canal/provincia; máximo `top_n` |

Sin población, importes y conteos son cero; ticket, NPS y duración son `NULL`.
Los CSV representan `NULL` como campo vacío. Los distintos se calculan sobre
todo el período; no se suman distintos mensuales o por provincia. Tampoco se
promedian tickets, NPS ni duraciones ya agregados.
Los importes se leen y suman como `DECIMAL(18,2)`. Los cocientes se exportan sin
redondeo de presentación; BI puede formatear ARS, decimales y escalas, sin
recalcular la métrica.

## Matriz de filtros

| Archivo / visuales | Fecha | Canal | Provincia | Producto |
|---|---|---|---|---|
| `sales.csv`: tarjetas, serie de ventas/ticket/compradores, ventas por provincia | Pedido | Pedido | Envío del pedido | No aplica |
| `sessions.csv`: tarjetas y series de actividad | Inicio de sesión | No aplica | No aplica | No aplica |
| `nps.csv`: tarjetas y series de satisfacción | Respuesta | Respuesta | No aplica | No aplica |
| `products.csv`: ventas y unidades de líneas | Pedido | Pedido | Envío del pedido | Filtra líneas |
| `ranking.csv`: top N mensual | Pedido | Pedido | Envío del pedido | Solo destaca |

No atribuir canal comercial, provincia o producto a las sesiones. Fuente/dispositivo
no son equivalentes al canal comercial; sus filtros quedan fuera de esta versión.
No inferir provincia/producto del NPS mediante compras o atributos del cliente.

Seleccionar producto **no cambia ventas de pedidos, ticket ni compradores**:
las ventas de líneas se muestran con el rótulo «sin IVA ni envío». El KPI opcional
«pedidos que contienen el producto» no está implementado.

El ranking conserva todos los competidores, aunque se elija producto; `destacado`
indica si pertenece a la selección. No volver a filtrar el ranking por producto
ni recalcular posiciones en BI. `top_n` debe estar entre 1 y 100 (por defecto 5).
Empates se resuelven por ID: se devuelven como máximo N productos por mes.
No aparecen productos sin líneas vendidas; el histórico solo tiene dos productos.
El rango de fechas se aplica antes de agrupar: enero parcial no representa enero
completo y debe rotularse con las fechas del contexto.

## Archivos y consumo sin cálculos en BI

- `context.json`: versión del contrato, parámetros, `context_id`, `snapshot_id`,
  hashes SHA-256 de fuentes y alcance de filtros por familia.
- `sales.csv`: niveles `total`, `month` y `province`.
- `sessions.csv`, `nps.csv`: niveles `total` y `month`.
- `products.csv`: niveles `total`, `month`, `product` y `month_product`.
- `ranking.csv`: una fila por mes/posición, con ventas y destacado.

`context_id` identifica parámetros normalizados y versión de contrato;
`snapshot_id` identifica el contenido de las fuentes utilizadas. Una ejecución
nueva con iguales parámetros y fuentes reproduce ambos IDs. Los IDs no son
credenciales ni sustituyen el catálogo de contextos que deberá diseñarse en BI.

**Seleccionar exactamente un contexto, snapshot y nivel por visual.**
Las tarjetas consumen la fila `total`; las series consumen `month`; el desglose
provincial consume `province`; el ranking consume sus filas ya ordenadas.
Las filas de distintos niveles contienen poblaciones superpuestas: **no sumarlas**.
Desactivar totales automáticos y mostrar valores sin recombinar. No crear
fórmulas de negocio en DAX ni Power Query.
**Excepción autorizada por el usuario (30/11/2026):** los visuales nativos pueden
usar medidas DAX de lectura: `HASONEVALUE` del contexto y `COUNTROWS = 1` de la
familia permiten devolver su `SELECTEDVALUE`; en cualquier otro caso, `BLANK`.
El conteo es solo una validación, no un KPI. No usar sumas, promedios, cocientes,
ranking, distintos de negocio ni sustitución de nulos en estas medidas.
Incluso dos filas con valores idénticos deben rechazarse.
Ordenar por `month_start`/`posicion`, no por el texto del mes.

Hay siempre una fila `total` por familia, aunque esté vacía. Las series y desgloses
solo contienen grupos con eventos válidos; no se rellenan meses sin actividad.
Un mes ausente no autoriza a convertir un NPS/ticket desconocido en cero.

El CLI permite recalcular cualquier combinación soportada, pero **todavía no
hay conexión automática entre selectores de Power BI y este cálculo**. Con CSV
estáticos solo podrán ofrecerse contextos previamente generados (ver catálogo
abajo). Filtros libres en vivo requieren validar una solución de consultas
parametrizadas en origen. Power BI ofrece solo los contextos del catálogo;
no conectar hechos para recalcular KPIs en el informe.

## Catálogo de contextos y tablas `kpi_*` en BigQuery

**Destino decidido:** Power BI importa desde BigQuery las tablas `kpi_*`, ya
calculadas por dbt. Power BI no calcula KPIs: solo selecciona un contexto,
visualiza y formatea.

`metrics/contextos.json` es la **única fuente editable** del catálogo:
5 períodos × canal (todos, `ONLINE`, `OFFLINE`) × provincia (todas, `BA`, `CBA`,
`SF`, `MZA`) = **75 contextos**, 60 visibles en Power BI. Enero 2024 y cualquier
mes se leen del nivel `month` del período que los contiene.

| Período | Rango declarado | Fin efectivo | Uso |
|---|---|---|---|
| Histórico | 2024-01-01 → `latest` | Última fecha validada | Acumulado: histórico original + lotes diarios |
| 2024 | 2024-01-01 → 2024-12-31 | Igual al declarado | Fijo: los lotes empiezan en oct 2025 |
| 2025 | 2025-01-01 → 2025-12-31 | Recortado a la última fecha validada | Ene–sep originales + lotes de 2025 |
| 2026 | 2026-01-01 → 2026-12-31 | Recortado a la última fecha validada | Solo lotes diarios de 2026 |
| Corte original (oculto) | 2024-01-01 → 2025-09-30 | Igual al declarado | Referencia del histórico original; ids del Histórico anterior |

La identidad (`context_id`) sale de la definición declarada, así que no cambia al
llegar lotes. Si un período todavía no tiene datos, su fin efectivo queda antes del
inicio y el contexto está vacío (conteos cero, cocientes `NULL`).
Producto no genera contextos: las ventas de líneas por producto están en el
nivel `product`/`month_product` y el ranking conserva a todos los competidores.

Cada entrada admite `label`, `periodo`, `start`, `end` (fecha o `latest`),
`channels`, `provinces`, `products`, `top_n` y `visible`. Se rechazan claves desconocidas, labels repetidos, entradas
con los mismos parámetros normalizados y filtros inexistentes.

```bash
python export_catalog.py --seed                       # regenera dbt/seeds/kpi_context_catalog.csv
python export_catalog.py --out metrics-output/catalogo # mismos resultados en CSV locales
```

Al editar el JSON, regenerar el seed: `tests/test_catalog.py` falla si no coinciden.

### Tablas dbt (`dbt/models/kpis/`, dataset `ecobottle_analytics`)

| Tabla | Grano | Niveles |
|---|---|---|
| `kpi_covered_days` | Un día publicable | Histórico 2024-01-01..2025-09-30 + lotes `complete` validados con la misma huella; `incluye_nps` solo en el histórico |
| `kpi_contexts` | Un contexto | `periodo`, `canal`, `provincia`, fin efectivo/declarado, `datos_hasta`, `visible`, `top_n` |
| `kpi_months` | Contexto × mes | `cobertura`: `completa`, `parcial` o `sin datos` |
| `kpi_sales` | Contexto × nivel | `total`, `month`, `province` |
| `kpi_sessions` | Contexto × nivel | `total`, `month` |
| `kpi_nps` | Contexto × nivel | `total`, `month` |
| `kpi_products` | Contexto × nivel | `total`, `month`, `product`, `month_product` |
| `kpi_ranking` | Contexto × mes × posición | Top N ya calculado, con `destacado` |
| `kpi_publication` | Una fila | `datos_hasta`, lotes incluidos y su huella |

Solo cuentan los días publicables. Las filas mensuales informan `cobertura`; los
meses del rango sin días publicables van con KPI `NULL`, nunca cero (en dw/ local
no existen: el cálculo local los agrega para meses fuera del histórico). Los lotes
diarios no traen encuestas, así que el NPS solo cubre el histórico.

Las columnas y reglas son las de la versión local. Cada contexto tiene un único
total por familia, incluso sin eventos (conteos cero y cocientes `NULL`).
`dbt build` crea seed, modelos y pruebas: relaciones con `kpi_contexts` y
`dbt/tests/kpi_contracts.sql` (un total por familia/contexto, niveles válidos y
posiciones únicas ≤ top N, fin efectivo ≤ `datos_hasta`, meses `sin datos` en
`NULL`) y `dbt/tests/kpi_batch_increment.sql` («Histórico» − «Corte original» y
«2026» = pedidos y ventas de los lotes validados). Power BI no lee estas tablas
directamente: el workflow las publica en `ecobottle_bi` (ver
[cloud/README.md](cloud/README.md#tablas-kpi_-para-power-bi)).

### Consumo en Power BI

- Tres segmentadores de **selección única** sobre `kpi_contexts`: `periodo`,
  `canal` y `provincia`. Los tres juntos identifican exactamente un contexto.
- Cada tabla `kpi_*` se relaciona con `kpi_contexts` por `context_id`
  (uno a varios, filtro desde contextos).
- Cada visual filtra el `level` que le corresponde: tarjetas `total`, series
  `month`, provincia `province`, ranking por `month_start`/`posicion`.
- Mostrar valores sin recombinar y desactivar totales. Solo DAX de lectura
  autorizado arriba, sin DAX ni Power Query de negocio.
- Seleccionar un canal o una provincia no borra sesiones: sus filas en ese
  contexto son las del mismo rango sin filtro, porque esos filtros no aplican.
- **Nunca agregar entre contextos ni niveles**: los distintos y cocientes no son
  aditivos (los compradores de 2024 más los de 2025 superan los del histórico).
  No se admiten varias provincias o canales a la vez: no son contextos del catálogo.

## KPIs parametrizados en BigQuery

Estas consultas ad hoc no aplican la capa de cobertura (`cobertura`, meses sin
datos ni días publicables): leen los hechos tal como están, incluidos lotes
cargados sin validar. El informe no las usa.

`metrics/sales_bigquery.sql`, `sessions_bigquery.sql`, `nps_bigquery.sql`,
`products_bigquery.sql` y `ranking_bigquery.sql` calculan las mismas familias y
niveles que la versión local, sobre los marts de `ecobottle_analytics`.
No se agregan tablas dbt estáticas por contexto: el cálculo se realiza al ejecutar
las consultas parametrizadas, después de aplicar los filtros correspondientes.
Los KPIs finales no se calculan en DAX ni Power Query.

Preparar todas las consultas, **sin conexión ni credenciales**:

```bash
GCP_PROJECT_ID=demo-project python cloud/metricas.py --start 2024-01-01 --end 2024-01-31 --channel ONLINE --province BA --province CBA --product 2
python -m unittest discover -s cloud/tests -p test_metric_queries.py -v
```

Requiere las dependencias de `cloud/requirements.txt`. El JSON preparado contiene
SQL y parámetros tipados por consulta; solo incluye los parámetros que realmente
aplican. Por ejemplo, sesiones recibe fechas, pero no canal/provincia/producto.

**Solo si se autoriza la consulta real**, configurar el proyecto correcto, ADC,
`BQ_LOCATION` y `BQ_MAX_BYTES_BILLED`, y agregar `--execute`. Se ejecutan seis
SELECT: validación de filtros una vez y las cinco familias de métricas. Se reutiliza
un cliente y los límites de `Config`; un filtro desconocido detiene el proceso
antes de calcular indicadores. El límite de bytes se aplica a cada consulta:
no es un presupuesto global para las seis.

El JSON ejecutado agrupa las filas bajo `metrics.sales`, `metrics.sessions`,
`metrics.nps`, `metrics.products` y `metrics.ranking`. Conserva `NULL` como `null`,
importes como texto decimal exacto, cocientes como números, fechas ISO, contexto y
origen. Las tarjetas y visuales deben seleccionar los niveles indicados en este
contrato, sin recombinarlos ni calcular métricas nuevas en BI.

Son consultas de solo lectura separadas, **no un snapshot atómico**. No utilizarlas
como evidencia de conciliación durante una reconstrucción/carga concurrente:
registrar un estado cloud estable y su alcance al validar realmente. No se
publican resultados ni se actualiza automáticamente el dashboard.

`cloud/tests/test_metric_queries.py` compara columnas, conteos, importes exactos,
fechas, nulos y niveles de todas las familias con el cálculo local. Para los
cocientes y promedios de punto flotante usa tolerancia absoluta de `1e-8`, sin
redondear importes. Incluye histórico, enero, multiselección, meses parciales,
anónimos, cierres nulos y ausencia de población.

## Ranking mensual en BigQuery

`metrics/ranking_bigquery.sql` reproduce el contrato local directamente sobre los
hechos/dimensiones de `ecobottle_analytics`.
Los parámetros DATE, ARRAY de STRING/INT64 e INT64 se enlazan por nombre: no se
interpolan valores de filtros en SQL. El único identificador sustituido es el ID
de proyecto, validado antes de construir las consultas.

`cloud/ranking_mensual.py` prepara las consultas y sus parámetros **sin conectarse
a Google por defecto**. Requiere las dependencias de `cloud/requirements.txt`:

```bash
GCP_PROJECT_ID=demo-project python cloud/ranking_mensual.py --start 2024-01-15 --end 2024-02-10 --channel ONLINE --province BA --province CBA --product 2 --top-n 1
python -m unittest discover -s cloud/tests -p test_monthly_ranking.py -v
```

La salida preparada es JSON (`mode: prepared`), no resultados de una consulta.
El proyecto de ejemplo no se consulta. No es un dry run remoto ni certifica que
las tablas o permisos existan.

**Solo si se autoriza la consulta real**, usar el proyecto correcto, configurar
ADC, `BQ_LOCATION` y `BQ_MAX_BYTES_BILLED`, y agregar `--execute`. Eso ejecuta
dos SELECT mediante la configuración cloud existente: primero rechaza filtros
desconocidos contra las dimensiones y luego calcula el ranking. Puede consumir
crédito de BigQuery; el límite de bytes se aplica a cada consulta, no a la suma.
No carga tablas ni ejecuta dbt.

El JSON ejecutado incluye contexto, origen, ubicación/límite y filas del ranking;
los importes se serializan como texto decimal para no perder centavos.
Los mensajes de los jobs van a stderr. No contiene `snapshot_id` local ni
acredita paridad con un snapshot CSV: la fuente es el estado de las tablas cloud
al consultar. El alcance se fija por las fechas del contexto; un rango que
incluya lotes diarios no es el histórico.

La prueba de paridad transpila el SQL BigQuery a DuckDB y compara todas sus filas
con `metrics/ranking.sql`, sobre histórico y fixtures de borde. Incluye nombres
de producto repetidos, para evitar agrupar por nombre en lugar de ID. **No
sustituye la ejecución real en BigQuery** ni conecta filtros libres en Power BI.

## Validación

`tests/test_metrics.py` comprueba referencias históricas y concilia enero 2024
contra `raw/`, además de filtros múltiples, ranking filtrado y datos de borde
en memoria. No necesita credenciales ni modifica las fuentes/exportaciones.
También reconstruye el modelo en memoria desde el SQL actual, ejecuta sus
controles y compara los resultados con el snapshot CSV.
Se conserva el total histórico de ARS 382.410.636,00, 10.998 pedidos, ticket
ARS 34.770,93, ventas de líneas ARS 309.891.600,00, 3.077 usuarios identificados,
70.751 sesiones anónimas, 3.083 respuestas y NPS 30,0 redondeado.

`cloud/tests/test_kpi_models.py` construye los modelos `kpi_*` transpilados en
DuckDB y compara los 45 contextos (y casos vacíos, multiselección y producto)
con el cálculo local, además de ejecutar `kpi_contracts.sql`.
`tests/test_catalog.py` verifica que cada contexto exportado coincide con su
cálculo individual, las referencias históricas, que los contextos por canal
conservan las sesiones del rango, la no aditividad de compradores y los
rechazos de catálogos inválidos sin escribir salida.

**Validación real en BigQuery (29/11/2026, commit `b440fa0`):** en el proyecto
`marketing-513302` (US), `dbt build --select kpi_context_catalog+` cargó el seed
(45 contextos), creó las seis tablas `kpi_*` y aprobó sus 20 pruebas, incluida
`kpi_contracts` (`PASS=27 WARN=0 ERROR=0 SKIP=0`). El contexto histórico
reproduce las referencias anteriores y 73.828 usuarios activos. Además, el
contenido completo de `kpi_sales`, `kpi_sessions`, `kpi_nps`, `kpi_products` y
`kpi_ranking` (747, 675, 675, 2.025 y 1.260 filas) coincide con
`export_catalog.py` sobre `dw/`: huella MD5 de las filas ordenadas, con importes
a 2 decimales y cocientes a 6. Para comparar, los once cocientes con empate
exacto en el sexto decimal se redondean hacia arriba, igual que `FORMAT` de
BigQuery. Los lotes diarios de 2026 cargados en cloud no afectan: todos los
contextos terminan el 30/09/2025.

Hay un [proyecto PBIP y modelo Import](powerbi/README.md) de cinco páginas,
con el warehouse estrella y las tablas de resultados. Se conectó al Desktop real
y se ejecutaron las medidas de lectura en los 45 contextos: 747 filas de ventas,
675 de actividad, 675 de NPS y 2.025 de productos, sin diferencias respecto del
SQL local (tolerancia `1e-8` en cocientes). Sin contexto único, con niveles
mezclados o sin filas, las medidas devuelven vacío.

Producto filtra `kpi_products` mediante `dim_product`, pero no tiene relación con
`kpi_ranking`. Una medida adicional de **formato**, no de negocio, compara el ID
seleccionado con el de la fila y devuelve verde/neutro. Se exige un contexto y
una fila real para no crear combinaciones ficticias. En el histórico conserva
42 filas de ranking, 21 por producto, al destacar uno.

La aceptación visual del informe publicado en Service, con capturas, está en
[powerbi/README.md](powerbi/README.md#aceptación-visual).

En cada run del workflow cloud, `cloud/verify_kpis.py` comprueba en BigQuery,
solo lectura, las filas de cada tabla `kpi_*` y las referencias históricas
anteriores; reemplaza la aceptación de la integración retirada de Looker.
