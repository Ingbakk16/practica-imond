# Diccionario de datos del warehouse

## Alcance y convenciones

Este documento describe las **12 tablas y 108 columnas** exportadas a [dw/](dw/),
con seis dimensiones, seis hechos, doce PK y 32 FK declaradas en DuckDB.
Es el diccionario del modelo vigente, no del futuro dashboard Power BI.
Complementa el [modelo estrella](dw/modelo_estrella.md) y el [README](README.md).

Fuentes de la definición: [DDL de dimensiones](sql/01_dimensiones.sql),
[DDL de hechos](sql/02_hechos.sql), [modelos dbt](dbt/models/marts/),
[contratos dbt](dbt/models/marts/schema.yml) y [pruebas SQL](dbt/tests/).
Los CSV contienen valores y encabezados, pero no conservan tipos ni restricciones.

- **Grano:** qué representa exactamente una fila. PK significa clave primaria;
  FK significa referencia a otra tabla. Las relaciones son muchos a uno desde la FK.
- Los tipos de las tablas siguientes son los de **DuckDB**, incluida la precisión
  monetaria. `No` indica obligatorio; `Sí` indica que permite `NULL`.
  `Solo -1` identifica una excepción condicionada por el miembro desconocido.
- `Directo` significa copiar la columna homónima del origen indicado para la tabla,
  sin normalizar texto ni aplicar filtros de estado. No se eliminan inactivos,
  cancelaciones o reembolsos de los hechos.
- Los identificadores son números sin unidad, no medidas sumables. Los textos no
  tienen unidad; salvo dominio explícito, el DDL no impone una enumeración.
  Un valor observado en un CSV no constituye por sí solo una restricción.
- Las dimensiones no guardan versiones históricas (no hay SCD tipo 2). La carga
  local reconstruye todo el warehouse; los atributos describen el origen cargado.

### Tiempo, moneda y reglas de negocio

- Histórico: **01/01/2024–30/09/2025**, con corte al 30/09/2025 23:59:59,
  hora de Argentina. Los `TIMESTAMP` locales y `DATETIME` cloud representan
  fecha/hora civil sin zona horaria incorporada; no se realiza conversión de zona.
- Las claves de fecha se obtienen del día del evento, con formato entero `AAAAMMDD`.
  Pedido y líneas usan fecha de pedido; sesiones, inicio; NPS, respuesta.
  Pagos y envíos distinguen fecha del pedido y fechas de sus propios eventos.
- Todos los importes están en **pesos argentinos (ARS)**. `currency_code` del origen
  no se exporta: el modelo no es multimoneda. `DECIMAL(12,2)` almacena dos decimales.
- Precios de lista y de líneas, descuentos y subtotal son **sin IVA ni envío**.
  El descuento de línea es un importe total, no un porcentaje ni descuento por unidad.
  `line_total = quantity × unit_price − discount_amount`.
  `subtotal = SUM(line_total)` por pedido; IVA = `ROUND(subtotal × 0.21, 2)`;
  `total_amount = subtotal + tax_amount + shipping_fee`.
  Son reglas verificadas por los controles financieros, no todas restricciones del DDL.
- Solo `PAID` y `FULFILLED` cuentan como venta. `venta_neta` es el nombre técnico
  existente: **en pedidos incluye IVA y envío**, mientras que **en líneas no**.
  No representa una medida contable universal de venta neta. Los demás estados
  aportan cero a este campo; no se resta automáticamente un reembolso.
- `payment.amount` representa el importe del registro de pago conservado, no
  ventas, cobros netos ni un flujo firmado de reembolsos.
- Duraciones y demoras son diferencias entre fechas, expresadas en **segundos**.
  Si falta un extremo, son `NULL`, no cero. El DDL exige duración de sesión no
  negativa; no declara un `CHECK` equivalente para las demoras de pago o entrega.

### Claves y miembros especiales

