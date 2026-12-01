# BigQuery con dbt: histórico y lotes diarios

**Destino del dashboard: [Power BI](../powerbi/README.md)**. dbt construye los KPI
en `ecobottle_analytics`; el workflow los verifica, publica de forma atómica
en `ecobottle_bi` y verifica esa publicación. El modelo Import lee `ecobottle_bi`
al actualizarse en Power BI Service.

Este circuito conserva la práctica local. Genera la base original con semilla 42, valida los CSV, carga las 13 fuentes una sola vez y construye las seis dimensiones y seis hechos con dbt Core. Admite lotes diarios manuales y programación (ver fase 4 abajo). Después ejecuta `verify_kpis.py`, de solo lectura: cantidad de filas de cada tabla `kpi_*`, referencias históricas (ventas, enero de 2024, productos, actividad y NPS total y por canal), validación de lotes y fecha esperada en runs programados.

## 1. Preparar el proyecto una sola vez

Realizar estos pasos con una cuenta administradora propia, en Google Cloud Console / Cloud Shell. El workflow no crea cuentas, permisos ni datasets por su cuenta.

1. Elegir el proyecto y confirmar en **Billing → My projects** que está vinculado al Free Trial. Registrar la fecha de vencimiento del crédito; USD 300 de prueba no es una franquicia permanente.
2. Usar BigQuery **on-demand**, sin reservas. Crear un presupuesto pequeño con alertas y configurar una cuota diaria de consultas acorde a la demo. Las alertas no detienen el gasto; el límite de bytes por consulta tampoco limita almacenamiento ni el total mensual.
3. Elegir una ubicación (por defecto `US`) y usarla en los cuatro datasets y en GitHub. No cambiar la ubicación después de cargar tablas.

En Cloud Shell, reemplazar el valor del proyecto:

```bash
export PROJECT_ID="tu-project-id"
export BQ_LOCATION="US"
gcloud config set project "$PROJECT_ID"
export PROJECT_NUMBER="$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')"

gcloud services enable bigquery.googleapis.com iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com

bq --location="$BQ_LOCATION" mk --dataset "$PROJECT_ID:ecobottle_raw"
bq --location="$BQ_LOCATION" mk --dataset "$PROJECT_ID:ecobottle_analytics"
bq --location="$BQ_LOCATION" mk --dataset "$PROJECT_ID:ecobottle_ops"
bq --location="$BQ_LOCATION" mk --dataset "$PROJECT_ID:ecobottle_bi"     # publicación para Power BI

gcloud iam service-accounts create ecobottle-actions --display-name="EcoBottle GitHub Actions"
export SERVICE_ACCOUNT="ecobottle-actions@$PROJECT_ID.iam.gserviceaccount.com"

gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:$SERVICE_ACCOUNT" --role="roles/bigquery.jobUser"
```

En **BigQuery → cada dataset → Sharing / Permissions**, agregar esa cuenta de servicio con **BigQuery Data Editor** (`roles/bigquery.dataEditor`) en **cada uno de los cuatro datasets**, no en todo el proyecto. Necesita crear vistas/tablas y leer/escribir las fuentes y el marcador de carga. No otorgar Owner ni BigQuery Admin a la cuenta del workflow.

## 2. Autenticación de GitHub sin clave privada

Crear un pool/provider dedicado. La condición siguiente usa los IDs numéricos de `Ingbakk16/practica-imond` y de su propietario, y admite solo `main` y `feature/big-query`. Si se transfiere el repositorio, revisar los IDs y la condición; no quitarla para resolver errores.

```bash
gcloud iam workload-identity-pools create github-ecobottle \
  --location=global --display-name="GitHub EcoBottle"

gcloud iam workload-identity-pools providers create-oidc github \
  --location=global --workload-identity-pool=github-ecobottle \
  --issuer-uri="https://token.actions.githubusercontent.com" \
  --attribute-mapping="google.subject=assertion.sub,attribute.repository_id=assertion.repository_id" \
  --attribute-condition="assertion.repository_owner_id == '144849991' && assertion.repository_id == '1398809175' && (assertion.ref == 'refs/heads/main' || assertion.ref == 'refs/heads/feature/big-query')"

gcloud iam service-accounts add-iam-policy-binding "$SERVICE_ACCOUNT" \
  --role="roles/iam.workloadIdentityUser" \
  --member="principalSet://iam.googleapis.com/projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/github-ecobottle/attribute.repository_id/1398809175"
```

