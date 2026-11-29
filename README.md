# EcoBottle AR

Proyecto de análisis comercial con datos sintéticos de ventas, actividad web y satisfacción.

**Estado actual:** warehouse local en DuckDB y extensión cloud en BigQuery/dbt existentes.
El dashboard se migrará de Looker Studio a **Power BI**; la migración todavía no está implementada.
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
El warehouse representa las 13 fuentes en seis dimensiones y seis hechos.
Categorías y direcciones se integran en producto, tienda y provincia del pedido.
Pagos y envíos conservan una fila por registro de origen y comparten las dimensiones
del pedido. Sus fechas opcionales y tiempos sin evento quedan en `NULL`.
El importe del pago no representa ventas ni caja neta; los tiempos se expresan en segundos.
Para cruzar hechos sin duplicar ventas, agregarlos primero a una fila por pedido.
El diccionario completo del DW todavía está pendiente.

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

## Estructura

| Ubicación | Contenido |
|---|---|
| `raw/` | Las 13 fuentes históricas en CSV. |
| `sql/`, `run_sql.py` | Transformaciones locales y consultas de control. |
| `dw/` | CSV del warehouse y diagrama generado. |
| `validate_warehouse.py` | Auditoría del modelo local y sus exportaciones. |
| `generator/` | Generadores y validadores de datos sintéticos. |
| `dbt/`, `cloud/`, `.github/workflows/` | Extensión BigQuery, pruebas y automatización existentes. |
| `lookerstudio/` | Referencia del dashboard anterior, no la entrega objetivo. |

## Documentación vigente

- Plan de correcciones y migración a Power BI: `PLAN_CORRECCIONES.md` (solo local, no incluido en el clon).
- [Diagrama de origen](assets/DER.png) y [modelo estrella actual](dw/modelo_estrella.md).
- [Guía técnica cloud](cloud/README.md).
- [Referencia de Looker Studio anterior a la migración](lookerstudio/README.md).

Los planes y reportes de estado anteriores se retiraron para evitar instrucciones
contradictorias; permanecen disponibles en el historial de Git.
Usar Conventional Commits para cambios nuevos, sin reescribir el historial publicado.