En local, las claves de producto, canal, provincia, cliente y tienda se generan
con `ROW_NUMBER()` ordenado por el ID de negocio. No se debe asumir que son
iguales al ID ni estables ante cambios en el conjunto de origen. En cloud se usa
directamente el ID de negocio como clave de esas dimensiones. Para conciliar
entornos, usar los IDs de negocio, no comparar las claves técnicas.
`date_key` se deriva del calendario en ambos entornos. Los hechos conservan sus
IDs originales como PK; no generan otra clave sustituta.

- `dim_customer.customer_key = -1`: fila «Desconocido». Solo ella permite ID,
  email, apellido, estado y alta nulos. En sesiones y NPS se asigna cuando el
  `customer_id` de origen es nulo. No agrupa a una persona real ni permite contar
  anónimos como un usuario distinto. Un ID no nulo sin correspondencia es un
  error de integridad, no una asignación deliberada al miembro desconocido.
- `dim_store.store_key = -1`: fila «Sin tienda». Solo ella permite ID, dirección,
  ciudad y provincia nulos. Los pedidos usan `COALESCE(store_key, -1)` al buscar
  tienda; pagos, líneas y envíos heredan ese resultado.
- No hay miembros `-1` en producto, canal, provincia ni fecha.
- La unicidad de email compara el valor exacto, sin convertir mayúsculas ni
  recortar espacios. Se rechazan emails vacíos o compuestos solo por espacios.

## Dimensiones

### dim_channel

**Propósito:** identificar el canal comercial. **Grano:** un canal.
**Origen:** `raw.channel`. **PK:** `channel_key`. **FK:** ninguna.

| Columna | Tipo local | Nulo | Significado, dominio y transformación |
|---|---|---|---|
| `channel_key` | INTEGER | No | Clave técnica PK; numeración local por `channel_id`; en cloud, ID de origen. |
| `channel_id` | INTEGER | No | ID de negocio del canal, único; directo. |
| `code` | VARCHAR | No | Código del canal, único; directo; sin lista cerrada impuesta por DDL. |
| `name` | VARCHAR | No | Nombre legible del canal; directo. |

### dim_customer

**Propósito:** describir clientes identificados y ofrecer el miembro desconocido.
**Grano:** un cliente, más una fila `-1`. **Origen:** `raw.customer` y fila sintética.
**PK:** `customer_key`. **FK:** ninguna.

| Columna | Tipo local | Nulo | Significado, dominio y transformación |
|---|---|---|---|
| `customer_key` | INTEGER | No | PK; numeración local por `customer_id`, ID en cloud; positivo para reales, `-1` desconocido. |
| `customer_id` | INTEGER | Solo -1 | ID original único; directo para reales, `NULL` en desconocido. |
| `email` | VARCHAR | Solo -1 | Email único exacto y no vacío; directo para reales, `NULL` en desconocido. |
| `first_name` | VARCHAR | No | Nombre original; literal `Desconocido` en la fila `-1`. |
| `last_name` | VARCHAR | Solo -1 | Apellido original; `NULL` en desconocido. |
| `status` | VARCHAR | Solo -1 | Estado original: `A` activo, `I` inactivo; `NULL` en desconocido. No filtra hechos. |
| `created_at` | TIMESTAMP | Solo -1 | Fecha/hora de alta original; `NULL` en desconocido; no es fecha de compra o sesión. |

### dim_date

**Propósito:** calendario compartido con varios roles de fecha.
**Grano:** un día. **Origen:** calendario generado, no un CSV fuente.
**PK:** `date_key`. **FK:** ninguna. Local: 01/01/2024–30/09/2025 inclusive.
Cloud: desde 01/01/2024 hasta el máximo día de actividad de pedidos, sesiones,
NPS, pagos, despachos y entregas incluidos en staging.

