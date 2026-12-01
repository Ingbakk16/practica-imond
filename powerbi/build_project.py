"""Build the reproducible commercial Power BI report (no cloud access).

Generated files use the authorized DAX read-only exception for native visual
value roles. File/schema checks do not replace Desktop visual inspection.
"""

import argparse
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from warehouse import warehouse_relationships, warehouse_schema


ROOT = Path(__file__).resolve().parent
SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report"
MODEL = "EcoBottle.SemanticModel"
REPORT = "EcoBottle.Report"
ARS = '"ARS " #,##0.00;-"ARS " #,##0.00;"ARS " 0.00'
MILLIONS = '"ARS " 0.00,," M"'
THOUSANDS = '"ARS " 0.00," K"'

TABLES = {
    "kpi_contexts": [
        ("context_id", "string", "Clave única del contexto precalculado."),
        ("orden", "int64", "Orden del catálogo; no es una métrica."),
        ("label", "string", "Descripción completa de la selección admitida."),
        ("periodo", "string", "Histórico (acumulado), 2024, 2025, 2026 o Corte original (oculto)."),
        ("canal", "string", "Todos, ONLINE u OFFLINE; selección única."),
        ("provincia", "string", "Todas o código de provincia; selección única."),
        ("start_date", "dateTime", "Inicio inclusivo del contexto."),
        ("end_date", "dateTime", "Fin efectivo: el declarado recortado a la última fecha publicada."),
        ("end_declarado", "dateTime", "Fin declarado en el catálogo; vacío = hasta la última fecha validada."),
        ("datos_hasta", "dateTime", "Última fecha con datos publicados (histórico + lotes validados)."),
        ("top_n", "int64", "Máximo de puestos calculado en SQL, no editable en BI."),
        ("visible", "boolean", "false: referencia interna (Corte original), fuera de los selectores."),
    ],
    "kpi_sales": [
        ("context_id", "string", "Contexto de fecha, canal y provincia."),
        ("level", "string", "total, month o province; seleccionar uno por visual."),
        ("month_start", "dateTime", "Primer día del mes de pedido; solo nivel month."),
        ("province", "string", "Provincia de envío del pedido; solo nivel province."),
        ("pedidos", "int64", "Pedidos PAID/FULFILLED; un conteo por pedido."),
        ("ventas_ars", "decimal", "Ventas de pedidos en ARS, con IVA y envío."),
        ("ticket_promedio_ars", "double", "Ventas/pedidos calculado en SQL; NULL sin pedidos."),
        ("clientes_compradores", "int64", "Clientes conocidos distintos del conjunto completo."),
        ("cobertura", "string", "Solo meses: completa, parcial o sin datos (KPI NULL, no cero)."),
    ],
    "kpi_sessions": [
        ("context_id", "string", "Contexto; canal/provincia no alteran sesiones."),
        ("level", "string", "total o month; no sumar niveles ni distintos mensuales."),
        ("month_start", "dateTime", "Mes de inicio de sesión."),
        ("sesiones", "int64", "Cantidad de sesiones, incluidas anónimas."),
        ("sesiones_anonimas", "int64", "Sesiones sin cliente; no son personas únicas."),
        ("usuarios_identificados_activos", "int64", "Clientes conocidos distintos con sesión."),
        ("usuarios_activos", "int64", "Consigna: identificados distintos + sesiones anónimas; no personas únicas."),
        ("sesiones_con_duracion", "int64", "Sesiones con duración conocida; incluye cero."),
        ("duracion_media_segundos", "double", "Media SQL en segundos; NULL sin duración conocida."),
        ("cobertura", "string", "Solo meses: completa, parcial o sin datos (KPI NULL, no cero)."),
    ],
    "kpi_nps": [
        ("context_id", "string", "Contexto; aplica fecha/canal, no provincia/producto."),
        ("level", "string", "total o month; no promediar resultados mensuales."),
        ("month_start", "dateTime", "Mes de respuesta, no de compra."),
        ("respuestas", "int64", "Cantidad de respuestas, incluidas anónimas."),
        ("promotores", "int64", "Respuestas con score 9–10."),
        ("pasivos", "int64", "Respuestas con score 7–8."),
        ("detractores", "int64", "Respuestas con score 0–6."),
        ("nps", "double", "Índice SQL de −100 a 100, no porcentaje; NULL sin respuestas."),
        ("cobertura", "string", "Solo meses: completa, parcial o sin datos (KPI NULL, no cero)."),
    ],
    "kpi_products": [
        ("context_id", "string", "Contexto de fecha, canal y provincia."),
        ("level", "string", "total, month, product o month_product."),
        ("month_start", "dateTime", "Mes del pedido."),
        ("product_id", "int64", "ID de negocio del producto; no sumar."),
        ("producto", "string", "Nombre del producto; identificar junto con product_id."),
        ("ventas_producto_ars", "decimal", "Ventas de líneas en ARS, sin IVA ni envío."),
        ("unidades_vendidas", "int64", "Unidades de líneas vendidas calculadas en SQL."),
        ("cobertura", "string", "Solo meses: completa, parcial o sin datos (KPI NULL, no cero)."),
    ],
    "kpi_ranking": [
        ("context_id", "string", "Contexto; producto destaca sin quitar competidores."),
        ("month_start", "dateTime", "Mes/año del ranking precalculado."),
        ("product_id", "int64", "ID de negocio; desempate estable en SQL."),
        ("producto", "string", "Nombre del producto."),
        ("ventas_producto_ars", "decimal", "Ventas de líneas en ARS, sin IVA ni envío."),
        ("posicion", "int64", "ROW_NUMBER SQL por mes; no recalcular ni sumar."),
        ("destacado", "boolean", "Destacado SQL; el catálogo actual no selecciona producto."),
    ],
    "kpi_publication": [
        ("datos_hasta", "dateTime", "Última fecha incluida: histórico y lotes diarios validados."),
        ("datos_nps_hasta", "dateTime", "Última fecha con encuestas NPS (los lotes no traen NPS)."),
        ("lotes_validados", "int64", "Lotes diarios incluidos en esta publicación."),
        ("primer_lote", "dateTime", "Primer lote diario incluido."),
        ("ultimo_lote", "dateTime", "Último lote diario incluido."),
        ("huella_lotes", "string", "Huella de los lotes incluidos y sus fingerprints."),
        ("publication_id", "string", "Identificador de la publicación atómica en ecobottle_bi."),
        ("published_at", "dateTime", "Momento de la publicación."),
        ("etiqueta", "string", "Texto precalculado: datos validados hasta y fecha de publicación."),
        ("etiqueta_nps", "string", "Texto precalculado: última fecha con encuestas NPS."),
    ],
}
DATE_ONLY = {"date_value", "month_start", "start_date", "end_date", "end_declarado", "datos_hasta",
             "datos_nps_hasta", "primer_lote", "ultimo_lote"}
