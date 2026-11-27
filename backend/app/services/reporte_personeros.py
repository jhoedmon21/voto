"""Reporte imprimible de cobertura de personeros por distrito.

La pregunta que resuelve este documento es la de la reunión de la mañana:
*de los colegios de este distrito, ¿cuáles están copados, cuáles están vacíos y
cuánta gente falta?* Por eso el cuerpo del PDF es una línea por local de
votación, no una lista de personas: el local es la unidad que se cubre. Debajo
de cada colegio van los **números de mesa** que siguen sin personero, para que
la hoja se pueda usar en la puerta del local sin abrir la aplicación.

Reglas de cálculo, alineadas con `/api/sv/personeros`:

* Sólo cuentan las asignaciones activas (ASIGNADO, CONFIRMADO o PRESENTE);
  una asignación retirada no cubre la mesa.
* Una mesa está cubierta si tiene **al menos un** personero activo; un colegio
  está copado si todas sus mesas lo están.
* «Se necesitan» es igual a «faltan»: un personero por mesa sin cobertura.
  No se inventa un requerimiento de dos por mesa porque el padrón no lo dice.
* Los colegios se ordenan con los faltantes primero, y dentro de cada grupo por
  nombre: la primera hoja es la lista de trabajo del día.

El PDF se arma con reportlab (ya es dependencia por las credenciales) en A4
vertical, texto vectorial y sin imágenes, para que imprima legible en blanco y
negro y pese pocos kilobytes.
"""
from __future__ import annotations

import io
from datetime import datetime

from sqlalchemy.orm import Session

from app.core.models import AsignacionPersonero, Table, Usuario, Venue
from app.services import sv_computo as comp

PARTIDO = "FUERZA AREQUIPEÑA"
ESTADOS_ACTIVOS = ("ASIGNADO", "CONFIRMADO", "PRESENTE")

# Tinta del sistema (misma paleta que la app).
INK = "#1D1D1F"
GRIS = "#6E6E73"
TENUE = "#86868B"
LINEA = "#D6D6D6"
NIEBLA = "#F5F5F7"
ROJO = "#C21C16"
VERDE = "#0E7A4A"

TEXTO_LEGAL = (
    "La cobertura cuenta sólo asignaciones activas (asignado, confirmado o "
    "presente). Una mesa puede tener titular y suplente; el faltante se mide "
    "por mesa sin ningún personero activo. Documento de trabajo interno: no "
    "reemplaza la acreditación oficial ante la ONPE."
)


def _miles(n: int) -> str:
    return f"{n:,}"


def _plural(n: int, singular: str, plural: str) -> str:
    """«1 colegio», «12 colegios»: el reporte se lee en voz alta en la reunión.
    """
    return f"{_miles(n)} {singular if n == 1 else plural}"


# El catálogo de ubigeos guarda los nombres en mayúsculas (vienen de la ONPE);
# en un documento se escriben capitalizados, con las partículas en minúscula.
_PARTICULAS = {"de", "del", "la", "las", "los", "y", "e", "el"}


def _titulo(texto: str) -> str:
    palabras = (texto or "").strip().lower().split()
    return " ".join(
        palabra if i and palabra in _PARTICULAS
        else palabra[:1].upper() + palabra[1:]
        for i, palabra in enumerate(palabras)
    )