| Columna | Tipo local | Nulo | Significado, dominio y transformación |
|---|---|---|---|
| `date_key` | INTEGER | No | PK; fecha codificada como entero `AAAAMMDD`. |
| `date_value` | DATE | No | Día de calendario único, sin hora. |
| `year` | INTEGER | No | Año calendario extraído del día. |
| `month` | INTEGER | No | Mes calendario, 1–12, extraído del día. |
| `month_name` | VARCHAR | No | Nombre del mes generado en inglés, por ejemplo `January`. |
| `day` | INTEGER | No | Día del mes, 1–31 según fecha. |
| `day_name` | VARCHAR | No | Nombre del día de semana generado en inglés, por ejemplo `Monday`. |

Usar año y mes juntos para agrupar períodos; `month` no identifica por sí solo
un mes único del histórico. Los rangos anteriores se derivan del calendario,
no de `CHECK` específicos para sus atributos.

### dim_product

**Propósito:** describir productos con categoría y familia aplanadas.
**Grano:** un producto. **Origen:** `raw.product` y dos uniones a
`raw.product_category` (categoría y su padre inmediato).
**PK:** `product_key`. **FK:** ninguna declarada.

| Columna | Tipo local | Nulo | Significado, dominio y transformación |
|---|---|---|---|
| `product_key` | INTEGER | No | PK; numeración local por `product_id`; en cloud, ID de origen. |
| `product_id` | INTEGER | No | ID de negocio único del producto; directo. |
| `sku` | VARCHAR | No | Código SKU único; directo. |
| `name` | VARCHAR | No | Nombre del producto; directo. |
| `category` | VARCHAR | Sí | Nombre de categoría por `product.category_id`; `LEFT JOIN`, no conserva su ID. |
| `family` | VARCHAR | Sí | Nombre del padre inmediato de la categoría mediante `parent_id`; `LEFT JOIN`; no recorre más niveles. |
| `list_price` | DECIMAL(12,2) | No | Precio de lista en ARS por unidad sin IVA; conversión decimal del original; no sustituye al precio efectivo de línea. |
| `status` | VARCHAR | No | Estado original: `A` activo, `I` inactivo; no excluye ventas históricas. |

### dim_province

**Propósito:** identificar provincias de atribución de pedidos.
**Grano:** una provincia. **Origen:** `raw.province`.
**PK:** `province_key`. **FK:** ninguna.

| Columna | Tipo local | Nulo | Significado, dominio y transformación |
|---|---|---|---|
| `province_key` | INTEGER | No | PK; numeración local por `province_id`; en cloud, ID de origen. |
| `province_id` | INTEGER | No | ID original único de provincia; directo. |
| `code` | VARCHAR | No | Código original único de provincia; no se transforma a otro estándar geográfico. |
| `name` | VARCHAR | No | Nombre original de provincia. |

### dim_store

**Propósito:** describir tiendas y su ubicación resumida.
**Grano:** una tienda, más una fila `-1`.
**Origen:** `raw.store`, `raw.address`, `raw.province` y fila sintética.
**PK:** `store_key`. **FK:** ninguna declarada; `address_id` es linaje al origen,
no FK a una dimensión de direcciones. `province_code` tampoco es una FK declarada.

| Columna | Tipo local | Nulo | Significado, dominio y transformación |
|---|---|---|---|
| `store_key` | INTEGER | No | PK; numeración local por `store_id`, ID en cloud; positivo para reales, `-1` sin tienda. |
| `store_id` | INTEGER | Solo -1 | ID de negocio único; directo para reales. |
| `name` | VARCHAR | No | Nombre original; literal `Sin tienda` para `-1`. |
| `address_id` | INTEGER | Solo -1 | ID original de dirección de tienda; directo de `store`. |
| `city` | VARCHAR | Solo -1 | Ciudad obtenida de la dirección de la tienda. |
| `province_code` | VARCHAR | Solo -1 | Código de provincia obtenido mediante la dirección de la tienda. |

## Hechos

Las claves de contexto repetidas en líneas, pagos y envíos describen **el pedido**,
no el lugar o cliente de un evento independiente. Los IDs de pedido enlazan
registros, pero no autorizan a sumar importes después de un cruce uno a muchos.

