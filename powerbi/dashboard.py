"""Native PBIR commercial story; business values remain external SQL results."""

import build_project as b


INK = "#183D37"
MUTED = "#66766F"
GREEN = "#087F6B"
PAPER = "#F3F6F3"
WHITE = "#FFFFFF"
MINT = "#E6F1EB"
GOLD = "#C58B35"
PAGE_ORDER = ["panorama", "mercados", "productos", "experiencia"]
VISIBLE_PERIODS = ["2024", "2025", "2026", "Histórico"]  # «Corte original» queda fuera
TITLES = {
    "panorama": ("01 · Resumen", "¿Cuánto vendemos y cuántos usuarios están activos?"),
    "mercados": ("02 · Provincias", "¿Qué provincias generan más ventas?"),
    "productos": ("03 · Productos", "¿Qué productos lideran las ventas cada mes?"),
    "experiencia": ("04 · Satisfacción", "¿Cómo evoluciona la satisfacción de los clientes?"),
}


def solid(value):
    return {"solid": {"color": b.literal(value)}}


def expr_measure(table, name):
    return {"Measure": {"Expression": {"SourceRef": {"Entity": table}}, "Property": name}}


def filters(table, field, values, name):
    definition = b.filter_definition(table, field, "")
    definition["Where"][0]["Condition"]["In"]["Values"] = [
        [{"Literal": {"Value": "'" + value.replace("'", "''") + "'"}}] for value in values
    ]
    return {
        "filters": [{
            "name": name, "type": "Categorical", "field": b.column(table, field),
            "filter": definition, "isHiddenInViewMode": True, "isLockedInViewMode": True,
        }]
    }


def add_filter(item, table, field, value):
    config = filters(table, field, [value], item["name"] + "_" + field)
    item.setdefault("filterConfig", {"filters": []})["filters"].extend(config["filters"])


def styled(name, kind, title, box, roles=None):
    item = b.visual(name, kind, title, *box, roles or {}, 0)
    item["visual"]["visualContainerObjects"] = {
        "title": [{"properties": {
            "show": b.literal(True), "text": b.literal(title),
            "fontSize": b.literal(13), "fontColor": solid(INK),
            "fontFamily": b.literal("Segoe UI"), "bold": b.literal(True),
        }}],
        "background": [{"properties": {
            "show": b.literal(True), "color": solid(WHITE), "transparency": b.literal(0),
        }}],
        "border": [{"properties": {
            "show": b.literal(True), "color": solid("#E3EAE4"), "radius": b.literal(10),
        }}],
        "padding": [{"properties": {
            "left": b.literal(12), "right": b.literal(12),
            "top": b.literal(8), "bottom": b.literal(8),
        }}],
    }
    return item


def text(name, value, box, size=12, foreground=MUTED, background=PAPER):
    item = styled(name, "textbox", "", box)
    item["visual"].pop("query")
    item["visual"]["visualContainerObjects"]["title"] = [{"properties": {"show": b.literal(False)}}]
    item["visual"]["visualContainerObjects"]["border"] = [{"properties": {"show": b.literal(False)}}]
    item["visual"]["visualContainerObjects"]["background"][0]["properties"]["color"] = solid(background)
    item["visual"]["visualContainerObjects"]["padding"] = [{"properties": {
        key: b.literal(0) for key in ("left", "right", "top", "bottom")
    }}]
    item["visual"]["visualContainerObjects"]["visualHeader"] = [{"properties": {"show": b.literal(False)}}]
    item["visual"]["objects"] = {"general": [{"properties": {
        "paragraphs": [{
            "textRuns": [{"value": value, "textStyle": {
                "fontFamily": "Segoe UI", "fontSize": f"{size}pt", "color": foreground,
            }}],
        }],
    }}]}
    return item