def cobertura_distrito(db: Session, ubigeo: str) -> dict:
    """Arma la cobertura de un distrito: totales, colegios y equipo.

    Devuelve un diccionario plano (sin ORM) para poder imprimirlo, testearlo o
    serializarlo sin arrastrar la sesión de base de datos.
    """
    distrito = comp.UBIGEO_DISTRITO.get(ubigeo)
    if distrito is None:
        raise ValueError(f"ubigeo {ubigeo!r} no pertenece a Arequipa")

    mesas = (
        db.query(Table.id, Table.numero_mesa, Table.venue_id,
                 Venue.name, Venue.address)
        .join(Venue, Venue.id == Table.venue_id)
        .filter(Venue.ubigeo == ubigeo)
        .all()
    )

    local_de_mesa: dict[int, int] = {}
    por_local: dict[int, dict] = {}
    for mesa_id, numero, venue_id, nombre, direccion in mesas:
        local_de_mesa[int(mesa_id)] = int(venue_id)
        fila = por_local.setdefault(int(venue_id), {
            "nombre": nombre or "Local sin nombre",
            "direccion": (direccion or "").strip(),
            "mesas": set(),
            "numeros": {},
            "cubiertas": set(),
            "personeros": set(),
        })
        fila["mesas"].add(int(mesa_id))
        fila["numeros"][int(mesa_id)] = (numero or "").strip()

    equipo: dict[int, dict] = {}
    if local_de_mesa:
        asignaciones = (
            db.query(AsignacionPersonero.mesa_id, AsignacionPersonero.usuario_id,
                     Usuario.nombres, Usuario.apellidos, Usuario.dni,
                     Usuario.telefono)
            .join(Usuario, Usuario.id == AsignacionPersonero.usuario_id)
            .filter(AsignacionPersonero.mesa_id.in_(local_de_mesa.keys()),
                    AsignacionPersonero.estado.in_(ESTADOS_ACTIVOS))
            .all()
        )
        for mesa_id, usuario_id, nombres, apellidos, dni, telefono in asignaciones:
            mesa_id, usuario_id = int(mesa_id), int(usuario_id)
            local = por_local[local_de_mesa[mesa_id]]
            local["cubiertas"].add(mesa_id)
            nombre = f"{nombres or ''} {apellidos or ''}".strip() or f"Usuario {usuario_id}"
            local["personeros"].add(nombre)
            fila = equipo.setdefault(usuario_id, {
                "nombre": nombre,
                "dni": dni or "",
                "telefono": telefono or "",
                "mesas": set(),
            })
            fila["mesas"].add(mesa_id)

    locales = []
    for fila in por_local.values():
        total = len(fila["mesas"])
        cubiertas = len(fila["cubiertas"])
        locales.append({
            "nombre": fila["nombre"],
            "direccion": fila["direccion"],
            "mesas": total,
            "cubiertas": cubiertas,
            "faltan": total - cubiertas,
            "copado": cubiertas >= total and total > 0,
            "personeros": sorted(fila["personeros"]),
            # Los números concretos que hay que cubrir: sin ellos el papel dice
            # «faltan 12» y obliga a abrir la app para saber cuáles.
            "mesas_faltantes": sorted(
                fila["numeros"][mid]
                for mid in fila["mesas"] - fila["cubiertas"]
            ),
        })
    # Faltantes arriba y, a igual faltante, por nombre: la primera hoja es la
    # lista de trabajo.
    locales.sort(key=lambda l: (-l["faltan"], l["nombre"].lower()))

    total_mesas = sum(l["mesas"] for l in locales)
    cubiertas = sum(l["cubiertas"] for l in locales)
    copados = sum(1 for l in locales if l["copado"])

    return {
        "ubigeo": ubigeo,
        "distrito": _titulo(distrito),
        "provincia": _titulo(comp._nombre_provincia(ubigeo[:4])),
        "generado": datetime.now(),
        "locales": locales,
        "equipo": sorted(
            (
                {
                    "nombre": f["nombre"],
                    "dni": f["dni"],
                    "telefono": f["telefono"],
                    "mesas": len(f["mesas"]),
                }
                for f in equipo.values()
            ),
            key=lambda p: p["nombre"].lower(),
        ),
        "totales": {
            "locales": len(locales),
            "copados": copados,
            "sin_gente": len(locales) - copados,
            "mesas": total_mesas,
            "cubiertas": cubiertas,
            "faltan": max(total_mesas - cubiertas, 0),
            "personeros": len(equipo),
            "cobertura": round(100.0 * cubiertas / total_mesas, 1) if total_mesas else 0.0,
        },
    }


