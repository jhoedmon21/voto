#!/usr/bin/env python
"""Prueba si el portal admite varias mesas por llamada (romper el suelo de 1/mesa).

El WAF reparte un numero FIJO de llamadas por CAPTCHA humano (medido: 50-125,
independiente del ritmo). Asi que la UNICA palanca real para bajar CAPTCHAs es
bajar el numero de llamadas, y para el detalle por mesa el suelo parece 1.

Este script SOMEREA las tres hipotesis que podrian romperlo, con pocas llamadas:

  A) `actas/buscar/mesa?codigoMesa=A,B`      -> lista separada por comas
  B) `actas/buscar/mesa?codigoMesa=A B`      -> lista separada por espacios
  C) `actas?pagina&tamanio=N&codigoLocalVotacion=L` -> cuantos registros trae
     una llamada y si `detalle` llega alguna vez poblado
  D) `actas/{idA},{idB}`                     -> detalle de varias actas

No es codigo de produccion: es una sonda. Se lee el resultado, se decide, y lo
que sirva se implementa en `buscar_mesas_locales.py`.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # pragma: no cover
    pass
sys.path.insert(0, str(Path(__file__).resolve().parent))

from onpe_client import API, OnpeClient, OnpeError, PERFIL  # noqa: E402

JSONL = Path(__file__).resolve().parent / "data" / "mesas_onpe.jsonl"


def muestras(n: int = 3) -> tuple[list[str], list[int], str]:
    """(mesas, id_acta, codigoLocalVotacion) reales del padrón descargado."""
    mesas: list[str] = []
    ids: list[int] = []
    local = ""
    for linea in JSONL.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(linea)
        except json.JSONDecodeError:
            continue
        if not r.get("encontrada"):
            continue
        actas = r.get("actas") or []
        if not actas:
            continue
        mesas.append(r["mesa"])
        ids.append(actas[0]["id_acta"])
        if not local:
            # El listado trae el codigo de local; si no, se deduce del id_acta.
            local = str(actas[0].get("codigo_local") or "")
        if len(mesas) >= n:
            break
    return mesas, ids, local


async def main() -> int:
    mesas, ids, local = muestras()
    print(f"mesas de prueba : {mesas}")
    print(f"id_acta         : {ids}")

    cliente = OnpeClient(headless=False, pausa=1.0, perfil_persistente=PERFIL,
                         reintentos=2)
    await cliente.__aenter__()
    try:
        print("\n--- A/B: codigoMesa con lista ---")
        for etiqueta, valor in (
            ("comas", ",".join(mesas)),
            ("espacios", " ".join(mesas)),
        ):
            try:
                datos = await cliente.buscar_mesa(valor)
                filas = datos if isinstance(datos, list) else [datos]
                codigos = {str(f.get("codigoMesa")) for f in filas if isinstance(f, dict)}
                print(f"  [{etiqueta:8}] {valor!r} -> {len(filas)} filas; "
                      f"codigos distintos: {sorted(codigos)}")
                print(f"             {'FUNCIONA' if len(codigos) > 1 else 'NO: ignora la lista'}")
            except OnpeError as exc:
                print(f"  [{etiqueta:8}] error: {str(exc)[:100]}")
            except Exception as exc:  # noqa: BLE001
                print(f"  [{etiqueta:8}] excepcion: {str(exc)[:100]}")

        print("\n--- C: listado por local con tamanio grande ---")
        for tam in (50, 500):
            try:
                r = await cliente.actas_de_distrito("40112", pagina=1, tamanio=tam)
                content = (r or {}).get("content") or []
                con_detalle = [f for f in content if f.get("detalle")]
                print(f"  tamanio={tam:<4} -> {len(content)} filas · "
                      f"totalRegistros={(r or {}).get('totalRegistros')} · "
                      f"con detalle={len(con_detalle)}")
            except OnpeError as exc:
                print(f"  tamanio={tam:<4} error: {str(exc)[:100]}")

        print("\n--- D: detalle de varias actas ---")
        for etiqueta, ruta in (
            ("comas", f"actas/{ids[0]},{ids[1]}"),
            ("guion", f"actas/{ids[0]}-{ids[1]}"),
        ):
            try:
                datos = await cliente.get_datos(ruta)
                es_lista = isinstance(datos, list)
                print(f"  [{etiqueta}] {ruta} -> {type(datos).__name__}"
                      f"{' con ' + str(len(datos)) + ' elementos' if es_lista else ''}")
                print(f"          {'FUNCIONA' if es_lista and len(datos) > 1 else 'NO: una sola acta'}")
            except OnpeError as exc:
                print(f"  [{etiqueta}] error: {str(exc)[:110]}")
            except Exception as exc:  # noqa: BLE001
                print(f"  [{etiqueta}] excepcion: {str(exc)[:110]}")

        print(f"\nllamadas gastadas: {cliente.llamadas} · reinicios: {cliente.reinicios}")
    finally:
        await cliente.__aexit__(None, None, None)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))