### fact_sales_order

**Propósito:** conservar pedidos y sus importes comerciales.
**Grano:** un pedido, sea o no venta.
**Origen:** `raw.sales_order`, `raw.address` (dirección de envío) y dimensiones.
**PK:** `order_id`. **FK:** cinco, detalladas en las filas siguientes.

| Columna | Tipo local | Nulo | Significado, dominio y transformación |
|---|---|---|---|
| `order_id` | BIGINT | No | PK; ID original del pedido. |
| `date_key` | INTEGER | No | FK → `dim_date.date_key`; día de `order_date`. |
| `channel_key` | INTEGER | No | FK → `dim_channel.channel_key`; búsqueda por `sales_order.channel_id`. |
| `customer_key` | INTEGER | No | FK → `dim_customer.customer_key`; búsqueda por `sales_order.customer_id`, cliente real requerido. |
| `store_key` | INTEGER | No | FK → `dim_store.store_key`; búsqueda por `store_id`, `COALESCE` a `-1` sin coincidencia. |
| `province_key` | INTEGER | No | FK → `dim_province.province_key`; provincia de `shipping_address_id`, no de facturación ni domicilio del cliente. |
| `order_date` | TIMESTAMP | No | Fecha/hora original del pedido; fecha comercial de ventas. |
| `status` | VARCHAR | No | Original: `CREATED`, `PAID`, `FULFILLED`, `CANCELLED`, `REFUNDED`. |
| `es_venta` | BOOLEAN | No | Verdadero si estado `PAID` o `FULFILLED`; falso en los demás. |
| `subtotal` | DECIMAL(12,2) | No | ARS sin IVA ni envío, después de descuentos; original convertido a decimal; concilia con líneas. |
| `tax_amount` | DECIMAL(12,2) | No | Importe IVA en ARS; original convertido a decimal; control del 21 % sobre subtotal redondeado a dos decimales. |
| `shipping_fee` | DECIMAL(12,2) | No | Cargo de envío en ARS; original convertido a decimal. |
| `total_amount` | DECIMAL(12,2) | No | Total original en ARS con IVA y envío; conversión decimal, también en pedidos no vendidos. |
| `venta_neta` | DECIMAL(12,2) | No | ARS: `total_amount` si `es_venta`, cero si no; incluye IVA y envío. |

La provincia siempre sigue la dirección de envío del origen; en compras
presenciales esa dirección puede corresponder a la tienda. El SQL no aplica
un reemplazo automático por provincia de tienda.

### fact_sales_order_item

**Propósito:** analizar unidades y ventas por producto sin IVA ni envío.
**Grano:** una línea de pedido, no un producto agregado por pedido.
**Origen:** `raw.sales_order_item`, pedido transformado y `dim_product`.
**PK:** `order_item_id`. **FK:** siete (pedido y seis dimensiones).

| Columna | Tipo local | Nulo | Significado, dominio y transformación |
|---|---|---|---|
| `order_item_id` | BIGINT | No | PK; ID original de la línea. |
| `order_id` | BIGINT | No | FK → `fact_sales_order.order_id`; pedido original de la línea. |
| `date_key` | INTEGER | No | FK → `dim_date.date_key`; heredada del pedido, no fecha propia de línea. |
| `channel_key` | INTEGER | No | FK → `dim_channel.channel_key`; heredada del pedido. |
| `customer_key` | INTEGER | No | FK → `dim_customer.customer_key`; heredada del pedido. |
| `store_key` | INTEGER | No | FK → `dim_store.store_key`; heredada del pedido, admite `-1`. |
| `province_key` | INTEGER | No | FK → `dim_province.province_key`; provincia de envío heredada del pedido. |
| `product_key` | INTEGER | No | FK → `dim_product.product_key`; búsqueda por `sales_order_item.product_id`. |
| `es_venta` | BOOLEAN | No | Indicador heredado del pedido, sin reclasificar la línea. |
| `quantity` | BIGINT | No | Cantidad original en unidades; entero estrictamente positivo, `CHECK (quantity > 0)`. |
| `unit_price` | DECIMAL(12,2) | No | Precio efectivo original en ARS por unidad, sin IVA; conversión decimal. |
| `discount_amount` | DECIMAL(12,2) | No | Descuento original total de la línea en ARS; conversión decimal. |
| `line_total` | DECIMAL(12,2) | No | Importe original de línea en ARS después del descuento, sin IVA ni envío; conversión decimal; se verifica su fórmula. |
| `venta_neta` | DECIMAL(12,2) | No | ARS: `line_total` si el pedido es venta, cero si no; sin IVA ni envío. |