def selector(page, field, title, x, table="kpi_contexts", default=None, single=True, width=310):
    item = styled(page + "_filtro_" + field, "advancedSlicerVisual", title, (x, 146, width, 84), {
        "Values": [b.projection(table, field)],
    })
    item["visual"]["objects"] = {
        "layout": [{"properties": {"orientation": b.literal(2)}}],
        "actionState": [{"properties": {
            "IsButtonsAdvanced": b.literal(True), "isCalloutValuesAdvanced": b.literal(True),
        }}],
        "fillCustom": [
            {"selector": {"id": state}, "properties": {
                "show": b.literal(True), "fillColor": solid(color), "transparency": b.literal(0),
            }} for state, color in [("default", WHITE), ("selection:selected", INK)]
        ],
        "background": [
            {"selector": {"id": state}, "properties": {"show": b.literal(False)}}
            for state in ("default", "selection:selected")
        ],
        "accentBar": [
            {"selector": {"id": state}, "properties": {"show": b.literal(False)}}
            for state in ("default", "selection:selected")
        ],
        "outline": [
            {"selector": {"id": state}, "properties": {
                "show": b.literal(True), "lineColor": solid(color),
                "weight": b.literal(2 if state == "selection:selected" else 1),
            }} for state, color in [("default", MINT), ("selection:selected", GREEN)]
        ],
        "value": [
            {"selector": {"id": state}, "properties": {
                "fontColor": solid(color), "fontSize": b.literal(10),
                "bold": b.literal(state == "selection:selected"),
            }} for state, color in [("default", INK), ("selection:selected", WHITE)]
        ],
        "selection": [{"properties": {
            "singleSelect": b.literal(single), "strictSingleSelect": b.literal(single),
            "selectAllCheckboxEnabled": b.literal(not single),
        }}],
        "general": [{"properties": {}}],
    }
    item["visual"]["visualContainerObjects"]["padding"] = [{"properties": {
        key: b.literal(6) for key in ("left", "right", "top", "bottom")
    }}]
    if default is not None:
        item["visual"]["objects"]["general"][0]["properties"]["filter"] = {
            "filter": b.filter_definition(table, field, default),
        }
    if table == "kpi_contexts":
        item["visual"]["syncGroup"] = {
            "groupName": "contexto_" + field, "fieldChanges": True, "filterChanges": True,
        }
    if table == "dim_product":
        definition = b.filter_definition(table, field, "")
        definition["Where"][0]["Condition"] = {"Not": {"Expression": {"In": {
            "Expressions": [b.column(table, field, source="s")],
            "Values": [[{"Literal": {"Value": "null"}}]],
        }}}}
        item["filterConfig"] = {"filters": [{
            "name": "producto_no_vacio", "type": "Categorical", "field": b.column(table, field),
            "filter": definition, "isHiddenInViewMode": True, "isLockedInViewMode": True,
        }]}
    return item


def data_label(page, measure):
    """Fecha de los datos publicados: texto precalculado en BigQuery, solo se lee."""
    item = styled(page + "_pie", "card", "", (900, 18, 508, 38), {
        "Values": [b.reader_projection("kpi_publication", measure)],
    })
    containers = item["visual"]["visualContainerObjects"]
    containers["title"] = [{"properties": {"show": b.literal(False)}}]
    containers["border"] = [{"properties": {"show": b.literal(False)}}]
    containers["background"][0]["properties"]["color"] = solid(PAPER)
    containers["padding"] = [{"properties": {key: b.literal(0) for key in ("left", "right", "top", "bottom")}}]
    containers["visualHeader"] = [{"properties": {"show": b.literal(False)}}]
    item["visual"]["objects"] = {
        "labels": [{"properties": {"fontSize": b.literal(11), "color": solid(MUTED)}}],
        "categoryLabels": [{"properties": {"show": b.literal(False)}}],
    }
    return item


def display_format(fmt):
    """Native visual units scale values; commas in custom formats did not."""
    if fmt == b.MILLIONS:
        return b.ARS, 1_000_000
    if fmt == b.THOUSANDS:
        return b.ARS, 1_000
    if fmt in {'0.00," K"', '0.0," K"'}:
        return "#,##0.00", 1_000
    return fmt, 1


def card(page, suffix, table, measure, title, x, fmt=None, y=242, width=326, level="total", height=112):
    value_format, units = display_format(fmt)
    item = styled(page + "_" + suffix, "card", title, (x, y, width, height), {
        "Values": [b.reader_projection(table, measure, value_format)],
    })
    add_filter(item, table, "level", level)
    item["visual"]["objects"] = {
        "labels": [{"properties": {
            "fontSize": b.literal(26), "color": solid(GREEN),
            "labelDisplayUnits": b.literal(units), "labelPrecision": b.literal(1 if fmt == "0.0" else (2 if fmt else 0)),
        }}],
        "categoryLabels": [{"properties": {"show": b.literal(False)}}],
    }
    return item