DESCRIPTIONS = {
    "kpi_contexts": "Dimensión de 75 contextos precalculados (60 visibles). Una selección por período/canal/provincia.",
    "kpi_sales": "Resultados SQL de pedidos. Nunca agregar entre contextos, niveles ni distintos.",
    "kpi_sessions": "Actividad por fecha de inicio. Canal/provincia/producto no aplican.",
    "kpi_nps": "Satisfacción por fecha de respuesta y canal. Provincia/producto no aplican.",
    "kpi_products": "Resultados SQL de líneas vendidas, sin IVA ni envío.",
    "kpi_ranking": "Top N mensual SQL. Conservar posiciones, competidores y año/mes.",
    "kpi_publication": "Una fila: hasta qué fecha llegan los datos publicados. Sin relaciones.",
}
READERS = {
    "kpi_contexts": {
        "Mostrar selección activa": "label",
    },
    "kpi_sales": {
        "Mostrar ventas ARS": "ventas_ars",
        "Mostrar ticket ARS": "ticket_promedio_ars",
        "Mostrar pedidos": "pedidos",
        "Mostrar compradores": "clientes_compradores",
    },
    "kpi_sessions": {
        "Mostrar activos": "usuarios_activos",
        "Mostrar identificados": "usuarios_identificados_activos",
        "Mostrar anonimas": "sesiones_anonimas",
        "Mostrar sesiones": "sesiones",
    },
    "kpi_nps": {
        "Mostrar NPS": "nps",
        "Mostrar respuestas": "respuestas",
        "Mostrar promotores": "promotores",
        "Mostrar pasivos": "pasivos",
        "Mostrar detractores": "detractores",
    },
    "kpi_products": {
        "Mostrar ventas producto ARS": "ventas_producto_ars",
        "Mostrar unidades": "unidades_vendidas",
    },
    "kpi_publication": {
        "Mostrar fecha de datos": "etiqueta",
        "Mostrar fecha NPS": "etiqueta_nps",
    },
}
STORY_READERS = {
    "Relato panorama": "panorama",
    "Relato concentracion": "mercados_foco",
    "Relato cierre": "mercados_cierre",
    "Relato productos": "productos",
    "Relato satisfaccion": "nps_perfil",
    "Relato tendencia NPS": "nps_cambio",
}
STORIES = json.loads((ROOT / "storytelling.json").read_text(encoding="utf-8"))
WAREHOUSE_TABLES = warehouse_schema(ROOT.parent)
ALL_TABLES = {**TABLES, **WAREHOUSE_TABLES}
RANKING_COLOR = """VAR ProductoElegido = SELECTEDVALUE ( dim_product[product_id] )
VAR ProductoFila = SELECTEDVALUE ( kpi_ranking[product_id] )
RETURN
    IF (
        HASONEVALUE ( kpi_contexts[context_id] ) && COUNTROWS ( kpi_ranking ) = 1,
        IF (
            NOT ISBLANK ( ProductoElegido ) && ProductoElegido = ProductoFila,
            "#087F6B",
            "#475467"
        ),
        BLANK ()
    )"""


