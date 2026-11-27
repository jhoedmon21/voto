# -*- coding: utf-8 -*-
"""Genera un Excel con el resumen de mesas, locales y distritos de la
provincia de La Unión (ubigeo 0408).

Cruza tres fuentes ya presentes en el proyecto:
  1. ``actas.xlsx`` (raíz) — relación oficial ONPE de locales y mesas
     (incluye centro poblado y dirección).
  2. ``backend/votopaucarpata.db`` (SQLite) — ``venues`` + ``tables`` para
     los electores hábiles cargados en el sistema.
  3. ``backend/app/core/ubigeo_catalogo.py`` — nombres de distrito INEI.

Hojas generadas:
  · Resumen          — cifras generales + nota de la fuente.
  · Por distrito     — locales, mesas y electores por distrito.
  · Por local        — un renglón por local con su rango de mesas.
  · Detalle mesas    — una fila por mesa (distrito → local → N° de mesa).

Uso (desde la raíz del proyecto):
    backend\\venv\\Scripts\\python.exe scripts\\generar_excel_mesas_la_union.py
Salida:
    resumen_mesas_la_union.xlsx (raíz del proyecto)
"""
from __future__ import annotations

import sqlite3
import sys
from collections import OrderedDict
from datetime import datetime
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "backend"))

from app.core.ubigeo_catalogo import DISTRITOS  # noqa: E402

PREFIJO = "0408"
PROVINCIA = "LA UNIÓN"
ORIGEN_XLSX = RAIZ / "actas.xlsx"
ORIGEN_DB = RAIZ / "backend" / "votopaucarpata.db"
SALIDA = RAIZ / "resumen_mesas_la_union.xlsx"

AZUL = "1A2F5A"
AZUL_CLARO = "DCE4F0"
GRIS = "EEF1F6"
BORDE = "9AA7BD"

DISTRITOS_UNION = {u: d for u, p, d in DISTRITOS if u.startswith(PREFIJO)}


# --------------------------------------------------------------- datos
def leer_mesas_oficiales() -> list[dict]:
    """Filas de la relación ONPE (``actas.xlsx``) para La Unión."""
    wb = openpyxl.load_workbook(ORIGEN_XLSX, read_only=True, data_only=True)
    ws = wb["NACIONAL"]
    filas: list[dict] = []
    for row in ws.iter_rows(values_only=True):
        if not row or not row[0]:
            continue
        ubigeo = str(row[0]).strip()
        if not ubigeo.startswith(PREFIJO) or len(ubigeo) != 6:
            continue
        filas.append({
            "ubigeo": ubigeo,
            "distrito_padron": (row[3] or "").strip().upper(),
            "ccpp": (row[4] or "").strip().upper(),
            "local_codigo": str(row[5] or "").strip(),
            "local_nombre": (row[6] or "").strip().upper(),
            "direccion": (row[7] or "").strip().upper(),
            "numero_mesa": str(row[8] or "").strip(),
        })
    wb.close()
    return filas


def leer_electores() -> dict[str, int]:
    """Electores hábiles por número de mesa según la BD del sistema."""
    if not ORIGEN_DB.exists():
        return {}
    con = sqlite3.connect(ORIGEN_DB)
    try:
        return {
            str(mesa).strip(): int(electores or 0)
            for mesa, electores in con.execute(
                "SELECT t.numero_mesa, t.electores_habiles "
                "FROM tables t JOIN venues v ON v.id = t.venue_id "
                "WHERE v.ubigeo LIKE ?", (f"{PREFIJO}%",)
            )
        }
    finally:
        con.close()


def construir() -> tuple[list[dict], list[dict], list[dict], list[dict]]:
    mesas = leer_mesas_oficiales()
    electores = leer_electores()

    for m in mesas:
        m["distrito"] = DISTRITOS_UNION.get(m["ubigeo"], m["distrito_padron"])
        m["electores"] = electores.get(m["numero_mesa"], 0)
    mesas.sort(key=lambda m: (m["ubigeo"], m["numero_mesa"]))

    # --- por local
    locales: "OrderedDict[tuple, dict]" = OrderedDict()
    for m in mesas:
        clave = (m["ubigeo"], m["local_codigo"], m["local_nombre"])
        reg = locales.setdefault(clave, {
            "ubigeo": m["ubigeo"],
            "distrito": m["distrito"],
            "local_codigo": m["local_codigo"],
            "local_nombre": m["local_nombre"],
            "direccion": m["direccion"],
            "ccpp": m["ccpp"],
            "mesas": [],
            "electores": 0,
        })
        reg["mesas"].append(m["numero_mesa"])
        reg["electores"] += m["electores"]

    # --- por distrito
    distritos = []
    for ubigeo in sorted({m["ubigeo"] for m in mesas}):
        grupo = [m for m in mesas if m["ubigeo"] == ubigeo]
        distritos.append({
            "ubigeo": ubigeo,
            "distrito": DISTRITOS_UNION.get(ubigeo, grupo[0]["distrito"]),
            "locales": len({(m["local_codigo"], m["local_nombre"]) for m in grupo}),
            "mesas": len(grupo),
            "electores": sum(m["electores"] for m in grupo),
        })

    return mesas, list(locales.values()), distritos, distritos


