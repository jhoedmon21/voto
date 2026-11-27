# Respaldo + limpieza para arrancar la jornada limpia (pedido explícito del
# Super Admin del 27/11/2026):
#
#   * BORRA todos los usuarios que no sean SUPER_ADMIN (con sus sesiones,
#     alcances, asignaciones, check-ins y respaldos de clave).
#   * BORRA los votos: actas de segunda vuelta (sv_*) y las de la primera
#     vuelta archivada (records, acta_metadata, auditoría global, rechazos y
#     validaciones ONPE sobre esas actas).
#   * RESETEA las mesas a pendientes (status='pending'), conservando el
#     padrón (locales, mesas y electores hábiles) y el espejo ONPE.
#
# Todo lo borrado queda respaldado en backups/limpieza_<fecha>.json antes de
# escribir nada. Idempotente: en una base ya limpia no repite nada.
from __future__ import annotations

import json
import sys
from datetime import date, datetime
from pathlib import Path

from dotenv import load_dotenv

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
load_dotenv(Path(__file__).resolve().parent / ".env")
import os  # noqa: E402

from sqlalchemy import create_engine, inspect, text  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
DESTINO = RAIZ / "backups" / f"limpieza_{datetime.now():%Y%m%d-%H%M}.json"


def filas(conn, tabla: str) -> list[dict]:
    out = []
    for fila in conn.execute(text(f"SELECT * FROM {tabla}")):
        out.append(dict(fila._mapping))
    return out


def main() -> None:
    eng = create_engine(os.getenv("DATABASE_URL"))
    insp = inspect(eng)

    # ---- 1. Respaldo ------------------------------------------------------
    respaldo: dict = {"generado": datetime.now().isoformat(), "tablas": {}}
    tablas_respaldo = [
        "usuarios", "usuario_alcance", "usuario_credenciales",
        "asignacion_personeros", "checkins_personero", "sesiones",
        "sv_actas", "sv_votos", "sv_auditoria",
        "records", "acta_metadata", "acta_auditoria_global",
        "acta_rechazos", "onpe_validaciones",
    ]
    with eng.connect() as conn:
        for tabla in tablas_respaldo:
            if insp.has_table(tabla):
                respaldo["tablas"][tabla] = filas(conn, tabla)
    DESTINO.parent.mkdir(exist_ok=True)
    DESTINO.write_text(
        json.dumps(respaldo, ensure_ascii=False, default=str),
        encoding="utf-8")
    print(f"respaldo: {DESTINO.name} "
          f"({sum(len(v) for v in respaldo['tablas'].values())} filas)")

    # ---- 2. Limpieza ------------------------------------------------------
    with eng.begin() as conn:
        print("\n— usuarios (todo menos SUPER_ADMIN) —")
        # Los check-ins cuelgan de la asignación, no del usuario: primero se
        # limpian vía asignacion_id y después el resto por usuario_id.
        if insp.has_table("checkins_personero"):
            r = conn.execute(text(
                "DELETE FROM checkins_personero WHERE asignacion_id IN "
                "(SELECT id FROM asignacion_personeros WHERE usuario_id IN "
                "(SELECT id FROM usuarios WHERE rol <> 'SUPER_ADMIN'))"))
            print(f"  checkins_personero: {r.rowcount} filas")
        for tabla in ("asignacion_personeros",
                      "usuario_credenciales", "usuario_alcance"):
            if insp.has_table(tabla):
                r = conn.execute(text(
                    f"DELETE FROM {tabla} WHERE usuario_id IN "
                    "(SELECT id FROM usuarios WHERE rol <> 'SUPER_ADMIN')"))
                print(f"  {tabla}: {r.rowcount} filas")
        # Las sesiones viejas del propio admin también caducan: se reloguea.
        if insp.has_table("sesiones"):
            r = conn.execute(text("DELETE FROM sesiones"))
            print(f"  sesiones (todas): {r.rowcount} filas")
        if insp.has_table("venues") and "coordinador_id" in insp.get_columns("venues"):
            r = conn.execute(text(
                "UPDATE venues SET coordinador_id = NULL "
                "WHERE coordinador_id IN (SELECT id FROM usuarios "
                "WHERE rol <> 'SUPER_ADMIN')"))
            print(f"  venues.coordinador_id a NULL: {r.rowcount}")
        r = conn.execute(text(
            "DELETE FROM usuarios WHERE rol <> 'SUPER_ADMIN'"))
        print(f"  usuarios: {r.rowcount} cuentas borradas")

        print("\n— votos de segunda vuelta —")
        for tabla in ("sv_votos", "sv_auditoria", "sv_actas"):
            if insp.has_table(tabla):
                r = conn.execute(text(f"DELETE FROM {tabla}"))
                print(f"  {tabla}: {r.rowcount} filas")

        print("\n— votos de la primera vuelta archivada —")
        for tabla in ("onpe_validaciones", "records", "acta_metadata",
                      "acta_auditoria_global", "acta_rechazos"):
            if insp.has_table(tabla):
                r = conn.execute(text(f"DELETE FROM {tabla}"))
                print(f"  {tabla}: {r.rowcount} filas")

        print("\n— mesas de vuelta a pendientes —")
        if insp.has_table("tables"):
            # Respetar el tipo de cada columna (processed/review son booleanos
            # en PostgreSQL, enteros en SQLite).
            def cero(nombre: str) -> str:
                col = next(c for c in insp.get_columns("tables")
                           if c["name"] == nombre)
                tipo = str(col["type"]).upper()
                return ("FALSE" if "BOOL" in tipo else "0")

            sets = ["status = 'pending'"]
            if "processed" in {c["name"] for c in insp.get_columns("tables")}:
                sets.append(f"processed = {cero('processed')}")
            if "review" in {c["name"] for c in insp.get_columns("tables")}:
                sets.append(f"review = {cero('review')}")
            r = conn.execute(text(f"UPDATE tables SET {', '.join(sets)}"))
            print(f"  tables: {r.rowcount} mesas a pendiente")

        print("\n— quedan en usuarios —")
        for rol, n in conn.execute(text(
                "SELECT rol, COUNT(*) FROM usuarios GROUP BY rol ORDER BY rol")):
            print(f"  {rol}: {n}")


if __name__ == "__main__":
    main()