def cobertura_provincia(db: Session, prefijo: str) -> dict:
    """Cobertura de toda una provincia: una fila por distrito.

    Es la hoja del comité provincial: no dice qué colegio falta —eso lo hace el
    reporte del distrito— sino a qué distrito hay que mandar gente. Se calcula
    reutilizando `cobertura_distrito`, distrito por distrito, para que las dos
    hojas no puedan dar cifras distintas del mismo padrón.
    """
    if not (prefijo or "").isdigit() or len(prefijo) != 4:
        raise ValueError(f"prefijo de provincia inválido: {prefijo!r}")
    ubigeos = sorted(u for u in comp.UBIGEO_DISTRITO if u.startswith(prefijo))
    if not ubigeos:
        raise ValueError(f"la provincia {prefijo!r} no pertenece a Arequipa")

    filas = []
    for ubigeo in ubigeos:
        distrito = cobertura_distrito(db, ubigeo)
        t = distrito["totales"]
        filas.append({
            "ubigeo": ubigeo,
            "distrito": distrito["distrito"],
            "locales": t["locales"],
            "copados": t["copados"],
            "sin_gente": t["sin_gente"],
            "mesas": t["mesas"],
            "cubiertas": t["cubiertas"],
            "faltan": t["faltan"],
            "personeros": t["personeros"],
            "cobertura": t["cobertura"],
        })
    # Donde más falta gente, arriba: la provincia se lee de arriba abajo.
    filas.sort(key=lambda f: (-f["faltan"], f["distrito"].lower()))

    def suma(campo: str) -> int:
        return sum(f[campo] for f in filas)

    mesas = suma("mesas")
    cubiertas = suma("cubiertas")
    return {
        "prefijo": prefijo,
        "provincia": _titulo(comp._nombre_provincia(prefijo)),
        "generado": datetime.now(),
        "distritos": filas,
        "totales": {
            "distritos": len(filas),
            "locales": suma("locales"),
            "copados": suma("copados"),
            "sin_gente": suma("sin_gente"),
            "mesas": mesas,
            "cubiertas": cubiertas,
            "faltan": suma("faltan"),
            "personeros": suma("personeros"),
            "cobertura": round(100.0 * cubiertas / mesas, 1) if mesas else 0.0,
        },
    }


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------
def _estilos():
    from reportlab.lib.styles import ParagraphStyle

    return {
        "kicker": ParagraphStyle(
            "kicker", fontName="Helvetica-Bold", fontSize=7.2, leading=9,
            textColor=GRIS, spaceAfter=2),
        "titulo": ParagraphStyle(
            "titulo", fontName="Helvetica-Bold", fontSize=19, leading=22,
            textColor=INK, spaceAfter=1),
        "subtitulo": ParagraphStyle(
            "subtitulo", fontName="Helvetica", fontSize=9.5, leading=12,
            textColor=GRIS),
        "meta": ParagraphStyle(
            "meta", fontName="Helvetica", fontSize=7.5, leading=10,
            textColor=TENUE, alignment=2),
        "seccion": ParagraphStyle(
            "seccion", fontName="Helvetica-Bold", fontSize=8, leading=10,
            textColor=GRIS, spaceBefore=14, spaceAfter=5),
        "celda": ParagraphStyle(
            "celda", fontName="Helvetica-Bold", fontSize=8, leading=10,
            textColor=INK),
        "celdaSuave": ParagraphStyle(
            "celdaSuave", fontName="Helvetica", fontSize=7.2, leading=9,
            textColor=GRIS),
        "cifra": ParagraphStyle(
            "cifra", fontName="Helvetica", fontSize=8, leading=10,
            textColor=INK, alignment=2),
        "kpiRotulo": ParagraphStyle(
            "kpiRotulo", fontName="Helvetica-Bold", fontSize=6.6, leading=8,
            textColor=GRIS),
        "kpiValor": ParagraphStyle(
            "kpiValor", fontName="Helvetica-Bold", fontSize=17, leading=19,
            textColor=INK, spaceBefore=3),
        "kpiValorRojo": ParagraphStyle(
            "kpiValorRojo", fontName="Helvetica-Bold", fontSize=17, leading=19,
            textColor=ROJO, spaceBefore=3),
        "kpiPie": ParagraphStyle(
            "kpiPie", fontName="Helvetica", fontSize=6.8, leading=8.4,
            textColor=TENUE),
        "nota": ParagraphStyle(
            "nota", fontName="Helvetica", fontSize=7.2, leading=10,
            textColor=GRIS),
        "legal": ParagraphStyle(
            "legal", fontName="Helvetica", fontSize=6.4, leading=8.6,
            textColor=TENUE),
    }


