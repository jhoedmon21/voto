"""Importador de resultados oficiales ONPE (ERM 2026, Arequipa) → zona onpe_*.

Lee los archivos que el usuario coloca en ``onpe-scraper/data/onpe/erm2026/``
(CSV/ZIP con CSV dentro; zona local, nunca descargas encubiertas) y hace
upsert IDEMPOTENTE en ``onpe_actas``/``onpe_votos`` — zona SEPARADA de
``records``/``acta_metadata``, que jamás toca.

Uso (desde backend/, con el venv):
    venv/Scripts/python.exe -m app.importar_onpe_actas --dry-run
    venv/Scripts/python.exe -m app.importar_onpe_actas --nivel regional --ubigeo 040000
    venv/Scripts/python.exe -m app.importar_onpe_actas --nivel todos
    venv/Scripts/python.exe -m app.importar_onpe_actas --actualizar-electores

Formatos aceptados por archivo (cabeceras insensibles a mayúsculas/acentos):
* ANCHO (formato histórico "resultados por mesa" de datosabiertos): una fila
  por (mesa, nivel) con columnas reservadas + UNA COLUMNA POR ORGANIZACIÓN.
* LARGO: una fila por (mesa, nivel, organizacion) con columnas
  ``organizacion`` y ``votos``.

Reservadas: numero_mesa|mesa, ubigeo, nivel, estado, electores(_habiles),
total_votantes|votantes, blancos, nulos, impugnados, organizacion, votos,
imagen(_ref), fuente, columna|pos (posición en cédula, verifica sort_order).

Reglas (PROYECTO.md §8/§9):
* Llaves: ``app/onpe_keys.py`` (nivel → candidate_type, ubigeo INEI 04xxxx).
* Cruce de mesas SOLO contra ``tables`` existentes; no se inventan mesas.
* Cruce de organizaciones por (ubigeo, ``party`` normalizado) verificado con
  ``sort_order`` cuando la fila trae ``columna``; los no resueltos se LISTAN.
* ``electores_habiles`` reales: solo se REPORTAN; con ``--actualizar-electores``
  se aplican con la MISMA semántica de POST /api/digitador/mesas/padron
  (reset de acta + auditoría append-only), nunca por SQL directo.
* Errores por fila → log y reporte; no abortan el lote.
"""
from __future__ import annotations

import argparse
import csv
import io
import logging
import sys
import zipfile
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.models import (ActaMetadata, ConsejeroCandidate, DistrictCandidate,
                             OnpeActa, OnpeVoto, ProvincialCandidate,
                             Record, RegionalCandidate, Table, Usuario, Venue)
from app.onpe_keys import (NIVEL_A_CANDIDATE_TYPE, es_ubigeo_arequipa,
                           hash_origen, normalizar_estado_onpe,
                           normalizar_nivel, normalizar_numero_mesa,
                           normalizar_organizacion, quitar_acentos)
from app.services.auditoria_actas import registrar_auditoria_acta

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
logger = logging.getLogger("importar_onpe_actas")

RAIZ = Path(__file__).resolve().parents[2]
ZONA_DATOS = RAIZ / "onpe-scraper" / "data" / "onpe" / "erm2026"
TAMANO_LOTE = 500

# Modelo de candidatos por nivel (la tabla es espejo del candidate_type).
MODELO_POR_NIVEL = {
    "regional": RegionalCandidate,
    "provincial": ProvincialCandidate,
    "distrital": DistrictCandidate,
    "consejero": ConsejeroCandidate,
}

RESERVADAS = {
    "numero_mesa": "mesa", "mesa": "mesa", "n mesa": "mesa",
    "ubigeo": "ubigeo",
    "nivel": "nivel", "tipo": "nivel", "cargo": "nivel",
    "estado": "estado", "estado acta": "estado",
    "electores": "electores", "electores habiles": "electores",
    "total votantes": "votantes", "votantes": "votantes",
    "blancos": "blancos", "nulos": "nulos", "impugnados": "impugnados",
    "organizacion": "organizacion", "organizacion politica": "organizacion",
    "votos": "votos",
    "imagen": "imagen", "imagen ref": "imagen", "url imagen": "imagen",
    "fuente": "fuente",
    "columna": "columna", "pos": "columna", "posicion": "columna",
}


