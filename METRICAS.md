# Contrato de KPIs y filtros — versión 1

Los KPIs se calculan en código versionado, no en la herramienta de BI.
`calculate_metrics.py` ejecuta las consultas de `metrics/` sobre los CSV del DW
en DuckDB en memoria. No reconstruye el warehouse ni modifica `raw/` o `dw/`.

**Estado:** implementación local en DuckDB para todas las familias del tablero
HTML ([dashboard/](dashboard/)), que solo muestra resultados ya calculados.
Las reglas siguientes son decisiones de implementación, revisables con el docente.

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
redondeo de presentación; el tablero puede formatear ARS, decimales y escalas,
sin recalcular la métrica.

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
ni recalcular posiciones en el tablero. `top_n` debe estar entre 1 y 100 (por defecto 5).
Empates se resuelven por ID: se devuelven como máximo N productos por mes.
No aparecen productos sin líneas vendidas; el histórico solo tiene dos productos.
El rango de fechas se aplica antes de agrupar: enero parcial no representa enero
completo y debe rotularse con las fechas del contexto.

## Archivos y consumo sin cálculos en el tablero

- `context.json`: versión del contrato, parámetros, `context_id`, `snapshot_id`,
  hashes SHA-256 de fuentes y alcance de filtros por familia.
- `sales.csv`: niveles `total`, `month` y `province`.
- `sessions.csv`, `nps.csv`: niveles `total` y `month`.
- `products.csv`: niveles `total`, `month`, `product` y `month_product`.
- `ranking.csv`: una fila por mes/posición, con ventas y destacado.