def _encabezado_y_pie(titulo: str, detalle: str, pagina=None):
    """Callback de página: filete superior, cabecera de continuación y pie.

    Sirve a las dos hojas (distrito y provincia); sólo cambian el título de la
    cabecera de continuación y el tamaño de página, que va en horizontal para
    la tabla de distritos.
    """
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm

    ancho, alto = pagina or A4

    def dibujar(canvas, doc):
        canvas.saveState()
        # Filete de marca dentro del área imprimible: en el borde exacto las
        # impresoras de la sala lo recortan.
        canvas.setFillColor(ROJO)
        canvas.rect(15 * mm, alto - 10 * mm, ancho - 30 * mm, 1.6 * mm,
                    stroke=0, fill=1)

        if doc.page > 1:
            canvas.setFont("Helvetica-Bold", 7)
            canvas.setFillColor(GRIS)
            canvas.drawString(15 * mm, alto - 15.5 * mm, titulo.upper())
            canvas.setFont("Helvetica", 7)
            canvas.setFillColor(TENUE)
            canvas.drawRightString(ancho - 15 * mm, alto - 15.5 * mm, detalle)

        canvas.setStrokeColor(LINEA)
        canvas.setLineWidth(0.5)
        canvas.line(15 * mm, 14 * mm, ancho - 15 * mm, 14 * mm)
        canvas.setFont("Helvetica", 6.4)
        canvas.setFillColor(TENUE)
        canvas.drawString(
            15 * mm, 10 * mm,
            "Fuerza Arequipeña · Cómputo Arequipa 2026 · documento de trabajo interno")
        canvas.drawRightString(ancho - 15 * mm, 10 * mm, f"Página {doc.page}")
        canvas.restoreState()

    return dibujar


def _tabla_resumen(datos: dict, estilos, ancho_celda: float = 44) -> "Table":
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Table, TableStyle

    t = datos["totales"]
    celdas = [
        ("Colegios", _miles(t["locales"]), "locales de votación en el padrón"),
        ("Copados", _miles(t["copados"]),
         "todas sus mesas con personero"),
        ("Sin nadie", _miles(t["sin_gente"]),
         "colegios sin ningún personero"),
        ("Se necesitan", _miles(t["faltan"]),
         "un personero por mesa sin cubrir"),
    ]
    fila_rotulos = [Paragraph(rotulo.upper(), estilos["kpiRotulo"])
                    for rotulo, _, _ in celdas]
    # El faltante se marca en rojo: es la cifra que ordena la acción.
    fila_valores = [
        Paragraph(valor, estilos["kpiValorRojo" if i == 3 else "kpiValor"])
        for i, (_, valor, _) in enumerate(celdas)
    ]
    fila_pies = [Paragraph(pie, estilos["kpiPie"]) for _, _, pie in celdas]

    tabla = Table([fila_rotulos, fila_valores, fila_pies],
                  colWidths=[ancho_celda * mm] * 4)
    tabla.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), NIEBLA),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (0, 0), 8),
        ("TOPPADDING", (0, 1), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 1), (-1, 1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 1),
        ("BOTTOMPADDING", (0, 2), (-1, 2), 8),
        ("LINEAFTER", (0, 0), (-2, -1), 0.4, "#E4E4E8"),
    ]))
    return tabla


