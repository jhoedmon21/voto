#!/usr/bin/env python
"""Test decisivo del cruce padron local <-> ONPE.

1. Para una muestra de mesas NUESTRAS de Paucarpata, que devuelve buscar/mesa.
2. Que valores de idAmbitoGeografico amplian el listado por distrito.
"""
from __future__ import annotations

import asyncio
import sqlite3
import sys
from collections import Counter
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
sys.path.insert(0, str(Path(__file__).resolve().parent))

from onpe_client import OnpeClient, OnpeError  # noqa: E402

DB = Path(__file__).resolve().parents[1] / "backend" / "votopaucarpata.db"


def mesas_de(ubigeo: str, limite: int = 8):
    c = sqlite3.connect(DB)
    cur = c.cursor()
    return [r[0] for r in cur.execute(
        "SELECT t.numero_mesa FROM tables t JOIN venues v ON v.id=t.venue_id "
        "WHERE v.ubigeo=? ORDER BY t.numero_mesa LIMIT ?", (ubigeo, limite))]


async def main() -> int:
    muestra = mesas_de("040112", 8)
    print("Mesas de nuestro padron en Paucarpata:", muestra)

    async with OnpeClient(headless=False, pausa=0.4) as o:
        print("\n=== 1. buscar/mesa sobre mesas nuestras ===")
        ok = 0
        for m in muestra:
            try:
                crudo = (await o.get("actas/buscar/mesa", codigoMesa=m)).datos
            except OnpeError as exc:
                print(f"  {m}: ERROR {str(exc)[:90]}")
                continue
            if not isinstance(crudo, dict):
                print(f"  {m}: respuesta no-JSON -> {str(crudo)[:160]}")
                continue
            filas = crudo.get("data") or []
            if not filas:
                print(f"  {m}: sin resultados")
                continue
            elec = sorted(f["idEleccion"] for f in filas)
            ubis = sorted({f["idUbigeo"] for f in filas})
            locales = sorted({f.get("nombreLocalVotacion") for f in filas})
            print(f"  {m}: {len(filas)} actas eleccion={elec} idUbigeoONPE={ubis} "
                  f"local={locales[:1]}")
            if any(str(u).zfill(6) == "040112" for u in ubis):
                ok += 1
        print(f"  -> {ok}/{len(muestra)} mesas nuestrasbajaron con el ubigeo correcto")

        print("\n=== 2. listado por distrito con varios idAmbitoGeografico ===")
        for ambito in (None, 0, 1, 2, 3):
            for ub in ("040112", "040101"):
                params = dict(pagina=1, tamanio=20, idUbigeo=ub)
                if ambito is not None:
                    params["idAmbitoGeografico"] = ambito
                try:
                    d = (await o.get("actas", **params)).datos["data"]
                    mesas = {f["codigoMesa"] for f in d.get("content", [])}
                    elec = Counter(f.get("idEleccion") for f in d.get("content", []))
                    print(f"  ambito={ambito} {ub}: total={d.get('totalRegistros')} "
                          f"paginas={d.get('totalPaginas')} filas={len(d.get('content', []))} "
                          f"mesas={len(mesas)} elec={dict(elec)}")
                except OnpeError as exc:
                    print(f"  ambito={ambito} {ub}: ERROR {str(exc)[:80]}")

        print("\n=== 3. con codigoLocalVotacion ===")
        try:
            loc = (await o.get("ubigeos/locales", idUbigeo="040112")).datos["data"]
            print(f"  locales en 040112: {len(loc)} -> {loc[:3]}")
            if loc:
                cod = loc[0]["codigoLocalVotacion"]
                d = (await o.get("actas", pagina=1, tamanio=20, idUbigeo="040112",
                                 idAmbitoGeografico=1, codigoLocalVotacion=cod)).datos["data"]
                print(f"  local {cod}: total={d.get('totalRegistros')} "
                      f"filas={len(d.get('content', []))}")
                for f in d.get("content", [])[:4]:
                    print(f"    mesa={f['codigoMesa']} elec={f['idEleccion']} "
                          f"copia={f.get('numeroCopia')}")
        except OnpeError as exc:
            print(f"  ERROR {str(exc)[:120]}")

        print(f"\nLlamadas={o.llamadas} reinicios={o.reinicios}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))