No descargar archivos de clave de la cuenta de servicio. El action `google-github-actions/auth` crea credenciales temporales ignoradas por Git; los artifacts no incluyen esos archivos. La configuración IAM puede tardar unos minutos en propagarse.

## 3. Configurar GitHub

En **Settings → Environments**, crear el environment **`bigquery`**. Restringir sus ramas de despliegue a `main` y `feature/big-query`; agregar aprobación manual si se desea.

Agregar estas **environment variables**, que son identificadores de configuración, no claves privadas:

| Variable | Valor |
|---|---|
| `GCP_PROJECT_ID` | El ID del proyecto, no el número. |
| `BQ_LOCATION` | La ubicación elegida, por ejemplo `US`. |
| `GCP_SERVICE_ACCOUNT` | `ecobottle-actions@PROJECT_ID.iam.gserviceaccount.com` |
| `GCP_WORKLOAD_IDENTITY_PROVIDER` | `projects/PROJECT_NUMBER/locations/global/workloadIdentityPools/github-ecobottle/providers/github` |

El workflow solo admite el repositorio original y esas ramas. No se dispara en pull requests, no corre SQL cloud desde forks y no agrega permisos OIDC al workflow local de fase 1.

## 4. Ejecutar y comprobar

Una vez integrado el workflow en la rama predeterminada, abrir **Actions → Build BigQuery warehouse → Run workflow** y seleccionar una rama autorizada. GitHub requiere que un workflow manual exista en la rama predeterminada para mostrar el botón. No hay ejecución por push; el cron está desactivado hasta su habilitación explícita (ver fase 4).

Orden de ejecución:

1. Instalar dependencias cloud fijadas y ejecutar tests offline del loader.
2. Generar CSV temporales con semilla 42 y validarlos. Comprobar igualdad byte a byte con `raw/` para asegurar una referencia histórica idéntica.
3. Reconstruir y auditar el warehouse DuckDB en el runner descartable.
4. Autenticar, cargar o reconocer la inicialización histórica y ejecutar `dbt build`.
5. Comparar BigQuery con DuckDB: diez conteos de tablas y KPIs mensuales por canal, producto, fuente/dispositivo y NPS. Los importes se comparan como decimales, no como flotantes; ticket, duración promedio y NPS pueden derivarse de los numeradores y denominadores conciliados.

El artifact **`bigquery-diagnostics`** conserva logs, resumen, `manifest.json` y `run_results.json` de dbt durante siete días, incluso ante fallos no cancelados. Los scripts Python informan bytes procesados por sus consultas; dbt registra sus resultados y los jobs pueden revisarse en BigQuery Job history. La concurrencia del workflow impide dos cargas simultáneas de esta demo.

**Comprobación después de corregir errores de acceso o SQL:** ejecutar primero el workflow con `daily_date` vacío. Un resultado verde debe implicar que carga, `dbt build` y conciliación terminaron sin errores (el shell ahora usa `pipefail`, para que `tee` no oculte fallos). Ejecutarlo por segunda vez y confirmar en `load.log` que el bootstrap histórico se omite. Solo después probar una fecha diaria. Los runs anteriores a esta corrección podían figurar verdes aunque los comandos cloud fallaran: no constituyen aceptación de la fase 2.

No hay publicación atómica de todo el warehouse: si dbt falla, corregir y volver a construir antes de consumirlo. Consultar las fuentes publicadas solo después de las validaciones.

## 5. Reintentos y protección de los datos

`cloud/load_historical.py` guarda en `ecobottle_ops.historical_bootstrap` los checksums y conteos de origen, un fingerprint conjunto y el estado de la carga.

- Mismo fingerprint y estado `complete`: omitir toda escritura en las fuentes. dbt y conciliación sí vuelven a ejecutarse.
- Mismo fingerprint y estado `loading`: repetir únicamente la inicialización incompleta, reemplazando sus 13 tablas. La fase diaria futura no debe comenzar hasta que el bootstrap esté completo.
- Fingerprint diferente, estado inesperado o tablas raw sin marcador: detenerse sin sobrescribirlas. Investigar el origen del conflicto; no borrar el marcador para forzar una carga.
- Si falla una tabla o su conteo, no marcar el bootstrap como completo. Si dbt falla después de cargar, el reintento no vuelve a cargar las fuentes.

La marca completa identifica el archivo cargado, no verifica por sí sola cada valor remoto en cada reintento. Los tests dbt y la conciliación detectan discrepancias posteriores; no se reparan fuentes automáticamente. El loader no es un comando de restauración ni un reseteo y nunca debe usarse para eliminar datos diarios.

