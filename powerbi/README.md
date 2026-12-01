# EcoBottle AR — informe comercial Power BI

**Estado:** cuatro páginas preparadas en PBIR; modelo cargado y probado en
Power BI Desktop mediante el servidor oficial de Microsoft. La presentación
visual completa está **no aceptada en Desktop** hasta aplicar los archivos PBIR
actualizados e inspeccionar las páginas. No confundir validación del motor con
una captura del informe renderizado.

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

## Qué hacer en el Desktop que ya está abierto

1. Si aparece **Aplicar cambios externos**, aplicarlos para leer las nuevas páginas.
2. Si el aviso no aparece, volver a abrir `EcoBottle.pbip`. No guardar una versión
   vieja del informe encima de los PBIR nuevos. Si hay cambios propios sin guardar,
   conservarlos antes en otra carpeta.
3. Si se requiere, usar **Actualizar**. El modelo de la sesión conectada ya cargó
   las 18 tablas; una copia en otra ubicación puede necesitar su propia carga.
4. Revisar las cuatro páginas, formatos, selectores y destaque del ranking. Guardar
   después de confirmar que se está viendo la versión nueva.

Desde Windows/WSL la carpeta usada en esta sesión es:

```text
\\wsl.localhost\Ubuntu\home\ingmar\orca\workspaces\practica-imond\Dashboard\powerbi
```

También se puede copiar toda la carpeta a Windows. Nunca copiar solo el `.pbip`:
necesita `EcoBottle.Report` y `EcoBottle.SemanticModel`. Las referencias entre
estos artefactos son relativas.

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
dbt antes de actualizar. No hay publicación en Power BI Service ni refresh
programado configurado; no se asumen licencias ni acceso del evaluador.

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