def _tabla_locales(datos: dict, estilos, solo_faltantes: bool) -> "Table":
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Table, TableStyle

    encabezados = ["#", "Colegio / local de votación", "Mesas", "Copadas",
                   "Faltan", "Personero(s) asignado(s)"]
    filas = [[Paragraph(e.upper(), estilos["kpiRotulo"]) for e in encabezados]]

    locales = [l for l in datos["locales"] if l["faltan"] > 0] if solo_faltantes \
        else datos["locales"]

    for i, local in enumerate(locales, start=1):
        nombre = local["nombre"]
        direccion = local["direccion"]
        detalle = f"<b>{nombre}</b>"
        if direccion:
            detalle += f"<br/><font color='{GRIS}' size='6.8'>{direccion}</font>"
        # Los números de mesa que faltan, para que la hoja se pueda usar en la
        # puerta del colegio sin abrir la aplicación. Se cortan a 18 para que la
        # tabla siga cabiendo; el listado completo está en pantalla.
        faltantes = local.get("mesas_faltantes") or []
        if faltantes:
            tope = 18
            listado = " · ".join(faltantes[:tope])
            if len(faltantes) > tope:
                listado += f" … (+{len(faltantes) - tope})"
            detalle += (
                f"<br/><font color='{GRIS}' size='6.6'>Mesas sin personero: "
                f"<font color='{INK}'>{listado}</font></font>"
            )
        if local["personeros"]:
            gente = ", ".join(local["personeros"])
        else:
            gente = "<font color='%s'>Sin personero asignado</font>" % ROJO
        filas.append([
            Paragraph(str(i), estilos["celdaSuave"]),
            Paragraph(detalle, estilos["celda"]),
            Paragraph(str(local["mesas"]), estilos["cifra"]),
            Paragraph(str(local["cubiertas"]), estilos["cifra"]),
            Paragraph(
                f"<font color='{ROJO}'><b>{local['faltan']}</b></font>"
                if local["faltan"] else "—",
                estilos["cifra"]),
            Paragraph(gente, estilos["celdaSuave"]),
        ])

    t = datos["totales"]
    filas.append([
        Paragraph("", estilos["celdaSuave"]),
        Paragraph(f"<b>Total del distrito</b> · "
                  f"{_plural(t['locales'], 'colegio', 'colegios')}",
                  estilos["celda"]),
        Paragraph(f"<b>{_miles(t['mesas'])}</b>", estilos["cifra"]),
        Paragraph(f"<b>{_miles(t['cubiertas'])}</b>", estilos["cifra"]),
        Paragraph(f"<font color='{ROJO}'><b>{_miles(t['faltan'])}</b></font>"
                  if t["faltan"] else "—", estilos["cifra"]),
        Paragraph(f"<b>{_miles(t['personeros'])}</b> "
                  f"{'personero' if t['personeros'] == 1 else 'personeros'} "
                  f"en el distrito", estilos["celdaSuave"]),
    ])

    tabla = Table(
        filas,
        colWidths=[7 * mm, 58 * mm, 13 * mm, 15 * mm, 13 * mm, 74 * mm],
        repeatRows=1,
    )
    estilos_tabla = [
        ("BACKGROUND", (0, 0), (-1, 0), "#FFFFFF"),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, INK),
        ("LINEBELOW", (0, 1), (-1, -2), 0.4, "#E8E8ED"),
        ("LINEABOVE", (0, -1), (-1, -1), 0.8, INK),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 3),
    ]
    # Los colegios sin nadie se leen de un vistazo: fondo apenas teñido.
    for i, local in enumerate(locales, start=1):
        if local["faltan"] and local["cubiertas"] == 0:
            estilos_tabla.append(("BACKGROUND", (0, i), (-1, i), "#FDF6F5"))
    tabla.setStyle(TableStyle(estilos_tabla))
    return tabla