## 6. Desarrollo local opcional

Usar Python 3.12 en un entorno virtual separado del circuito de práctica:

```bash
python3.12 -m venv .venv-cloud
source .venv-cloud/bin/activate
pip install -r cloud/requirements.txt
python -m unittest discover -s cloud/tests -v

export GCP_PROJECT_ID="tu-project-id"
export BQ_LOCATION="US"
export BQ_MAX_BYTES_BILLED="1000000000"
export DBT_SEND_ANONYMOUS_USAGE_STATS="false"
dbt parse --project-dir dbt --profiles-dir dbt
```

Los tests offline y `dbt parse` no necesitan autenticación. Para ejecutar consultas localmente, usar `gcloud auth application-default login` con una cuenta autorizada, sin exportar claves al repositorio. **Los siguientes comandos escriben en BigQuery y pueden consumir crédito**:

```bash
export GENERATED_RAW="$(mktemp -d)"
python generator/generate_raw.py --seed 42 --out "$GENERATED_RAW"
python generator/validate_raw.py --dir "$GENERATED_RAW"
python cloud/load_historical.py --dir "$GENERATED_RAW"
dbt build --project-dir dbt --profiles-dir dbt
```

Para conciliar: `python cloud/reconcile.py --database /ruta/a/warehouse.duckdb`, usando una base histórica ya construida y validada. El script abre DuckDB en modo solo lectura. La conciliación histórica deja de ser una referencia de totales válida cuando se agreguen lotes diarios; adaptarla por alcance histórico en la fase siguiente, no modificar los CSV de referencia.

## Decisiones del modelo

