#!/usr/bin/env python
"""Descubrimiento del contrato HTTP de https://resultadoelectoral.onpe.gob.pe/main/actas.

El portal es una SPA Angular detrás de AWS WAF: no se puede pedir por `requests`
(202 sin cuerpo). Con un navegador real se resuelve el challenge y se capturan
las peticiones/respuestas XHR reales, que es la unica forma de saber el
contrato exacto (no adivinarlo).

Salida: onpe-scraper/data/descubrimiento_actas.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

# La consola de Windows (cp1252) no puede imprimir el texto del portal: utf-8.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # pragma: no cover - solo relevante en Windows
    pass

RAIZ = Path(__file__).resolve().parent
DATA = RAIZ / "data"
ACTAS_URL = "https://resultadoelectoral.onpe.gob.pe/main/actas"


async def capturar(page, registradas: list, verbose: bool = True) -> None:
    async def on_response(resp):
        url = resp.url
        if urlparse(url).path.endswith((".js", ".css", ".png", ".jpg", ".svg", ".woff", ".woff2", ".ico")):
            return
        try:
            cuerpo = await resp.text()
        except Exception:
            cuerpo = ""
        registradas.append({
            "url": url,
            "metodo": resp.request.method,
            "post_data": resp.request.post_data,
            "req_headers": dict(resp.request.headers),
            "status": resp.status,
            "resp": cuerpo[:20000],
        })
        if verbose:
            print(f"  [{resp.status}] {resp.request.method} {url}  ({len(cuerpo)} chars)")

    page.on("response", on_response)


async def _lanzar(p, *, headful: bool):
    """Lanzar Chromium.

    El `playwright install` falla en esta maquina (descarga del build bloqueada),
    asi que se usa el Chrome instalado en el sistema (`channel="chrome"`) y solo
    se cae al Chromium empaquetado si no existe.
    """
    from playwright.async_api import Error as PWError
    try:
        return await p.chromium.launch(channel="chrome", headless=not headful)
    except PWError as exc:
        print(f"Chrome del sistema no disponible ({exc}); uso el Chromium empaquetado.")
        return await p.chromium.launch(headless=not headful)


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=ACTAS_URL)
    ap.add_argument("--headful", action="store_true")
    ap.add_argument("--espera", type=int, default=8000)
    ap.add_argument("--intentos", type=int, default=40)
    ap.add_argument("--perfil", default="onpe_waf",
                    help="perfil persistente: reutiliza el token WAF entre ejecuciones")
    args = ap.parse_args()

    from playwright.async_api import async_playwright

    registradas: list = []
    async with async_playwright() as p:
        DATA.mkdir(exist_ok=True)
        ctx = await p.chromium.launch_persistent_context(
            str(DATA / args.perfil), channel="chrome", headless=not args.headful,
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            viewport={"width": 1440, "height": 900},
            locale="es-PE",
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await capturar(page, registradas)

        print(f"Abriendo {args.url} (resolviendo challenge WAF)...")
        await page.goto(args.url, wait_until="domcontentloaded", timeout=120000)
        # El WAF recarga la pagina: esperamos a que aparezca la app real
        for i in range(args.intentos):
            await page.wait_for_timeout(2000)
            titulo = await page.title()
            if "ONPE" in titulo.upper():
                print(f"Challenge resuelto en {i * 2}s (titulo: {titulo})")
                break
            print(f"  ... {i * 2}s titulo='{titulo}'")
        print("Titulo final:", await page.title())
        await page.wait_for_timeout(args.espera)

        (DATA / "actas_spa.html").write_text(await page.content(), encoding="utf-8")
        await page.screenshot(path=str(DATA / "actas_spa.png"), full_page=True)

        # Dump del texto visible: sirve para mapear los controles reales
        texto = await page.inner_text("body")
        (DATA / "actas_spa.txt").write_text(texto, encoding="utf-8")
        print("--- TEXTO VISIBLE (primeros 2500) ---")
        print(texto[:2500])

        await ctx.close()

    DATA.mkdir(exist_ok=True)
    (DATA / "descubrimiento_actas.json").write_text(
        json.dumps({
            "generado_en": datetime.now(timezone.utc).isoformat(),
            "url": args.url,
            "peticiones": registradas,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n{len(registradas)} peticiones -> {DATA / 'descubrimiento_actas.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))