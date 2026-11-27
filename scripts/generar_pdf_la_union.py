# -*- coding: utf-8 -*-
"""Genera el PDF del padrón de locales y mesas de votación de la
provincia de La Unión (ubigeo 0408), con detalle mesa por mesa.

Fuente: la misma base que usa la aplicación (``DATABASE_URL`` de
``backend/.env``): locales en ``venues``, mesas y electores hábiles en
``tables``, nombres de distrito en ``app.core.ubigeo_catalogo``.

Contenido:
  1. Resumen general de la provincia.
  2. Resumen por distrito (locales, mesas, electores).
  3. Detalle por distrito: cada local con dirección, y debajo cada una de
     sus mesas numeradas con sus electores hábiles; subtotales por local y
     total por distrito.
  4. Fichas de local: ubigeo, sector, dirección y coordenadas.

Uso (desde la raíz del proyecto):
    backend\\venv\\Scripts\\python.exe scripts\\generar_pdf_la_union.py
Salida:
    reporte_padron_la_union.pdf (raíz del proyecto)
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "backend"))

from reportlab.lib import colors  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet  # noqa: E402
from reportlab.lib.units import cm  # noqa: E402
from reportlab.platypus import (KeepTogether, Paragraph, SimpleDocTemplate,  # noqa: E402
                                Spacer, Table, TableStyle)

from app.core.database import SessionLocal  # noqa: E402
from app.core.models import Table as Mesa  # noqa: E402
from app.core.models import Venue  # noqa: E402
from app.core.ubigeo_catalogo import DISTRITOS  # noqa: E402

SALIDA = RAIZ / "reporte_padron_la_union.pdf"
PREFIJO = "0408"          # provincia de La Unión
PROVINCIA = "LA UNIÓN"

DISTRITOS_UNION = {u: d for u, p, d in DISTRITOS if u.startswith(PREFIJO)}

# ------------------------------------------------------------------ estilos
ss = getSampleStyleSheet()
TITULO = ParagraphStyle("titulo", parent=ss["Title"], fontSize=15, leading=19,
                        textColor=colors.HexColor("#1a2f5a"))
SUBTITULO = ParagraphStyle("sub", parent=ss["Normal"], fontSize=9, leading=12,
                           alignment=1, textColor=colors.HexColor("#444444"))
SECCION = ParagraphStyle("sec", parent=ss["Heading2"], fontSize=11.5, leading=15,
                         spaceBefore=14, spaceAfter=6,
                         textColor=colors.HexColor("#1a2f5a"))
DISTRITO_H = ParagraphStyle("distrito", parent=ss["Heading3"], fontSize=10.5,
                            leading=14, spaceBefore=10, spaceAfter=4,
                            textColor=colors.HexColor("#0f1f3d"))
NOTA = ParagraphStyle("nota", parent=ss["Normal"], fontSize=7.8, leading=10.5,
                      textColor=colors.HexColor("#333333"))
CELDA = ParagraphStyle("celda", parent=ss["Normal"], fontSize=7.8, leading=9.6)
CELDA_B = ParagraphStyle("celdaB", parent=CELDA, fontName="Helvetica-Bold")
CELDA_C = ParagraphStyle("celdaC", parent=CELDA, fontSize=7.6, leading=9.2)
CELDA_CB = ParagraphStyle("celdaCB", parent=CELDA_C, fontName="Helvetica-Bold")

AZUL = colors.HexColor("#1a2f5a")
GRIS_CLARO = colors.HexColor("#eef1f6")
GRIS_TOTAL = colors.HexColor("#dce4f0")
GRIS_DIST = colors.HexColor("#c8d4e6")
BORDE = colors.HexColor("#9aa7bd")


def celda(texto, bold: bool = False, compacta: bool = False) -> Paragraph:
    if compacta:
        return Paragraph(str(texto), CELDA_CB if bold else CELDA_C)
    return Paragraph(str(texto), CELDA_B if bold else CELDA)


def estilo_tabla(filas: int, totales: list[int] | None = None,
                 compacta: bool = False) -> TableStyle:
    pad = 1.9 if compacta else 2.6
    st = [
        ("BACKGROUND", (0, 0), (-1, 0), AZUL),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 7.8),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDE),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, GRIS_CLARO]),
        ("TOPPADDING", (0, 0), (-1, -1), pad),
        ("BOTTOMPADDING", (0, 0), (-1, -1), pad),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ]
    for fila in totales or []:
        st += [("BACKGROUND", (0, fila), (-1, fila), GRIS_TOTAL),
               ("FONTNAME", (0, fila), (-1, fila), "Helvetica-Bold")]
    return TableStyle(st)


def num(valor) -> str:
    if valor is None:
        return "—"
    return f"{int(valor):,}".replace(",", " ")


# ------------------------------------------------------------------ datos
def cargar_datos():
    db = SessionLocal()
    try:
        filas = (
            db.query(Venue, Mesa)
            .join(Mesa, Mesa.venue_id == Venue.id)
            .filter(Venue.ubigeo.like(f"{PREFIJO}%"))
            .order_by(Venue.ubigeo, Venue.name, Mesa.numero_mesa)
            .all()
        )
    finally:
        db.close()

    locales: dict[int, dict] = {}
    for venue, mesa in filas:
        reg = locales.setdefault(venue.id, {
            "id": venue.id,
            "ubigeo": venue.ubigeo,
            "distrito": DISTRITOS_UNION.get(venue.ubigeo, venue.ubigeo),
            "nombre": venue.name.strip().upper(),
            "direccion": (venue.address or "—").strip().upper(),
            "sector": (venue.sector or "—").strip().upper(),
            "lat": venue.latitude,
            "lon": venue.longitude,
            "mesas": [],
            "electores": 0,
        })
        reg["mesas"].append({
            "numero": mesa.numero_mesa,
            "electores": mesa.electores_habiles,
        })
        reg["electores"] += mesa.electores_habiles or 0

    for reg in locales.values():
        reg["mesas"].sort(key=lambda m: m["numero"])
    return sorted(locales.values(), key=lambda x: (x["ubigeo"], x["nombre"]))


def resumen_distritos(locales: list[dict]) -> list[dict]:
    salida = []
    for ubigeo in sorted({l["ubigeo"] for l in locales}):
        grupo = [l for l in locales if l["ubigeo"] == ubigeo]
        salida.append({
            "ubigeo": ubigeo,
            "distrito": DISTRITOS_UNION.get(ubigeo, ubigeo),
            "locales": len(grupo),
            "mesas": sum(len(l["mesas"]) for l in grupo),
            "electores": sum(l["electores"] for l in grupo),
        })
    return salida


# ------------------------------------------------------------------ pdf
def construir_pdf() -> Path:
    locales = cargar_datos()
    distritos = resumen_distritos(locales)
    total_locales = len(locales)
    total_mesas = sum(len(l["mesas"]) for l in locales)
    total_electores = sum(l["electores"] for l in locales)
    max_electores = max((l["electores"] for l in locales), default=0)

    doc = SimpleDocTemplate(
        str(SALIDA), pagesize=A4,
        leftMargin=1.3 * cm, rightMargin=1.3 * cm,
        topMargin=1.5 * cm, bottomMargin=1.4 * cm,
        title=f"Padrón de locales y mesas de votación — Provincia de {PROVINCIA}",
        author="Cómputo Arequipa",
    )

    def encabezado(canv, _doc):
        canv.saveState()
        canv.setFont("Helvetica-Bold", 8)
        canv.setFillColor(AZUL)
        canv.drawString(1.3 * cm, A4[1] - 0.95 * cm,
                        "CÓMPUTO AREQUIPA — SEGUNDA ELECCIÓN REGIONAL 2026")
        canv.setFont("Helvetica", 8)
        canv.drawRightString(A4[0] - 1.3 * cm, A4[1] - 0.95 * cm,
                             f"Página {canv.getPageNumber()}")
        canv.setStrokeColor(AZUL)
        canv.setLineWidth(0.8)
        canv.line(1.3 * cm, A4[1] - 1.1 * cm, A4[0] - 1.3 * cm, A4[1] - 1.1 * cm)
        canv.restoreState()

    def pie(canv, _doc):
        canv.saveState()
        canv.setFont("Helvetica", 7)
        canv.setFillColor(colors.HexColor("#666666"))
        canv.drawString(1.3 * cm, 0.8 * cm,
                        f"Padrón ONPE — Provincia de {PROVINCIA} (ubigeo {PREFIJO})")
        canv.drawRightString(A4[0] - 1.3 * cm, 0.8 * cm,
                             "Documento de trabajo interno")
        canv.restoreState()

    story = []
    story.append(Paragraph(
        f"PADRÓN DE LOCALES Y MESAS DE VOTACIÓN<br/>PROVINCIA DE {PROVINCIA} "
        f"(UBIGEO {PREFIJO})", TITULO))
    story.append(Spacer(1, 0.2 * cm))
    story.append(Paragraph(
        "Fuente: padrón ONPE cargado en el sistema (tablas <b>venues</b> y "
        "<b>tables</b> de la base de datos de la aplicación). Electores hábiles "
        "según el padrón por mesa.<br/>"
        f"Generado: {datetime.now():%d/%m/%Y %H:%M} — {total_locales} locales, "
        f"{total_mesas} mesas, {len(distritos)} distritos, "
        f"{num(total_electores)} electores hábiles.", SUBTITULO))

    # ---------------------------------------------------------- 1. Resumen
    story.append(Paragraph("1. Resumen general", SECCION))
    resumen = [
        [celda("Provincia", True), celda(f"{PROVINCIA} (ubigeo {PREFIJO})")],
        [celda("Distritos con locales", True), celda(str(len(distritos)))],
        [celda("Locales de votación", True), celda(str(total_locales))],
        [celda("Mesas de sufragio", True), celda(str(total_mesas))],
        [celda("Electores hábiles (padrón)", True), celda(num(total_electores))],
        [celda("Electores por mesa (mín. / máx.)", True),
         celda(f"{min((m['electores'] or 0) for l in locales for m in l['mesas'])} / "
               f"{max((m['electores'] or 0) for l in locales for m in l['mesas'])}")],
        [celda("Promedio de mesas por local", True),
         celda(f"{total_mesas / total_locales:.2f}" if locales else "0")],
        [celda("Local con más electores", True),
         celda(next((f"{l['nombre']} ({num(l['electores'])})"
                     for l in locales if l["electores"] == max_electores), "—"))],
    ]
    t = Table(resumen, colWidths=[7.4 * cm, 11.0 * cm], hAlign="LEFT")
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, BORDE),
        ("BACKGROUND", (0, 0), (0, -1), GRIS_CLARO),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    story.append(t)

    # ------------------------------------------------- 2. Resumen distritos
    story.append(Paragraph("2. Resumen por distrito", SECCION))
    enc = [celda("Ubigeo", True), celda("Distrito", True), celda("Locales", True),
           celda("Mesas", True), celda("Electores hábiles", True),
           celda("% del padrón", True)]
    filas = [enc]
    for d in distritos:
        pct = (100.0 * d["electores"] / total_electores) if total_electores else 0
        filas.append([
            celda(d["ubigeo"]), celda(d["distrito"]), celda(d["locales"]),
            celda(d["mesas"]), celda(num(d["electores"])), celda(f"{pct:.1f} %"),
        ])
    filas.append([
        celda("TOTAL", True), celda(PROVINCIA, True), celda(total_locales, True),
        celda(total_mesas, True), celda(num(total_electores), True),
        celda("100,0 %", True),
    ])
    t = Table(filas, colWidths=[1.7 * cm, 3.4 * cm, 1.8 * cm, 1.6 * cm, 2.8 * cm, 2.2 * cm],
              hAlign="LEFT", repeatRows=1)
    t.setStyle(estilo_tabla(len(filas), totales=[len(filas) - 1]))
    story.append(t)

    # --------------------------------------- 3. Detalle mesa por mesa
    story.append(Paragraph("3. Detalle de mesas por local y distrito", SECCION))
    story.append(Paragraph(
        "Cada local despliega todas sus mesas una por una: número de mesa y electores "
        "hábiles asignados en el padrón ONPE. Al cierre de cada local va su subtotal y "
        "al cierre de cada distrito su total, que cierra contra el punto 2.", NOTA))
    story.append(Spacer(1, 0.3 * cm))

    MAX_MESAS_FILA = 7
    ancho_col = 19.0 * cm / MAX_MESAS_FILA

    for d in distritos:
        grupo = [l for l in locales if l["ubigeo"] == d["ubigeo"]]
        filas = []
        bandas_local = []
        subtotales = []

        for l in grupo:
            # Banda de local: nombre + dirección + sector
            filas.append([
                celda(f"{l['nombre']}  ·  {l['direccion']}", True, True),
                celda(f"Sector {l['sector']} · ubigeo {l['ubigeo']}", True, True),
            ] + [""] * (MAX_MESAS_FILA - 2))
            bandas_local.append(len(filas) - 1)

            # Mesas del local en una fila (o varias si supera el máximo)
            mesas = l["mesas"]
            for i in range(0, len(mesas), MAX_MESAS_FILA):
                tramo = mesas[i:i + MAX_MESAS_FILA]
                fila = []
                for m in tramo:
                    fila.append(celda(
                        f"<b>{m['numero']}</b><br/>{num(m['electores'])} electores",
                        False, True))
                fila += [celda("", False, True)] * (MAX_MESAS_FILA - len(tramo))
                filas.append(fila)

            filas.append([
                celda(f"Subtotal {l['nombre']}: {len(mesas)} mesa(s) · "
                      f"{num(l['electores'])} electores hábiles", True, True),
            ] + [""] * (MAX_MESAS_FILA - 1))
            subtotales.append(len(filas) - 1)

        anchos = [ancho_col] * MAX_MESAS_FILA
        t = Table(filas, colWidths=anchos, repeatRows=0)
        st = TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.35, BORDE),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("TOPPADDING", (0, 0), (-1, -1), 2.2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2.2),
            ("LEFTPADDING", (0, 0), (-1, -1), 2),
            ("RIGHTPADDING", (0, 0), (-1, -1), 2),
        ])
        for fila in bandas_local:
            st.add("SPAN", (0, fila), (-1, fila))
            st.add("BACKGROUND", (0, fila), (-1, fila), AZUL)
            st.add("TEXTCOLOR", (0, fila), (-1, fila), colors.white)
            st.add("ALIGN", (1, fila), (-1, fila), "RIGHT")
            st.add("TOPPADDING", (0, fila), (-1, fila), 3)
            st.add("BOTTOMPADDING", (0, fila), (-1, fila), 3)
        for fila in subtotales:
            st.add("SPAN", (0, fila), (-1, fila))
            st.add("BACKGROUND", (0, fila), (-1, fila), GRIS_TOTAL)
            st.add("ALIGN", (0, fila), (-1, fila), "LEFT")
        t.setStyle(st)

        cierre = [[
            celda(f"TOTAL {d['distrito']} — {d['locales']} local(es) · "
                  f"{d['mesas']} mesas · {num(d['electores'])} electores hábiles",
                  True, True),
        ]]
        tc = Table(cierre, colWidths=[19.0 * cm])
        tc.setStyle(TableStyle([
            ("SPAN", (0, 0), (-1, -1)),
            ("BACKGROUND", (0, 0), (-1, -1), GRIS_DIST),
            ("BOX", (0, 0), (-1, -1), 0.9, AZUL),
            ("LINEABOVE", (0, 0), (-1, 0), 0.9, AZUL),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))

        encabezado_distrito = Paragraph(
            f"{d['distrito']} (ubigeo {d['ubigeo']}) — {d['locales']} local(es), "
            f"{d['mesas']} mesas, {num(d['electores'])} electores hábiles",
            DISTRITO_H)
        story.append(KeepTogether([encabezado_distrito, Spacer(1, 0.08 * cm), t, tc]))
        story.append(Spacer(1, 0.45 * cm))

    # --------------------------------------------- 4. Fichas de local
    story.append(Paragraph("4. Fichas de local de votación", SECCION))
    for d in distritos:
        grupo = [l for l in locales if l["ubigeo"] == d["ubigeo"]]
        bloque = [Paragraph(d["distrito"], DISTRITO_H)]
        for l in grupo:
            rango = ", ".join(m["numero"] for m in l["mesas"])
            filas = [
                [celda("Local de votación", True), celda(l["nombre"])],
                [celda("Dirección", True), celda(l["direccion"])],
                [celda("Distrito / ubigeo", True),
                 celda(f"{d['distrito']} · {l['ubigeo']}")],
                [celda("Sector", True), celda(l["sector"])],
                [celda("Mesas", True),
                 celda(f"{len(l['mesas'])} ({rango})")],
                [celda("Electores hábiles", True), celda(num(l["electores"]))],
                [celda("Coordenadas", True),
                 celda(f"{l['lat']:.6f}, {l['lon']:.6f}")],
            ]
            t = Table(filas, colWidths=[3.6 * cm, 14.8 * cm], hAlign="LEFT")
            t.setStyle(TableStyle([
                ("GRID", (0, 0), (-1, -1), 0.35, BORDE),
                ("BACKGROUND", (0, 0), (0, -1), GRIS_CLARO),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 1.8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1.8),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
            ]))
            bloque.append(KeepTogether([t, Spacer(1, 0.16 * cm)]))
        story.append(KeepTogether(bloque))

    doc.build(story, onFirstPage=encabezado, onLaterPages=encabezado)

    print(f"[ok] PDF generado: {SALIDA}")
    print(f"     {total_locales} locales / {total_mesas} mesas / "
          f"{total_electores} electores hábiles / {len(distritos)} distritos")
    return SALIDA


if __name__ == "__main__":
    try:
        construir_pdf()
    except Exception as e:  # pragma: no cover
        print(f"[error] {e}", file=sys.stderr)
        raise
