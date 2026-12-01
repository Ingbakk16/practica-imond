# EcoBottle AR — informe comercial Power BI

**Estado:** cuatro páginas en PBIR, publicadas en Power BI Service y validadas con
capturas ([aceptación visual](#aceptación-visual)). La aceptación no se deduce de
las pruebas de esquema: se basa en las capturas del informe publicado.

**[Enlace público del informe](https://app.powerbi.com/view?r=eyJrIjoiODllOWFkMTktZWYzMC00OGU0LWFkM2EtYjczM2Q4ZTg3NmRhIiwidCI6IjNlMDUxM2Q2LTY4ZmEtNDE2ZS04ZGUxLTZjNWNkYzMxOWZmYSIsImMiOjR9)** («Publicar en la web»: acceso anónimo; los
datos son sintéticos, incluidos los clientes con correos `@example.net`).
No hay actualización programada: los datos son los de la última actualización
manual en Service.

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
2. **Actualizar** con una identidad de Google con lectura en `ecobottle_analytics`
   y permiso para ejecutar consultas en el proyecto. Las 18 tablas son Import.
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

Se valida el informe renderizado en Service con estos valores, calculados por
`kpi_*` y verificados en BigQuery por `cloud/verify_kpis.py`. Las capturas se
guardan en [`evidencias/`](evidencias/). En pantalla, con configuración en español,
ventas se ven como `ARS 382.41 mill.`, ticket `ARS 34.77 mil`, usuarios `73.83 mil`
y NPS `30.0` (índice −100 a 100); el separador decimal depende de la configuración
regional.

| Contexto (período · canal · provincia) | Ventas | Pedidos | Compradores | Ticket | Activos | NPS |
|---|---:|---:|---:|---:|---:|---:|
| Histórico · Todos · Todas | 382,41 M | 10.998 | 3.194 | 34,77 K | 73,83 K | 30,0 |
| 2024 · Todos · Todas | 211,78 M | 6.092 | 2.061 | 34,76 K | 41,03 K | 26,6 |
| 2025 (ene–sep) · Todos · Todas | 170,63 M | 4.906 | 2.264 | 34,78 K | 33,94 K | 33,9 |
| Histórico · ONLINE · Todas | 227,01 M | 6.458 | 2.297 | 35,15 K | 73,83 K | 24,0 |
| Histórico · Todos · BA | 142,70 M | 4.098 | 1.237 | 34,82 K | 73,83 K | 30,0 |
| 2024 · OFFLINE · MZA | 17,58 M | 518 | 196 | 33,94 K | 41,03 K | 39,9 |

Comprobaciones por página:

- **01 · Resumen:** las seis filas anteriores; series mensuales con 21 meses en
  el histórico. Activos no cambia con canal ni provincia.
- **02 · Provincias:** histórico por provincia: BA 142,70 M, CBA 89,54 M,
  SF 87,55 M, MZA 62,63 M.
- **03 · Productos:** histórico de `Classic A Bottle`: 147,17 M y 12.498 unidades;
  líneas totales 309,89 M y 23.545 unidades. Ranking de enero de 2024: 1.º
  Sport B Bottle 7,71 M, 2.º Classic A Bottle 5,24 M; el producto elegido se
  destaca sin quitar competidores.
- **04 · Satisfacción:** histórico 3.083 respuestas, 1.428 promotores, 503
  detractores; NPS no cambia con provincia.
- **Sin datos:** ningún contexto del catálogo carece de ventas o respuestas.
  Ticket y NPS vacíos se comprueban en `cloud/tests/test_kpi_models.py`
  (contexto vacío: ticket NULL, no cero) y con `validacion.dax` en Desktop
  (sin contexto o sin filas, las medidas devuelven BLANK).

### Resultado en Power BI Service (30/11/2026)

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
dataset `ecobottle_analytics`, ubicación US. Parámetros `BigQueryProject` y
`BigQueryDataset` en Administrar parámetros.

Hay dos capas, ambas funcionales:

- **Warehouse estrella:** las doce tablas `dim_*`/`fact_*`, seis dimensiones y
  seis hechos, con las 108 columnas del [diccionario](../DICCIONARIO_DATOS.md).
  El detalle se conserva en el modelo para inspección técnica, fuera del informe comercial.
- **Resultados SQL precalculados:** seis tablas `kpi_*` para los 45 contextos
  acordados; permiten mostrar distintos, cocientes y ranking sin recalcularlos
  en Power BI.

El DER de `assets/DER.png` describe las trece tablas **de origen**, no el esquema
estrella ni esta capa de presentación. El modelo Power BI conserva las
dimensiones/hechos y agrega resultados de presentación: no sustituye el DW con
una colección decorativa de tablas.

**Diferencia de fuente respecto de la consigna literal:** esta pide CSV de `DW`.
Se mantiene la adaptación acordada a BigQuery; importar el equivalente cloud del
warehouse no convierte esa fuente en una lectura de los CSV locales. No afirmar
cumplimiento literal de ese punto ni cambiarlo silenciosamente.

El detalle de hechos y el calendario se acotan en Power Query al histórico
01/01/2024–30/09/2025, por su fecha de negocio. No se cambian importes ni reglas.
Las dimensiones provienen del estado cloud vigente y pueden conservar miembros
sin actividad histórica: por ejemplo, más clientes que el snapshot local.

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
resúmenes: requieren nuevos resultados SQL. El filtro de período ofrece Histórico,
2024 y 2025 ene–sep; los meses se observan en las series.

## Rendimiento y actualización

Las 18 particiones son Import. Interactuar con los filtros no consulta BigQuery;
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
