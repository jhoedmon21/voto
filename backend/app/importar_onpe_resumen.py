"""Importador de los AGREGADOS oficiales ONPE (resumen-general/*) a la BD.

Lee ``onpe-scraper/data/resumen_erl.jsonl`` -- lo que deja
``onpe-scraper/cargar_resumen_arequipa.py`` -- y hace UPSERT IDEMPOTENTE en
``onpe_resumen_totales`` / ``onpe_resumen_organizacion`` / ``onpe_resumen_mapa``.

Es una zona DISTINTA de ``onpe_actas``/``onpe_votos``: aqui no hay mesa, hay
AMBITO (NACIONAL / 04 / 0401 / 040112) y eleccion. Razon de existir: el portal
publica el ranking y los datos del mapa de toda una region en UNA llamada,
mientras que recorrer las 5.496 mesas exige una llamada por acta y el WAF del
portal no lo permite. Nunca escribe en ``records``, ``acta_metadata``,
``onpe_actas`` ni ``onpe_validaciones``.

Ademas, este modulo es el complementario de ``app/importar_onpe_actas.py``:
aquel carga las actas POR MESA (cuando exista el CSV/ZIP oficial o se bajen a
mano las imagenes), este carga los AGREGADOS que el portal si publica hoy.

Uso (desde backend/):
    venv/Scripts/python.exe -m app.importar_onpe_resumen --dry-run
    venv/Scripts/python.exe -m app.importar_onpe_resumen
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.models import (OnpeResumenMapa, OnpeResumenOrganizacion,
                             OnpeResumenTotales)

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
logger = logging.getLogger("importar_onpe_resumen")

RAIZ = Path(__file__).resolve().parents[2]
JSONL = RAIZ / "onpe-scraper" / "data" / "resumen_erl.jsonl"

# El nivel viaja en la clave del job ("...|regional"), no en el JSON.
NIVELES = ("regional", "consejero", "provincial", "distrital")


# ---------------------------------------------------------------------------
# Lectura
# ---------------------------------------------------------------------------

def registros(ruta: Path) -> list[dict]:
    """Lee el JSONL. Laterales repetidas (el loader reanuda) se aplanan."""
    if not ruta.exists():
        return []
    vistos: dict[str, dict] = {}
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        if not linea.strip():
            continue
        try:
            reg = json.loads(linea)
        except json.JSONDecodeError:
            logger.warning("linea ilegible, se ignora: %s", linea[:80])
            continue
        if reg.get("clave"):
            vistos[reg["clave"]] = reg      # la ultima gana
    return list(vistos.values())


def _int(valor) -> int | None:
    if valor is None or valor == "":
        return None
    try:
        return int(float(valor))
    except (TypeError, ValueError):
        return None


def _float(valor) -> float | None:
    if valor is None or valor == "":
        return None
    try:
        return float(valor)
    except (TypeError, ValueError):
        return None


def _fecha(valor) -> datetime | None:
    if not valor:
        return None
    try:
        return datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Extraccion (tolerante: la ONPE cambia nombres entre tirajes)
# ---------------------------------------------------------------------------

def _primer(datos: dict, *nombres) -> object:
    for n in nombres:
        if n in datos and datos[n] not in (None, ""):
            return datos[n]
    return None


def ambito_de(params: dict, datos: dict | None) -> str:
    """Ambito de la peticion: NACIONAL | 04 | 0401 | 040112."""
    if params.get("distrito"):
        return str(params["distrito"])
    if params.get("provincia"):
        return str(params["provincia"])
    if params.get("n1") or params.get("departamento"):
        return str(params.get("n1") or params.get("departamento"))
    if datos:
        d = datos.get("idUbigeoDistrito") or datos.get("idUbigeoProvincia")
        if d:
            return str(d).zfill(6)
        if datos.get("idUbigeoDepartamento"):
            return str(datos["idUbigeoDepartamento"]).zfill(2)
    return "NACIONAL"


def fila_totales(reg: dict) -> dict | None:
    datos = reg.get("datos")
    if not isinstance(datos, dict):
        return None
    params = reg.get("params", {})
    emitidos = _int(_primer(datos, "totalVotosEmitidos"))
    part = _float(_primer(datos, "participacionCiudadana"))
    electorado = None
    if emitidos and part and part > 0:
        electorado = int(round(emitidos / (part / 100.0)))
    return {
        "nivel": reg.get("nivel") or "regional",
        "ambito_ubigeo": ambito_de(params, datos)[:6],
        "id_eleccion": _int(params.get("id_eleccion")) or 0,
        "fecha_actualizacion": _fecha(_primer(datos, "fechaActualizacion")),
        "total_actas": _int(_primer(datos, "totalActas")),
        "actas_contabilizadas": _int(_primer(datos, "contabilizadas")),
        "actas_enviadas_jee": _int(_primer(datos, "enviadasJee")),
        "actas_pendientes_jee": _int(_primer(datos, "pendientesJee")),
        "pct_actas_contabilizadas": _float(_primer(datos, "actasContabilizadas")),
        "pct_actas_enviadas_jee": _float(_primer(datos, "actasEnviadasJee")),
        "pct_actas_pendientes_jee": _float(_primer(datos, "actasPendientesJee")),
        "total_votos_emitidos": emitidos,
        "total_votos_validos": _int(_primer(datos, "totalVotosValidos")),
        "porcentaje_votos_emitidos": _float(_primer(datos, "porcentajeVotosEmitidos")),
        "porcentaje_votos_validos": _float(_primer(datos, "porcentajeVotosValidos")),
        "participacion_ciudadana": part,
        "electorado": electorado,
        "payload": json.dumps(datos, ensure_ascii=False),
    }


def _filas_participantes(reg: dict) -> list[dict]:
    """El ranking llega como lista; cada elemento trae la org y sus votos."""
    datos = reg.get("datos")
    if not isinstance(datos, list):
        return []
    params = reg.get("params", {})
    ambito = ambito_de(params, None)[:6]
    salida = []
    for item in datos:
        if not isinstance(item, dict):
            continue
        codigo = _primer(item, "codigoAgrupacionPolitica", "cCodigo", "codigo",
                         "agrupacionPolitica", "codigoOrganizacion")
        codigo = str(codigo) if codigo is not None else None
        org = _primer(item, "descripcion", "descripcionOrganizacion", "nombreOrganizacion",
                      "organizacion", "nombre")
        if codigo is None and org is None:
            continue
        salida.append({
            "nivel": reg.get("nivel") or "regional",
            "ambito_ubigeo": ambito,
            "id_eleccion": _int(params.get("id_eleccion")) or 0,
            "codigo_agrupacion": (codigo or "")[:20] or None,
            "organizacion": str(org or "")[:200],
            "posicion": _int(_primer(item, "nPosicion", "posicion", "orden", "posicionCedula")),
            "votos": _int(_primer(item, "nVotos", "votos", "totalVotos")),
            "porcentaje_votos_validos": _float(
                _primer(item, "nPorcentajeVotosValidos", "porcentajeVotosValidos", "porcentaje")),
            "porcentaje_votos_emitidos": _float(
                _primer(item, "nPorcentajeVotosEmitidos", "porcentajeVotosEmitidos")),
            "payload": json.dumps(item, ensure_ascii=False),
        })
    return salida


def _filas_mapa(reg: dict) -> list[dict]:
    """El mapa devuelve una fila por distrito (y agrupacion si la trae)."""
    datos = reg.get("datos")
    if isinstance(datos, dict):
        datos = datos.get("data") or datos.get("content") or []
    if not isinstance(datos, list):
        return []
    params = reg.get("params", {})
    salida = []
    for item in datos:
        if not isinstance(item, dict):
            continue
        ub = _primer(item, "idUbigeoDistrito", "idUbigeo", "ubigeo", "codigoUbigeo")
        if ub in (None, ""):
            continue
        codigo = _primer(item, "codigoAgrupacionPolitica", "cCodigo", "codigo")
        salida.append({
            "nivel": reg.get("nivel") or "regional",
            "id_eleccion": _int(params.get("id_eleccion")) or 0,
            "ubigeo": str(ub).zfill(6)[:6],
            "codigo_agrupacion": str(codigo)[:20] if codigo is not None else None,
            "organizacion": str(_primer(item, "descripcion", "organizacion", "nombre") or "")[:200],
            "votos": _int(_primer(item, "nVotos", "votos", "totalVotos")),
            "porcentaje": _float(_primer(item, "porcentaje", "nPorcentajeVotosValidos",
                                         "porcentajeVotosValidos")),
            "ganador": bool(_primer(item, "ganador", "esGanador", "winner") or False),
            "payload": json.dumps(item, ensure_ascii=False),
        })
    return salida


# ---------------------------------------------------------------------------
# Importacion
# ---------------------------------------------------------------------------

def importar(db: Session, *, dry_run: bool) -> dict:
    regs = registros(JSONL)
    if not regs:
        logger.error("No hay datos en %s. Ejecuta antes "
                     "`python onpe-scraper/cargar_resumen_arequipa.py`.", JSONL)
        return {}

    rep = {"registros_jsonl": len(regs), "totales": 0, "organizaciones": 0, "mapa": 0,
           "saltadas": [], "errores": []}

    filas_totales, filas_org, filas_mapa = [], [], []
    for reg in regs:
        endpoint = reg.get("endpoint")
        try:
            if endpoint == "totales":
                f = fila_totales(reg)
                if f:
                    filas_totales.append(f)
            elif endpoint == "participantes":
                filas_org.extend(_filas_participantes(reg))
            elif endpoint in ("mapa_calor", "participacion_ubigeos"):
                filas_mapa.extend(_filas_mapa(reg))
            else:
                rep["saltadas"].append(reg.get("clave", "?"))
        except Exception as exc:  # noqa: BLE001
            rep["errores"].append(f"{reg.get('clave')}: {exc}")

    if dry_run:
        rep.update({"totales": len(filas_totales), "organizaciones": len(filas_org),
                    "mapa": len(filas_mapa)})
        return rep

    # --- totales: upsert por (nivel, ambito, id_eleccion) ---------------
    for f in filas_totales:
        existente = db.query(OnpeResumenTotales).filter_by(
            nivel=f["nivel"], ambito_ubigeo=f["ambito_ubigeo"],
            id_eleccion=f["id_eleccion"]).first()
        if existente is None:
            existente = OnpeResumenTotales(**f)
            db.add(existente)
        else:
            for k, v in f.items():
                setattr(existente, k, v)
        rep["totales"] += 1
    db.commit()

    # --- organizaciones: upsert por (nivel, ambito, id_eleccion, codigo) --
    for f in filas_org:
        if not f["codigo_agrupacion"]:
            continue
        existente = db.query(OnpeResumenOrganizacion).filter_by(
            nivel=f["nivel"], ambito_ubigeo=f["ambito_ubigeo"],
            id_eleccion=f["id_eleccion"],
            codigo_agrupacion=f["codigo_agrupacion"]).first()
        if existente is None:
            db.add(OnpeResumenOrganizacion(**f))
        else:
            for k, v in f.items():
                setattr(existente, k, v)
        rep["organizaciones"] += 1
    db.commit()

    # --- mapa: upsert por (nivel, id_eleccion, ubigeo, codigo) -----------
    for f in filas_mapa:
        existente = db.query(OnpeResumenMapa).filter_by(
            nivel=f["nivel"], id_eleccion=f["id_eleccion"], ubigeo=f["ubigeo"],
            codigo_agrupacion=f["codigo_agrupacion"] or "").first()
        if existente is None:
            db.add(OnpeResumenMapa(**f))
        else:
            for k, v in f.items():
                setattr(existente, k, v)
        rep["mapa"] += 1
    db.commit()
    return rep


def main() -> int:
    ap = argparse.ArgumentParser(description="Importa agregados ONPE (resumen-general) a la BD")
    ap.add_argument("--dry-run", action="store_true", help="cuenta sin escribir")
    args = ap.parse_args()

    with SessionLocal() as db:
        rep = importar(db, dry_run=args.dry_run)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep else 1


if __name__ == "__main__":
    sys.exit(main())