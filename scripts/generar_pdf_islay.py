# -*- coding: utf-8 -*-
"""Genera el PDF de votaciones registradas de la provincia de Islay.

Fuente: BD 'actas' (PostgreSQL 16) restaurada desde ll/computo_arequipa.sql.
Los votos digitados viven en la tabla legacy `records` (table_id -> mesa,
candidate_type, candidate_id, votes); las mesas en `tables` y los locales en
`venues`. Solo se consideran actas CON FOTO (image_url no nulo).

Uso:  backend\\venv\\Scripts\\python.exe scripts\\generar_pdf_islay.py
Salida: reporte_votaciones_islay.pdf (raiz del proyecto)
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import psycopg2
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (KeepTogether, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

RAIZ = Path(__file__).resolve().parents[1]
SALIDA = RAIZ / "reporte_votaciones_islay.pdf"

CONN = dict(host="localhost", port=5432, dbname="actas",
            user="postgres", password="Areq2026!pg")

UBIGEO_DISTRITO = {
    "040701": "MOLLENDO", "040702": "COCACHACRA", "040703": "DEAN VALDIVIA",
    "040704": "ISLAY", "040705": "MEJÍA", "040706": "PUNTA DE BOMBÓN",
}

# ---------------------------------------------------------------- estilos
ss = getSampleStyleSheet()
TITULO = ParagraphStyle("titulo", parent=ss["Title"], fontSize=15, leading=19,
                        textColor=colors.HexColor("#1a2f5a"))
SUBTITULO = ParagraphStyle("sub", parent=ss["Normal"], fontSize=9.5, leading=13,
                           alignment=1, textColor=colors.HexColor("#444444"))
SECCION = ParagraphStyle("sec", parent=ss["Heading2"], fontSize=11.5, leading=15,
                         spaceBefore=14, spaceAfter=6,
                         textColor=colors.HexColor("#1a2f5a"))
NOTA = ParagraphStyle("nota", parent=ss["Normal"], fontSize=8, leading=11,
                      textColor=colors.HexColor("#333333"))
CELDA = ParagraphStyle("celda", parent=ss["Normal"], fontSize=7.5, leading=9.2)
CELDA_B = ParagraphStyle("celdaB", parent=CELDA, fontName="Helvetica-Bold")

AZUL = colors.HexColor("#1a2f5a")
GRIS_CLARO = colors.HexColor("#eef1f6")
GRIS_TOTAL = colors.HexColor("#dce4f0")


def celda(texto: str, bold: bool = False) -> Paragraph:
    return Paragraph(texto, CELDA_B if bold else CELDA)


def estilo_tabla(filas: int, columnas: int, totalDesde: int | None = None) -> TableStyle:
    st = [
        ("BACKGROUND", (0, 0), (-1, 0), AZUL),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 7.5),
        ("ALIGN", (2, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9aa7bd")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, GRIS_CLARO]),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ]
    if totalDesde is not None:
        st += [("BACKGROUND", (0, totalDesde), (-1, -1), GRIS_TOTAL),
               ("FONTNAME", (0, totalDesde), (-1, -1), "Helvetica-Bold")]
    return TableStyle(st)


# ---------------------------------------------------------------- datos
def cargar_datos():
    con = psycopg2.connect(**CONN)
    cur = con.cursor()

    # contexto regional: mesas con foto por provincia
    cur.execute("""
        SELECT substring(v.ubigeo, 1, 4), count(*)
        FROM tables t JOIN venues v ON v.id = t.venue_id
        WHERE t.image_url IS NOT NULL GROUP BY 1 ORDER BY 2 DESC""")
    foto_por_provincia = cur.fetchall()

    # cobertura de Islay
    cur.execute("""
        SELECT count(DISTINCT v.id), count(DISTINCT t.id)
        FROM venues v LEFT JOIN tables t ON t.venue_id = v.id
        WHERE v.ubigeo LIKE '0407%'""")
    n_locales, n_mesas = cur.fetchone()

    # mesas de Islay con votos digitados + metadata por columna
    cur.execute("""
        SELECT t.id, t.numero_mesa, v.name, v.ubigeo, t.status,
               m.total_electores, m.total_votantes,
               m.blancos_distrital, m.nulos_distrital, m.impugnados_distrital,
               m.blancos_provincial, m.nulos_provincial, m.impugnados_provincial,
               m.blancos_consejero, m.nulos_consejero, m.impugnados_consejero,
               m.blancos_regional, m.nulos_regional, m.impugnados_regional
        FROM tables t
        JOIN venues v ON v.id = t.venue_id
        LEFT JOIN acta_metadata m ON m.table_id = t.id
        WHERE v.ubigeo LIKE '0407%'
          AND EXISTS (SELECT 1 FROM records r WHERE r.table_id = t.id)
        ORDER BY t.numero_mesa""")
    cols = [d[0] for d in cur.description]
    mesas = [dict(zip(cols, fila)) for fila in cur.fetchall()]

    ids = [m["id"] for m in mesas]

    # votos
    cur.execute("""
        SELECT table_id, candidate_type, candidate_id, votes
        FROM records WHERE table_id = ANY(%s)""", (ids,))
    votos = cur.fetchall()

    # catalogo de candidatos que aparecen en esas mesas
    catalogos = {
        "regional": ("regional_candidates", "id"),
        "provincial": ("provincial_candidates", "id"),
        "consejero": ("consejero_candidates", "id"),
        "district": ("district_candidates", "id"),
    }
    candidatos = {}
    for tipo, (tabla, _) in catalogos.items():
        ids_tipo = {cid for _, t2, cid, _ in votos if t2 == tipo}
        if not ids_tipo:
            continue
        cur.execute(f"SELECT id, name, party FROM {tabla} WHERE id = ANY(%s)",
                    (sorted(ids_tipo),))
        for cid, nombre, org in cur.fetchall():
            candidatos[(tipo, cid)] = (nombre.strip(), (org or "").strip())

    con.close()

    # presencia: (tipo, mesa) con registros; y votos por (tipo, cand, mesa)
    presentes = {(t, m) for _, t, _, _ in votos for m in [_] if True}
    presentes = {(t, m) for m, t, _, _ in votos}
    matriz: dict[tuple, int] = {}
    for mesa_id, tipo, cid, v in votos:
        matriz[(tipo, cid, mesa_id)] = v or 0
    return (mesas, votos, matriz, presentes, candidatos,
            foto_por_provincia, n_locales, n_mesas)


# ---------------------------------------------------------------- pdf
def matriz_tipo(tipo, titulo, mesas, matriz, presentes, candidatos, story, cols_meta):
    """Tabla candidato x mesas para un tipo de eleccion."""
    ids_cand = sorted({cid for (t, cid) in candidatos if t == tipo
                       and any((tipo, m["id"]) in presentes for m in mesas)})
    if not ids_cand:
        return
    story.append(Paragraph(titulo, SECCION))

    header = [celda("Candidato", True), celda("Organización", True)]
    header += [celda(('*' if m["status"] == "requires_review" else '') + m["numero_mesa"], True)
               for m in mesas]
    header.append(celda("TOTAL", True))
    filas = [header]

    totales_cand = []
    for cid in ids_cand:
        nombre, org = candidatos[(tipo, cid)]
        vals = []
        for m in mesas:
            if (tipo, m["id"]) in presentes:
                vals.append(matriz.get((tipo, cid, m["id"]), 0))
            else:
                vals.append(None)
        total = sum(v for v in vals if v is not None)
        totales_cand.append((total, nombre, org))
        filas.append([celda(nombre), celda(org)]
                     + [celda("—" if v is None else str(v)) for v in vals]
                     + [celda(str(total), True)])

    # ordenar candidatos por total descendente (reconstruir filas)
    orden = sorted(range(len(ids_cand)), key=lambda i: -totales_cand[i][0])
    filas = [filas[0]] + [filas[1 + i] for i in orden]
    totales_cand = [totales_cand[i] for i in orden]

    # filas de cierre: suma, blancos, nulos, impugnados, votantes
    def fila_cierre(etiqueta, key_b, key_n, key_i):
        fila = [celda(etiqueta, True), celda("", True)]
        for m in mesas:
            if (tipo, m["id"]) not in presentes:
                fila.append(celda("—"))
            elif key_b is None:
                fila.append(celda(str(sum(matriz.get((tipo, cid, m["id"]), 0)
                                          for cid in ids_cand)), True))
            else:
                fila.append(celda(f"{m[key_b] or 0} / {m[key_n] or 0} / {m[key_i] or 0}"))
        fila.append(celda("—" if key_b is not None else
                          str(sum(matriz.get((tipo, cid, m["id"]), 0)
                                  for cid in ids_cand for m in mesas
                                  if (tipo, m["id"]) in presentes)), True))
        return fila

    filas.append(fila_cierre("Votos válidos (suma)", None, None, None))
    filas.append(fila_cierre("Blancos / Nulos / Impug.", cols_meta[0], cols_meta[1], cols_meta[2]))

    ancho_cand, ancho_org = 5.3 * cm, 4.4 * cm
    ancho_mesa = 1.32 * cm
    ancho_total = 1.5 * cm
    tabla = Table(filas, colWidths=[ancho_cand, ancho_org]
                  + [ancho_mesa] * len(mesas) + [ancho_total],
                  repeatRows=1)
    tabla.setStyle(estilo_tabla(len(filas), len(header), totalDesde=len(filas) - 2))
    story.append(tabla)
    story.append(Spacer(1, 0.15 * cm))
    ganador = totales_cand[0]
    story.append(Paragraph(
        f"<b>Mayor votación:</b> {ganador[1]} ({ganador[2]}) con {ganador[0]} votos "
        f"en {len(mesas)} acta(s) digitada(s).", NOTA))


def construir_pdf():
    (mesas, votos, matriz, presentes, candidatos,
     foto_prov, n_locales, n_mesas) = cargar_datos()

    prov_nombres = {"0401": "Arequipa", "0402": "Camaná", "0405": "Castilla",
                    "0407": "Islay", "0403": "Caylloma", "0404": "Caravelí",
                    "0406": "Condesuyos", "0408": "La Unión"}
    tot_votantes = sum(m["total_votantes"] or 0 for m in mesas)
    n_proc = sum(1 for m in mesas if m["status"] == "processed")

    doc = SimpleDocTemplate(str(SALIDA), pagesize=A4,
                            leftMargin=1.5 * cm, rightMargin=1.5 * cm,
                            topMargin=1.4 * cm, bottomMargin=1.4 * cm,
                            title="Votaciones registradas — Provincia de Islay",
                            author="Cómputo Arequipa")

    def encabezado(canv, doc_):
        canv.saveState()
        canv.setFont("Helvetica-Bold", 8)
        canv.setFillColor(AZUL)
        canv.drawString(1.5 * cm, A4[1] - 0.9 * cm, "CÓMPUTO AREQUIPA — ELECCIONES REGIONALES Y MUNICIPALES 2026")
        canv.setFont("Helvetica", 8)
        canv.drawRightString(A4[0] - 1.5 * cm, A4[1] - 0.9 * cm,
                             f"Página {canv.getPageNumber()}")
        canv.setStrokeColor(AZUL)
        canv.setLineWidth(0.8)
        canv.line(1.5 * cm, A4[1] - 1.05 * cm, A4[0] - 1.5 * cm, A4[1] - 1.05 * cm)
        canv.restoreState()

    story = []
    story.append(Paragraph("CONSOLIDADO DE VOTACIONES REGISTRADAS<br/>PROVINCIA DE ISLAY (UBIGEO 0407)", TITULO))
    story.append(Spacer(1, 0.2 * cm))
    story.append(Paragraph(
        "Fuente: base de datos <b>actas</b> (PostgreSQL 16), restaurada del dump "
        "<b>computo_arequipa.sql</b>. Votos digitados en el sistema legacy (tabla records).<br/>"
        f"Generado: {datetime.now():%d/%m/%Y %H:%M} — Considera únicamente actas <b>CON FOTO</b> y con votos registrados.",
        SUBTITULO))

    # 1. resumen
    story.append(Paragraph("1. Resumen general", SECCION))
    resumen = [
        [celda("Locales de votación en Islay", True), celda(str(n_locales))],
        [celda("Mesas habilitadas en Islay", True), celda(str(n_mesas))],
        [celda("Mesas con votos registrados (con foto)", True), celda(f"{len(mesas)}")],
        [celda("Mesas procesadas / por revisar", True),
         celda(f"{n_proc} / {len(mesas) - n_proc}")],
        [celda("Electores que sufragaron (sumaria)", True), celda(f"{tot_votantes}")],
    ]
    t = Table(resumen, colWidths=[9 * cm, 3.2 * cm], hAlign="LEFT")
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9aa7bd")),
        ("BACKGROUND", (0, 0), (0, -1), GRIS_CLARO),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    story.append(t)

    # 2. detalle por mesa
    story.append(Paragraph("2. Actas con votos registrados (por mesa)", SECCION))
    enc = [celda("Mesa", True), celda("Local de votación", True), celda("Distrito", True),
           celda("Electores", True), celda("Votantes", True), celda("Estado", True),
           celda("Foto", True)]
    filas = [enc]
    for m in mesas:
        estado = "Procesada" if m["status"] == "processed" else "Requiere revisión *"
        filas.append([
            celda(m["numero_mesa"], True),
            celda(m["name"].title()),
            celda(UBIGEO_DISTRITO.get(m["ubigeo"], m["ubigeo"])),
            celda(str(m["total_electores"] or m["total_votantes"] or "—")),
            celda(str(m["total_votantes"] or "—")),
            celda(estado),
            celda("Sí"),
        ])
    t = Table(filas, colWidths=[1.6 * cm, 6.6 * cm, 2.6 * cm, 1.9 * cm, 1.9 * cm, 2.6 * cm, 1.2 * cm],
              repeatRows=1)
    t.setStyle(estilo_tabla(len(filas), 7))
    story.append(t)
    story.append(Paragraph("* Acta marcada por el sistema con descuadres; pendiente de validación.", NOTA))

    # 3. resultados
    story.append(Paragraph("3. Resultados por tipo de elección", SECCION))
    story.append(Paragraph(
        "Columnas: número de mesa. «—» = la mesa no tiene registros de ese tipo. "
        "El candidato con mayor votación aparece primero.", NOTA))
    matriz_tipo("regional", "3.1  Gobernador Regional (Cusco–Arequipa — lista regional)",
                mesas, matriz, presentes, candidatos, story,
                ("blancos_regional", "nulos_regional", "impugnados_regional"))
    matriz_tipo("consejero", "3.2  Consejero Regional por la provincia de Islay",
                mesas, matriz, presentes, candidatos, story,
                ("blancos_consejero", "nulos_consejero", "impugnados_consejero"))
    matriz_tipo("provincial", "3.3  Alcaldía Provincial de Islay (Mollendo)",
                mesas, matriz, presentes, candidatos, story,
                ("blancos_provincial", "nulos_provincial", "impugnados_provincial"))
    matriz_tipo("district", "3.4  Alcaldía Distrital de Mejía",
                mesas, matriz, presentes, candidatos, story,
                ("blancos_distrital", "nulos_distrital", "impugnados_distrital"))

    # 4. observaciones
    story.append(Paragraph("4. Observaciones y alcance de los datos", SECCION))
    dist_foto = ", ".join(f"{prov_nombres.get(p, p)}: {n}" for p, n in foto_prov)
    observaciones = [
        f"El sistema registra <b>166 mesas con foto</b> en toda la región. Solo <b>5</b> "
        f"pertenecen a Islay y son las únicas con votos digitados en esta base. "
        f"Distribución de las 166: {dist_foto}.",
        "Los votos provienen de la tabla legacy <b>records</b> del dump; las tablas del "
        "esquema nuevo (actas, detalle_votos_acta) están vacías en el dump de origen, por "
        "lo que el consolidado se calculó directamente sobre records + candidates.",
        "La mesa <b>009257</b> (IE Víctor M. Torres Cáceres, distrito Punta de Bombón) solo tiene "
        "registros de Gobernador Regional y Consejero Regional; no contiene votos de "
        "alcaldía provincial ni distrital.",
        "La mesa <b>009177</b> (distrito Cocachacra) tiene las candidaturas provinciales y distritales en ceros "
        "(solo gobernador y consejero registran votos).",
        "Las mesas <b>009177</b> y <b>009182</b> quedaron con estado «Requiere revisión» "
        "por descuadres detectados al digitación; sus cifras no están validadas.",
        "No hay actas digitadas para los distritos de Mollendo, Dean Valdivia, Islay "
        "ni Mejía en esta base.",
    ]
    for i, obs in enumerate(observaciones, 1):
        story.append(Paragraph(f"{i}. {obs}", NOTA))
        story.append(Spacer(1, 0.08 * cm))

    doc.build(story, onFirstPage=encabezado, onLaterPages=encabezado)
    print(f"[ok] PDF generado: {SALIDA}")


if __name__ == "__main__":
    try:
        construir_pdf()
    except Exception as e:
        print(f"[error] {e}", file=sys.stderr)
        raise