# --------------------------------------------------------------- estilos
def titulo(ws, fila: int, texto: str, ancho: int, tam: int = 15) -> None:
    ws.merge_cells(start_row=fila, start_column=1, end_row=fila, end_column=ancho)
    c = ws.cell(row=fila, column=1, value=texto)
    c.font = Font(bold=True, size=tam, color=AZUL)
    c.alignment = Alignment(horizontal="left", vertical="center")


def subtitulo(ws, fila: int, texto: str, ancho: int) -> None:
    ws.merge_cells(start_row=fila, start_column=1, end_row=fila, end_column=ancho)
    c = ws.cell(row=fila, column=1, value=texto)
    c.font = Font(size=9, italic=True, color="555555")
    c.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)


def encabezado(ws, fila: int, columnas: list[str]) -> None:
    for i, texto in enumerate(columnas, start=1):
        c = ws.cell(row=fila, column=i, value=texto)
        c.font = Font(bold=True, size=10, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=AZUL)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = Border(*[Side(style="thin", color=BORDE)] * 4)
    ws.row_dimensions[fila].height = 30


def cuerpo(ws, fila: int, valores: list, *, negrita: bool = False,
           relleno: str | None = None, alinear_derecha: set[int] | None = None) -> None:
    alinear_derecha = alinear_derecha or set()
    for i, valor in enumerate(valores, start=1):
        c = ws.cell(row=fila, column=i, value=valor)
        c.font = Font(size=10, bold=negrita)
        c.border = Border(*[Side(style="thin", color=BORDE)] * 4)
        c.alignment = Alignment(
            horizontal="right" if i in alinear_derecha else "left",
            vertical="center", wrap_text=False)
        if relleno:
            c.fill = PatternFill("solid", fgColor=relleno)


def anchos(ws, medidas: list[int]) -> None:
    for i, ancho in enumerate(medidas, start=1):
        ws.column_dimensions[get_column_letter(i)].width = ancho


def num(valor) -> str:
    return f"{int(valor):,}".replace(",", " ")


# --------------------------------------------------------------- hojas
def hoja_resumen(wb, mesas, locales, distritos) -> None:
    ws = wb.active
    ws.title = "Resumen"
    total_electores = sum(d["electores"] for d in distritos)
    total_mesas = len(mesas)

    titulo(ws, 1, "MESAS, LOCALES Y DISTRITOS — PROVINCIA DE LA UNIÓN", 4)
    subtitulo(ws, 2, f"Ubigeo {PREFIJO} · Región Arequipa · Elecciones Regionales y "
                     f"Municipales 2026 · Generado {datetime.now():%d/%m/%Y %H:%M}", 4)
    ws.cell(row=3, column=1, value="")

    datos = [
        ("Provincia", f"{PROVINCIA} (ubigeo {PREFIJO})"),
        ("Distritos", len(distritos)),
        ("Locales de votación", len(locales)),
        ("Mesas de sufragio", total_mesas),
        ("Electores hábiles (registrados en el sistema)", num(total_electores)),
        ("Mesas por local (promedio)", f"{total_mesas / len(locales):.2f}"),
        ("Mesa con número más bajo", min(m["numero_mesa"] for m in mesas)),
        ("Mesa con número más alto", max(m["numero_mesa"] for m in mesas)),
        ("Distrito con más mesas",
         max(distritos, key=lambda d: d["mesas"])["distrito"]),
        ("Local con más mesas",
         max(locales, key=lambda l: len(l["mesas"]))["local_nombre"]),
    ]
    fila = 4
    for etiqueta, valor in datos:
        c1 = ws.cell(row=fila, column=1, value=etiqueta)
        c1.font = Font(bold=True, size=10)
        c1.fill = PatternFill("solid", fgColor=GRIS)
        c1.border = Border(*[Side(style="thin", color=BORDE)] * 4)
        c2 = ws.cell(row=fila, column=2, value=valor)
        c2.font = Font(size=10)
        c2.border = Border(*[Side(style="thin", color=BORDE)] * 4)
        ws.merge_cells(start_row=fila, start_column=2, end_row=fila, end_column=4)
        fila += 1

    fila += 1
    notas = [
        "Fuentes: relación oficial ONPE de locales y mesas (actas.xlsx, hoja NACIONAL, "
        "al 15/09/2026), base del sistema (venues/tables) para electores hábiles y "
        "catálogo INEI para los nombres de distrito.",
        "Electores hábiles: la base del sistema tiene el tope por defecto de 250 "
        "electores por mesa, no la cifra oficial ONPE por mesa; úsese solo como "
        "referencia hasta cargar el padrón real por mesa.",
        "El detalle completo mesa por mesa está en la hoja «Detalle mesas».",
    ]
    for nota in notas:
        ws.merge_cells(start_row=fila, start_column=1, end_row=fila, end_column=4)
        c = ws.cell(row=fila, column=1, value=nota)
        c.font = Font(size=9, color="333333")
        c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.row_dimensions[fila].height = 30
        fila += 1

    anchos(ws, [46, 22, 18, 18])


