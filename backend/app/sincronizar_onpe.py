"""Sincroniza el padrón local con las mesas y colegios que publica la ONPE.

El padrón (`venues` + `tables`) se armó con una foto de la ONPE y puede quedar
corto: mesas creadas por aumento de electores, locales habilitados a última
hora. Este comando compara el espejo `onpe_actas` contra el padrón y da de alta
lo que falte, de forma idempotente.

Qué hace y qué NO hace:

* Un **colegio nuevo** se crea solo con el nombre que publica la ONPE
  (``onpe_actas.local_nombre``) y con la ubicación estimada (promedio de los
  colegios del distrito). Queda marcado con sector ``ONPE`` y dirección
  "Ubicación por confirmar" para que alguien lo corrija.
* Una **mesa nueva** se cuelga del colegio que le corresponde. Si el distrito
  tiene varios colegios y el nombre no permite desambiguar, NO se adivina: se
  reporta para revisión manual.
* Nunca inventa una mesa que la ONPE no publique.

Uso (desde backend/):
    venv/Scripts/python.exe -m app.sincronizar_onpe            # solo informa
    venv/Scripts/python.exe -m app.sincronizar_onpe --aplicar  # crea lo que falte
    venv/Scripts/python.exe -m app.sincronizar_onpe --aplicar --sin-locales
"""
from __future__ import annotations

import argparse
import logging

from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.models import OnpeActa
from app.services.padron_onpe import (crear_colegio_desde_onpe, detectar_nuevos,
                                      obtener_o_crear_mesa, venue_para_mesa)

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
logger = logging.getLogger("sincronizar_onpe")


def aplicar(db: Session, crear_locales: bool = True) -> dict:
    """Da de alta colegios y mesas que falten. Devuelve el resumen."""
    rep = {"colegios_creados": 0, "mesas_creadas": 0,
           "ambiguas": [], "sin_colegio": []}

    if crear_locales:
        for acta in db.query(OnpeActa).filter(OnpeActa.local_nombre.isnot(None)).all():
            if venue_para_mesa(db, acta) is None:
                if crear_colegio_desde_onpe(db, acta) is not None:
                    rep["colegios_creados"] += 1

    for mesa in detectar_nuevos(db)["mesas_nuevas"]:
        table, estado = obtener_o_crear_mesa(db, mesa["numero_mesa"])
        if table is not None:
            rep["mesas_creadas"] += 1
        elif estado == "ambiguo":
            rep["ambiguas"].append(mesa)
        else:
            rep["sin_colegio"].append(mesa)

    db.commit()
    return rep


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aplicar", action="store_true",
                        help="crea lo que falte (sin esta bandera solo informa)")
    parser.add_argument("--sin-locales", action="store_true",
                        help="no crea colegios nuevos, solo mesas de colegios existentes")
    args = parser.parse_args()

    with SessionLocal() as db:
        if not args.aplicar:
            rep = detectar_nuevos(db)
            logger.info("mesas nuevas en la ONPE: %s", len(rep["mesas_nuevas"]))
            for m in rep["mesas_nuevas"][:40]:
                logger.info("  mesa %s  ubigeo %s  local %s",
                            m["numero_mesa"], m["ubigeo"], m["local"] or "—")
            logger.info("colegios nuevos: %s", len(rep["colegios_nuevos"]))
            for c in rep["colegios_nuevos"][:40]:
                logger.info("  %s  %s", c["ubigeo"], c["nombre"])
            if not rep["mesas_nuevas"] and not rep["colegios_nuevos"]:
                logger.info("El padrón ya está al día con el espejo ONPE.")
            logger.info("Nada escrito. Usa --aplicar para darlo de alta.")
            return

        rep = aplicar(db, crear_locales=not args.sin_locales)
        logger.info("colegios creados: %s", rep["colegios_creados"])
        logger.info("mesas creadas: %s", rep["mesas_creadas"])
        if rep["ambiguas"]:
            logger.warning("mesas sin colegio identificable: %s", len(rep["ambiguas"]))
            for m in rep["ambiguas"][:20]:
                logger.warning("  mesa %s  ubigeo %s", m["numero_mesa"], m["ubigeo"])
        if rep["sin_colegio"]:
            logger.warning("mesas de distritos sin colegio en el padrón: %s",
                           len(rep["sin_colegio"]))


if __name__ == "__main__":
    main()
