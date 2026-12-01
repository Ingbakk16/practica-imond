# EcoBottle AR · Hallazgos comerciales

**Período:** enero de 2024 a septiembre de 2025 inclusive. Usamos el **Corte original** de `dw/`, con todas las provincias y ambos canales salvo donde se indica lo contrario. Como control, el corte suma **ARS 382.410.636 en 10.998 pedidos vendidos**. Es un período fijo y reproducible; el selector «Histórico» del informe publicado, en cambio, avanza con cada carga validada.

## Ventas: diciembre de 2024 fue el pico, también en pedidos

En noviembre se vendieron **ARS 18,75 millones en 572 pedidos**; en diciembre, **ARS 28,45 millones en 785 pedidos**. El aumento de facturación vino acompañado de más pedidos vendidos. Las ventas se miden por pedido pagado o entregado e incluyen IVA y envío.

![Ventas mensuales en millones de pesos; diciembre de 2024 encabeza la serie](assets/hallazgos/ventas.svg)

**Límite y decisión:** el corte contiene un solo diciembre. Sirve para dimensionar un pico, pero no para asegurar que se repita cada año ni atribuirlo a una campaña. Para el próximo cierre de año, usar el volumen de diciembre como escenario de capacidad y revisar los pedidos semanales antes de comprometer compras adicionales.

## Satisfacción: la brecha entre canales merece investigación

El **NPS online fue 24,0** sobre **1.991 respuestas**; el **offline fue 40,9** sobre **1.092**. La diferencia es de **16,9 puntos** a favor de offline. Se compara el índice de cada canal para el período completo, calculado sobre sus respuestas, sin promediar los índices mensuales.

![Índices de recomendación y cantidad de respuestas por canal](assets/hallazgos/nps.svg)

**Límite y decisión:** se observa a quienes respondieron. La brecha no demuestra que comprar online reduzca la satisfacción ni identifica una causa. Hacer entrevistas de seguimiento a detractores de ambos canales con la misma guía y contrastar los motivos antes de elegir una mejora para la tienda online.

## Productos: Sport B Bottle gana más meses, pero no domina todo el período

**Sport B Bottle** fue primero en **12 de 21 meses** con ventas; **Classic A Bottle** ganó los **9** restantes. Se cuenta el primer puesto del ranking de cada mes, con todos los productos compitiendo. Aquí se compara facturación de líneas, sin IVA ni envío.

![Meses en primer lugar: Sport B Bottle 12 y Classic A Bottle 9](assets/hallazgos/productos.svg)

**Límite y decisión:** liderar por facturación no implica vender más unidades ni aportar más margen. Antes de asignar el próximo presupuesto de reposición, contrastar las unidades mensuales de ambos productos con el stock disponible; mantener cobertura de Classic en vez de concentrar la compra en Sport solo por el ranking.

## Lotes diarios: demostración del pipeline

Los lotes sintéticos posteriores al corte se publican en BigQuery para demostrar la actualización del informe. Tienen reglas propias de generación de pedidos y sesiones y no incorporan encuestas. Se excluyen de los tres gráficos y de las recomendaciones: los días sin cobertura no representan ventas nulas, y la ausencia de encuestas no equivale a un NPS de cero. Ver [cobertura y publicación](METRICAS.md) y [evidencias del informe acumulado](powerbi/README.md).

## Reproducir las cifras y los gráficos

Desde la raíz del repositorio, con `requirements.txt` instalado, ejecutar:

```bash
salida=$(mktemp -d)
python3 calculate_metrics.py --dw dw --start 2024-01-01 --end 2025-09-30 --out "$salida/corte"
python3 export_catalog.py --dw dw --catalog metrics/contextos.json --out "$salida/catalogo"
python3 analysis/hallazgos.py "$salida/catalogo"
```

- **Ventas:** `sales.csv` de `corte` contiene el total (`level=total`) y los importes y pedidos de cada mes (`level=month`). El gráfico divide los importes por un millón y redondea solo la etiqueta.
- **NPS:** el script selecciona en `catalogo/contexts.csv` las filas de «Corte original» para todas las provincias y lee `level=total` de `nps.csv` para cada canal. La brecha se obtiene restando el NPS online al offline antes de redondear.
- **Productos:** `ranking.csv` de `corte` permite identificar cada mes y ganador (`posicion=1`); el gráfico cuenta esas filas por producto. Los manifiestos de las exportaciones identifican el snapshot de origen por sus hashes.

Para contrastar las cifras citadas (incluida la brecha de NPS) y los gráficos con un nuevo cálculo sobre `dw/`:

```bash
python3 -m unittest discover -s tests -p test_catalog.py -k hallazgos
```