### fact_web_session

**Propósito:** analizar actividad web identificada y anónima.
**Grano:** una sesión. **Origen:** `raw.web_session` y dimensiones.
**PK:** `session_id`. **FK:** dos.

| Columna | Tipo local | Nulo | Significado, dominio y transformación |
|---|---|---|---|
| `session_id` | BIGINT | No | PK; ID original de sesión, no identificador de persona anónima. |
| `date_key` | INTEGER | No | FK → `dim_date.date_key`; día de inicio de sesión. |
| `customer_key` | INTEGER | No | FK → `dim_customer.customer_key`; búsqueda por cliente; `-1` si el ID original es nulo. |
| `started_at` | TIMESTAMP | No | Fecha/hora original de inicio. |
| `ended_at` | TIMESTAMP | Sí | Fecha/hora original de cierre; ausencia de cierre se conserva. |
| `source` | VARCHAR | No | Fuente de adquisición/tráfico original; no equivale a `channel_key` comercial; sin enumeración en DDL. |
| `device` | VARCHAR | No | Dispositivo original; sin enumeración en DDL. |
| `duration_seconds` | BIGINT | Sí | Segundos entre inicio y cierre; `NULL` sin cierre; `CHECK` de valor no negativo cuando existe. |

No hay pedido, producto, provincia ni canal comercial en este hecho.
Compartir cliente no demuestra que una sesión originó una compra.
Usuarios identificados se cuentan por cliente real distinto; sesiones anónimas
son sesiones, no personas únicas. La definición final de «usuarios activos»
corresponde al acuerdo de KPIs, no se resuelve en este diccionario.

### fact_nps_response

**Propósito:** analizar satisfacción por respuesta y canal.
**Grano:** una respuesta, no un cliente único.
**Origen:** `raw.nps_response` y dimensiones. **PK:** `nps_id`. **FK:** tres.

| Columna | Tipo local | Nulo | Significado, dominio y transformación |
|---|---|---|---|
| `nps_id` | BIGINT | No | PK; ID original de respuesta. |
| `date_key` | INTEGER | No | FK → `dim_date.date_key`; día de respuesta, no de compra. |
| `channel_key` | INTEGER | No | FK → `dim_channel.channel_key`; búsqueda por canal original de respuesta. |
| `customer_key` | INTEGER | No | FK → `dim_customer.customer_key`; búsqueda por cliente; `-1` si el ID original es nulo. |
| `responded_at` | TIMESTAMP | No | Fecha/hora original de respuesta. |
| `score` | INTEGER | No | Puntaje original de 0 a 10 inclusive; `CHECK`; unidad: puntos. |
| `comment` | VARCHAR | Sí | Comentario libre original; puede faltar. |

Promotores: 9–10; pasivos: 7–8; detractores: 0–6.
NPS = `100 × (promotores − detractores) / respuestas`; sin respuestas, no hay
valor definido. No promediar NPS mensuales para obtener el de todo un período.
El origen no relaciona respuesta con pedido, producto ni provincia: no
atribuirlos a través de otras compras del cliente.

### fact_payment

**Propósito:** conservar pagos, métodos, estados y demora desde el pedido.
**Grano:** un registro de pago; un pedido puede tener varios.
**Origen:** `raw.payment`, pedido transformado y calendario.
**PK:** `payment_id`. **FK:** siete.