# ---------------------------------------------------------------------------
# Lectura de archivos (CSV suelto o ZIP con CSV)
# ---------------------------------------------------------------------------

def archivos_de_zona() -> list[Path]:
    """CSV/ZIP disponibles en la zona local; los ignora silenciosamente si no hay."""
    if not ZONA_DATOS.exists():
        return []
    return sorted(p for p in ZONA_DATOS.iterdir()
                  if p.suffix.lower() in (".csv", ".zip") and p.is_file())


def _filas_csv(texto: str):
    lector = csv.DictReader(io.StringIO(texto))
    for fila in lector:
        yield {(RESERVADAS.get(quitar_acentos(k or "").strip().lower(), "org:" + (k or ""))): (v or "").strip()
               for k, v in fila.items()}


def filas_de_archivo(ruta: Path) -> list[dict]:
    """Devuelve filas normalizadas; soporta CSV y ZIP con un CSV dentro."""
    if ruta.suffix.lower() == ".zip":
        with zipfile.ZipFile(ruta) as z:
            for nombre in z.namelist():
                if nombre.lower().endswith(".csv"):
                    return list(_filas_csv(z.read(nombre).decode("utf-8-sig", "replace")))
        return []
    return list(_filas_csv(ruta.read_text(encoding="utf-8-sig", errors="replace")))


def _nivel_de_fila(fila: dict, nivel_archivo: str) -> str:
    if fila.get("nivel"):
        return normalizar_nivel(fila["nivel"])
    return nivel_archivo


def _nivel_de_nombre(ruta: Path) -> str:
    n = quitar_acentos(ruta.stem.lower())
    for nivel in ("consejero", "regional", "provincial", "distrital"):
        if nivel in n:
            return nivel
    return ""


def _entero(valor: str) -> int | None:
    v = (valor or "").strip().replace(" ", "")
    if not v:
        return None
    try:
        return int(float(v))
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Cruces (mesas y organizaciones)
# ---------------------------------------------------------------------------

def indice_mesas(db: Session, numeros: set[str]) -> dict[str, Table]:
    """numero_mesa normalizado → Table. Solo mesas EXISTENTES; no se crean."""
    if not numeros:
        return {}
    sal = {}
    lista = sorted(numeros)
    for i in range(0, len(lista), 500):
        for t in db.query(Table).filter(Table.numero_mesa.in_(lista[i:i + 500])):
            sal[normalizar_numero_mesa(t.numero_mesa)] = t
    return sal


def _ubigeos_de_nivel(db: Session, nivel: str) -> set[str]:
    modelo = MODELO_POR_NIVEL[nivel]
    return {c.ubigeo for c in db.query(modelo.ubigeo).distinct()
            if c.ubigeo and es_ubigeo_arequipa(c.ubigeo)}


def indice_candidatos(db: Session, nivel: str, ubigeos: set[str]) -> dict[tuple[str, str], tuple[int, int]]:
    """(ubigeo, party normalizado) → [(candidato_id, sort_order)]."""
    if not ubigeos:
        return {}
    modelo = MODELO_POR_NIVEL[nivel]
    indice: dict[tuple[str, str], list[tuple[int, int]]] = {}
    for c in db.query(modelo).filter(modelo.ubigeo.in_(ubigeos)):
        llave = (c.ubigeo, normalizar_organizacion(c.party or ""))
        indice.setdefault(llave, []).append((c.id, c.sort_order or 0))
    return indice


def resolver_candidato(indice: dict, ubigeo: str, organizacion: str,
                       columna: int | None) -> int | None:
    """ID del candidato por (ubigeo, party normalizado); verifica sort_order.

    Sin match, ambiguo o sort_order inconsistente → None (se reporta, no se adivina).
    """
    coincide = indice.get((ubigeo, normalizar_organizacion(organizacion)), [])
    if not coincide:
        return None
    if len(coincide) == 1:
        return coincide[0][0]
    if columna is not None:
        exactos = [cid for cid, so in coincide if so == columna]
        if len(exactos) == 1:
            return exactos[0]
    return None  # ambiguo: sin columna o columna no decide


