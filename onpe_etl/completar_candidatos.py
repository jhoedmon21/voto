#!/usr/bin/env python
"""Completa los catálogos de candidatos con la cédula REAL del portal ONPE.

El catálogo local (cargado del expediente JNE) quedó incompleto frente al
portal: p. ej. regional tenía 15 de las ~27 organizaciones de la cédula de
gobernador, y varios distritos les faltan partidos. El portal
(presentacion-backend) es la fuente autoritativa de qué organizaciones
compitieron y en qué posición de la cédula (nPosicion = sort_order ONPE).

Este paso agrega las organizaciones FALTANTES (nunca borra ni reordena las
existentes) leídas de data/raw/{mesa}/{nivel}.json, agregando por
(ámbito de nivel, organización):
    * distrital  → ubigeo del distrito del acta
    * provincial / consejero → ubigeo provincial (040X00)
    * regional → 040000
El nombre queda vacío (persona) y party = organización (llave de cruce del
importador); sort_order = posición modal vista en las actas (consistente:
si difiere entre actas del mismo ámbito, se deja NULL y se reporta).

Idempotente: solo INSERT de organizaciones que no existen en el catálogo del
ámbito. Re-ejecutar no duplica ni mueve sort_order de candidatos cargados
por JNE (aunque ese sort_order difiera del portal: se reporta la diferencia
y manda el catálogo local para los ya existentes).

Uso (desde la raíz del repo):
    backend\\venv\\Scripts\\python.exe onpe_etl\\completar_candidatos.py [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import DIR_RAW, log

from app.core.database import SessionLocal
from app.core.models import (ConsejeroCandidate, DistrictCandidate,
                             ProvincialCandidate, RegionalCandidate)
from app.onpe_keys import es_ubigeo_arequipa, normalizar_organizacion

MODELO_POR_NIVEL = {
    "regional": RegionalCandidate,
    "provincial": ProvincialCandidate,
    "consejero": ConsejeroCandidate,
    "distrital": DistrictCandidate,
}
NIVELES = tuple(MODELO_POR_NIVEL)


def ambito_de(nivel: str, ubigeo_distrito: str) -> str:
    if not es_ubigeo_arequipa(ubigeo_distrito):
        return ""
    if nivel == "distrital":
        return ubigeo_distrito
    if nivel in ("provincial", "consejero"):
        return ubigeo_distrito[:4] + "00"
    return "040000"


def main() -> int:
    parser = argparse.ArgumentParser(description="Completa candidatos con la cédula del portal ONPE")
    parser.add_argument("--dry-run", action="store_true", help="solo informa, no inserta")
    args = parser.parse_args()

    # 1. Agregado de la cédula observada por (nivel, ámbito): org → posiciones vistas
    cedula: dict[tuple[str, str], dict[str, Counter]] = {}
    ficheros = 0
    for dir_mesa in sorted(DIR_RAW.iterdir()):
        if not dir_mesa.is_dir():
            continue
        for nivel in NIVELES:
            archivo = dir_mesa / f"{nivel}.json"
            if not archivo.exists():
                continue
            acta = json.loads(archivo.read_text(encoding="utf-8"))
            ficheros += 1
            ambito = ambito_de(nivel, acta.get("ubigeo") or "")
            if not ambito:
                continue
            por_org = cedula.setdefault((nivel, ambito), {})
            for v in acta.get("votos") or []:
                org = str(v.get("organizacion") or "").strip()
                if org:
                    por_org.setdefault(normalizar_organizacion(org),
                                       Counter())[org] += 1
                    pos = v.get("columna")
                    if isinstance(pos, int):
                        por_org[normalizar_organizacion(org)]["__pos_%d" % pos] += 1

    log(f"Cédula observada en {ficheros} archivos de {len(cedula)} (nivel, ámbito).")

    # 2. Cruce con el catálogo local e inserción de faltantes
    db = SessionLocal()
    resumen = {"insertados": 0, "ya_estaban": 0, "pos_inconsistente": 0, "dif_sort_order": []}
    try:
        for (nivel, ambito), orgs in sorted(cedula.items()):
            modelo = MODELO_POR_NIVEL[nivel]
            existentes = {normalizar_organizacion(c.party or ""): c
                          for c in db.query(modelo).filter(modelo.ubigeo == ambito)}
            for llave, cont in sorted(orgs.items()):
                nombre_onpe = cont.most_common(1)[0][0]
                posiciones = {int(k.split("_")[-1]): n for k, n in cont.items()
                              if k.startswith("__pos_")}
                pos_modal = Counter(posiciones).most_common(1)[0][0] if posiciones else None
                pos_consistente = (len(posiciones) <= 1) if posiciones else False
                c = existentes.get(llave)
                if c is not None:
                    resumen["ya_estaban"] += 1
                    if pos_modal is not None and c.sort_order and c.sort_order != pos_modal:
                        resumen["dif_sort_order"].append(
                            f"{nivel}/{ambito} {nombre_onpe}: local {c.sort_order} vs portal {pos_modal}")
                    continue
                if pos_modal is not None and not pos_consistente:
                    resumen["pos_inconsistente"] += 1
                    log(f"  [!] {nivel}/{ambito} {nombre_onpe}: posición varia entre actas {posiciones}")
                if args.dry_run:
                    log(f"  [dry-run] insertaría {nivel}/{ambito}: {nombre_onpe} "
                        f"(sort_order={pos_modal if pos_consistente else None})")
                    resumen["insertados"] += 1
                    continue
                nuevo = modelo(name=nombre_onpe, party=nombre_onpe, ubigeo=ambito,
                               color="#94A3B8",
                               sort_order=pos_modal if pos_consistente else None)
                db.add(nuevo)
                db.flush()
                resumen["insertados"] += 1
        if not args.dry_run:
            db.commit()
    finally:
        db.close()

    log("=" * 62)
    log(f"Candidatos: insertados {resumen['insertados']} | ya existían "
        f"{resumen['ya_estaban']} | posición inconsistente {resumen['pos_inconsistente']}")
    if resumen["dif_sort_order"]:
        log(f"Diferencias de sort_order local vs portal ({len(resumen['dif_sort_order'])}):")
        for d in resumen["dif_sort_order"][:15]:
            log(f"  - {d}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