def _tabla_equipo(datos: dict, estilos) -> "Table":
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Table, TableStyle

    filas = [[
        Paragraph("PERSONERO", estilos["kpiRotulo"]),
        Paragraph("DNI", estilos["kpiRotulo"]),
        Paragraph("TELÉFONO", estilos["kpiRotulo"]),
        Paragraph("MESAS", estilos["kpiRotulo"]),
    ]]
    for p in datos["equipo"]:
        filas.append([
            Paragraph(p["nombre"], estilos["celda"]),
            Paragraph(p["dni"] or "—", estilos["celdaSuave"]),
            Paragraph(p["telefono"] or "—", estilos["celdaSuave"]),
            Paragraph(str(p["mesas"]), estilos["cifra"]),
        ])

    tabla = Table(filas, colWidths=[92 * mm, 30 * mm, 40 * mm, 18 * mm],
                  repeatRows=1)
    tabla.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, INK),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, "#E8E8ED"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
    ]))
    return tabla


def _firmas(estilos) -> "Table":
    """Pie de firmas: el reporte se archiva firmado en la coordinación."""
    from reportlab.lib.units import mm
    from reportlab.platypus import HRFlowable, Paragraph, Spacer, Table, TableStyle

    def celda(rotulo: str):
        return [
            Spacer(1, 16 * mm),
            HRFlowable(width="88%", thickness=0.6, color="#A1A1A6", spaceAfter=2,
                       hAlign="LEFT"),
            Paragraph(rotulo, estilos["kpiRotulo"]),
        ]

    tabla = Table(
        [[celda("RESPONSABLE DISTRITAL"), celda("COORDINACIÓN PROVINCIAL")]],
        colWidths=[88 * mm, 88 * mm],
    )
    tabla.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    return tabla


