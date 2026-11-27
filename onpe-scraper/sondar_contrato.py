#!/usr/bin/env python
"""Sondeo tolerante a fallos del backend de la ONPE.

Prueba las combinaciones plausibles de parametros y vuelca la forma real de las
respuestas que funcionan. Sirve para fijar los nombres de campo antes de
escribir el cargador; no toca la base de datos.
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

from onpe_client import OnpeClient, OnpeError  # noqa: E402


def mostrar(titulo, obj, limite=2500):
    print(f"\n### {titulo}")
    print(json.dumps(obj, ensure_ascii=False, indent=2)[:limite])


async def intentar(titulo, coro, limite=2500):
    try:
        res = await coro
        mostrar(titulo, res, limite)
        return res
    except OnpeError as exc:
        print(f"\n### {titulo}\n  ERROR {exc}")
        return None
    except Exception as exc:  # noqa: BLE001
        print(f"\n### {titulo}\n  EXCEPCION {type(exc).__name__}: {exc}")
        return None


async def main() -> int:
    async with OnpeClient(headless=False, pausa=0.4) as o:
        await o.proceso_activo()

        # 1. eleccion de actas: el SPA manda el proceso, pero pide 400 -> probar variantes
        for etiqueta, ruta, params in (
            ("actas/elecciones?procesoId=4", "actas/elecciones", dict(procesoId=4)),
            ("actas/elecciones (sin params)", "actas/elecciones", {}),
            ("actas/elecciones?procesoId=1", "actas/elecciones", dict(procesoId=1)),
            ("actas/elecciones?procesoId=erm2026", "actas/elecciones",
             dict(procesoId="erm2026")),
        ):
            await intentar(etiqueta, o.get(ruta, **params))

        # 2. ubigeos: discovering el valor de idAmbitoGeografico
        for ambito in (0, 1, 2, 3):
            await intentar(
                f"ubigeos/departamentos?idEleccion=3&idAmbitoGeografico={ambito}",
                o.get("ubigeos/departamentos", idEleccion=3, idAmbitoGeografico=ambito))

        await intentar("ubigeos/provincias?idEleccion=3&idAmbitoGeografico=1&idUbigeoDepartamento=04",
                       o.get("ubigeos/provincias", idEleccion=3, idAmbitoGeografico=1,
                             idUbigeoDepartamento="04"))
        await intentar("ubigeos/distritos?idEleccion=3&idAmbitoGeografico=1&idUbigeoProvincia=0401",
                       o.get("ubigeos/distritos", idEleccion=3, idAmbitoGeografico=1,
                             idUbigeoProvincia="0401"))
        await intentar("ubigeos/locales?idUbigeo=040112",
                       o.get("ubigeos/locales", idUbigeo="040112"))

        # 3. listado de actas por distrito
        for ambito in (1, 2, 3):
            for pag in (0, 1):
                await intentar(
                    f"actas?pagina={pag}&tamanio=5&idAmbitoGeografico={ambito}&idUbigeo=040112",
                    o.get("actas", pagina=pag, tamanio=5, ambito=ambito, id_ubigeo="040112"))

        # 4. busqueda directa por mesa (la pantalla "Buscar acta por mesa")
        for mesa in ("023001", "005174", "006528"):
            await intentar(f"actas/buscar/mesa?codigoMesa={mesa}",
                           o.get("actas/buscar/mesa", codigoMesa=mesa))

        print(f"\nLlamadas HTTP: {o.llamadas}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))