def _ubigeo_de_mesa(db: Session, table: Table) -> str:
    """Ubigeo INEI del distrito del local de la mesa (cruce de organizaciones)."""
    return table.venue.ubigeo if table.venue is not None else ""


def ubigeo_de_match(nivel: str, ubigeo_distrito: str | None) -> str:
    """Ubigeo de ÁMBITO para emparejar candidatos según el nivel.

    Un acta vive en un distrito (p. ej. 040112), pero los candidatos de
    provincial/consejero compiten por provincia (040100) y los regionales por
    departamento (040000). Derivar el ámbito evita cruzar por el ubigeo
    equivocado (candidato provincial con ubigeo distrital no matchea nunca).
    """
    u = (ubigeo_distrito or "").strip()
    if not es_ubigeo_arequipa(u):
        return ""
    if nivel == "distrital":
        return u
    if nivel in ("provincial", "consejero"):
        return u[:4] + "00"
    return "040000"  # regional: todo Arequipa


# ---------------------------------------------------------------------------
# Aplicación de electores reales (misma semántica de /api/digitador/mesas/padron)
# ---------------------------------------------------------------------------

def resetear_acta_con_padron(db: Session, table: Table, electores: int,
                             usuario: Usuario, motivo: str) -> int:
    """Espejo ORM de POST /api/digitador/mesas/padron (routers/digitador_global.py):
    nuevo padrón + mesa a PENDIENTE + borrado de records/acta_metadata + auditoría.
    NO usa SQL directo y deja huella append-only igual que el endpoint.
    Devuelve el id de auditoría.
    """
    antes: dict = {
        "electores_habiles": table.electores_habiles,
        "records": db.query(Record).filter(Record.table_id == table.id).count(),
        "acta_metadata": db.query(ActaMetadata).filter(ActaMetadata.table_id == table.id).count(),
    }
    table.electores_habiles = electores
    table.processed = False
    table.requires_review = False
    table.status = "pending"
    for fila in db.query(Record).filter(Record.table_id == table.id):
        db.delete(fila)
    for fila in db.query(ActaMetadata).filter(ActaMetadata.table_id == table.id):
        db.delete(fila)
    db.flush()
    auditoria = registrar_auditoria_acta(
        db, acta_id=table.id, numero_mesa=table.numero_mesa, accion="MODIFICAR",
        usuario=usuario, valores_anteriores=antes,
        valores_nuevos={"electores_habiles": electores, "operacion": "reset_padron_onpe"},
        motivo=motivo,
    )
    return auditoria.id


def usuario_de_sistema(db: Session) -> Usuario | None:
    return db.query(Usuario).filter(Usuario.rol == "SUPER_ADMIN").order_by(Usuario.id).first()


# ---------------------------------------------------------------------------
# Importación
# ---------------------------------------------------------------------------

