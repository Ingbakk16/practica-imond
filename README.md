# EcoBottle AR

Proyecto de análisis comercial con datos sintéticos de ventas, actividad web y satisfacción.

**Estado actual:** warehouse local en **DuckDB** (modelo estrella exportado a
[dw/](dw/)) y **tablero HTML autocontenido** en [dashboard/index.html](dashboard/index.html).
Todo funciona sin credenciales ni servicios externos y cubre el corte original de
los datos: 01/01/2024–30/09/2025.

**Desvío respecto de la consigna:** la consigna pide el tablero en Power BI o
Looker Studio. Se entrega, en cambio, una página HTML que se abre con doble clic,
sin instalar nada ni iniciar sesión. Cubre las mismas vistas mínimas y filtros, y
sus cifras salen del mismo SQL que el resto del proyecto.

## Ejecutar localmente

Se recomienda Python 3.12, usado en la validación de GitHub Actions.

```bash
python -m venv .venv
```

Activar con `.venv\Scripts\activate` en Windows o `source .venv/bin/activate` en Linux y macOS.
Si el comando `python` no existe, usar `python3`.

```bash
python -m pip install -r requirements.txt
python generator/validate_raw.py
python run_sql.py
python validate_warehouse.py
python dashboard/build_dashboard.py
git status --short -- raw/ dw/ dashboard/
```

1. `validate_raw.py` comprueba las reglas de las 13 fuentes de `raw/`.
2. `run_sql.py` reconstruye `warehouse.duckdb`, exporta las tablas a `dw/` y genera
   el [modelo estrella](dw/modelo_estrella.md).
3. `validate_warehouse.py` audita las exportaciones sin depender del orden de las filas.
4. `build_dashboard.py` calcula los KPIs desde `dw/` y regenera `dashboard/index.html`.

En un clon limpio, el último comando debe quedar sin salida: las fuentes, el
warehouse y el tablero coinciden con lo versionado.

## Tablero

Abrir [dashboard/index.html](dashboard/index.html) en el navegador. Es un único
archivo, sin librerías ni conexiones externas: funciona sin internet.

![Resumen del tablero: filtros en el panel lateral, slider de meses y los cuatro KPIs de la consigna](assets/tablero/resumen.jpg)

![Sección de satisfacción con el slider en 2025: composición de respuestas, NPS por canal y su evolución mensual](assets/tablero/satisfaccion-2025.jpg)

| Sección | Contenido |
|---|---|
| Resumen | Tarjetas de ventas ($M), usuarios activos (nK), ticket promedio ($K) y NPS, cada una con su evolución mensual. |
| Ventas | Serie mensual por canal, ventas por provincia y ticket promedio mensual. |
| Usuarios activos | Usuarios identificados y sesiones anónimas por mes. |
| NPS | Promotores, pasivos y detractores; NPS por canal y su tendencia mensual. |
| Productos | Ventas mensuales por producto, total del período y ranking mensual top N. |
| Hallazgos | Las tres conclusiones de [HALLAZGOS.md](HALLAZGOS.md), con cifras leídas de los datos. |

**Filtros:** un slider de meses para el período, con atajos para todo el corte,
2024 y 2025, más canal, provincia y producto. Hacer
clic en una provincia, un canal o un producto de los gráficos también filtra.
Cada sección indica qué filtros no le aplican: las sesiones web no tienen canal
ni provincia, y las respuestas NPS no tienen provincia ni producto. El producto
no cambia las ventas por pedido: filtra las ventas de líneas (sin IVA ni envío)
y destaca el producto en el ranking. Cada gráfico tiene una tabla con sus datos y un detalle al pasar el mouse.

**Cómo se arma:** `build_dashboard.py` ejecuta en DuckDB el mismo SQL de
[metrics/](metrics/) para cada rango de meses que permite el slider (231 rangos ×
3 opciones de canal × 5 de provincia) y para las series mensuales, y guarda los
resultados como JSON dentro de [dashboard/template.html](dashboard/template.html).
Tarda alrededor de medio minuto. La página no calcula KPIs: con cada filtro busca
la fila ya calculada y la dibuja. Los totales de cada rango salen de su propia
consulta, porque usuarios y compradores distintos, ticket y NPS no se pueden sumar
mes a mes. Después de cambiar `dw/`, `metrics/` o la plantilla, volver a ejecutar
`python dashboard/build_dashboard.py`; `--check` falla si el HTML quedó
desactualizado, y la CI lo comprueba en cada pull request y en cada push a `main`.