| Columna | Tipo local | Nulo | Significado, dominio y transformación |
|---|---|---|---|
| `payment_id` | BIGINT | No | PK; ID original del pago. |
| `order_id` | BIGINT | No | FK → `fact_sales_order.order_id`; pedido original asociado. |
| `order_date_key` | INTEGER | No | FK → `dim_date.date_key`; fecha comercial heredada del pedido. |
| `paid_date_key` | INTEGER | Sí | FK → `dim_date.date_key`; día de `paid_at` mediante `LEFT JOIN`; `NULL` sin fecha o sin coincidencia en calendario local. |
| `channel_key` | INTEGER | No | FK → `dim_channel.channel_key`; heredada del pedido. |
| `customer_key` | INTEGER | No | FK → `dim_customer.customer_key`; heredada del pedido. |
| `store_key` | INTEGER | No | FK → `dim_store.store_key`; heredada del pedido, admite `-1`. |
| `province_key` | INTEGER | No | FK → `dim_province.province_key`; provincia de envío del pedido, no ubicación del pago. |
| `method` | VARCHAR | No | Método original: `CASH` (efectivo), `CARD` (tarjeta), `TRANSFER` (transferencia), `GATEWAY` (pasarela). |
| `status` | VARCHAR | No | Estado original: `PENDING`, `PAID`, `FAILED`, `REFUNDED`; independiente del estado del pedido. |
| `amount` | DECIMAL(12,2) | No | Importe original del registro en ARS, convertido a decimal; no se cambia signo ni filtra por estado. |
| `paid_at` | TIMESTAMP | Sí | Fecha/hora original del evento de pago; no se inventa para pendientes o fallidos. |
| `transaction_ref` | VARCHAR | Sí | Referencia original de transacción; el DW no impone unicidad. |
| `payment_delay_seconds` | BIGINT | Sí | Segundos de `order_date` a `paid_at`; `NULL` sin evento; no es duración entre pagos ni se fuerza a positivo. |

### fact_shipment

**Propósito:** conservar envíos y medir tiempo de despacho a entrega.
**Grano:** un registro de envío; un pedido puede tener varios.
**Origen:** `raw.shipment`, pedido transformado y calendario.
**PK:** `shipment_id`. **FK:** ocho.

| Columna | Tipo local | Nulo | Significado, dominio y transformación |
|---|---|---|---|
| `shipment_id` | BIGINT | No | PK; ID original de envío. |
| `order_id` | BIGINT | No | FK → `fact_sales_order.order_id`; pedido original asociado. |
| `order_date_key` | INTEGER | No | FK → `dim_date.date_key`; fecha comercial heredada del pedido. |
| `shipped_date_key` | INTEGER | Sí | FK → `dim_date.date_key`; día de despacho por `LEFT JOIN`; `NULL` sin fecha o sin coincidencia en calendario local. |
| `delivered_date_key` | INTEGER | Sí | FK → `dim_date.date_key`; día de entrega por `LEFT JOIN`; `NULL` sin fecha o sin coincidencia en calendario local. |
| `channel_key` | INTEGER | No | FK → `dim_channel.channel_key`; heredada del pedido. |
| `customer_key` | INTEGER | No | FK → `dim_customer.customer_key`; heredada del pedido. |
| `store_key` | INTEGER | No | FK → `dim_store.store_key`; heredada del pedido, admite `-1`. |
| `province_key` | INTEGER | No | FK → `dim_province.province_key`; destino según dirección de envío del pedido. |
| `carrier` | VARCHAR | No | Transportista original; sin lista cerrada en DDL. |
| `tracking_number` | VARCHAR | Sí | Seguimiento original; el DW no impone unicidad. |
| `status` | VARCHAR | No | Estado original: `READY`, `SHIPPED`, `DELIVERED`, `CANCELLED`; independiente del estado del pedido. |
| `shipped_at` | TIMESTAMP | Sí | Fecha/hora original de despacho; se conserva ausencia de evento. |
| `delivered_at` | TIMESTAMP | Sí | Fecha/hora original de entrega; se conserva ausencia de evento. |
| `delivery_seconds` | BIGINT | Sí | Segundos entre despacho y entrega; `NULL` si falta cualquiera; no mide desde pedido ni se fuerza a positivo. |