def importar(ruta: Path, db: Session, *, niveles: set[str], ubigeo: str | None,
             dry_run: bool, actualizar_electores: bool, descargar_imagenes: bool) -> dict:
    """Importa un archivo a la zona onpe_*; devuelve el reporte del archivo."""
    nivel_archivo = _nivel_de_nombre(ruta)
    reporte: dict = {"archivo": str(ruta), "filas_leidas": 0, "actas_upsert": 0,
                     "votos_insertados": 0, "electores_reportados": 0,
                     "electores_actualizados": 0, "errores": [],
                     "mesas_onpe_sin_local": set(), "organizaciones_sin_resolver": set(),
                     "por_nivel": {}}

    filas = filas_de_archivo(ruta)
    if not filas:
        reporte["errores"].append("sin filas legibles (¿CSV vacío o cabecera no reconocida?)")
        return reporte

    # --- 1. agrupar por (mesa, nivel) y validar fila a fila -----------------
    grupos: dict[tuple[str, str], dict] = {}
    for n, fila in enumerate(filas, start=2):  # start=2: la 1 es la cabecera
        reporte["filas_leidas"] += 1
        try:
            mesa = normalizar_numero_mesa(fila.get("mesa", ""))
            nivel = _nivel_de_fila(fila, nivel_archivo)
            if not mesa or nivel not in NIVEL_A_CANDIDATE_TYPE:
                raise ValueError(f"fila {n}: mesa o nivel ilegible (nivel={nivel!r})")
            ub = fila.get("ubigeo", "")
            if ubigeo and ub and ub != ubigeo:
                continue  # filtro por ubigeo
            if niveles and nivel not in niveles:
                continue
            g = grupos.setdefault((mesa, nivel), {"ubigeo": ub, "votos": [], "fila0": n})
            if ub and not g["ubigeo"]:
                g["ubigeo"] = ub
            if fila.get("organizacion"):
                votos = _entero(fila.get("votos", "")) or 0
                g["votos"].append((fila["organizacion"], votos,
                                   _entero(fila.get("columna", ""))))
            else:  # ANCHO: columnas org:...
                for k, v in fila.items():
                    if k.startswith("org:"):
                        votos = _entero(v)
                        if votos is not None:
                            g["votos"].append((k[4:], votos, None))
            for campo in ("electores", "votantes", "blancos", "nulos", "impugnados"):
                if fila.get(campo):
                    g[campo] = _entero(fila[campo])
            if fila.get("estado"):
                g["estado"] = normalizar_estado_onpe(fila["estado"])
            if fila.get("imagen"):
                g["imagen"] = fila["imagen"]
            g["fuente"] = fila.get("fuente", "") or ruta.name
        except (ValueError, KeyError) as exc:
            reporte["errores"].append(str(exc))

    # --- 2. cruce de mesas y upsert por lotes -------------------------------
    mesas_indice = indice_mesas(db, {m for (m, _) in grupos})
    usuario = usuario_de_sistema(db) if actualizar_electores else None
    pendientes = sorted(grupos.items())
    for inicio in range(0, len(pendientes), TAMANO_LOTE):
        lote = pendientes[inicio:inicio + TAMANO_LOTE]
        try:
            for (mesa, nivel), g in lote:
                cont = reporte["por_nivel"].setdefault(nivel, {"actas": 0, "votos": 0})
                table = mesas_indice.get(mesa)
                ubigeo_mesa = _ubigeo_de_mesa(db, table) if table else ""
                if table is None:
                    reporte["mesas_onpe_sin_local"].add(mesa)
                if not g["ubigeo"]:
                    g["ubigeo"] = ubigeo_mesa  # el distrito lo da el padrón local
                hash_f = hash_origen(mesa, nivel, g["ubigeo"], sorted(g["votos"]),
                                     g.get("votantes"), g.get("blancos"), g.get("nulos"))
                if dry_run:
                    cont["actas"] += 1
                    continue
                acta = db.query(OnpeActa).filter_by(numero_mesa=mesa, nivel=nivel).first()
                nuevo = acta is None
                if nuevo:
                    acta = OnpeActa(numero_mesa=mesa, nivel=nivel)
                    db.add(acta)
                acta.ubigeo = g["ubigeo"] or None
                acta.estado_onpe = g.get("estado") or "CONTABILIZADA"
                acta.electores_habiles = g.get("electores")
                acta.total_votantes = g.get("votantes")
                acta.blancos = g.get("blancos") or 0
                acta.nulos = g.get("nulos") or 0
                acta.impugnados = g.get("impugnados") or 0
                acta.imagen_ref = g.get("imagen")
                acta.fuente = g["fuente"]
                acta.hash_origen = hash_f
                db.flush()
                reporte["actas_upsert"] += 1
                cont["actas"] += 1
                acta.votos = [OnpeVoto(organizacion=o, votos=n_v) for o, n_v, _ in g["votos"]]
                cont["votos"] += len(g["votos"])
                reporte["votos_insertados"] += len(g["votos"])
                if g.get("electores") is not None:
                    reporte["electores_reportados"] += 1
                # electores reales: solo con flag, vía la semántica del endpoint
                if (actualizar_electores and table is not None and g.get("electores")
                        and table.electores_habiles != g["electores"] and usuario is not None):
                    resetear_acta_con_padron(db, table, g["electores"], usuario,
                                             "electores hábiles reales importados de la ONPE")
                    reporte["electores_actualizados"] += 1
            if not dry_run:
                db.commit()
        except Exception as exc:  # lote completo: rollback y seguir con el siguiente
            db.rollback()
            reporte["errores"].append(f"lote {inicio}: {exc}")

    # --- 3. cruce de organizaciones (por nivel, sobre lo ya cargado) --------
    if not dry_run:
        for nivel in sorted({n for (_, n) in grupos}):
            ubigeos = _ubigeos_de_nivel(db, nivel)
            idx = indice_candidatos(db, nivel, ubigeos)
            q = (db.query(OnpeVoto).join(OnpeActa)
                 .filter(OnpeActa.nivel == nivel, OnpeVoto.candidato_id.is_(None)))
            for v in q:
                cid = resolver_candidato(idx, ubigeo_de_match(nivel, v.acta.ubigeo),
                                         v.organizacion, None)
                if cid:
                    v.candidato_id = cid
                else:
                    reporte["organizaciones_sin_resolver"].add(f"{nivel}|{v.acta.ubigeo or '?'}|{v.organizacion}")
            db.commit()

    reporte["mesas_onpe_sin_local"] = sorted(reporte["mesas_onpe_sin_local"])
    reporte["organizaciones_sin_resolver"] = sorted(reporte["organizaciones_sin_resolver"])
    return reporte


