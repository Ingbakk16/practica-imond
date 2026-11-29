# Contrato de KPIs y filtros — versión 1

Los KPIs se calculan en código versionado, no en la herramienta de BI.
`calculate_metrics.py` ejecuta las consultas de `metrics/` sobre los CSV del DW
en DuckDB en memoria. No reconstruye el warehouse ni modifica `raw/` o `dw/`.

**Estado:** primera implementación local. Las reglas siguientes son decisiones
provisionales de implementación, revisables con el usuario/docente. No acreditan
la migración de Looker, el consumo sin cálculos en Power BI ni paridad cloud.
La integración anterior de Looker sigue operativa sin cambios. El ranking también
cuenta con consulta parametrizada BigQuery y paridad offline; no se ejecutó en
BigQuery real.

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
Desactivar totales automáticos y mostrar valores sin resumir; no crear medidas
DAX, campos calculados de Looker ni fórmulas de negocio en Power Query.
Ordenar por `month_start`/`posicion`, no por el texto del mes.

Hay siempre una fila `total` por familia, aunque esté vacía. Las series y desgloses
solo contienen grupos con eventos válidos; no se rellenan meses sin actividad.
Un mes ausente no autoriza a convertir un NPS/ticket desconocido en cero.

El CLI permite recalcular cualquier combinación soportada, pero **todavía no
hay conexión automática entre selectores de Power BI y este cálculo**. Con CSV
estáticos solo podrán ofrecerse contextos previamente generados. Filtros libres
en vivo requieren validar una solución de consultas parametrizadas en origen.
La selección de contextos por familia y su comportamiento en Power BI siguen
pendientes de prototipo; no conectar hechos para recalcular KPIs en el informe.

## Ranking mensual en BigQuery

`metrics/ranking_bigquery.sql` reproduce el contrato local directamente sobre los
hechos/dimensiones de `ecobottle_analytics`, sin depender de `ecobottle_looker`.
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
No carga tablas, no ejecuta dbt ni publica en Looker.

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
La consulta antigua `lookerstudio/ranking_mensual.sql` se conserva únicamente
para reproducir el reporte anterior: no define el nuevo contrato.

## Validación

`tests/test_metrics.py` comprueba referencias históricas y concilia enero 2024
contra `raw/`, además de filtros múltiples, ranking filtrado y datos de borde
en memoria. No necesita credenciales ni modifica las fuentes/exportaciones.
También reconstruye el modelo en memoria desde el SQL actual, ejecuta sus
controles y compara los resultados con el snapshot CSV.
Se conserva el total histórico de ARS 382.410.636,00, 10.998 pedidos, ticket
ARS 34.770,93, ventas de líneas ARS 309.891.600,00, 3.077 usuarios identificados,
70.751 sesiones anónimas, 3.083 respuestas y NPS 30,0 redondeado.

El equivalente dbt/BigQuery del resto de los indicadores, la validación cloud real
y la visualización final quedan pendientes. Los modelos `looker_*` actuales siguen
siendo fuentes de detalle de la integración anterior: no constituyen esta capa de
resultados finales.
