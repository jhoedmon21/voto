#!/usr/bin/env python
"""Mide el volumen real de actas por distrito y valida el cruce con el padron local."""
from __future__ import annotations

import asyncio
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
sys.path.insert(0, str(Path(__file__).resolve().parent))

from onpe_client import AMBITO_ACTAS, OnpeClient, OnpeError  # noqa: E402

DB = Path(__file__).resolve().parents[1] / "backend" / "votopaucarpata.db"


def padron_local():
    c = sqlite3.connect(DB)
    cur = c.cursor()
    mesas = {}
    for num, ub in cur.execute(
            "SELECT t.numero_mesa, v.ubigeo FROM tables t JOIN venues v ON v.id=t.venue_id"):
        mesas[num] = ub
    dist = Counter(mesas.values())
    return mesas, dist


async def main() -> int:
    mesas_local, dist_local = padron_local()
    print(f"Padron local: {len(mesas_local)} mesas en {len(dist_local)} distritos")

    async with OnpeClient(headless=False, pausa=0.4) as o:
        print("\n=== tamanio maximo de pagina ===")
        for tam in (10, 20, 50, 100, 200):
            try:
                d = (await o.get("actas", pagina=1, tamanio=tam, idAmbitoGeografico=AMBITO_ACTAS,
                                 idUbigeo="040112")).datos["data"]
                print(f"  tamanio={tam}: OK totalRegistros={d.get('totalRegistros')} "
                      f"totalPaginas={d.get('totalPaginas')} devueltas={len(d.get('content', []))}")
            except OnpeError as exc:
                print(f"  tamanio={tam}: ERROR {str(exc)[:90]}")

        print("\n=== inventario completo por distrito (todas las paginas) ===")
        totales = {}
        for ub in ("040112", "040101", "040104", "040115"):
            pagina, todas = 1, []
            meta = {}
            while pagina <= 40:
                try:
                    d = (await o.get("actas", pagina=pagina, tamanio=50,
                                     idAmbitoGeografico=AMBITO_ACTAS, idUbigeo=ub)).datos["data"]
                except OnpeError as exc:
                    print(f"  {ub} pag{pagina}: ERROR {str(exc)[:90]}")
                    break
                meta = {"total": d.get("totalRegistros"), "paginas": d.get("totalPaginas"),
                        "contabilizada": d.get("contabilizada"), "observada": d.get("observada"),
                        "pendiente": d.get("pendiente")}
                todas += d.get("content", [])
                if pagina >= (d.get("totalPaginas") or 0):
                    break
                pagina += 1
            mesas_onpe = {f["codigoMesa"] for f in todas}
            elec = Counter(f.get("idEleccion") for f in todas)
            locales_n = len({f.get("totalRegistros") for f in todas})
            locales_local = {m for m, u in mesas_local.items() if u == ub}
            comunes = mesas_onpe & locales_local
            totales[ub] = (len(todas), len(mesas_onpe))
            print(f"  {ub}: registros={len(todas)} {meta} mesas_onnpe={len(mesas_onpe)} "
                  f"elecciones={dict(elec)}")
            print(f"       padron_local={len(locales_local)} comunes={len(comunes)} "
                  f"solo_onpe={len(mesas_onpe - locales_local)} solo_local={len(locales_local - mesas_onpe)}")

        print(f"\nLlamadas={o.llamadas} reinicios={o.reinicios}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))