def hoja_distritos(wb, distritos, total_mesas) -> None:
    ws = wb.create_sheet("Por distrito")
    titulo(ws, 1, "RESUMEN POR DISTRITO — PROVINCIA DE LA UNIÓN", 6)
    subtitulo(ws, 2, "Locales, mesas y electores hábiles por distrito (ubigeo INEI).", 6)

    encabezado(ws, 4, ["Ubigeo", "Distrito", "Locales", "Mesas",
                       "% de mesas", "Electores hábiles"])
    fila = 5
    for d in distritos:
        pct = 100.0 * d["mesas"] / total_mesas if total_mesas else 0
        cuerpo(ws, fila, [d["ubigeo"], d["distrito"], d["locales"], d["mesas"],
                          f"{pct:.1f} %", num(d["electores"])],
               alinear_derecha={3, 4, 5, 6})
        fila += 1

    cuerpo(ws, fila, ["TOTAL", PROVINCIA, sum(d["locales"] for d in distritos),
                      total_mesas, "100,0 %",
                      num(sum(d["electores"] for d in distritos))],
           negrita=True, relleno=AZUL_CLARO, alinear_derecha={3, 4, 5, 6})
    ws.freeze_panes = "A5"
    anchos(ws, [10, 22, 10, 10, 12, 20])


def hoja_locales(wb, locales) -> None:
    ws = wb.create_sheet("Por local")
    titulo(ws, 1, "LOCALES DE VOTACIÓN Y SUS MESAS — PROVINCIA DE LA UNIÓN", 9)
    subtitulo(ws, 2, "Un renglón por local; se listan el rango y el total de mesas.", 9)

    encabezado(ws, 4, ["Ubigeo", "Distrito", "Código local", "Local de votación",
                       "Dirección", "Centro poblado", "Mesas", "Mesa inicial",
                       "Mesa final"])
    fila = 5
    for l in locales:
        mesas = sorted(l["mesas"])
        cuerpo(ws, fila, [l["ubigeo"], l["distrito"], l["local_codigo"],
                          l["local_nombre"], l["direccion"],
                          l["ccpp"] or "—", len(mesas), mesas[0], mesas[-1]],
               alinear_derecha={7})
        fila += 1

    cuerpo(ws, fila, ["TOTAL", PROVINCIA, "", f"{len(locales)} locales", "", "",
                      sum(len(l["mesas"]) for l in locales), "", ""],
           negrita=True, relleno=AZUL_CLARO, alinear_derecha={7})
    ws.freeze_panes = "A5"
    ws.auto_filter.ref = f"A4:I{fila - 1}"
    anchos(ws, [10, 18, 13, 46, 30, 18, 8, 12, 12])


def hoja_detalle(wb, mesas) -> None:
    ws = wb.create_sheet("Detalle mesas")
    titulo(ws, 1, "DETALLE DE MESAS POR DISTRITO Y LOCAL — PROVINCIA DE LA UNIÓN", 9)
    subtitulo(ws, 2, f"{len(mesas)} mesas de sufragio ordenadas por distrito y local. "
                     "La columna «Mesa · Local · Distrito» muestra la unión de los tres datos.",
             9)

    encabezado(ws, 4, ["N°", "Ubigeo", "Distrito", "Código local",
                       "Local de votación", "Dirección", "N° de mesa",
                       "Mesa · Local · Distrito", "Electores hábiles"])
    fila = 5
    for i, m in enumerate(mesas, start=1):
        union = f"{m['numero_mesa']} · {m['local_nombre']} · {m['distrito']}"
        cuerpo(ws, fila, [i, m["ubigeo"], m["distrito"], m["local_codigo"],
                          m["local_nombre"], m["direccion"], m["numero_mesa"],
                          union, m["electores"]],
               alinear_derecha={1, 9})
        fila += 1

    cuerpo(ws, fila, ["", "TOTAL", PROVINCIA, "", "", "", len(mesas), "",
                      num(sum(m["electores"] for m in mesas))],
           negrita=True, relleno=AZUL_CLARO, alinear_derecha={7, 9})
    ws.freeze_panes = "A5"
    ws.auto_filter.ref = f"A4:I{fila - 1}"
    anchos(ws, [6, 10, 16, 13, 46, 30, 12, 56, 18])


def main() -> Path:
    mesas, locales, distritos, _ = construir()
    if not mesas:
        raise SystemExit("[error] No se encontraron mesas para la provincia 0408.")

    wb = openpyxl.Workbook()
    hoja_resumen(wb, mesas, locales, distritos)
    hoja_distritos(wb, distritos, len(mesas))
    hoja_locales(wb, locales)
    hoja_detalle(wb, mesas)
    wb.save(SALIDA)

    print(f"[ok] Excel generado: {SALIDA}")
    print(f"     {len(distritos)} distritos / {len(locales)} locales / {len(mesas)} mesas")
    return SALIDA


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # pragma: no cover
        print(f"[error] {e}", file=sys.stderr)
        raise