## Cobertura de las 13 fuentes y atributos no exportados

«Omitido» significa no proyectado al DW, no eliminado del CSV original.
Los campos usados para unir pueden estar representados por claves técnicas sin
conservar su nombre original.

| Fuente `raw` | Representación final | Aplanados, reemplazados u omitidos |
|---|---|---|
| `address` | Ciudad/provincia de tienda y provincia del pedido; esta última se hereda a líneas, pagos y envíos. | `address_id` solo se conserva en tienda; `province_id` se resuelve a contexto de provincia. No se exportan `line1`, `line2`, `postal_code`, `country_code`, `created_at`; ciudad de envío tampoco. No hay dimensión dirección. |
| `channel` | `dim_channel`. | Se conservan los tres atributos de origen y se añade clave técnica. |
| `customer` | `dim_customer`. | Se omite `phone`; se añade clave técnica y miembro desconocido. |
| `nps_response` | `fact_nps_response`. | IDs de cliente/canal se resuelven a claves; se añade fecha de calendario. |
| `payment` | `fact_payment`. | Conserva los siete atributos originales; añade contexto del pedido, fecha y demora. |
| `product` | `dim_product`. | `category_id` se resuelve a nombres; se omite `created_at`; se añade clave técnica. |
| `product_category` | `dim_product.category` y `family`. | `category_id` y `parent_id` solo se usan en uniones; no se exportan IDs ni jerarquía completa. |
| `province` | `dim_province` y código en tienda. | Los tres atributos se conservan en dimensión; se añade clave técnica. |
| `sales_order` | `fact_sales_order` y contexto heredado por otros hechos. | IDs de dimensiones se resuelven a claves; `shipping_address_id` a provincia; `billing_address_id` y `currency_code` no se exportan. |
| `sales_order_item` | `fact_sales_order_item`. | `product_id` se resuelve a clave; añade contexto e indicador/importe de venta. |
| `shipment` | `fact_shipment`. | Conserva los siete atributos originales; añade contexto del pedido, fechas y duración. |
| `store` | `dim_store`. | Conserva ID, nombre y dirección; añade ubicación aplanada, clave y miembro sin tienda. |
| `web_session` | `fact_web_session`. | `customer_id` se resuelve a clave; añade fecha y duración. |

El DW no permite reconstruir direcciones completas ni consultar teléfono,
fecha de creación de producto, moneda por pedido o dirección de facturación.
La cobertura de una fuente no significa que todos sus atributos se exporten.

## Diferencias de implementación local y cloud

| Aspecto | DuckDB local | BigQuery / dbt |
|---|---|---|
| Enteros | `INTEGER` de 32 bits y `BIGINT` de 64 bits según las tablas. | `INT64` (también denominado `INTEGER`) para ambos. |
| Texto y booleanos | `VARCHAR`, `BOOLEAN`. | `STRING`, `BOOL`/`BOOLEAN`. |
| Dinero | `DECIMAL(12,2)`, conversión explícita al insertar. | `NUMERIC`, origen cargado con ese tipo; no impone automáticamente precisión `(12,2)`. |
| Fecha/hora | `DATE`, `TIMESTAMP` sin zona. | `DATE`, `DATETIME` del origen; no confundir con `TIMESTAMP` UTC de BigQuery. |
| Claves dimensionales | Numeración por ID de negocio en cinco dimensiones. | IDs de negocio como claves; miembros `-1` equivalentes. |
| Calendario | Intervalo histórico fijo. | Hasta el máximo evento incluido en staging. |
| Fuentes | Los 13 CSV históricos de `raw/`. | Histórico más lotes diarios con estado `complete`, mediante `UNION ALL` en staging de dirección, cliente, pedido, línea, pago, envío y sesión. Canal, producto, categorías, provincia, tienda y NPS solo usan histórico. |
| Restricciones | PK, FK, unicidad, nulabilidad y `CHECK` declarados en DDL; rechazan cargas inválidas. | Los modelos no imponen las restricciones del DDL local; contratos de pruebas dbt verifican integridad después de construir. Una prueba no equivale a rechazo transaccional al insertar. |
| Publicación | CSV históricos generados por `run_sql.py`. | Tablas de marts y resultados `kpi_*`, publicados para Power BI en `ecobottle_bi`; estos últimos no forman parte de las 12 exportaciones de este diccionario. |