def chart(page, suffix, table, measure, category, title, box, level="month", kind="lineChart", fmt=None):
    value_format, units = display_format(fmt)
    measures = measure if isinstance(measure, list) else [measure]
    monthly = category == "month_start"
    item = styled(page + "_" + suffix, kind, title, box, {
        "Category": [b.projection(table, category, "MMM yyyy" if monthly else None)],
        "Y": [{
            **b.reader_projection(table, name, value_format),
            "displayName": name.removeprefix("Mostrar ").capitalize(),
        } for name in measures],
    })
    add_filter(item, table, "level", level)
    # Meses sin datos (KPI NULL): mostrarlos igual, para que el eje cubra todo el
    # período y el hueco se vea en vez de unir puntos o cortar la serie.
    if monthly:
        item["visual"]["query"]["queryState"]["Category"]["showAll"] = True
    item["visual"]["query"]["sortDefinition"] = {
        "sort": [{"field": b.column(table, category), "direction": "Ascending"}],
        "isDefaultSort": False,
    }
    if kind == "clusteredBarChart":
        item["visual"]["query"]["sortDefinition"]["sort"] = [
            {"field": expr_measure(table, measures[0]), "direction": "Descending"},
        ]
    item["visual"]["objects"] = {
        "valueAxis": [{"properties": {
            "labelDisplayUnits": b.literal(units), "fontColor": solid(MUTED),
            "showAxisTitle": b.literal(False),
        }}],
        "categoryAxis": [{"properties": {
            "fontColor": solid(MUTED), "showAxisTitle": b.literal(False),
        }}],
        "legend": [{"properties": {"show": b.literal(len(measures) > 1)}}],
    }
    if monthly and kind == "lineChart":
        # Un eje continuo de fechas acota el rango a los puntos con valor (el NPS
        # terminaba en sep 2025). Categórico: cada mes del período es una categoría
        # y los meses sin datos quedan como hueco al final o en el medio.
        axis = item["visual"]["objects"]["categoryAxis"][0]["properties"]
        axis["axisType"] = b.literal("Categorical")
        # Ancho mínimo bajo: los 35 meses del Histórico entran sin barra de desplazamiento.
        axis["preferredCategoryWidth"] = b.literal(8)
        # Marcadores: un mes aislado con datos (nov 2026) se ve como punto.
        item["visual"]["objects"]["lineStyles"] = [{"properties": {"showMarker": b.literal(True)}}]
    return item


def table(page, suffix, fields, title, box, level=None):
    projections = [
        {**b.projection(source, field, fmt), "displayName": label}
        for source, field, label, fmt in fields
    ]
    item = styled(page + "_" + suffix, "tableEx", title, box, {"Values": projections})
    if level:
        add_filter(item, fields[0][0], "level", level)
    item["visual"]["objects"] = {
        "total": [{"properties": {"totals": b.literal(False)}}],
        "grid": [{"properties": {
            "gridVertical": b.literal(False), "gridHorizontal": b.literal(True),
            "rowPadding": b.literal(5),
        }}],
        "columnHeaders": [{"properties": {
            "fontColor": solid(INK), "backColor": solid(MINT), "fontSize": b.literal(11),
        }}],
        "values": [{"properties": {"fontColor": solid(INK), "fontSize": b.literal(11)}}],
    }
    return item


def common(page):
    chapter, title = TITLES[page]
    items = [
        text(page + "_marca", "EcoBottle AR   /   " + chapter, (32, 18, 820, 38), 15, GREEN),
        text(page + "_titulo", title, (32, 64, 1376, 68), 28, INK),
        data_label(page, "Mostrar fecha NPS" if page == "experiencia" else "Mostrar fecha de datos"),
    ]
    for field, label, default, x, width in [
        ("periodo", "Período", "Histórico", 32, 464),
        ("canal", "Canal", "Todos", 516, 368),
        ("provincia", "Provincia" if page != "experiencia" else "Provincia · no aplica al NPS", "Todas", 904, 504),
    ]:
        items.append(selector(page, field, label, x, default=default, width=width))
    periods = next(i for i in items if i["name"] == page + "_filtro_periodo")
    periods["filterConfig"] = filters("kpi_contexts", "periodo", VISIBLE_PERIODS, page + "_periodos_visibles")
    return items