- Staging usa vistas sobre fuentes con esquemas explícitos del loader; no se autodetectan importes ni IDs.
- Los IDs numéricos de origen son las claves estables de las dimensiones; no se recalculan con `ROW_NUMBER()`. Se conservan `*_id`, `*_key` y las filas `-1` de la práctica.
- Las seis dimensiones y los seis hechos se reconstruyen como tablas. `dim_date` llega hasta la última fecha de actividad de pedidos, sesiones, respuestas, pagos, despachos o entregas, sin usar la fecha de hoy como límite histórico.
- Pagos y envíos conservan su propio grano y comparten las dimensiones del pedido; no se suman como ventas. Ver [supuestos del modelo](../README.md#datos-y-reglas-principales). La conciliación incluye conteos y métricas de ambos hechos; su ejecución real en BigQuery debe verificarse después de desplegarlos.
- Los horarios sin zona del origen permanecen como `DATETIME` de Argentina. No convertirlos implícitamente en timestamps UTC. Importes: `NUMERIC` de BigQuery; los valores conservan los centavos del origen.
- Los tests dbt controlan las relaciones (BigQuery no aplica FK), unicidad, nulos, estados, puntajes, importes, miembros anónimos y conservación de filas.
- No se necesitan buckets, streaming, dbt Cloud, modelos incrementales ni servicios de IA. Algunas dependencias del adaptador dbt incluyen clientes de otros servicios, pero este proyecto no los utiliza ni necesita habilitar sus APIs.

## KPIs parametrizados (sin publicación)

La [capa de métricas](../METRICAS.md#kpis-parametrizados-en-bigquery) calcula
ventas, pedidos, ticket, compradores, sesiones, usuarios identificados, duración,
productos, NPS y ranking con el mismo contrato local. Los KPIs finales se
calculan en SQL sobre los marts de dbt, no en BI.

```bash
GCP_PROJECT_ID=demo-project python cloud/metricas.py --start 2024-01-01 --end 2024-01-31 --channel ONLINE --province BA --province CBA --product 2
```

El modo predeterminado solo prepara SQL/parámetros sin cliente ni conexión.
`--execute` habilita seis SELECT con ADC y los límites de `Config`, sin cargar,
materializar ni publicar resultados. El límite de bytes es por consulta, no por
la ejecución completa. Las consultas separadas no garantizan un snapshot común:
validar contra un warehouse estable, sin cargas/reconstrucciones concurrentes.
Las pruebas de paridad son offline; la aceptación real sigue pendiente.

## Tablas `kpi_*` para Power BI

`dbt build` carga el seed `kpi_context_catalog` (75 contextos, generado desde
`metrics/contextos.json`) y materializa en `ecobottle_analytics` los días
publicables (`kpi_covered_days`), `kpi_contexts`, `kpi_months`, las cinco familias
`kpi_*` y `kpi_publication`, con sus pruebas. Ver el contrato en
[METRICAS.md](../METRICAS.md#catálogo-de-contextos-y-tablas-kpi_-en-bigquery).

Un lote diario **solo entra a los KPI cuando está validado**: `complete` en
`daily_batches` y la misma huella en `daily_validations`. El orden del workflow es:

1. cargar los lotes y reconstruir dbt completo (los hechos incluyen el lote cargado,
   que `reconcile_daily.py` necesita; los KPI todavía no);
2. conciliar el histórico y cada lote, y marcarlo validado;
3. **reconstruir solo la capa KPI** (`build_dbt.py --select "kpi_context_catalog+ kpi_covered_days+"`),
   ahora con los lotes recién validados;
4. `verify_kpis.py` sobre `ecobottle_analytics` (control previo);
5. `publish_kpis.py`: copia las siete tablas a **`ecobottle_bi` en una sola
   transacción** y refresca las vistas de dimensiones y hechos filtradas por los
   días publicados. Si cualquier paso anterior o la transacción falla, Power BI
   sigue viendo la publicación anterior completa;
6. `verify_kpis.py --dataset ecobottle_bi` sobre lo publicado.

`verify_kpis.py` conserva las referencias exactas del «Corte original» y de 2024, y
controla que «Histórico» = corte original + lotes, «2025» = ene–sep original +
lotes de 2025 y «2026» = sus lotes; que los lotes no sumen NPS; y que todas las
tablas compartan `datos_hasta`. `publish_kpis.py` además rechaza publicar una capa
KPI construida antes de la última validación.

Para medir el efecto de un lote, `cloud/kpi_snapshot.py` guarda los totales
publicados por contexto, calcula el efecto esperado desde los CSV del lote y compara.
Es de solo lectura y empareja los contextos por etiqueta, no por ID:

```bash
python cloud/kpi_snapshot.py snapshot --dataset ecobottle_bi --out P0.json  # totales publicados
python cloud/kpi_snapshot.py expected --dir <lote> --out E.json            # efecto esperado del lote
python cloud/kpi_snapshot.py compare P0.json P1.json --expected E.json      # aceptación del lote
python cloud/kpi_snapshot.py compare P1.json P2.json                        # un reproceso no cambia nada
```

**Evidencia real (01/12/2026, Cloud Shell, mismos pasos que el workflow):** creado
`ecobottle_bi` con Data Editor para la cuenta del workflow. Publicación base
`a8defcbf` con los 15 lotes existentes (datos hasta 08/11/2026). Lote
2026-11-09 (semilla 42, 100 pedidos, todos de tienda): dbt `PASS=212` y capa KPI
`PASS=33`, conciliado y publicado como `5136fe0d`; `kpi_snapshot.py compare` dio
**ACCEPTED** en los 75 contextos: «Histórico» y «2026» +100 pedidos y
+ARS 4.719.000,00 (BA +16 y +ARS 646.140,00; ONLINE sin cambios), «2024»,
«2025» y «Corte original» idénticos, ticket recalculado y NPS sin cambios (2026
vacío). Reproceso con la misma fecha y semilla: la carga no escribió filas y la
comparación dio **ACCEPTED** sin diferencias. Evidencia en `~/evidence-61/` de
Cloud Shell.

## Ranking mensual parametrizado (sin publicación)

La [capa de métricas](../METRICAS.md#ranking-mensual-en-bigquery) incluye ranking
mensual con fecha, canal, provincia, top N y producto como destacado.
Se calcula sobre el warehouse, no en la herramienta de BI.

```bash
GCP_PROJECT_ID=demo-project python cloud/ranking_mensual.py --start 2024-01-01 --end 2024-01-31 --channel ONLINE --province BA --top-n 5
```

Por defecto solo imprime SQL y parámetros, sin cliente, autenticación ni consulta
remota. `--execute` habilita dos SELECT de solo lectura, con ADC y los límites de
`Config`; puede consumir crédito y no debe confundirse con un dry run.
Las pruebas offline comparan el SQL de ambos motores en DuckDB. Todavía no hay
evidencia de ejecución real del nuevo ranking en BigQuery ni conexión a Power BI.
El dashboard usa las tablas `kpi_*`, no esta consulta.

## Aceptación de fase 2

- [ ] Proyecto, permisos, ubicación y límites configurados por el propietario.
- [ ] Workflow cloud exitoso y artifact revisado.
- [ ] BigQuery concilia con el histórico DuckDB.
- [ ] Segundo run omite la carga y no agrega duplicados.
- [ ] Ninguna fuente histórica local fue modificada.

Esta lista define controles de aceptación, no su estado actual. Registrar evidencia nueva al revisar la operación cloud, como en la [evidencia operativa del paso 8](#evidencia-operativa-del-paso-8).

## Fase 3: un lote diario manual (sin schedule)

**Primero cerrar la aceptación de la fase 2.** La ejecución manual de GitHub requiere que el workflow exista en la rama predeterminada. Un PR sin fusionar ejecuta el workflow de validación local, **no** prueba la autenticación OIDC de BigQuery. Para probar cloud antes de fusionar, usar credenciales locales autorizadas y los comandos siguientes; esto puede consumir crédito GCP.

El generador original y los 13 CSV de `raw/` no cambian. Cada día usa fecha Argentina, semilla 42 y 100 pedidos por defecto. En días de apertura genera ventas presenciales completas; los domingos y feriados fijos del generador original (01/01, 01/05, 25/12), tiendas cerradas, genera pedidos online `PAID`, envío `READY` y una sesión web por pedido. No inventa entregas ni encuestas. En ambas variantes crea clientes y direcciones nuevos; `shipment.csv` y `web_session.csv` diarios están vacíos los días presenciales. La fecha elegida es explícita, desde el 01/10/2025 en adelante; el salto desde el histórico no se rellena automáticamente. Otros feriados móviles no se modelan en esta demo.

**IDs y compatibilidad:** el histórico ya usa IDs de hasta 13.000 millones; la versión 2 del generador diario reserva IDs desde 20.000 millones, incluso para el primer día permitido (01/10/2025). El validador rechaza IDs diarios fuera de ese rango. Antes de cargar un lote, consultar `ecobottle_ops.daily_batches` en BigQuery para comprobar si hay lotes anteriores; `cloud/setup_daily.py` detiene el workflow si encuentra manifiestos de otra versión. No borrar marcadores ni tablas para sortear ese bloqueo: cualquier migración de lotes ya cargados requiere un plan específico. La conciliación histórica compara exclusivamente IDs anteriores al nuevo rango diario.

En el editor SQL de BigQuery (sustituir `PROJECT_ID`), verificar antes de habilitar lotes diarios:

```sql
SELECT batch_id, status, JSON_VALUE(manifest, '$.version') AS generator_version
FROM `PROJECT_ID.ecobottle_ops.daily_batches`
ORDER BY batch_id;
```

Si aparecen lotes de versión 1, detenerse y pedir una migración explícita; no volver a generar o eliminar datos históricos.

Comprobación **sin cloud** (usar un directorio nuevo cada vez):

```bash
python -m unittest discover -s generator/tests -v
python generator/generate_daily.py --date 2026-11-01 --seed 42 --orders 100 --out /tmp/ecobottle-day
python generator/validate_daily.py --dir /tmp/ecobottle-day
```

Para generar hasta 31 días consecutivos de manera independiente (la misma fecha y semilla producen exactamente el mismo lote, se ejecute sola o dentro del rango): `python generator/generate_daily.py --start 2026-11-01 --end 2026-11-07 --out /tmp/ecobottle-week`. Validar cada subcarpeta con `generator/validate_daily.py`; para cargar todas, `python cloud/load_daily.py --range --dir /tmp/ecobottle-week`. Si falla una fecha, repetir el mismo comando omite las completas y reintenta solo la incompleta. Después, ejecutar `dbt build` y conciliar cada subcarpeta. No hay schedule ni carga automática de días faltantes.

Con el histórico ya cargado, los datasets provisionados y las variables GCP de la sección 6 configuradas, una carga **manual** y su comprobación usan:

```bash
python cloud/setup_daily.py
python cloud/load_daily.py --dir /tmp/ecobottle-day
dbt build --project-dir dbt --profiles-dir dbt
python cloud/reconcile.py --database /ruta/al/warehouse.duckdb
python cloud/reconcile_daily.py --dir /tmp/ecobottle-day
```

`cloud/setup_daily.py` crea tablas vacías antes del primer `dbt build`, incluso si solo se quiere reconstruir el histórico. La carga diaria se niega a comenzar sin bootstrap histórico completo, mantiene registros nuevos en `ecobottle_raw.daily_*` (no trunca las fuentes históricas), e identifica cada día con un manifiesto y fingerprint en `ecobottle_ops.daily_batches`. Solo los lotes `complete` son visibles para dbt. Repetir un lote completo con la misma entrada no escribe; cambiar semilla, versión o contenido para una fecha existente se rechaza. Repetir uno `loading` reemplaza únicamente sus propias filas; las tablas analíticas se reconstruyen con dbt después. Ejecutar **un solo escritor cloud a la vez**: el workflow serializa sus ejecuciones, pero los comandos locales simultáneos no están coordinados.

El workflow **Build BigQuery warehouse** admite opcionalmente `daily_date`, `daily_seed` y `daily_orders`. Con la fecha vacía solo ejecuta el histórico, como en fase 2. Con fecha, valida primero el histórico, luego genera y carga ese día, ejecuta dbt nuevamente y concilia tanto el histórico como el lote. Un fallo después de marcar `complete`, pero antes de dbt, se recupera repitiendo la misma fecha y semilla: la carga se omite y dbt se reconstruye. Un fallo de dbt impide la verificación de `kpi_*` y deja el run en error.

## Fase 4: rangos manuales y programación opcional

El workflow **Build BigQuery warehouse** conserva la ejecución histórica sin fecha. Con `daily_date` y `daily_end` permite hasta siete días consecutivos (ambos extremos incluidos); sin `daily_end`, procesa un día. Usa semilla 42 y 100 pedidos por defecto. Los lotes se generan y cargan uno por uno, después se ejecutan dbt y las conciliaciones; un fallo conserva los lotes ya cargados y repetir las mismas entradas omite esas escrituras. No ejecutar escritores locales simultáneamente con el workflow.

El cron está **desactivado por defecto**: el job programado solo se ejecuta si la variable **del repositorio** (Settings → Secrets and variables → Actions → Variables) **`ECOBOTTLE_DAILY_ENABLED`** vale exactamente `true`. Debe ser de repositorio porque el `if` del job se evalúa antes de cargar variables del environment. Antes de activarlo, verificar facturación, vencimiento de créditos, presupuesto y cuota de consultas; elegir y registrar la primera fecha de la demo en la variable **del environment `bigquery`** `ECOBOTTLE_DAILY_START_DATE` (`YYYY-MM-DD`, desde 2025-10-01). Usar la fecha real de puesta en marcha, no la fecha del corte histórico ni las fechas de pruebas manuales. No es obligatorio llenar el intervalo anterior. El cron corre a las 06:17 UTC (03:17 de Argentina); selecciona hasta el día anterior según `America/Argentina/Buenos_Aires`, no según el reloj UTC del runner.

Cada ejecución consulta los días **validados** desde la fecha de inicio; recupera fechas faltantes y lotes que se cargaron pero fallaron antes de completar dbt y ambas conciliaciones. La tabla `ecobottle_ops.daily_validations` conserva el fingerprint y se escribe **después** de estos controles; `daily_batches.status = complete` solo acredita la carga de origen. Si faltan más de siete fechas, el workflow falla explícitamente, sin saltar ni cargar una selección parcial: recuperar por rangos manuales de hasta siete días y mantener los mismos parámetros para fechas ya cargadas. Un fallo de dbt después de cargar se recupera sin duplicar fuentes. Consultar logs por fecha en `bigquery-diagnostics` (retención de siete días); GitHub Actions puede retrasar u omitir cron, por eso no se asume ejecución puntual. Un fallo deja el run en error; Power BI solo lee BigQuery al actualizar su modelo semántico.

**Si se conserva la automatización cloud:** verificar que una fecha omitida se detecte, observar siete ejecuciones programadas, revisar consumo y configurar avisos de fallo de Actions. Las pruebas offline no acreditan la operación actual ni la recuperación real. No activar la programación sin confirmar límites de costo y configuración. Registrar esa evidencia en la [sección siguiente](#evidencia-operativa-del-paso-8), incluida la publicación en `main` antes de habilitar el cron.

### Evidencia operativa del paso 8

**Modalidad de entrega: cargas manuales.** Actions está habilitado para ejecutar
[`bigquery.yml`](https://github.com/Ingbakk16/practica-imond/actions/workflows/bigquery.yml)
en `main`; la variable de repositorio `ECOBOTTLE_DAILY_ENABLED=false` mantiene
pausada la ingesta diaria. Las siete corridas programadas no aplican a esta
entrega. El refresh diario de Power BI Service es independiente: vuelve a leer
la última publicación, aunque no se hayan cargado lotes.
La última [ejecución programada visible en `main`](https://github.com/Ingbakk16/practica-imond/actions/runs/42655895326)
es del 09/11/2026 (`3ca50eb6`), anterior a la publicación en `ecobottle_bi`.

Ese mismo día se abrió el enlace público del informe: la página **01 · Resumen**
mostró «Datos validados hasta 09/11/2026 · publicados 01/12/2026 12:44»,
ventas de ARS 460,84 millones y NPS 30,0. Esto comprueba qué datos podía ver
el evaluador; el historial de refresh se consulta por separado en Service.

Billing confirmó que el proyecto tiene una cuenta de prueba vinculada, con
28 días de vigencia y USD 300 de crédito restante al 01/12/2026. El saldo es
de la cuenta: no mide los bytes procesados ni el costo de un lote del proyecto.

**Revisión de la configuración y el consumo (01/12/2026):**

| Fuente consultada | Resultado |
|---|---|
| GitHub → Environments → `bigquery` | `ECOBOTTLE_DAILY_START_DATE=2026-11-01`, ubicación `US`. El environment indica «No restriction» en ramas de despliegue; la condición del proveedor OIDC se comprueba aparte. |
| IAM del proyecto | `ecobottle-actions` tiene `BigQuery Job User` directamente en el proyecto. Este rol permite ejecutar trabajos; por sí solo no acredita escritura en cada dataset. |
| BigQuery API → Cuotas → `Query usage per day` | Uso actual del proyecto: **16.130 MiB** de una cuota de **200 TiB/día**. Es consumo agregado de consultas, no el costo ni el uso de una ejecución individual. |
| Power BI Service → EcoBottle AR → modelo EcoBottle → historial | Último refresh **a petición**, completado de 14:23:59 a 14:24:20 del 01/12 (21 s). Próxima actualización indicada: 02/12 a las 06:00, hora mostrada por Service. La cuenta mostraba 30 días de prueba restantes. |

**Atraso inicial:** entre la última fecha publicada (09/11) y el día elegible
al cierre (30/11) faltaban 21 días. `select_daily_dates.py` admite hasta siete
por ejecución; por eso se recuperaron en los tres rangos que se detallan abajo.

**Condición de reactivación: permanecer dentro del nivel gratuito mensual.**
Billing muestra tres proyectos vinculados a la misma cuenta. Los 16.130 MiB
observados son uso diario de Marketing, no el consumo mensual de la cuenta.
El informe de diciembre al día 1 mostraba USD 0,00 para los tres proyectos,
sin desglose de uso todavía; Billing advierte que los costos pueden demorar
más de 24 horas en aparecer.
BigQuery distingue la [franquicia de consultas *on-demand* de 1 TiB/mes y la
de almacenamiento de 10 GiB](https://cloud.google.com/bigquery/pricing).
Los créditos de prueba no amplían esas franquicias. El workflow limita las
consultas individuales, pero no reserva saldo para el conjunto de jobs, los
reintentos o los refresh de Service. Google también indica que las
[cuotas diarias personalizadas son aproximadas](https://cloud.google.com/bigquery/docs/custom-quotas).
Por eso el cron permanece inactivo: antes de despachar hay que conciliar uso
mensual de los proyectos vinculados y acotar el consumo adicional.

Se generaron y validaron **en local**, con semilla 42, los 21 lotes del 10 al
30/11 (100 pedidos por fecha); esto no los carga ni adelanta la publicación.

**Recuperación manual (01/12/2026):** con `ECOBOTTLE_DAILY_ENABLED=false`,
se completaron en `main` los tres rangos consecutivos:
[10–16/11](https://github.com/Ingbakk16/practica-imond/actions/runs/46729342457),
[17–23/11](https://github.com/Ingbakk16/practica-imond/actions/runs/46733073635)
y [24–30/11](https://github.com/Ingbakk16/practica-imond/actions/runs/46736987456).
Se recuperaron 21 días (2.100 pedidos). En cada rango finalizaron correctamente
la conciliación, la publicación y la verificación de las tablas de `ecobottle_bi`.
Estos runs manuales no cuentan como
ejecuciones programadas ni confirman el refresh de Power BI Service.

**Verificación posterior en Power BI (01/12/2026):** en el área EcoBottle AR,
el historial del modelo `EcoBottle` registró una actualización a petición de
17:58:17 a 17:58:47, estado **Completado** (hora mostrada en Service).
Al volver a abrir la página «01 · Resumen» del enlace público, el pie indicaba
«Datos validados hasta 30/11/2026 · publicados 01/12/2026 17:41».
En Histórico se mostraban ventas de ARS 564,74 millones, ticket de ARS 38,42 mil,
74,43 mil usuarios activos y NPS 30,0.

**Idempotencia comprobada en BigQuery (01/12/2026).** Se regeneró el lote
del 30/11 con semilla 42 y 100 pedidos. El manifiesto coincidió con el
registrado y validado en BigQuery (SHA-256 `761dde8ff295607721fe1cb46d6ee23fd217358e6cca2d37244712f7ea9901a9`).
Se ejecutó `reconcile_daily.py` antes y después de `load_daily.py`; ambas
conciliaciones pasaron y el cargador informó que el lote ya estaba completo
y no escribió en las fuentes. `kpi_snapshot.py compare` devolvió `ACCEPTED`
para los 75 contextos. El Histórico conservó **14.698 pedidos y ARS 564.740.856**
al 30/11, publicación `ca24140d-5afd-40ce-88c5-aa80e6e48330`.
Los 30 jobs de consulta registrados en la prueba sumaron 2.673.973 bytes
procesados y 262.144.000 bytes facturables (250 MiB); no es un cargo monetario
ni el total mensual. Evidencia en Cloud Shell: `~/paso8-reproceso-VooxJs/`
(`prueba.log`, `carga.log`, `antes.json`, `despues.json`).

**Permisos comprobados:** el proveedor OIDC `github` está activo y exige
simultáneamente el ID del propietario, el ID del repositorio y la referencia
`main` o `feature/big-query`. La cuenta de carga `ecobottle-actions` tiene
`WRITER` en `ecobottle_raw`, `ecobottle_ops`, `ecobottle_analytics` y
`ecobottle_bi`. El acceso de lectura de Service se comprobó con el refresh
autenticado y la nueva fecha visible en el informe público. Las 14 consultas
que referenciaron `ecobottle_bi` durante el refresh se ejecutaron con una
identidad que tiene `OWNER` en `ecobottle_bi` y `ecobottle_analytics`: es un
permiso más amplio del necesario para leer. La revisión no modificó IAM.

**Consumo de la recuperación:** en `region-us.INFORMATION_SCHEMA.JOBS_BY_PROJECT`
se filtraron las consultas de la cuenta del workflow por la ventana UTC de
cada job de GitHub, excluyendo las filas padre `SCRIPT` para no contar dos
veces sus consultas hijas:

| Rango de noviembre | Consultas | Bytes procesados | Bytes facturables |
|---|---:|---:|---:|
| 10–16 | 836 | 165.967.777 | 13.233.029.120 |
| 17–23 | 836 | 174.530.443 | 13.128.171.520 |
| 24–30 | 836 | 183.381.540 | 13.128.171.520 |

En la región `US`, del inicio de diciembre a las 21:14 UTC del día 1, los
tres proyectos vinculados sumaban **57.063.505.920 bytes facturables**
en consultas (3.679 en Marketing y ninguna en los otros dos). El total incluye
las tres corridas; no debe sumarse otra vez ni interpretarse como almacenamiento.
Billing seguía indicando **USD 0,00** para los tres proyectos al consultar
el informe del mes el 01/12 tras las cargas. Es el importe observado al cierre
de la entrega; la factura de diciembre y el consumo posterior no se conocen
por anticipado. Evidencia en Cloud Shell junto a los snapshots:
`cierre-operativo.log`, `corridas.log`, `roles-refresh.log` y `consumo-us.log`.

## Recuperación de un error interno de BigQuery

El run programado #21 del 04/11/2026 falló en un modelo de presentación con HTTP 500,
`backendError`. El workflow revisado ejecuta `cloud/build_dbt.py` en las dos
construcciones. Ante errores transitorios terminales vuelve a ejecutar el
build completo, con nuevos jobs, hasta tres intentos y esperas de 15/30 segundos.
No reintenta errores SQL, permisos ni tests fallidos. La ingesta no se repite
dentro de estos reintentos y `verify_kpis.py` solo corre si el build y las
conciliaciones terminaron bien.

Referencias: [reintentos de dbt BigQuery](https://docs.getdbt.com/docs/local/connect-data-platform/bigquery-setup?version=1.12)
y [backendError de BigQuery](https://docs.cloud.google.com/bigquery/docs/error-messages).