def pdf_cobertura_distrito(datos: dict, solo_faltantes: bool = False) -> bytes:
    """PDF A4 del distrito: resumen, una línea por colegio y el equipo."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.platypus import (Paragraph, SimpleDocTemplate, Spacer, Table,
                                    TableStyle)

    estilos = _estilos()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=15 * mm, rightMargin=15 * mm,
        topMargin=24 * mm, bottomMargin=18 * mm,
        title=f"Cobertura de personeros · {datos['distrito']}",
        author=PARTIDO, subject="Cobertura de personeros por distrito",
    )

    t = datos["totales"]
    generado = datos["generado"].strftime("%d/%m/%Y %H:%M")

    # Cabecera: título a la izquierda, ficha del distrito a la derecha.
    izquierda = [
        Paragraph(f"{PARTIDO} · CÓMPUTO AREQUIPA 2026", estilos["kicker"]),
        Paragraph("Cobertura de personeros", estilos["titulo"]),
        Paragraph(f"Distrito de {datos['distrito']} · provincia de "
                  f"{datos['provincia']}", estilos["subtitulo"]),
    ]
    derecha = [
        Paragraph(f"Ubigeo {datos['ubigeo']}", estilos["meta"]),
        Paragraph(f"Generado el {generado}", estilos["meta"]),
        Paragraph(f"Cobertura {t['cobertura']:.1f} % de las mesas", estilos["meta"]),
    ]
    cabecera = Table([[izquierda, derecha]], colWidths=[118 * mm, 62 * mm])
    cabecera.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))

    historia = [
        cabecera,
        Spacer(1, 7 * mm),
        _tabla_resumen(datos, estilos),
        Spacer(1, 2.5 * mm),
        Paragraph(
            f"{_miles(t['cubiertas'])} de {_miles(t['mesas'])} mesas con personero "
            f"activo · {_plural(t['faltan'], 'mesa sin cubrir', 'mesas sin cubrir')} · "
            f"{_plural(t['personeros'], 'personero acreditado', 'personeros acreditados')} "
            f"en el distrito.",
            estilos["nota"]),
        Paragraph(
            "COLEGIOS CON FALTANTES PRIMERO" if solo_faltantes
            else "COLEGIOS DEL DISTRITO", estilos["seccion"]),
    ]

    if not datos["locales"]:
        historia.append(Paragraph(
            "Este distrito no tiene mesas cargadas en el padrón.", estilos["nota"]))
    elif solo_faltantes and not any(l["faltan"] for l in datos["locales"]):
        historia.append(Paragraph(
            "Todos los colegios del distrito están copados: no hay faltantes.",
            estilos["nota"]))
    else:
        historia.append(_tabla_locales(datos, estilos, solo_faltantes))

    if datos["equipo"]:
        from reportlab.platypus import KeepTogether

        # El equipo viaja junto: un listado de dos filas partido entre páginas
        # deja una hoja con una sola línea, que no se puede archivar.
        historia.append(KeepTogether([
            Paragraph("PERSONEROS DEL DISTRITO", estilos["seccion"]),
            _tabla_equipo(datos, estilos),
        ]))

    if datos["locales"]:
        historia.append(Spacer(1, 12 * mm))
        historia.append(_firmas(estilos))

    historia.append(Spacer(1, 5 * mm))
    historia.append(Paragraph(TEXTO_LEGAL, estilos["legal"]))

    pie = _encabezado_y_pie(
        f"Cobertura de personeros · {datos['distrito']}",
        "Sólo colegios con faltantes" if solo_faltantes else "Distrito completo")
    doc.build(historia, onFirstPage=pie, onLaterPages=pie)
    return buf.getvalue()


def _tabla_distritos(datos: dict, estilos) -> "Table":
    """Una fila por distrito: colegios, copados, sin nadie y faltantes."""
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Table, TableStyle

    encabezados = ["#", "Distrito", "Colegios", "Copados", "Sin nadie",
                   "Mesas", "Copadas", "Faltan", "Cobertura"]
    filas = [[Paragraph(e.upper(), estilos["kpiRotulo"]) for e in encabezados]]

    for i, d in enumerate(datos["distritos"], start=1):
        filas.append([
            Paragraph(str(i), estilos["celdaSuave"]),
            Paragraph(f"<b>{d['distrito']}</b>", estilos["celda"]),
            Paragraph(_miles(d["locales"]), estilos["cifra"]),
            Paragraph(_miles(d["copados"]), estilos["cifra"]),
            Paragraph(
                f"<font color='{ROJO}'>{_miles(d['sin_gente'])}</font>"
                if d["sin_gente"] else "—", estilos["cifra"]),
            Paragraph(_miles(d["mesas"]), estilos["cifra"]),
            Paragraph(_miles(d["cubiertas"]), estilos["cifra"]),
            Paragraph(
                f"<font color='{ROJO}'><b>{_miles(d['faltan'])}</b></font>"
                if d["faltan"] else "—", estilos["cifra"]),
            Paragraph(f"{d['cobertura']:.1f} %", estilos["cifra"]),
        ])

    t = datos["totales"]
    filas.append([
        Paragraph("", estilos["celdaSuave"]),
        Paragraph(f"<b>Provincia de {datos['provincia']}</b> · "
                  f"{_plural(t['distritos'], 'distrito', 'distritos')}",
                  estilos["celda"]),
        Paragraph(f"<b>{_miles(t['locales'])}</b>", estilos["cifra"]),
        Paragraph(f"<b>{_miles(t['copados'])}</b>", estilos["cifra"]),
        Paragraph(f"<b>{_miles(t['sin_gente'])}</b>", estilos["cifra"]),
        Paragraph(f"<b>{_miles(t['mesas'])}</b>", estilos["cifra"]),
        Paragraph(f"<b>{_miles(t['cubiertas'])}</b>", estilos["cifra"]),
        Paragraph(f"<font color='{ROJO}'><b>{_miles(t['faltan'])}</b></font>"
                  if t["faltan"] else "—", estilos["cifra"]),
        Paragraph(f"<b>{t['cobertura']:.1f} %</b>", estilos["cifra"]),
    ])

    tabla = Table(
        filas,
        colWidths=[10 * mm, 76 * mm, 22 * mm, 24 * mm, 24 * mm,
                   20 * mm, 24 * mm, 24 * mm, 30 * mm],
        repeatRows=1,
    )
    estilos_tabla = [
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, INK),
        ("LINEBELOW", (0, 1), (-1, -2), 0.4, "#E8E8ED"),
        ("LINEABOVE", (0, -1), (-1, -1), 0.8, INK),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        # Una provincia grande (Arequipa: 29 distritos) tiene que caber en dos
        # hojas: con el relleno del reporte por colegio se iba a tres.
        ("TOPPADDING", (0, 0), (-1, -1), 3.2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.2),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 3),
    ]
    # Un distrito sin un solo personero se ve antes de leer la cifra.
    for i, d in enumerate(datos["distritos"], start=1):
        if d["mesas"] and d["cubiertas"] == 0:
            estilos_tabla.append(("BACKGROUND", (0, i), (-1, i), "#FDF6F5"))
    tabla.setStyle(TableStyle(estilos_tabla))
    return tabla


def pdf_cobertura_provincia(datos: dict) -> bytes:
    """PDF A4 horizontal de la provincia: resumen y una fila por distrito.

    Va en horizontal porque la pregunta del comité provincial es comparativa
    —qué distrito necesita gente y cuánta— y eso pide nueve columnas legibles
    en la misma hoja, no un listado vertical de un solo número por línea.
    """
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import mm
    from reportlab.platypus import (Paragraph, SimpleDocTemplate, Spacer, Table,
                                    TableStyle)

    estilos = _estilos()
    pagina = landscape(A4)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=pagina,
        leftMargin=15 * mm, rightMargin=15 * mm,
        topMargin=24 * mm, bottomMargin=18 * mm,
        title=f"Cobertura de personeros · provincia de {datos['provincia']}",
        author=PARTIDO, subject="Cobertura de personeros por distrito",
    )

    t = datos["totales"]
    generado = datos["generado"].strftime("%d/%m/%Y %H:%M")

    izquierda = [
        Paragraph(f"{PARTIDO} · CÓMPUTO AREQUIPA 2026", estilos["kicker"]),
        Paragraph("Cobertura de personeros por distrito", estilos["titulo"]),
        Paragraph(f"Provincia de {datos['provincia']} · "
                  f"{_plural(t['distritos'], 'distrito', 'distritos')}",
                  estilos["subtitulo"]),
    ]
    derecha = [
        Paragraph(f"Provincia {datos['prefijo']}", estilos["meta"]),
        Paragraph(f"Generado el {generado}", estilos["meta"]),
        Paragraph(f"Cobertura {t['cobertura']:.1f} % de las mesas", estilos["meta"]),
    ]
    cabecera = Table([[izquierda, derecha]], colWidths=[190 * mm, 77 * mm])
    cabecera.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))

    historia = [
        cabecera,
        Spacer(1, 7 * mm),
        _tabla_resumen(datos, estilos, ancho_celda=63),
        Spacer(1, 2.5 * mm),
        Paragraph(
            f"{_miles(t['cubiertas'])} de {_miles(t['mesas'])} mesas con personero "
            f"activo en la provincia · {_plural(t['faltan'], 'mesa sin cubrir', 'mesas sin cubrir')} · "
            f"{_plural(t['personeros'], 'personero acreditado', 'personeros acreditados')}.",
            estilos["nota"]),
        Paragraph("DISTRITOS CON MÁS FALTANTES PRIMERO", estilos["seccion"]),
    ]

    if not datos["distritos"]:
        historia.append(Paragraph(
            "Esta provincia no tiene distritos en el padrón.", estilos["nota"]))
    else:
        from reportlab.platypus import KeepTogether

        historia.append(_tabla_distritos(datos, estilos))
        # Las firmas y la nota legal viajan con la tabla: una hoja final con
        # sólo el párrafo legal no se archiva.
        historia.append(KeepTogether([
            Spacer(1, 10 * mm),
            _firmas(estilos),
            Spacer(1, 5 * mm),
            Paragraph(TEXTO_LEGAL, estilos["legal"]),
        ]))

    pie = _encabezado_y_pie(
        f"Cobertura de personeros · provincia de {datos['provincia']}",
        "Una línea por distrito", pagina=pagina)
    doc.build(historia, onFirstPage=pie, onLaterPages=pie)
    return buf.getvalue()