def panorama():
    page = "panorama"
    items = common(page)
    items += [
        card(page, "ventas", "kpi_sales", "Mostrar ventas ARS", "Ventas", 32, b.MILLIONS),
        card(page, "ticket", "kpi_sales", "Mostrar ticket ARS", "Ticket promedio", 382, b.THOUSANDS),
        card(page, "activos", "kpi_sessions", "Mostrar activos", "Usuarios activos", 732, '0.00," K"'),
        card(page, "nps", "kpi_nps", "Mostrar NPS", "NPS", 1082, "0.0"),
        chart(page, "ventas_mes", "kpi_sales", "Mostrar ventas ARS", "month_start",
              "Ventas mensuales", (32, 378, 676, 490), fmt=b.MILLIONS),
        chart(page, "activos_mes", "kpi_sessions", "Mostrar activos", "month_start",
              "Usuarios activos por mes · todos los canales", (732, 378, 676, 354), fmt='0.0," K"'),
        card(page, "identificados", "kpi_sessions", "Mostrar identificados", "Usuarios identificados", 732, y=756, height=112),
        card(page, "anonimas", "kpi_sessions", "Mostrar anonimas", "Sesiones anónimas", 1082, y=756, height=112),
    ]
    return items


def mercados():
    page = "mercados"
    items = common(page)
    items += [
        card(page, "ventas", "kpi_sales", "Mostrar ventas ARS", "Ventas", 32, b.MILLIONS),
        card(page, "pedidos", "kpi_sales", "Mostrar pedidos", "Pedidos", 382),
        card(page, "compradores", "kpi_sales", "Mostrar compradores", "Compradores", 732),
        card(page, "ticket", "kpi_sales", "Mostrar ticket ARS", "Ticket promedio", 1082, b.THOUSANDS),
        chart(page, "provincias", "kpi_sales", "Mostrar ventas ARS", "province",
              "Ventas por provincia de envío", (32, 378, 676, 490),
              level="province", kind="clusteredBarChart", fmt=b.MILLIONS),
        chart(page, "ticket_mes", "kpi_sales", "Mostrar ticket ARS", "month_start",
              "Ticket promedio por mes", (732, 378, 676, 490), fmt=b.THOUSANDS),
    ]
    return items


def productos():
    page = "productos"
    items = common(page)
    items += [
        selector(page, "name", "Producto", 32, "dim_product", "Classic A Bottle", width=676),
        card(page, "ventas_producto", "kpi_products", "Mostrar ventas producto ARS",
             "Ventas sin IVA ni envío", 732, b.MILLIONS, y=242, level="product"),
        card(page, "unidades", "kpi_products", "Mostrar unidades",
             "Unidades vendidas", 1082, level="product"),
        chart(page, "producto_mes", "kpi_products", "Mostrar ventas producto ARS", "month_start",
               "Ventas mensuales del producto", (32, 378, 676, 490),
              level="month_product", fmt=b.MILLIONS),
        table(page, "ranking", [
            ("kpi_ranking", "month_start", "Mes", "MMM yyyy"),
             ("kpi_ranking", "posicion", "Puesto", "#,##0"),
            ("kpi_ranking", "producto", "Producto", None),
             ("kpi_ranking", "ventas_producto_ars", "Ventas", b.ARS),
         ], "Ranking mensual · todos los productos", (732, 378, 676, 490)),
    ]
    next(i for i in items if i["name"] == page + "_filtro_name")["position"].update(y=242, height=112)
    ranking = next(i for i in items if i["name"] == page + "_ranking")
    ranking["visual"]["query"]["sortDefinition"] = {
        "sort": [
            {"field": b.column("kpi_ranking", "month_start"), "direction": "Descending"},
            {"field": b.column("kpi_ranking", "posicion"), "direction": "Ascending"},
        ], "isDefaultSort": False,
    }
    # Conditional formatting needs a per-row selector for each column; without it
    # Power BI evaluates the measure once, outside any row, and keeps the default color.
    highlight = {"solid": {"color": {"expr": expr_measure("kpi_ranking", "Color producto ranking")}}}
    ranking["visual"]["objects"]["values"] += [
        {"properties": {"fontColor": highlight}, "selector": {
            "data": [{"dataViewWildcard": {"matchingOption": 1}}], "metadata": projection["queryRef"],
        }}
        for projection in ranking["visual"]["query"]["queryState"]["Values"]["projections"]
    ]
    return items