def reader_expression(table, field):
    """Read one stored value; never derive a KPI or combine rows/contexts."""
    if table == "kpi_publication":  # una sola fila, sin contexto
        return (
            "IF (\n"
            f"    COUNTROWS ( {table} ) = 1,\n"
            f"    SELECTEDVALUE ( {table}[{field}] ),\n"
            "    BLANK ()\n"
            ")"
        )
    return (
        "IF (\n"
        "    HASONEVALUE ( kpi_contexts[context_id] )\n"
        f"        && COUNTROWS ( {table} ) = 1,\n"
        f"    SELECTEDVALUE ( {table}[{field}] ),\n"
        "    BLANK ()\n"
        ")"
    )


def story_expression(name):
    """Select external precomputed copy; no analysis, formatting or ratios in DAX."""
    field = STORY_READERS[name]
    cases = []
    for row in STORIES["contexts"]:
        quote = lambda value: '"' + value.replace('"', '""') + '"'
        cases.append(f"        {quote(row['context_id'])}, {quote(row[field])},")
    return (
        "IF (\n"
        "    HASONEVALUE ( kpi_contexts[context_id] ) && COUNTROWS ( kpi_contexts ) = 1,\n"
        "    SWITCH (\n"
        "        SELECTEDVALUE ( kpi_contexts[context_id] ),\n"
        + "\n".join(cases) + "\n"
        "        BLANK ()\n"
        "    ),\n"
        "    BLANK ()\n"
        ")"
    )