Las nulabilidades y dominios documentados son el contrato esperado, no una
afirmación sobre el indicador físico `NULLABLE` de cada columna en BigQuery.
Las pruebas genéricas cubren unicidad, relaciones, obligatorios y dominios;
`warehouse_constraints.sql` cubre excepciones de cliente/tienda, email vacío,
cantidad y duración. Otros tests verifican finanzas, conservación de fuentes,
miembros desconocidos y sesiones. Su ejecución real en cloud requiere credenciales.

Los eventos opcionales fuera del calendario local pueden conservar fecha/hora
pero no clave de fecha por el `LEFT JOIN`; no interpretar siempre una clave
nula como ausencia de evento. Las fechas obligatorias usan uniones internas:
un origen fuera de alcance o sin correspondencia exige revisar conservación de
filas; no es una regla para descartar silenciosamente datos.

## Uso seguro y límites analíticos

- Para ventas totales, sumar `fact_sales_order.venta_neta` sin multiplicar pedidos.
  Para ventas por producto, usar `fact_sales_order_item.venta_neta`, rotulada
  sin IVA ni envío. Filtrar productos no reparte automáticamente totales de pedido.
- Antes de cruzar pagos, envíos o líneas entre sí, agregarlos al grano requerido
  (por ejemplo, una fila por pedido). Una unión directa puede multiplicar todas
  las medidas; contar pagos o envíos tampoco equivale a contar pedidos.
- Las fechas de pedido, pago y entrega responden preguntas diferentes. Elegir
  explícitamente el rol de calendario al analizar cada hecho.
- No sumar conteos distintos mensuales de clientes ni promediar tickets o NPS
  mensuales sin reconstruir numeradores y denominadores.
- No inferir canal comercial de `source`, personas únicas de sesiones anónimas,
  conversión sesión–pedido, ni producto/provincia de una respuesta NPS.
- Separar siempre el histórico de la extensión sintética diaria al conciliar
  con las cifras del README. No se definen aquí nuevas reglas de KPIs, filtros
  ni relaciones de Power BI pendientes de acuerdo.

## Comprobación documental

Para comprobar sin dependencias ni credenciales que cada columna exportada
aparece una sola vez y en el orden del CSV, ejecutar desde la raíz:

```bash
python3 - <<'PY'
import csv
import pathlib
import re

text = pathlib.Path("DICCIONARIO_DATOS.md").read_text()
sections = dict(re.findall(r"^### ((?:dim|fact)_\w+)\n(.*?)(?=^##|\Z)", text, re.M | re.S))
files = sorted(pathlib.Path("dw").glob("*.csv"))
assert set(sections) == {p.stem for p in files}
total = 0
for path in files:
    with path.open(newline="") as file:
        expected = next(csv.reader(file))
    actual = re.findall(r"^\| `(\w+)` \|", sections[path.stem], re.M)
    assert actual == expected, (path.stem, actual, expected)
    total += len(actual)
assert (len(files), total) == (12, 108)
print(f"Cobertura correcta: {len(files)} tablas, {total} columnas.")
PY
```

Esta comprobación verifica cobertura, no sustituye la revisión semántica frente
al SQL ni la auditoría del warehouse. No requiere regenerar CSV ni cargar cloud.