`context_id` identifica parámetros normalizados y versión de contrato;
`snapshot_id` identifica el contenido de las fuentes utilizadas. Una ejecución
nueva con iguales parámetros y fuentes reproduce ambos IDs. Los IDs no son
credenciales ni sustituyen el [catálogo de contextos](#catálogo-de-contextos).

**Seleccionar exactamente un contexto, snapshot y nivel por visual.**
Las tarjetas consumen la fila `total`; las series consumen `month`; el desglose
provincial consume `province`; el ranking consume sus filas ya ordenadas.
Las filas de distintos niveles contienen poblaciones superpuestas: **no sumarlas**.
Mostrar valores sin recombinar ni sumar filas en el tablero.
Ordenar por `month_start`/`posicion`, no por el texto del mes.

Hay siempre una fila `total` por familia, aunque esté vacía. Las series y desgloses
solo contienen grupos con eventos válidos; no se rellenan meses sin actividad.
Un mes ausente no autoriza a convertir un NPS/ticket desconocido en cero.

El CLI permite recalcular cualquier combinación soportada. El tablero, en cambio,
es una página estática: solo ofrece selecciones previamente calculadas (rangos de
meses completos, un canal o todos, una provincia o todas). Otras selecciones
(varias provincias, fechas a mitad de mes) requieren ejecutar `calculate_metrics.py`.

## Catálogo de contextos

`metrics/contextos.json` es la **única fuente editable** del catálogo:
3 períodos × canal (todos, `ONLINE`, `OFFLINE`) × provincia (todas, `BA`, `CBA`,
`SF`, `MZA`) = **45 contextos**. Cualquier mes se lee del nivel `month` del
período que lo contiene.

| Período | Rango | Uso |
|---|---|---|
| Histórico | 2024-01-01 → 2025-09-30 | Todo el corte; base de los hallazgos |
| 2024 | 2024-01-01 → 2024-12-31 | Año completo |
| 2025 | 2025-01-01 → 2025-09-30 | Enero a septiembre, fin del corte |

`context_id` sale de los parámetros normalizados de cada entrada. Producto no
genera contextos: las ventas de líneas por producto están en el nivel
`product`/`month_product` y el ranking conserva a todos los competidores.

Cada entrada admite `label`, `periodo`, `start`, `end`, `channels`, `provinces`,
`products` y `top_n`. Se rechazan claves desconocidas, labels repetidos, entradas
con los mismos parámetros normalizados, fechas fuera de orden y filtros inexistentes.

```bash
python export_catalog.py --out metrics-output/catalogo
```

Escribe `contexts.csv` (período, canal, provincia, fechas y `context_id`) y un CSV
por familia con la columna `context_id`, a una carpeta nueva o vacía.

## Consumo en el tablero

`python dashboard/build_dashboard.py` ejecuta las consultas de `metrics/` con
`calculate_family`, guarda las filas como JSON dentro de `dashboard/index.html`
y no agrega cálculos de negocio. El período se elige con un slider de meses
completos, de enero de 2024 a septiembre de 2025 (21 meses, 231 rangos).

| Bloque del JSON | Contextos | Niveles |
|---|---|---|
| `mensual` | Corte completo × canal × provincia (15) | Ventas, sesiones y NPS `month`; productos `month_product`; ranking |
| `rangos.sales`, `rangos.products` | Rango × canal × provincia (3.465) | `total` y `province` / `total` y `product` |
| `rangos.nps` | Rango × canal (693) | `total`: la provincia no se aplica |
| `rangos.sessions` | Rango (231) | `total`: canal y provincia no se aplican |

- Las series se recortan a los meses del rango: con meses completos, la fila de
  un mes es la misma en cualquier rango que lo contenga. Los totales, en cambio,
  salen de la consulta de ese rango y nunca de sumar meses.
- Los filtros de fecha, canal y provincia son de **selección única**: los tres
  juntos identifican exactamente una fila de totales.
- Cada visual lee el `level` que le corresponde: tarjetas `total`, series
  `month`, provincia `province`, ranking por `month_start`/`posicion`.
- La serie de ventas apilada por canal y las barras por provincia leen los
  contextos hermanos (`ONLINE`/`OFFLINE`, o «Todas» las provincias), sin sumarlos.
- Seleccionar un canal o una provincia no borra sesiones: sus filas en ese
  contexto son las del mismo rango sin filtro, porque esos filtros no aplican.
  El tablero lo indica en cada sección.
- El filtro de producto selecciona filas `product`/`month_product` y resalta el
  producto en el ranking; no cambia ventas por pedido, ticket ni NPS.
- **Nunca agregar entre contextos ni niveles**: los distintos y cocientes no son
  aditivos (los compradores de 2024 más los de 2025 superan los del histórico).
  La única cuenta de la página es la proporción de promotores, pasivos y
  detractores sobre las respuestas, para dibujar la barra de composición.

## Validación

`tests/test_metrics.py` comprueba referencias históricas y concilia enero 2024
contra `raw/`, además de filtros múltiples, ranking filtrado y datos de borde
en memoria. No necesita credenciales ni modifica las fuentes/exportaciones.
También reconstruye el modelo en memoria desde el SQL actual, ejecuta sus
controles y compara los resultados con el snapshot CSV.
Se conserva el total histórico de ARS 382.410.636,00, 10.998 pedidos, ticket
ARS 34.770,93, ventas de líneas ARS 309.891.600,00, 3.077 usuarios identificados,
70.751 sesiones anónimas, 3.083 respuestas y NPS 30,0 redondeado.

`tests/test_catalog.py` verifica que cada contexto exportado coincide con su
cálculo individual, las referencias históricas, que los contextos por canal
conservan las sesiones del rango, la no aditividad de compradores y los
rechazos de catálogos inválidos sin escribir salida.

`tests/test_dashboard.py` comprueba que el HTML versionado está al día, que
sus filas mensuales y una muestra de rangos coinciden con `calculate()`, que hay
filas para cada posición del slider, que los atajos «Todo», 2024 y 2025 coinciden
con los períodos del catálogo, las referencias históricas y los hallazgos, y que
la página no carga recursos externos.
