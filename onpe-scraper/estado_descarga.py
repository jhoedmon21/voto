#!/usr/bin/env python
"""Como va la descarga: cuantas mesas del padron tienen ya acta de la ONPE.

Pensado para mirar el progreso de una corrida larga (`run_mesas_grandes.ps1`)
sin abrir la base ni el JSONL. Solo LEE: no escribe nada.

Compara las dos fuentes de verdad y dice cual de las dos va atrasada:

  * `data/mesas_onpe.jsonl` -> lo que se ha descargado del portal.
  * `onpe_actas`            -> lo que ya esta cargado en la base de datos.

    Lo normal es que la base vaya un poco por detras: el importador corre cada
    N mesas para que lo bajado caiga aunque la corrida se corte. Que la base
    este AL DIA respecto del JSONL es lo que indica que se puede parar.

Uso (desde la raiz del repo):
    backend\\venv\\Scripts\\python.exe onpe-scraper\\estado_descarga.py
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # pragma: no cover
    pass

RAIZ = Path(__file__).resolve().parents[1]
DB = RAIZ / "backend" / "votopaucarpata.db"
JSONL = Path(__file__).resolve().parent / "data" / "mesas_onpe.jsonl"


def mesas_padron(c: sqlite3.Connection) -> list[tuple[str, str]]:
    """(ubigeo, numero_mesa) de todo el padron de Arequipa."""
    return [(u, m) for m, u in c.execute(
        "SELECT t.numero_mesa, v.ubigeo FROM tables t "
        "JOIN venues v ON v.id = t.venue_id "
        "WHERE v.ubigeo LIKE '04%'")]


def mesas_jsonl() -> dict[tuple[str, str], bool]:
    """Clave (ubigeo, mesa) -> encontrada? Toma la ULTIMA linea de cada una."""
    if not JSONL.exists():
        return {}
    vistas: dict[tuple[str, str], bool] = {}
    for linea in JSONL.read_text(encoding="utf-8").splitlines():
        if not linea.strip():
            continue
        try:
            r = json.loads(linea)
        except json.JSONDecodeError:
            continue
        vistas[(r.get("ubigeo"), r.get("mesa"))] = bool(r.get("encontrada"))
    return vistas


def main() -> int:
    if not DB.exists():
        print(f"No existe la base: {DB}")
        return 1
    c = sqlite3.connect(DB)
    q = lambda s: c.execute(s).fetchone()[0]

    padron = mesas_padron(c)
    bajadas = mesas_jsonl()
    en_base = q("SELECT COUNT(DISTINCT numero_mesa) FROM onpe_actas")

    con_datos = [k for k, v in bajadas.items() if v]
    sin_datos = [k for k, v in bajadas.items() if not v]
    pendientes = [k for k in padron if k not in bajadas]

    print(f"Padron Arequipa .......... {len(padron)} mesas")
    print(f"Consultadas a la ONPE .... {len(bajadas)}  "
          f"(con acta {len(con_datos)} · sin coincidencia {len(sin_datos)})")
    print(f"Pendientes de consultar .. {len(pendientes)}")
    print(f"Cargadas en la BD ........ {en_base} mesas")

    desfasaje = len(con_datos) - en_base
    if desfasaje > 0:
        print(f"\nLa BD va {desfasaje} mesas por detras del JSONL: normal a mitad de "
              f"corrida (el importador corre cada N). Para ponerme al dia:\n"
              f"    cd backend && venv\\Scripts\\python.exe -m app.importar_onpe_mesas")
    else:
        print("\nBD al dia con lo descargado.")

    print("\nActas por nivel / estado:")
    for nivel, estado, n in c.execute(
            "SELECT nivel, estado_onpe, COUNT(*) FROM onpe_actas "
            "GROUP BY nivel, estado_onpe ORDER BY nivel, estado_onpe"):
        print(f"   {nivel:<11} {estado:<14} {n}")

    r = c.execute("SELECT SUM(blancos), SUM(nulos), SUM(impugnados), "
                  "SUM(total_votantes), SUM(electores_habiles) FROM onpe_actas").fetchone()
    print(f"\nPie acumulado (por nivel, tal como lo publica la ONPE):")
    print(f"   blancos={r[0] or 0}  nulos={r[1] or 0}  impugnados={r[2] or 0}")
    print(f"   votantes={r[3] or 0}  electores habiles={r[4] or 0}")

    figuras = q("SELECT COUNT(*) FROM onpe_actas "
                "WHERE imagen_ref IS NOT NULL AND imagen_ref <> ''")
    print(f"\nFiguras de acta enlazadas: {figuras}  "
          f"(la ONPE todavia no publica los PDF del ERM 2026: ver README 8.7a)")

    if pendientes:
        print("\nPendientes por distrito (top 12):")
        conteo: dict[str, int] = {}
        for ub, _ in pendientes:
            conteo[ub] = conteo.get(ub, 0) + 1
        for ub, n in sorted(conteo.items(), key=lambda kv: -kv[1])[:12]:
            hechas = sum(1 for k, v in bajadas.items() if k[0] == ub and v)
            print(f"   {ub}  {n:>4} pendientes   ({hechas} ya bajadas)")

    digitado = q("SELECT COUNT(*) FROM records")
    print(f"\n`records` (digitacion propia): {digitado} — debe seguir en 0 mientras "
          f"no se digite en campo: los datos de la ONPE viven aparte, en onpe_*.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())