## Supuestos y reglas principales

- Corte original: 01/01/2024–30/09/2025, hasta las 23:59:59 de Argentina.
- Importes en pesos argentinos; precios de lista sin IVA.
- Ventas: pedidos `PAID` o `FULFILLED`; total del pedido con IVA y envío.
- Ventas por producto: líneas de pedidos válidos, sin IVA ni envío.
- Usuarios activos: usuarios web identificados distintos del período + sesiones anónimas.
  Una sesión anónima no representa necesariamente una persona distinta. Los compradores
  se cuentan por separado.
- NPS: `100 × (promotores − detractores) / respuestas`, por fecha de respuesta.
  No existe una relación directa entre respuesta y pedido en el origen.
- Provincia de ventas: dirección de envío; en compras presenciales, puede ser la dirección de la tienda.
- Las sesiones web no tienen canal, provincia ni producto; las respuestas NPS tienen
  canal, pero no provincia ni producto. No se infieren de compras ni de clientes.

Las [consultas clave](#consultas-clave) muestran cómo se calcula cada KPI;
los controles completos están en [sql/03_consultas.sql](sql/03_consultas.sql).
La [capa de KPIs y filtros](METRICAS.md) calcula los resultados finales en
SQL/Python; el tablero no recalcula indicadores:

```bash
python calculate_metrics.py --out metrics-output/historico
python export_catalog.py --out metrics-output/catalogo
python -m unittest discover -s tests -v
```

Ambos leen los CSV existentes de `dw/`, no modifican las fuentes ni reconstruyen
el DW. `calculate_metrics.py` admite cualquier rango de fechas y combinación de
filtros; `export_catalog.py` exporta los 45 contextos del
[catálogo](metrics/contextos.json), que también usa la sección de hallazgos.

El warehouse representa las 13 fuentes en seis dimensiones y seis hechos.
Categorías y direcciones se integran en producto, tienda y provincia del pedido.
Pagos y envíos conservan una fila por registro de origen y comparten las dimensiones
del pedido. Sus fechas opcionales y tiempos sin evento quedan en `NULL`.
El importe del pago no representa ventas ni caja neta; los tiempos se expresan en segundos.
Para cruzar hechos sin duplicar ventas, agregarlos primero a una fila por pedido.
El [diccionario de datos del DW](DICCIONARIO_DATOS.md) describe las doce tablas,
sus 108 columnas, claves y transformaciones.

### Restricciones del modelo

El DDL de DuckDB declara doce PK y 32 FK, incluida la relación de líneas con
pedidos. Exige cantidades positivas y limita los estados de clientes/productos a
`A`/`I`, los de pedidos a `CREATED`/`PAID`/`FULFILLED`/`CANCELLED`/`REFUNDED`,
los de pagos a `PENDING`/`PAID`/`FAILED`/`REFUNDED` y los de envíos a
`READY`/`SHIPPED`/`DELIVERED`/`CANCELLED`. Los métodos de pago admitidos son
`CASH`, `CARD`, `TRANSFER` y `GATEWAY`. No se excluyen inactivos ni reembolsos.

Los clientes reales requieren ID, email no vacío, nombre, apellido, estado y fecha
de alta. El email es único por su valor exacto, sin normalizar mayúsculas ni
espacios. Solo la fila desconocida (`customer_key = -1`) permite ID, email,
apellido, estado y fecha de alta nulos. Las tiendas reales requieren ID,
dirección, ciudad y provincia; esos campos son nulos solo en la fila
`store_key = -1` («Sin tienda»). Los precios de lista son obligatorios.
Categoría y familia siguen siendo opcionales por el aplanado mediante `LEFT JOIN`;
las claves de negocio, SKU y códigos conservan sus restricciones de unicidad.

Se mantienen opcionales el cierre de sesión, comentario NPS, referencia de pago,
seguimiento de envío y fechas de pago/despacho/entrega, junto con sus claves de
fecha y tiempos cuando no hay evento. Las sesiones anónimas conservan la clave
`-1`: identifica ausencia de cliente, no una persona compartida.

Para ejecutar los casos de rechazo y borde:

```bash
python -m unittest discover -s tests -p test_warehouse_constraints.py -v
```

Estas pruebas construyen el modelo en DuckDB en memoria con datos inválidos,
nulos opcionales, reembolsos, inactivos y anónimos, sin modificar `raw/` ni `dw/`.

Los cambios de DDL se aplican al reconstruir con `run_sql.py`; no modifican una
base ya creada.

### Referencias históricas para validar

| Métrica | Valor |
|---|---:|
| Ventas | ARS 382.410.636,00 |
| Pedidos válidos | 10.998 |
| Ticket promedio | ARS 34.770,93 |
| Ventas por producto, sin IVA ni envío | ARS 309.891.600,00 |
| Usuarios web identificados | 3.077 |
| Sesiones anónimas | 70.751 |
| Usuarios activos (identificados + sesiones anónimas) | 73.828 |
| Respuestas NPS | 3.083 |
| NPS, redondeado a un decimal | 30,0 |

Estas cifras corresponden al corte completo, el atajo «Todo» del tablero.

## Consultas clave

Cómo se obtiene cada KPI del tablero desde el modelo estrella. Se pueden ejecutar
en `python run_sql.py --ui` después de armar el warehouse. Los resultados son los
del corte original. Las versiones completas, junto con los controles de integridad,
están en [sql/03_consultas.sql](sql/03_consultas.sql). El tablero usa las mismas
reglas, calculadas por contexto en [metrics/](metrics/).

**Ventas ($M) y ticket promedio ($K).** Solo cuentan los pedidos `PAID` y
`FULFILLED` (`es_venta`). El total del pedido, con IVA y envío, se suma una vez por
pedido. El ticket se divide sobre la misma población, no promedia tickets mensuales.

```sql
SELECT COUNT(*) AS pedidos, SUM(venta_neta) AS ventas_ars,
       ROUND(SUM(venta_neta) / COUNT(*), 2) AS ticket_promedio_ars
FROM fact_sales_order
WHERE es_venta;
```

Resultado: 10.998 pedidos, ARS 382.410.636,00 y ticket de ARS 34.770,93.

**Serie temporal de ventas.** Igual que la anterior, agrupada por la fecha del pedido.

```sql
SELECT d.year, d.month, SUM(o.venta_neta) AS ventas_ars
FROM fact_sales_order AS o
JOIN dim_date AS d ON d.date_key = o.date_key
WHERE o.es_venta
GROUP BY d.year, d.month
ORDER BY d.year, d.month;
```

Resultado: enero de 2024 suma ARS 15.965.464,50, y así para cada mes hasta septiembre de 2025.

**Usuarios activos (nK).** Según la consigna: clientes identificados distintos más
sesiones anónimas (`customer_key = -1`). Una sesión anónima no equivale a una persona.

```sql
SELECT COUNT(DISTINCT NULLIF(customer_key, -1)) AS usuarios_identificados,
       COUNT(*) FILTER (WHERE customer_key = -1) AS sesiones_anonimas,
       COUNT(DISTINCT NULLIF(customer_key, -1))
           + COUNT(*) FILTER (WHERE customer_key = -1) AS usuarios_activos
FROM fact_web_session;
```

Resultado: 3.077 identificados + 70.751 sesiones anónimas = 73.828 usuarios activos.

**NPS.** Promotores (9–10) menos detractores (0–6), sobre el total de respuestas,
en escala de −100 a 100.

```sql
SELECT COUNT(*) AS respuestas,
       ROUND(100.0 * (COUNT(*) FILTER (WHERE score >= 9)
           - COUNT(*) FILTER (WHERE score <= 6)) / COUNT(*), 1) AS nps
FROM fact_nps_response;
```

Resultado: 3.083 respuestas y NPS 30,0.

**Ventas por provincia.** La provincia viene de la dirección de envío del pedido.
En las compras en tienda es la provincia de la tienda.

```sql
SELECT p.name AS provincia, COUNT(*) AS pedidos, SUM(o.venta_neta) AS ventas_ars
FROM fact_sales_order AS o
JOIN dim_province AS p ON p.province_key = o.province_key
WHERE o.es_venta
GROUP BY p.name
ORDER BY ventas_ars DESC;
```

Resultado: Buenos Aires ARS 142.699.252,50 · Córdoba ARS 89.535.175,50 ·
Santa Fe ARS 87.547.407,00 · Mendoza ARS 62.628.801,00.

**Ranking mensual por producto (top N).** Suma las líneas de los pedidos vendidos,
sin IVA ni envío, por mes y producto. Desempata por `product_id` y conserva hasta
N puestos por mes (acá N = 5).

```sql
WITH ventas AS (
    SELECT d.year, d.month, p.product_id, p.name AS producto,
           SUM(i.venta_neta) AS ventas_ars
    FROM fact_sales_order_item AS i
    JOIN dim_date AS d ON d.date_key = i.date_key
    JOIN dim_product AS p ON p.product_key = i.product_key
    GROUP BY d.year, d.month, p.product_id, p.name
)
SELECT year, month, producto, ventas_ars,
       ROW_NUMBER() OVER (PARTITION BY year, month
                          ORDER BY ventas_ars DESC, product_id) AS posicion
FROM ventas
QUALIFY posicion <= 5
ORDER BY year, month, posicion;
```

Resultado: en enero de 2024, Sport B Bottle (ARS 7.706.250,00) primero y
Classic A Bottle (ARS 5.236.200,00) segundo. El total de líneas del corte suma
ARS 309.891.600,00.
## Tablas del warehouse en CSV

Los enlaces **CSV** permiten consultar o descargar las tablas desde el repositorio.
GitHub muestra los CSV como tablas cuando su tamaño lo permite; si no ofrece vista
previa, usar **Raw** para abrir o descargar el archivo e importarlo en una planilla.

| Dimensiones | Hechos |
|---|---|
| [dim_channel — CSV](dw/dim_channel.csv) | [fact_sales_order — CSV](dw/fact_sales_order.csv) |
| [dim_customer — CSV](dw/dim_customer.csv) | [fact_sales_order_item — CSV](dw/fact_sales_order_item.csv) |
| [dim_date — CSV](dw/dim_date.csv) | [fact_payment — CSV](dw/fact_payment.csv) |
| [dim_product — CSV](dw/dim_product.csv) | [fact_shipment — CSV](dw/fact_shipment.csv) |
| [dim_province — CSV](dw/dim_province.csv) | [fact_web_session — CSV](dw/fact_web_session.csv) |
| [dim_store — CSV](dw/dim_store.csv) | [fact_nps_response — CSV](dw/fact_nps_response.csv) |

Son datos sintéticos del período 01/01/2024–30/09/2025, reconstruidos con
`run_sql.py`. La primera fila de cada CSV contiene los nombres de las columnas;
sus tipos y relaciones están en el [modelo estrella](dw/modelo_estrella.md).

## Estructura

| Ubicación | Contenido |
|---|---|
| `raw/` | Las 13 fuentes en CSV. |
| `generator/` | Generador y validador de los datos sintéticos de origen. |
| `sql/`, `run_sql.py` | Transformaciones del warehouse y consultas de control. |
| `dw/` | CSV del warehouse y diagrama generado. |
| `validate_warehouse.py` | Auditoría del modelo y sus exportaciones. |
| `metrics/`, `calculate_metrics.py`, `export_catalog.py` | SQL de KPIs, catálogo de contextos y su exportación. |
| `dashboard/` | Generador, plantilla y tablero HTML. |
| `analysis/`, `assets/hallazgos/` | Gráficos de los hallazgos. |
| `tests/`, `.github/workflows/` | Pruebas y validación automática. |

## Documentación vigente

- [Diccionario de datos del warehouse](DICCIONARIO_DATOS.md).
- [Contrato de KPIs, filtros, catálogo y tablero](METRICAS.md).
- [Hallazgos comerciales: ventas, satisfacción y productos](HALLAZGOS.md).
- [Diagrama de origen](assets/DER.png) y [modelo estrella actual](dw/modelo_estrella.md).
- [Generador de datos de ejemplo](generator/README.md).

### Repetir las pruebas de entrega

Después de la construcción y auditoría local, en el mismo entorno virtual:

```bash
python -m unittest discover -s tests -v
python dashboard/build_dashboard.py --check
```

Las pruebas no necesitan credenciales ni conexión. Comprueban las referencias
de arriba, las restricciones del modelo, el catálogo de contextos, que los datos
del tablero coinciden con el SQL y que la página no carga recursos externos.
El workflow de GitHub Actions repite además la generación, la construcción y la
auditoría en un entorno limpio.

Los planes y reportes de estado anteriores, junto con la extensión en BigQuery/dbt
y el informe de Power BI, se retiraron para ajustarse a la consigna; permanecen
disponibles en el historial de Git.
Usar Conventional Commits para cambios nuevos, sin reescribir el historial publicado.