def mesas_locales_sin_onpe(db: Session, niveles: set[str], ubigeo: str | None) -> list[str]:
    """Mesas del padrón local (con acta registrada localmente) sin datos ONPE."""
    ids_con_acta = {r[0] for r in db.query(Record.table_id).distinct()}
    q = db.query(Table.numero_mesa).join(Venue, Venue.id == Table.venue_id).filter(
        Table.id.in_(ids_con_acta or [-1]))
    if ubigeo:
        q = q.filter(Venue.ubigeo == ubigeo)
    locales = {normalizar_numero_mesa(m[0]) for m in q}
    if not locales:
        return []
    con_onpe = {m for (m,) in db.query(OnpeActa.numero_mesa).filter(
        OnpeActa.numero_mesa.in_(locales))}
    return sorted(locales - con_onpe)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description="Importa resultados ONPE (ERM 2026) a la zona onpe_*")
    parser.add_argument("--dry-run", action="store_true", help="parsea y cruza sin escribir")
    parser.add_argument("--nivel", default="todos",
                        choices=("regional", "provincial", "distrital", "consejero", "todos"))
    parser.add_argument("--ubigeo", default=None, help="filtro exacto 04XXXX (INEI)")
    parser.add_argument("--archivo", default=None, help="importa solo este archivo de la zona")
    parser.add_argument("--actualizar-electores", action="store_true",
                        help="aplica electores reales vía la semántica de /api/digitador/mesas/padron (con auditoría)")
    parser.add_argument("--descargar-imagenes", action="store_true",
                        help="reservado: las imágenes por URL solo se REFERENCIAN (imagen_ref); no descarga")
    args = parser.parse_args()

    if args.ubigeo and not es_ubigeo_arequipa(args.ubigeo):
        parser.error("--ubigeo debe ser INEI de Arequipa (04xxxx)")
    niveles = set() if args.nivel == "todos" else {args.nivel}

    rutas = ([ZONA_DATOS / args.archivo] if args.archivo else archivos_de_zona())
    if not rutas or not all(r.exists() for r in rutas):
        logger.error("No hay archivos en %s. Coloca allí el CSV/ZIP oficial de la ONPE "
                     "(dataset 'resultados por mesa' de datosabiertos.gob.pe o muestras "
                     "de resultadoelectoral.onpe.gob.pe).", ZONA_DATOS)
        return 1

    resumen: dict = {"archivos": [], "mesas_locales_sin_onpe": []}
    with SessionLocal() as db:
        for ruta in rutas:
            rep = importar(ruta, db, niveles=niveles, ubigeo=args.ubigeo,
                           dry_run=args.dry_run,
                           actualizar_electores=args.actualizar_electores,
                           descargar_imagenes=args.descargar_imagenes)
            resumen["archivos"].append(rep)
        if not args.dry_run:
            resumen["mesas_locales_sin_onpe"] = mesas_locales_sin_onpe(db, niveles, args.ubigeo)

    import json
    print(json.dumps(resumen, ensure_ascii=False, indent=2, default=list))
    return 0


if __name__ == "__main__":
    sys.exit(main())
