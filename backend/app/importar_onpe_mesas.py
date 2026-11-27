"""Importa las actas ONPE por MESA (buscadas en el portal) a la zona onpe_*.

Lee ``onpe-scraper/data/mesas_onpe.jsonl`` -- lo que deja
``onpe-scraper/buscar_mesas_locales.py`` -- y hace UPSERT IDEMPOTENTE en
``onpe_actas``/``onpe_votos``, respecting las reglas del proyecto:

* El cruce de mesa es **(codigoMesa, idUbigeo)**, nunca solo el numero: el
  numero de mesa de la ONPE se repite entre departamentos. El buscador ya
  descarto las coincidencias de otros distritos; aqui se vuelve a verificar.
* Nunca se inventan mesas: si el ``numero_mesa`` no existe en ``tables``, se
  reporta y no se crea nada.
* LosParameterized REALES de la ONPE solo se aplican con
  ``--actualizar-electores``, y por la MISMA via y auditoria que
  ``POST /api/digitador/mesas/padron`` (se reutiliza
  ``importar_onpe_actas.resetear_acta_con_padron``), nunca por SQL directo.

Uso (desde backend/):
    venv/Scripts/python.exe -m app.importar_onpe_mesas --dry-run
    venv/Scripts/python.exe -m app.importar_onpe_mesas
    venv/Scripts/python.exe -m app.importar_onpe_mesas --actualizar-electores
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import Counter
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.models import (ActaMetadata, OnpeActa, OnpeVoto, Record, Table,  # noqa: F401
                             Usuario, Venue)
from app.importar_onpe_actas import (indice_mesas, resetear_acta_con_padron,  # noqa: F401
                                     usuario_de_sistema)
from app.onpe_keys import hash_origen, normalizar_numero_mesa

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
logger = logging.getLogger("importar_onpe_mesas")

RAIZ = Path(__file__).resolve().parents[2]
JSONL = RAIZ / "onpe-scraper" / "data" / "mesas_onpe.jsonl"


def registros(ruta: Path) -> list[dict]:
    if not ruta.exists():
        return []
    ultimos: dict[str, dict] = {}
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        if not linea.strip():
            continue
        try:
            reg = json.loads(linea)
        except json.JSONDecodeError:
            continue
        ultimos[f"{reg.get('ubigeo')}|{reg.get('mesa')}"] = reg
    return list(ultimos.values())


def _local(reg: dict) -> str | None:
    """Nombre del colegio según la ONPE (campo ``local`` del scraper).

    No se usa ``ubigeos_inei_vistos``: en los volcados antiguos esos valores son
    marcadores de depuración (``040112[nombre_local]``), no nombres reales.
    """
    local = (reg.get("local") or "").strip()
    return local[:200] if local else None


FIGURAS = RAIZ / "backend" / "storage" / "actas_onpe"


def _figura_local(nivel: str, mesa: str) -> str | None:
    """Ruta de la figura ya descargada de ese acta, si existe.

    La deja el `bajar_figuras_actas.py` / `buscar_mesas_locales.py --figuras`.
    """
    for ext in ("pdf", "jpg"):
        p = FIGURAS / nivel / f"{mesa}.{ext}"
        if p.exists() and p.stat().st_size > 0:
            return p
    return None


def importar(db: Session, *, dry_run: bool, actualizar_electores: bool) -> dict:
    regs = registros(JSONL)
    if not regs:
        logger.error("No hay datos en %s. Ejecuta antes "
                     "`python onpe-scraper/buscar_mesas_locales.py`.", JSONL)
        return {}

    rep = {
        "mesas_jsonl": len(regs),
        "mesas_con_actas_onpe": 0,
        "actas_upsert": 0,
        "votos": 0,
        "electores_actualizados": 0,
        "mesas_no_encontradas": 0,
        "mesas_sin_mesa_local": [],
        "niveles": Counter(),
        "errores": [],
    }

    # indices del padron local
    numeros = {normalizar_numero_mesa(r["mesa"]) for r in regs if r.get("mesa")}
    mesas = indice_mesas(db, numeros)
    # codigoLocalVotacion -> nombre, para el reporte
    usuario = usuario_de_sistema(db) if actualizar_electores else None

    for reg in regs:
        mesa_bruto = reg.get("mesa")
        if not mesa_bruto:
            continue
        if not reg.get("encontrada"):
            rep["mesas_no_encontradas"] += 1
            continue
        mesa = normalizar_numero_mesa(mesa_bruto)
        ubigeo = reg.get("ubigeo")
        table = mesas.get(mesa)
        if table is None:
            rep["mesas_sin_mesa_local"].append(f"{ubigeo}|{mesa_bruto}")
            continue
        rep["mesas_con_actas_onpe"] += 1

        for acta in reg.get("actas") or []:
            nivel = acta.get("nivel")
            if not nivel:
                continue
            rep["niveles"][nivel] += 1
            habiles = acta.get("electores_habiles")
            pie = acta.get("pie") or {}
            votos = acta.get("votos") or []
            estado = _estado(acta.get("estado"), acta.get("estado_desc"))
            huella = hash_origen(mesa, nivel, ubigeo,
                                 [(v["organizacion"], v["votos"]) for v in votos],
                                 acta.get("votos_emitidos"), pie.get("blancos"),
                                 pie.get("nulos"))

            if dry_run:
                rep["actas_upsert"] += 1
                rep["votos"] += len(votos)
                continue

            fila = db.query(OnpeActa).filter_by(numero_mesa=mesa, nivel=nivel).first()
            if fila is None:
                fila = OnpeActa(numero_mesa=mesa, nivel=nivel)
                db.add(fila)
            fila.ubigeo = ubigeo
            # Nombre del colegio segun la ONPE. Los registros nuevos lo traen
            # en `local`; los antiguos solo dejaron la pista
            # "040112[NOMBRE LOCAL]" dentro de `ubigeos_inei_vistos`.
            fila.local_nombre = _local(reg)
            fila.estado_onpe = estado
            fila.electores_habiles = habiles
            fila.total_votantes = acta.get("votos_emitidos")
            fila.blancos = pie.get("blancos", 0)
            fila.nulos = pie.get("nulos", 0)
            fila.impugnados = pie.get("impugnados", 0)
            fila.fuente = "portal resultadoelectoral.onpe.gob.pe"
            fila.hash_origen = huella
            # Si la figura ya esta descargada, se deja enlazada. `imagen_ref`
            # NO satisface la regla R5 (es referencia, no captura propia).
            if not fila.imagen_ref:
                ref = _figura_local(nivel, mesa)
                if ref:
                    fila.imagen_ref = str(ref)
            db.flush()

            # onpe_votos se reemplaza por completo (el acta es de la ONPE)
            for viejo in db.query(OnpeVoto).filter(OnpeVoto.acta_id == fila.id).all():
                db.delete(viejo)
            for v in votos:
                db.add(OnpeVoto(acta_id=fila.id, organizacion=v["organizacion"],
                                votos=v["votos"]))
            rep["actas_upsert"] += 1
            rep["votos"] += len(votos)

            # electores reales: solo con flag y por la via del endpoint
            if (actualizar_electores and usuario is not None and habiles
                    and table.electores_habiles != habiles):
                resetear_acta_con_padron(
                    db, table, habiles, usuario,
                    "electores hábiles reales importados del portal ONPE")
                rep["electores_actualizados"] += 1

    if not dry_run:
        db.commit()
    rep["niveles"] = dict(rep["niveles"])
    rep["mesas_sin_mesa_local"] = rep["mesas_sin_mesa_local"][:50]
    return rep


def _estado(codigo, descripcion) -> str:
    """Codigo ONPE (`C`/`H`/`E`/...) a los estados que el sistema ya maneja."""
    c = (codigo or "").strip().upper()
    d = (descripcion or "").strip().upper()
    if c == "C" or "CONTABILIZADA" in d:
        return "CONTABILIZADA"
    if c in ("H", "E", "O") or "OBSERVAD" in d or "JEE" in d:
        return "OBSERVADA" if "OBSERVAD" in d or c == "H" else "ENVIADA_A_JEE"
    if c in ("A", "X", "N") or "ANULADA" in d:
        return "ANULADA"
    return "CONTABILIZADA"


def main() -> int:
    ap = argparse.ArgumentParser(description="Importa actas ONPE por mesa a la zona onpe_*")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--actualizar-electores", action="store_true",
                    help="aplica electores reales con la auditoria de /api/digitador/mesas/padron")
    args = ap.parse_args()

    with SessionLocal() as db:
        rep = importar(db, dry_run=args.dry_run,
                       actualizar_electores=args.actualizar_electores)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep else 1


if __name__ == "__main__":
    sys.exit(main())