# EcoBottle AR

Proyecto de análisis comercial con datos sintéticos de ventas, actividad web y satisfacción.

**Estado actual:** warehouse local en DuckDB y extensión cloud en BigQuery/dbt existentes.
El dashboard es **Power BI**, publicado en Power BI Service desde BigQuery y
validado contra los resultados calculados en código. «Histórico» acumula el corte
original (2024-01-01..2025-09-30) y los lotes diarios validados; 2024, 2025 y 2026
se pueden ver por separado.

[Abrir el informe público](https://app.powerbi.com/view?r=eyJrIjoiODllOWFkMTktZWYzMC00OGU0LWFkM2EtYjczM2Q4ZTg3NmRhIiwidCI6IjNlMDUxM2Q2LTY4ZmEtNDE2ZS04ZGUxLTZjNWNkYzMxOWZmYSIsImMiOjR9)
Las correcciones y sus criterios de aceptación se siguen en `PLAN_CORRECCIONES.md`,
un documento interno local excluido de Git.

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
```

`run_sql.py` reconstruye `warehouse.duckdb`, exporta las tablas a `dw/` y genera
el [modelo estrella](dw/modelo_estrella.md). No modificar los CSV de `raw/`.

## Datos y reglas principales

- Histórico: 01/01/2024–30/09/2025; corte al 30/09/2025 a las 23:59:59, hora de Argentina.
- Importes en pesos argentinos; precios de lista sin IVA.
- Ventas: pedidos `PAID` o `FULFILLED`; total del pedido con IVA y envío.
- Ventas por producto: líneas de pedidos válidos, sin IVA ni envío.
- Usuarios web identificados y compradores son poblaciones distintas. Las sesiones anónimas
  se conservan por separado; la definición final de usuarios activos es una tarea del plan.
- NPS: `100 × (promotores − detractores) / respuestas`, por fecha de respuesta.
  No existe una relación directa entre respuesta y pedido en el origen.
- Provincia de ventas: dirección de envío; en compras presenciales, puede ser la dirección de la tienda.
- Los lotes diarios son una extensión de demostración y no deben confundirse con el histórico.

Consultas y controles: [sql/03_consultas.sql](sql/03_consultas.sql).
La primera [capa de KPIs y filtros](METRICAS.md) calcula resultados finales en
SQL/Python, sin fórmulas de negocio en BI:

```bash
python calculate_metrics.py --out metrics-output/historico
python -m unittest discover -s tests -v
```

Lee los CSV existentes de `dw/`, no modifica las fuentes ni reconstruye el DW.
Todas las familias del dashboard cuentan también con SQL parametrizado BigQuery
y paridad offline; `cloud/metricas.py` prepara las consultas sin conectarse por
defecto.
El dashboard se hará en Power BI importando desde BigQuery las tablas dbt `kpi_*`:
45 contextos (período × canal × provincia) definidos en `metrics/contextos.json`
y calculados en SQL; Power BI no calcula KPIs. `python export_catalog.py --out
metrics-output/catalogo` produce los mismos resultados en CSV locales.
Las tablas `kpi_*` ya se construyeron y validaron en BigQuery: coinciden fila
por fila con esos CSV (ver `METRICAS.md`, sección Validación). El informe
Power BI está publicado y aceptado con capturas en Service. El [proyecto PBIP](powerbi/README.md)
contiene cuatro capítulos comerciales sobre el modelo de datos:
18 tablas Import (doce del DW y seis de resultados), 35 relaciones y DAX solo
de lectura/formato. En Desktop, las medidas coinciden con SQL en los 45 contextos;
en Service, las páginas y filtros reproducen esos resultados.

El warehouse representa las 13 fuentes en seis dimensiones y seis hechos.
Categorías y direcciones se integran en producto, tienda y provincia del pedido.
Pagos y envíos conservan una fila por registro de origen y comparten las dimensiones
del pedido. Sus fechas opcionales y tiempos sin evento quedan en `NULL`.
El importe del pago no representa ventas ni caja neta; los tiempos se expresan en segundos.
Para cruzar hechos sin duplicar ventas, agregarlos primero a una fila por pedido.
El [diccionario de datos del DW](DICCIONARIO_DATOS.md) describe las doce tablas,
sus 108 columnas, claves, transformaciones y diferencias entre local y cloud.

### Restricciones del modelo local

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

Estas restricciones corresponden al modelo local; BigQuery no las impone como
DuckDB. Las pruebas de `dbt/models/marts/schema.yml` cubren las PK, FK, unicidad,
nulabilidad obligatoria y dominios; `dbt/tests/warehouse_constraints.sql` cubre
nulabilidad condicional, email no vacío, cantidad positiva y duración no negativa.
`dbt/tests/session_customer_preservation.sql` comprueba la correspondencia de
sesiones identificadas y anónimas con el origen.

Para ejecutar los casos de rechazo y borde sin credenciales cloud:

```bash
python -m pip install -r cloud/requirements.txt
python -m unittest discover -s cloud/tests -p test_warehouse_constraints.py -v
```

Estas pruebas construyen el modelo local y ejecutan los modelos dbt históricos,
sus contratos y las macros genéricas de dbt en DuckDB en memoria. Incluyen datos
inválidos, nulos opcionales, reembolsos, inactivos y anónimos, sin modificar `raw/`
ni `dw/`. Forman parte de la suite offline del workflow de validación; no
sustituyen la ejecución real de modelos y pruebas en BigQuery.

Validación del refuerzo al 29/11/2026, sobre el commit `2ab06cf`: 91 pruebas
offline aprobadas (84 cloud y 7 del generador), origen validado y construcción y
auditoría local correctas. En BigQuery, `dbt run` ejecutó 29 modelos y `dbt test`
aprobó 167 pruebas, sin errores, advertencias ni omisiones. No se modificaron
los CSV históricos ni se cargaron fuentes o lotes nuevos.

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
| Respuestas NPS | 3.083 |
| NPS, redondeado a un decimal | 30,0 |

Estas cifras corresponden únicamente al histórico, no al histórico más lotes diarios.

## Consultar las tablas sin permisos de Google Cloud

Los enlaces **CSV** permiten consultar o descargar las tablas históricas desde este
repositorio público, sin cuenta de Google ni permisos sobre BigQuery. GitHub muestra
los CSV como tablas cuando su tamaño lo permite; si no ofrece vista previa, usar
**Raw** para abrir o descargar el archivo e importarlo en Excel o Power BI.

| Dimensiones: acceso público | Hechos: acceso público |
|---|---|
| [dim_channel — CSV](dw/dim_channel.csv) | [fact_sales_order — CSV](dw/fact_sales_order.csv) |
| [dim_customer — CSV](dw/dim_customer.csv) | [fact_sales_order_item — CSV](dw/fact_sales_order_item.csv) |
| [dim_date — CSV](dw/dim_date.csv) | [fact_payment — CSV](dw/fact_payment.csv) |
| [dim_product — CSV](dw/dim_product.csv) | [fact_shipment — CSV](dw/fact_shipment.csv) |
| [dim_province — CSV](dw/dim_province.csv) | [fact_web_session — CSV](dw/fact_web_session.csv) |
| [dim_store — CSV](dw/dim_store.csv) | [fact_nps_response — CSV](dw/fact_nps_response.csv) |

Son datos sintéticos del período 01/01/2024–30/09/2025, reconstruidos con
`run_sql.py` y conciliados con el alcance histórico de BigQuery. No son una vista
en vivo: no incluyen lotes diarios ni se actualizan automáticamente cuando cambia
BigQuery. La primera fila de cada CSV contiene los nombres de las columnas; sus
tipos y relaciones están en el [modelo estrella](dw/modelo_estrella.md).

### Acceso directo a BigQuery (opcional, requiere permisos)

Quienes ya tengan permisos de lectura pueden abrir el
[dataset del warehouse](https://console.cloud.google.com/bigquery?project=marketing-513302&p=marketing-513302&d=ecobottle_analytics&page=dataset),
la tabla de [pagos](https://console.cloud.google.com/bigquery?project=marketing-513302&p=marketing-513302&d=ecobottle_analytics&t=fact_payment&page=table)
o la de [envíos](https://console.cloud.google.com/bigquery?project=marketing-513302&p=marketing-513302&d=ecobottle_analytics&t=fact_shipment&page=table).
Usar **Esquema** para ver columnas y tipos, y **Vista previa** para inspeccionar
filas sin ejecutar una consulta. Este acceso sigue protegido; para consultar sin
permisos, usar los CSV públicos de arriba.

## Estructura

| Ubicación | Contenido |
|---|---|
| `raw/` | Las 13 fuentes históricas en CSV. |
| `sql/`, `run_sql.py` | Transformaciones locales y consultas de control. |
| `dw/` | CSV del warehouse y diagrama generado. |
| `validate_warehouse.py` | Auditoría del modelo local y sus exportaciones. |
| `generator/` | Generadores y validadores de datos sintéticos. |
| `dbt/`, `cloud/`, `.github/workflows/` | Extensión BigQuery, pruebas y automatización existentes. |
| `powerbi/` | Informe PBIP de cuatro páginas, publicado en Power BI Service y validado. |

## Documentación vigente

- Plan de correcciones y migración a Power BI: `PLAN_CORRECCIONES.md` (solo local, no incluido en el clon).
- [Diccionario de datos del warehouse](DICCIONARIO_DATOS.md).
- [Contrato de KPIs, filtros y exportación local](METRICAS.md).
- [Hallazgos comerciales del corte original: ventas, satisfacción y productos](HALLAZGOS.md).
- [Diagrama de origen](assets/DER.png) y [modelo estrella actual](dw/modelo_estrella.md).
- [Guía técnica cloud](cloud/README.md).
- [Informe Power BI](powerbi/README.md).

Los planes y reportes de estado anteriores se retiraron para evitar instrucciones
contradictorias; permanecen disponibles en el historial de Git.
Usar Conventional Commits para cambios nuevos, sin reescribir el historial publicado.
