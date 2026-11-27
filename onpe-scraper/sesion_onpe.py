#!/usr/bin/env python
"""Sesion persistente del portal de resultados ONPE + descubrimiento del contrato API.

El portal (https://resultadoelectoral.onpe.gob.pe) es una SPA Angular detras de
AWS WAF con CAPTCHA. Este script NO intenta eludir el challenge: abre un Chrome
real, espera a que la persona resuelva el CAPTCHA a mano y, una vez dentro,
captura el contrato HTTP REAL (metodo, cuerpo y respuesta de cada XHR). Ese
contrato es lo que permite despues la descarga masiva sin volver a adivinar
rutas, reutilizando las cookies guardadas.

Salidas (onpe-scraper/data/):
    perfil_onpe/            perfil persistente de Chrome (conserva el token WAF)
    onpe_cookies.json       cookies de la sesion validada
    descubrimiento_actas.json  traza de peticiones/respuestas del SPA
    actas_spa.html / .txt   DOM y texto visible para mapear los controles

Uso:
    python onpe-scraper/sesion_onpe.py                    # espera a que resuelvas
    python onpe-scraper/sesion_onpe.py --timeout 900      # espera hasta 15 min
    python onpe-scraper/sesion_onpe.py --recargar         # reutiliza el perfil
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # pragma: no cover - solo Windows
    pass

RAIZ = Path(__file__).resolve().parent
DATA = RAIZ / "data"
PERFIL = DATA / "perfil_onpe"
BASE = "https://resultadoelectoral.onpe.gob.pe"
ACTAS_URL = f"{BASE}/main/actas"

# Extensiones que no aportan al contrato: solo ruido.
SIN_INTERES = (".js", ".css", ".png", ".jpg", ".jpeg", ".svg", ".woff", ".woff2",
               ".ico", ".ttf", ".eot", ".mp4", ".webp")


def _interesa(url: str) -> bool:
    ruta = urlparse(url).path.lower()
    return not any(ruta.endswith(x) for x in SIN_INTERES)


class Traza:
    """Acumula las peticiones XHR observadas durante la navegacion."""

    def __init__(self) -> None:
        self.peticiones: list[dict] = []

    async def on_response(self, resp) -> None:
        if not _interesa(resp.url):
            return
        try:
            cuerpo = await resp.text()
        except Exception:
            cuerpo = ""
        self.peticiones.append({
            "url": resp.url,
            "metodo": resp.request.method,
            "post_data": resp.request.post_data,
            "req_headers": dict(resp.request.headers),
            "status": resp.status,
            "resp": cuerpo[:40000],
            "long_resp": len(cuerpo),
        })
        print(f"  [{resp.status}] {resp.request.method} {resp.url} ({len(cuerpo)} ch)")

    async def on_request(self, req) -> None:
        if _interesa(req.url) and req.method == "POST":
            print(f"  -> POST {req.url} body={str(req.post_data)[:300]}")


async def esperar_app(page, timeout: int) -> bool:
    """Espera a que el WAF deje la pantalla de 'Human Verification'."""
    limite = asyncio.get_event_loop().time() + timeout
    ultimo = ""
    while asyncio.get_event_loop().time() < limite:
        titulo = await page.title()
        if titulo != ultimo:
            print(f"  [{int(timeout - (limite - asyncio.get_event_loop().time()))}s restantes] titulo='{titulo}'")
            ultimo = titulo
        if "human verification" not in titulo.lower() and "verification" not in titulo.lower():
            return True
        await page.wait_for_timeout(1500)
    return False


async def main() -> int:
    ap = argparse.ArgumentParser(description="Sesion ONPE con resolucion humana del CAPTCHA")
    ap.add_argument("--url", default=ACTAS_URL)
    ap.add_argument("--timeout", type=int, default=600, help="segundos de espera al CAPTCHA")
    ap.add_argument("--recargar", action="store_true", help="no navegar: solo reutilizar el perfil")
    ap.add_argument("--cerrar", action="store_true", help="cerrar el navegador al terminar")
    args = ap.parse_args()

    DATA.mkdir(exist_ok=True)
    PERFIL.mkdir(exist_ok=True)

    from playwright.async_api import async_playwright

    traza = Traza()
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            str(PERFIL),
            channel="chrome",                       # Chrome del sistema (playwright install falla aqui)
            headless=False,
            args=["--disable-features=Translate,TranslateUI", "--no-default-browser-check",
                  "--start-maximized"],
            locale="es-PE",
            viewport={"width": 1440, "height": 900},
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        page.on("response", traza.on_response)
        page.on("request", traza.on_request)

        if not args.recargar:
            print(f"-> {args.url}")
            await page.goto(args.url, wait_until="domcontentloaded", timeout=120000)

        print()
        print("=" * 72)
        print(" Si aparece 'Let's confirm you are human', pulsa 'Begin' y resuelve")
        print(" el CAPTCHA en la ventana del navegador. No se puede automatizar.")
        print("=" * 72)
        print()

        ok = await esperar_app(page, args.timeout)
        if not ok:
            print("No se supero el challenge. Reintenta el comando.")
            if not args.cerrar:
                input("Enter para cerrar el navegador...")
            await ctx.close()
            return 1

        print("\nChallenge superado. Dejando cargar la SPA...")
        await page.wait_for_timeout(10000)
        # La SPA pide los catálogos al arrancar: espera a que se estabilice.
        for _ in range(6):
            antes = len(traza.peticiones)
            await page.wait_for_timeout(4000)
            if len(traza.peticiones) == antes:
                break

        (DATA / "actas_spa.html").write_text(await page.content(), encoding="utf-8")
        texto = await page.inner_text("body")
        (DATA / "actas_spa.txt").write_text(texto, encoding="utf-8")

        cookies = await ctx.cookies()
        (DATA / "onpe_cookies.json").write_text(json.dumps(cookies, ensure_ascii=False, indent=2),
                                               encoding="utf-8")
        (DATA / "descubrimiento_actas.json").write_text(json.dumps({
            "generado_en": datetime.now(timezone.utc).isoformat(),
            "url": args.url,
            "titulo": await page.title(),
            "peticiones": traza.peticiones,
        }, ensure_ascii=False, indent=2), encoding="utf-8")

        print("\n--- TEXTO VISIBLE DE LA APP ---")
        print(texto[:3000])
        print(f"\n--- {len(traza.peticiones)} peticiones capturadas ---")
        for pet in traza.peticiones:
            print(f"  {pet['metodo']} {pet['url']}  [{pet['status']}] {pet['long_resp']} ch")

        if not args.cerrar:
            print("\nEl navegador queda abierto (Ctrl+C para salir; las cookies ya estan guardadas).")
            try:
                while True:
                    await asyncio.sleep(5)
            except (KeyboardInterrupt, asyncio.CancelledError):
                pass
        await ctx.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))