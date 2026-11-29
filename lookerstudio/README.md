# Looker Studio — referencia anterior

**El dashboard objetivo pasa a ser Power BI. La migración aún está pendiente.**
El único plan vigente está en `PLAN_CORRECCIONES.md` en la raíz (documento interno local, excluido de Git).

Se conserva esta carpeta como referencia para reproducir métricas y contrastar
el dashboard anterior, no como guía de la entrega final:

- [Métricas del reporte anterior](METRICAS.md).
- [Consulta de ranking mensual anterior](ranking_mensual.sql), con sintaxis BigQuery.
  El [ranking nuevo](../METRICAS.md#ranking-mensual-en-bigquery) calcula filtros
  antes de posicionar y desempata por ID; la consulta anterior no lo sustituye.
- [Captura de Resumen](evidencias/resumen-historico.png).
- [Captura de Ventas](evidencias/ventas-ranking-historico.png).
- [Captura de publicación](evidencias/publicacion-validada-2026-11-04.png).
- [Informe anterior](https://datastudio.google.com/reporting/dfabaac0-911f-4735-b1b9-52733368cff9/page/93oCG);
  su disponibilidad y actualización actuales no se certifican aquí.

El código de publicación/verificación Looker y los modelos `looker_*` todavía
existen en `cloud/`, `dbt/` y el workflow cloud. Esta limpieza documental no los
desactiva ni modifica recursos remotos. Su retiro debe hacerse con sus dependencias
y pruebas, después de validar el reemplazo en Power BI.
