#!/usr/bin/env python
"""Vuelca la estructura COMPLETA de las respuestas clave de la ONPE.

Guarda cada respuesta tal cual en data/forma_<nombre>.json para poder mapear
campos sin adivinar. No escribe en la base de datos.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
sys.path.insert(0, str(Path(__file__).resolve().parent))

from onpe_client import AMBITO_ACTAS, OnpeClient, OnpeError  # noqa: E402

DATA = Path(__file__).resolve().parent / "data"
DATA.mkdir(exist_ok=True)


async def guardar(o: OnpeClient, nombre: str, ruta: str, **params):
    try:
        res = await o.get(ruta, **params)
    except OnpeError as exc:
        print(f"  [ERROR] {nombre}: {str(exc)[:200]}")
        return None
    (DATA / f"forma_{nombre}.json").write_text(
        json.dumps(res.datos, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  [OK] {nombre} -> forma_{nombre}.json  ({len(str(res.datos))} chars)")
    return res.datos


async def main() -> int:
    async with OnpeClient(headless=False, pausa=0.5) as o:
        # Listado de actas de un distrito (trae la fila de mesa)
        listado = await guardar(
            o, "actas_listado", "actas",
            pagina=1, tamanio=2, idAmbitoGeografico=AMBITO_ACTAS, idUbigeo="040112")

        # Extraccion de ids reales del listado para pedir el detalle
        ids = []
        if isinstance(listado, dict) and listado.get("data"):
            for fila in listado["data"].get("content", []):
                if fila.get("id"):
                    ids.append(fila["id"])
        print("  ids del listado:", ids)

        # Detalle de acta (aqui deben estar los votos por organizacion)
        for i, id_acta in enumerate(ids[:2]):
            await guardar(o, f"acta_detalle_{i}", f"actas/{id_acta}")

        # Busqueda por mesa: devuelve todas las actas (4 elecciones) de la mesa
        await guardar(o, "buscar_mesa_005174", "actas/buscar/mesa", codigoMesa="005174")

        # Un solo registro de esa mesa, para el detalle
        busca = json.loads((DATA / "forma_buscar_mesa_005174.json").read_text(encoding="utf-8")) \
            if (DATA / "forma_buscar_mesa_005174.json").exists() else None
        if busca and busca.get("data"):
            for j, fila in enumerate(busca["data"][:4]):
                await guardar(o, f"buscar_detalle_{j}", f"actas/{fila['id']}")

        # Locales y distritos
        await guardar(o, "ubigeos_locales_040112", "ubigeos/locales", idUbigeo="040112")
        await guardar(o, "ubigeos_distritos", "ubigeos/distritos",
                      idEleccion=4, idAmbitoGeografico=AMBITO_ACTAS, idUbigeoProvincia="0401")

        print(f"\nLlamadas HTTP: {o.llamadas}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))