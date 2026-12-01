# EcoBottle AR — informe comercial Power BI

**Estado:** cuatro páginas en PBIR, publicadas en Power BI Service y validadas con
capturas ([aceptación visual](#aceptación-visual)). La aceptación no se deduce de
las pruebas de esquema: se basa en las capturas del informe publicado.

**[Enlace público del informe](https://app.powerbi.com/view?r=eyJrIjoiODllOWFkMTktZWYzMC00OGU0LWFkM2EtYjczM2Q4ZTg3NmRhIiwidCI6IjNlMDUxM2Q2LTY4ZmEtNDE2ZS04ZGUxLTZjNWNkYzMxOWZmYSIsImMiOjR9)** («Publicar en la web»: acceso anónimo; los
datos son sintéticos, incluidos los clientes con correos `@example.net`).
Los datos llegan hasta la última fecha de lotes diarios **validados y publicados**
en BigQuery; el pie de cada página la muestra. Power BI la ve recién después de
actualizar el modelo en Service (ver [Datos diarios](#datos-diarios-y-actualización)).

## Historia y navegación

| Página | Pregunta | Visuales |
|---|---|---|
| **01 · Resumen** | ¿Cómo evoluciona el negocio? | Ventas, ticket, activos y NPS; series reales de ventas/actividad; desglose identificados/anónimos |
| **02 · Provincias** | ¿Dónde se concentran las ventas? | Ventas, pedidos, compradores y ticket; barras provinciales; tendencia de ticket |
| **03 · Productos** | ¿Qué producto lidera cada mes? | Selector de producto, ventas/unidades de líneas, serie mensual y ranking SQL con destaque |
| **04 · Satisfacción** | ¿Qué dicen nuestros clientes? | NPS, respuestas, promotores/detractores; tendencia y composición mensual de respuestas |

El prototipo inicial ya no forma parte de la navegación ni de la entrega.
Las series temporales son gráficos nativos, no tablas.
La tabla de ranking complementa la serie de producto.

Diseño: lienzo 1440 × 900, fondo claro, verde petróleo, tipografía Segoe UI,
tarjetas alineadas, pestañas numeradas, títulos en forma de pregunta y unidades junto a cada indicador. Todos los visuales son nativos: sin mapas online, imágenes
remotas, visuales de terceros ni dependencias de red para dibujar los gráficos.

## Abrir y publicar

1. Abrir `EcoBottle.pbip` en Power BI Desktop. La carpeta completa es necesaria:
   `EcoBottle.Report` y `EcoBottle.SemanticModel` se referencian en forma relativa.
   Desde Windows con WSL se abre por `\\wsl.localhost\Ubuntu\<ruta del repo>\powerbi`,
   o copiando la carpeta entera a Windows.
2. **Actualizar** con una identidad de Google con lectura en `ecobottle_bi` y
   `ecobottle_analytics` (las vistas leen esta última) y permiso para ejecutar
   consultas en el proyecto. Las 19 tablas son Import.
3. **Publicar** en un área de trabajo de Power BI Service. Service requiere una
   cuenta laboral o educativa (no admite cuentas personales como Gmail).
4. En Service, configuración del modelo semántico → **Credenciales del origen de
   datos** → Google BigQuery → iniciar sesión con OAuth2. No se necesita gateway.
   Sin credenciales, el informe muestra los datos de la publicación pero no actualiza.
5. Dar acceso al evaluador según la licencia disponible: compartir el informe o
   agregarlo al área de trabajo requiere Pro/PPU (o capacidad) para ambos;
   «Publicar en la web» lo hace público y anónimo, si el administrador lo permite.
   Probar el enlace con la cuenta del evaluador o en una ventana privada.

## Aceptación visual

Se valida el informe renderizado en Service contra la publicación de BigQuery que
importó. Las cifras de «Histórico», «2025» y «2026» **crecen con cada lote
validado**; las de «2024» (y las del «Corte original», que no se ofrece en el
selector) no cambian. Valores de la publicación `5136fe0d` (datos validados hasta
09/11/2026), obtenidos con `cloud/kpi_snapshot.py snapshot`:

| Contexto (período · canal · provincia) | Ventas | Pedidos | Compradores | Ticket | Activos | NPS |
|---|---:|---:|---:|---:|---:|---:|
| Histórico · Todos · Todas | 460,84 M | 12.598 | 4.794 | 36,58 K | 74,13 K | 30,0 |
| Histórico · ONLINE · Todas | 241,74 M | 6.758 | 2.597 | 35,77 K | 74,13 K | 24,0 |
| Histórico · Todos · BA | 162,22 M | 4.498 | 1.637 | 36,06 K | 74,13 K | 30,0 |
| 2024 · Todos · Todas (fijo) | 211,78 M | 6.092 | 2.061 | 34,76 K | 41,03 K | 26,6 |
| 2024 · OFFLINE · MZA (fijo) | 17,58 M | 518 | 196 | 33,94 K | 41,03 K | 39,9 |
| 2025 · Todos · Todas | 204,93 M | 5.606 | 2.964 | 36,55 K | 34,04 K | 33,9 |
| 2026 · Todos · Todas | 44,13 M | 900 | 900 | 49,04 K | 0,20 K | vacío |

En pantalla, con configuración en español, ventas se ven como `ARS 460.84 mill.`,
ticket `ARS 36.58 mil` y usuarios `74.13 mil`; el separador decimal depende de la
configuración regional.

Comprobaciones:

- **Cobertura:** entre oct 2025 y oct 2026 la serie de «Histórico» muestra un hueco
  (meses `sin datos`), no ceros; oct 2025 (1–7) y nov 2026 son meses `parcial`. Las
  series mensuales usan «Mostrar elementos sin datos» (`showAll`): el eje llega al
  último mes del período aunque ese mes no tenga valor, como el NPS de 2026.
- **NPS:** los lotes diarios no traen encuestas: «Histórico» conserva 30,0 y
  3.083 respuestas; «2026» queda vacío. La página 04 indica la fecha de las encuestas.
- **2025:** 4.906 pedidos de ene–sep del corte original + 700 de los lotes de octubre.
- **Pie de página:** «Datos validados hasta 09/11/2026 · publicados …».
- **Selector:** 2024, 2025, 2026 e Histórico; «Corte original» no aparece.

### Resultado en Power BI Service (01/12/2026, paso 6.1)

Modelo publicado desde `ecobottle_bi` (publicación `5136fe0d`); actualización desde
Service completada en 14 s y actualización programada diaria activa tras el
reemplazo. El enlace público muestra la misma versión.

| Comprobación | Resultado | Evidencia |
|---|---|---|
| Tarjetas de 2024, 2025, 2026 e Histórico | Coinciden con la tabla de arriba; 2026 con NPS «(En blanco)», no cero | `service-14`, `service-15` |
| Selector y pie | 2024 · 2025 · 2026 · Histórico, sin «Corte original»; «Datos validados hasta 09/11/2026» | `service-14` |
| Series del Histórico | 35 meses sin desplazamiento; hueco oct 2025–oct 2026; nov 2026 visible como punto | `service-14`, `service-17`, `service-18` |
| Serie de 2026 | ene–oct vacíos, nov 2026 con datos | `service-15` |
| NPS | Eje hasta nov 2026, sin valores después de sep 2025; pie «Encuestas NPS hasta 30/09/2025» | `service-16` |
| Ranking | nov 2026 y oct 2025 encabezan el ranking; destaque del producto elegido | `service-18` |

Advertencia de lectura: los meses `parcial` comparan pocos días con meses completos.
Oct 2025 tiene 7 días de lotes y la actividad web cae casi a cero (los lotes solo
generan sesiones los domingos); nov 2026 suma 44,13 M en 9 días porque los lotes
generan 100 pedidos diarios. No son tendencias del negocio.

### Resultado en Power BI Service (30/11/2026, antes del paso 6.1)

Informe `EcoBottle` publicado en el área de trabajo **EcoBottle AR**; credenciales
OAuth2 de Google BigQuery configuradas y actualización a petición **completada**
en 17 s ([captura](evidencias/service-00-actualizacion-bigquery.jpg)).

| Comprobación | Resultado | Evidencia |
|---|---|---|
| Seis contextos de la tabla en 01 · Resumen | Coinciden todas las tarjetas e identificados/anónimos | `service-01` a `service-06` |
| Activos no cambia con canal/provincia | 73,83 K con ONLINE y con BA | `service-04`, `service-05` |
| 02 · Provincias, histórico | Tarjetas iguales; barras exactas: 142.699.252,5 / 89.535.175,5 / 87.547.407 / 62.628.801 | `service-07` |
| 03 · Productos, Classic A Bottle | 147,17 M y 12.498 unidades; ranking con ambos productos por mes | `service-08` |
| 04 · Satisfacción | Histórico 30,0 / 3.083 / 1.428 / 503; SF no cambia el NPS; OFFLINE 40,9 | `service-09`, `service-10` |
| Destaque del producto en el ranking | Defecto inicial: todas las filas con el color por defecto. Corregido en `dashboard.py` (selector por fila) y republicado: el producto elegido en verde, el resto en gris | `service-11` |
| Enlace público («Publicar en la web») | Abre sin sesión en 01 · Resumen, histórico, con las mismas cifras | `service-12` |

Desktop: [01 · Resumen histórico](evidencias/desktop-01-resumen-historico.png).

Al guardar, Desktop reescribe los PBIR: actualiza esquemas, quita propiedades y
guarda como valores por defecto la página activa y el producto elegido. Antes de
publicar, dejar el informe en 01 · Resumen con Histórico · Todos · Todas y
Classic A Bottle. No commitear esa reescritura: los archivos del repo son los del
generador (`build_project.py --check`).

## Fuente y correspondencia con la consigna

**Fuente acordada: BigQuery, modo Import**, proyecto `marketing-513302`,
dataset `ecobottle_bi`, ubicación US. Parámetros `BigQueryProject` y
`BigQueryDataset` en Administrar parámetros. `ecobottle_bi` es la publicación
atómica del pipeline: las tablas `kpi_*` y `kpi_publication` se reemplazan juntas en
una transacción, y las dimensiones y hechos son vistas sobre `ecobottle_analytics`.

Hay dos capas, ambas funcionales:

- **Warehouse estrella:** las doce tablas `dim_*`/`fact_*`, seis dimensiones y
  seis hechos, con las 108 columnas del [diccionario](../DICCIONARIO_DATOS.md).
  El detalle se conserva en el modelo para inspección técnica, fuera del informe comercial.
- **Resultados SQL precalculados:** seis tablas `kpi_*` para los 75 contextos
  del catálogo (60 visibles) y `kpi_publication` con la fecha de los datos;
  permiten mostrar distintos, cocientes y ranking sin recalcularlos en Power BI.

El DER de `assets/DER.png` describe las trece tablas **de origen**, no el esquema
estrella ni esta capa de presentación. El modelo Power BI conserva las
dimensiones/hechos y agrega resultados de presentación: no sustituye el DW con
una colección decorativa de tablas.

**Diferencia de fuente respecto de la consigna literal:** esta pide CSV de `DW`.
Se mantiene la adaptación acordada a BigQuery; importar el equivalente cloud del
warehouse no convierte esa fuente en una lectura de los CSV locales. No afirmar
cumplimiento literal de ese punto ni cambiarlo silenciosamente.

Las vistas de hechos solo exponen los días publicados (histórico más lotes
validados) y el calendario llega hasta la fecha publicada; Power Query ya no filtra
fechas. Las dimensiones provienen del estado cloud vigente y pueden conservar
miembros sin actividad publicada, por ejemplo clientes de un lote aún no validado.

## Relaciones y fechas

- Cinco relaciones activas 1 → muchos desde `kpi_contexts`.
- Veintinueve relaciones desde dimensiones a hechos; tres fechas de evento
  de pagos/envíos quedan inactivas para evitar rutas ambiguas.
- `dim_product[product_id]` filtra `kpi_products[product_id]` y las líneas del DW,
  **no** `kpi_ranking`. No existen relaciones entre hechos en el modelo BI.
- Total: 35 relaciones, filtro unidireccional.
- Calendario `dim_date` marcado como tabla de fechas; `date_value` único.
- Columnas técnicas ocultas y `summarizeBy: none`; fecha/hora automática
  desactivada y medidas implícitas desalentadas.

El warehouse conserva sus FK entre hechos en el DDL. No es necesario replicar
esas rutas en el informe para mantenerlas como controles de integridad del DW.

## DAX permitido: lectura y presentación, no negocio

La excepción autorizada por el usuario el 30/11/2026 permite 16 medidas de
lectura, incluida la etiqueta del contexto activo:

```dax
IF (
    HASONEVALUE ( kpi_contexts[context_id] )
        && COUNTROWS ( kpi_sales ) = 1,
    SELECTEDVALUE ( kpi_sales[ventas_ars] ),
    BLANK ()
)
```

El conteo solo verifica que existe una fila; no es un KPI nuevo. Las medidas
rechazan contextos múltiples, filas duplicadas aunque tengan igual valor y
niveles mezclados. Conservan cero y NULL. No hay SUM, AVERAGE, DIVIDE, RANKX
ni distintos de negocio en medidas.

Una medida adicional, `Color producto ranking`, solo elige un color según el
producto seleccionado. También exige un contexto y una fila reales: sin esa
guarda, las consultas de formato pueden generar combinaciones inexistentes.
No elimina competidores ni calcula posiciones.

Los seis relatos comerciales y la etiqueta del contexto activo son textos
precalculados fuera de Power BI. Solo se seleccionan por `context_id`; no
calculan métricas. Estas medidas quedan en el modelo por compatibilidad; ninguna página las muestra.

## Alcance de filtros

- Resumen: tres selectores sincronizados, **selección única** de período,
  canal y provincia. La combinación identifica un contexto.
- Tarjetas: nivel `total`. Series: `month`. Provincias: `province`.
- Producto: por defecto `Classic A Bottle`; tarjetas de líneas usan `product`,
  la serie `month_product`. El ranking conserva todos los competidores.
- Actividad solo cambia con período, no con canal/provincia.
- NPS cambia con período/canal, no provincia/producto. Se muestra como índice
  −100 a 100, no porcentaje.
- Seleccionar puntos de gráficos no modifica tarjetas ni otros gráficos:
  evita presentar totales precalculados como un filtro nuevo no soportado.

No se ofrecen fechas libres ni multiselección de canales/provincias en los
resúmenes: requieren nuevos resultados SQL. El filtro de período ofrece 2024,
2025, 2026 e Histórico (acumulado hasta la última fecha validada); los meses se
observan en las series.

## Datos diarios y actualización

- **Qué entra:** un lote diario entra a los KPI recién cuando está cargado
  (`complete`) y conciliado (`daily_validations` con la misma huella). Un lote
  fallido o reprocesado con otra huella no cambia ninguna cifra.
- **Cuándo cambia BigQuery:** el workflow reconstruye la capa KPI después de validar,
  la verifica y la publica en `ecobottle_bi` en una sola transacción; si algo falla,
  queda la publicación anterior.
- **Cuándo cambia el informe:** el modo Import guarda una copia. Hace falta
  **actualizar el modelo semántico en Service**; lo recomendado es una actualización
  programada diaria después del pipeline (el cron corre 06:17 UTC; programar
  ~09:00 UTC / 06:00 ART; **configurada el 01/12/2026: diaria 09:00 UTC, aviso de
  error al propietario**, [captura](evidencias/service-13-actualizacion-programada.jpg)).
  Requiere credenciales OAuth2 de Google vigentes en el
  modelo y licencia Pro (o capacidad) después de la prueba. El enlace público puede
  tardar alrededor de una hora más en mostrar la actualización.
- **Qué fecha se muestra:** el pie lee `kpi_publication[etiqueta]`, un texto
  precalculado en BigQuery. Service muestra además, en su encabezado, cuándo se
  actualizó el modelo.

## Rendimiento y actualización

Las 19 particiones son Import. Interactuar con los filtros no consulta BigQuery;
las pruebas del motor registraron cero consultas DirectQuery. La lectura de
miles de valores de presentación tardó 24–40 ms en las consultas de prueba;
**esto no mide el tiempo de apertura ni de renderizado completo del informe**.

La primera carga y **Actualizar** sí leen BigQuery y pueden facturar consultas.
No ejecutan dbt, no reconstruyen contextos y no actualizan automáticamente el
informe al abrir. Conservar la caché local `.pbi/` permite que Desktop reutilice
su estado donde lo soporte; no se elimina ni se versiona.

Para cambiar métricas/contextos, seguir `METRICAS.md`, regenerar seed y construir
dbt antes de actualizar. El informe está publicado en Power BI Service sin
actualización programada; el acceso del evaluador depende de la licencia.

La identidad de Google necesita permisos de lectura de las tablas y ejecución
de consultas en el proyecto de facturación. Credenciales, OAuth, ADC y claves
no se guardan en estos archivos. El MCP se ejecuta en Windows y se registró en
OpenCode desde WSL; su configuración contiene rutas personales, no credenciales.

## Comprobaciones y reproducción

```bash
python3 powerbi/build_project.py --check
python3 -m unittest discover -s tests -v
```

El generador incluye `dashboard.py` para presentación y `warehouse.py` para leer
el contrato del diccionario. Sin parámetros crea ausentes/idénticos y **rechaza
sobrescribir cambios**. Para una salida nueva:

```bash
python3 powerbi/build_project.py --output /ruta/nueva/EcoBottle
```

Para actualizar generados existentes, `--baseline <copia-previa>` solo permite
escritura si cada archivo coincide con ese respaldo; se comprueba todo antes de
escribir. No utilizarlo para descartar ediciones del usuario.

Las consultas de [validacion.dax](validacion.dax) se pueden ejecutar en la vista
de consultas DAX de Desktop. Son diagnósticos; no son medidas de negocio del
informe.

La integración con Looker Studio se retiró del repositorio; no se cambiaron IAM, schedules ni recursos cloud.