def json_text(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def lineage(name):
    return str(uuid5(NAMESPACE_URL, "ecobottle/powerbi/" + name))


def column(table, name, source=None):
    return {
        "Column": {
            "Expression": {"SourceRef": {("Source" if source else "Entity"): source or table}},
            "Property": name,
        }
    }


def literal(value):
    if isinstance(value, bool):
        return {"expr": {"Literal": {"Value": str(value).lower()}}}
    if isinstance(value, int):
        return {"expr": {"Literal": {"Value": str(value) + "D"}}}
    return {"expr": {"Literal": {"Value": "'" + value.replace("'", "''") + "'"}}}


def filter_definition(table, name, value):
    return {
        "Version": 2,
        "From": [{"Name": "s", "Entity": table, "Type": 0}],
        "Where": [{
            "Condition": {
                "In": {
                    "Expressions": [column(table, name, source="s")],
                    "Values": [[{"Literal": {"Value": "'" + value.replace("'", "''") + "'"}}]],
                }
            }
        }],
    }


def level_filter(name, level):
    return {
        "filters": [{
            "name": name + "_level",
            "field": column("kpi_sales", "level"),
            "type": "Categorical",
            "filter": filter_definition("kpi_sales", "level", level),
            "isHiddenInViewMode": True,
            "isLockedInViewMode": True,
        }]
    }


def projection(table, name, format_string=None):
    result = {"field": column(table, name), "queryRef": f"{table}.{name}"}
    if format_string:
        result["format"] = format_string
    return result


def reader_projection(table, name, format_string=None):
    if name not in READERS.get(table, {}) and not (table == "kpi_contexts" and name in STORY_READERS):
        raise ValueError(f"Medida de lectura no autorizada: {table}.{name}")
    result = {
        "field": {"Measure": {
            "Expression": {"SourceRef": {"Entity": table}}, "Property": name,
        }},
        "queryRef": f"{table}.{name}",
    }
    if format_string:
        result["format"] = format_string
    return result


def visual(name, kind, title, x, y, width, height, roles, index):
    return {
        "$schema": SCHEMA + "/definition/visualContainer/2.1.0/schema.json",
        "name": name,
        "position": {
            "x": x, "y": y, "width": width, "height": height,
            "z": index, "tabOrder": index,
        },
        "visual": {
            "visualType": kind,
            "query": {"queryState": {
                role: {"projections": fields} for role, fields in roles.items()
            }},
            "visualContainerObjects": {
                "title": [{"properties": {
                    "show": literal(True), "text": literal(title),
                    "fontSize": literal(13),
                }}],
            },
            "drillFilterOtherVisuals": False,
        },
    }


def table_tmdl(name):
    fields_definition = ALL_TABLES[name]
    lines = [
        f"/// {DESCRIPTIONS.get(name, 'Warehouse estrella. Detalle trazable; ver DICCIONARIO_DATOS.md.')}",
        f"table {name}",
        f"\tlineageTag: {lineage(name)}", "",
    ]
    if name == "dim_date":
        lines.insert(-1, "\tdataCategory: Time")
    for field, kind, description in fields_definition:
        lines += [
            f"\t/// {description}", f"\tcolumn {field}", f"\t\tdataType: {kind}",
            f"\t\tlineageTag: {lineage(name + '/' + field)}",
            "\t\tsummarizeBy: none", f"\t\tsourceColumn: {field}",
        ]
        if field in {"context_id", "level", "orden", "top_n", "product_id"} or field.endswith("_key"):
            lines.append("\t\tisHidden")
        if name == "kpi_contexts" and field == "context_id":
            lines.append("\t\tisKey")
        if name.startswith("dim_") and field == name.removeprefix("dim_") + "_key":
            lines.append("\t\tisKey")
        if name == "dim_date" and field == "month_name":
            lines.append("\t\tsortByColumn: month")
        if name == "dim_date" and field == "date_value":
            lines.append("\t\tisUnique")
        if kind == "dateTime":
            date_only = field in DATE_ONLY
            lines.append("\t\tformatString: " + ("yyyy-MM-dd" if date_only else "yyyy-MM-dd HH:mm:ss"))
            if date_only:
                lines.append("\t\tannotation UnderlyingDateTimeDataType = Date")
        elif kind == "int64":
            lines.append("\t\tformatString: #,##0")
        elif field.endswith("_ars"):
            lines.append('\t\tformatString: "' + ARS.replace('"', '""') + '"')
        elif kind == "double":
            lines.append("\t\tformatString: 0.0")
        lines.append("")
    for measure_name, field in READERS.get(name, {}).items():
        fmt = (
            ARS if field.endswith("_ars")
            else ("0.0" if field == "nps" else (None if field in {"label", "etiqueta", "etiqueta_nps"} else "#,##0"))
        )
        lines += [
            "\t/// Lectura autorizada: una fila (y un contexto); no calcula KPIs. Conserva NULL.",
            f"\tmeasure '{measure_name}' =",
            *["\t\t\t" + line for line in reader_expression(name, field).splitlines()],
            *([] if fmt is None else ['\t\tformatString: "' + fmt.replace('"', '""') + '"']),
            "\t\tdisplayFolder: Lectura de resultados SQL",
            f"\t\tlineageTag: {lineage(name + '/measure/' + measure_name)}",
            "",
        ]
    if name == "kpi_contexts":
        for measure_name in STORY_READERS:
            lines += [
                "\t/// Texto comercial precalculado en Python; solo selección por contexto, sin KPIs en DAX.",
                f"\tmeasure '{measure_name}' =",
                *["\t\t\t" + line for line in story_expression(measure_name).splitlines()],
                "\t\tisHidden", "\t\tdisplayFolder: Presentacion",
                f"\t\tlineageTag: {lineage(name + '/measure/' + measure_name)}", "",
            ]
    if name == "kpi_ranking":
        lines += [
            "\t/// Solo formato: destaca el producto elegido, sin filtrar competidores ni calcular puestos.",
            "\tmeasure 'Color producto ranking' =",
            *["\t\t\t" + line for line in RANKING_COLOR.splitlines()],
            "\t\tisHidden", "\t\tdisplayFolder: Formato",
            f"\t\tlineageTag: {lineage(name + '/measure/Color producto ranking')}", "",
        ]
    fields = ", ".join('"' + c[0] + '"' for c in fields_definition)
    mtypes = {
        "string": "type text", "int64": "Int64.Type", "dateTime": "type date",
        "decimal": "Currency.Type", "double": "type number", "boolean": "type logical",
    }
    types = ", ".join(
        '{"' + c[0] + '", ' + ("type datetime" if c[1] == "dateTime" and c[0] not in DATE_ONLY
                               else mtypes[c[1]]) + "}" for c in fields_definition
    )
    kind = "View" if name in WAREHOUSE_TABLES else "Table"  # dimensiones/hechos: vistas de ecobottle_bi
    lines += [
        f"\tpartition {name} = m", "\t\tmode: import", "\t\tsource =",
        "\t\t\t\tlet",
        "\t\t\t\t    Source = GoogleBigQuery.Database([BillingProject = BigQueryProject]),",
        "\t\t\t\t    Project = Source{[Name = BigQueryProject]}[Data],",
        '\t\t\t\t    Dataset = Project{[Name = BigQueryDataset, Kind = "Schema"]}[Data],',
        f'\t\t\t\t    Rows = Dataset{{[Name = "{name}", Kind = "{kind}"]}}[Data],',
        # Las vistas de ecobottle_bi ya filtran hechos y calendario a los días publicados.
        f"\t\t\t\t    Selected = Table.SelectColumns(Rows, {{{fields}}}),",
        f"\t\t\t\t    Typed = Table.TransformColumnTypes(Selected, {{{types}}})",
        "\t\t\t\tin", "\t\t\t\t    Typed", "",
        "\tannotation PBI_ResultType = Table", "",
    ]
    return "\n".join(lines)


def project_files():
    """Return relative paths and text; deterministic and side-effect free."""
    files = {
        "EcoBottle.pbip": json_text({
            "version": "1.0",
            "artifacts": [{"report": {"path": REPORT}}],
            "settings": {"enableAutoRecovery": True},
        }),
        f"{REPORT}/definition.pbir": json_text({
            "version": "4.0", "datasetReference": {"byPath": {"path": "../" + MODEL}},
        }),
        f"{REPORT}/definition/version.json": json_text({
            "$schema": SCHEMA + "/definition/versionMetadata/1.0.0/schema.json",
            "version": "2.0.0",
        }),
        f"{MODEL}/definition.pbism": json_text({"version": "4.0", "settings": {"qnaEnabled": False}}),
        f"{MODEL}/definition/database.tmdl": (
            "database EcoBottle\n\tcompatibilityLevel: 1601\n\tcompatibilityMode: powerBI\n"
        ),
        f"{MODEL}/definition/model.tmdl": (
            "model Model\n\tculture: es-AR\n\tsourceQueryCulture: es-AR\n"
            "\tdefaultPowerBIDataSourceVersion: powerBI_V3\n\tdiscourageImplicitMeasures\n\n"
            "annotation __PBI_TimeIntelligenceEnabled = 0\n\n"
            + "\n".join("ref table " + name for name in ALL_TABLES) + "\n"
        ),
        f"{MODEL}/definition/expressions.tmdl": (
            'expression BigQueryProject = "marketing-513302" meta '
            '[IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n'
            "\tannotation PBI_ResultType = Text\n\n"
            'expression BigQueryDataset = "ecobottle_bi" meta '
            '[IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n'
            "\tannotation PBI_ResultType = Text\n"
        ),
    }
    relations = []
    for name in ALL_TABLES:
        files[f"{MODEL}/definition/tables/{name}.tmdl"] = table_tmdl(name)
        if name in TABLES and name not in {"kpi_contexts", "kpi_publication"}:
            relations += [
                f"relationship {lineage('relationship/' + name)}",
                f"\tfromColumn: {name}.context_id", "\tfromCardinality: many",
                "\ttoColumn: kpi_contexts.context_id", "\ttoCardinality: one",
                "\tcrossFilteringBehavior: oneDirection", "\tisActive: true", "",
            ]
    for table, field, dimension, key, active in warehouse_relationships(WAREHOUSE_TABLES):
        relations += [
            f"relationship {lineage('relationship/' + table + '/' + field)}",
            f"\tfromColumn: {table}.{field}", "\tfromCardinality: many",
            f"\ttoColumn: {dimension}.{key}", "\ttoCardinality: one",
            "\tcrossFilteringBehavior: oneDirection",
            f"\tisActive: {str(active).lower()}", "",
        ]
    relations += [
        f"relationship {lineage('relationship/kpi_products/product_id')}",
        "\tfromColumn: kpi_products.product_id", "\tfromCardinality: many",
        "\ttoColumn: dim_product.product_id", "\ttoCardinality: one",
        "\tcrossFilteringBehavior: oneDirection", "\tisActive: true", "",
    ]
    files[f"{MODEL}/definition/relationships.tmdl"] = "\n".join(relations)
    from dashboard import report_files
    files.update(report_files())
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Compare without writing.")
    parser.add_argument("--output", type=Path, default=ROOT)
    parser.add_argument("--baseline", type=Path, help="Allow updates only if existing files match this backup.")
    args = parser.parse_args()
    files = project_files()
    if not args.check:
        for name, content in files.items():
            path = args.output / name
            if path.exists() and path.read_text(encoding="utf-8") != content:
                baseline = args.baseline / name if args.baseline else None
                if baseline is None or not baseline.is_file() or baseline.read_bytes() != path.read_bytes():
                    raise SystemExit(f"No se sobrescribe un archivo modificado: {path}")
    mismatches = []
    for name, content in files.items():
        path = args.output / name
        if args.check:
            if not path.is_file() or path.read_text(encoding="utf-8") != content:
                mismatches.append(name)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
    if mismatches:
        raise SystemExit("Archivos distintos del proyecto:\n" + "\n".join(mismatches))
    print(f"{len(files)} archivos {'verificados' if args.check else 'preparados'}. "
          "La aceptación visual se registra en powerbi/README.md (Aceptación visual).")


if __name__ == "__main__":
    main()