def experiencia():
    page = "experiencia"
    items = common(page)
    items += [
        card(page, "nps", "kpi_nps", "Mostrar NPS", "NPS", 32, "0.0"),
        card(page, "respuestas", "kpi_nps", "Mostrar respuestas", "Respuestas", 382),
        card(page, "promotores", "kpi_nps", "Mostrar promotores", "Promotores", 732),
        card(page, "detractores", "kpi_nps", "Mostrar detractores", "Detractores", 1082),
        chart(page, "nps_mes", "kpi_nps", "Mostrar NPS", "month_start",
               "NPS mensual · puntos", (32, 378, 676, 490), fmt="0.0"),
        chart(page, "respuestas_mes", "kpi_nps",
              ["Mostrar promotores", "Mostrar pasivos", "Mostrar detractores"], "month_start",
               "Respuestas mensuales por categoría NPS", (732, 378, 676, 490),
               kind="columnChart"),
    ]
    trend = next(i for i in items if i["name"] == page + "_nps_mes")
    trend["visual"]["objects"]["valueAxis"][0]["properties"].update({
        "start": b.literal(-100), "end": b.literal(100),
    })
    return items


def report_files():
    files = {}
    for page, factory in zip(PAGE_ORDER, [panorama, mercados, productos, experiencia]):
        items = factory()
        for index, item in enumerate(items):
            item["position"]["z"] = index
            item["position"]["tabOrder"] = index
        interactions = [
            {"source": source["name"], "target": target["name"], "type": "NoFilter"}
            for source in items
            if source["visual"]["visualType"] not in {"advancedSlicerVisual", "textbox"}
            for target in items if source is not target
        ]
        page_dir = f"{b.REPORT}/definition/pages/{page}"
        files[f"{page_dir}/page.json"] = b.json_text({
            "$schema": b.SCHEMA + "/definition/page/2.0.0/schema.json",
            "name": page, "displayName": TITLES[page][0], "displayOption": "FitToPage",
            "width": 1440, "height": 900, "visualInteractions": interactions,
            "objects": {"background": [{"properties": {
                "color": solid(PAPER), "transparency": b.literal(0),
            }}]},
        })
        for item in items:
            files[f"{page_dir}/visuals/{item['name']}/visual.json"] = b.json_text(item)
    files[f"{b.REPORT}/definition/pages/pages.json"] = b.json_text({
        "$schema": b.SCHEMA + "/definition/pagesMetadata/1.0.0/schema.json",
        "pageOrder": PAGE_ORDER, "activePageName": PAGE_ORDER[0],
    })
    files[f"{b.REPORT}/definition/report.json"] = b.json_text({
        "$schema": b.SCHEMA + "/definition/report/2.0.0/schema.json",
        "themeCollection": {"customTheme": {
            "name": "EcoBottle", "reportVersionAtImport": "5.55", "type": "RegisteredResources",
        }},
        "resourcePackages": [{
            "name": "RegisteredResources", "type": "RegisteredResources",
            "items": [{"name": "EcoBottle", "path": "EcoBottle.json", "type": "CustomTheme"}],
        }],
        "settings": {
            "allowInlineExploration": False, "defaultDrillFilterOtherVisuals": False,
            "isPersistentUserStateDisabled": True,
        },
        "annotations": [{"name": "MetricContract", "value": "SQL KPIs; guarded DAX readout only. BigQuery Import."}],
    })
    files[f"{b.REPORT}/StaticResources/RegisteredResources/EcoBottle.json"] = b.json_text({
        "name": "EcoBottle",
        "dataColors": [GREEN, GOLD, "#A85645", "#446C81", "#809888", "#B6C5B6"],
        "background": PAPER, "foreground": INK, "tableAccent": GREEN,
        "good": GREEN, "neutral": GOLD, "bad": "#A85645",
        "textClasses": {
            "callout": {"fontFace": "Segoe UI", "fontSize": 28, "color": INK},
            "title": {"fontFace": "Segoe UI", "fontSize": 13, "color": INK},
            "header": {"fontFace": "Segoe UI", "fontSize": 12, "color": INK},
            "label": {"fontFace": "Segoe UI", "fontSize": 11, "color": MUTED},
        },
    })
    return files
