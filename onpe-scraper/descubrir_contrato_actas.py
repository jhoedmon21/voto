#!/usr/bin/env python
"""Descubrimiento del contrato de ACTAS: reutiliza la sesion validada del perfil.

Con la cookie sola la ONPE devuelve 403 (el WAF ademas de la cookie mide el
huella TLS), asi que todo se pide desde dentro del navegador. Este script:

1. Reabre el perfil persistente (ya con el token WAF) y va a /main/actas.
2. Vuelca los controles de filtrado reales (selects y sus opciones).
3. Se baja el bundle de la SPA y lista TODAS las rutas de
   ``presentacion-backend`` que declara: es el contrato, no una guess.
4. Conduce el filtro (region/provincia/distrito -> FILTRAR) capturando el XHR.

Salida: onpe-scraper/data/contrato_actas.json
"""
from __future__ import annotations

import asyncio
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # pragma: no cover
    pass

RAIZ = Path(__file__).resolve().parent
DATA = RAIZ / "data"
PERFIL = DATA / "perfil_onpe"
BASE = "https://resultadoelectoral.onpe.gob.pe"
ACTAS_URL = f"{BASE}/main/actas"


async def main() -> int:
    from playwright.async_api import async_playwright

    DATA.mkdir(exist_ok=True)
    capturado: list[dict] = []
    contratos: list[str] = []

    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            str(PERFIL), channel="chrome", headless=False,
            args=["--disable-features=Translate,TranslateUI"],
            locale="es-PE", viewport={"width": 1440, "height": 900})
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()

        async def on_response(resp):
            if "presentacion-backend" in resp.url:
                try:
                    cuerpo = await resp.text()
                except Exception:
                    cuerpo = ""
                capturado.append({"url": resp.url, "metodo": resp.request.method,
                                  "status": resp.status, "resp": cuerpo[:60000]})
                print(f"  [{resp.status}] {resp.request.method} {resp.url} ({len(cuerpo)} ch)")
        page.on("response", on_response)

        print("->", ACTAS_URL)
        await page.goto(ACTAS_URL, wait_until="domcontentloaded", timeout=120000)
        for _ in range(30):
            await page.wait_for_timeout(2000)
            if "verification" not in (await page.title()).lower():
                break
        print("titulo:", await page.title())
        await page.wait_for_timeout(8000)

        # --- 1. controles de filtrado ------------------------------------
        print("\n--- CONTROLES DE FILTRADO ---")
        controles = await page.evaluate("""() => {
            const out = [];
            document.querySelectorAll('select, mat-select, [role=combobox]').forEach(el => {
                out.push({tag: el.tagName, id: el.id || null,
                          name: el.getAttribute('name'), texto: (el.innerText||'').slice(0,80),
                          aria: el.getAttribute('aria-label')});
            });
            return out;
        }""")
        for c in controles:
            print("  ", c)

        # --- 2. bundle de la SPA: rutas reales del backend ---------------
        print("\n--- RUTAS EN EL BUNDLE ---")
        js_urls = await page.evaluate(
            "() => Array.from(document.querySelectorAll('script[src]')).map(s => s.src)")
        for u in js_urls:
            try:
                r = await page.request.get(u)
                txt = await r.text()
            except Exception:
                continue
            (DATA / "spa_bundle.js").write_text(txt, encoding="utf-8")
            for m in re.finditer(r"[\"'\`]([^\"'\`]*(?:presentacion-backend|/api/|backend/)[^\"'\`]*)[\"'\`]", txt):
                ruta = m.group(1)
                if len(ruta) < 200 and ruta not in contratos:
                    contratos.append(ruta)
            print(f"   bundle {u.split('/')[-1]}: {len(txt)} ch, {len(re.findall(r'presentacion-backend', txt))} menciones")

        # Vecindad de cada mención: ahí están los parámetros de la llamada.
        bundle = (DATA / "spa_bundle.js").read_text(encoding="utf-8", errors="replace")
        contexto: list[str] = []
        for m in re.finditer(r"presentacion-backend", bundle):
            frag = bundle[max(0, m.start() - 260): m.start() + 260]
            if frag not in contexto:
                contexto.append(frag)

        # --- 3. conducir el filtro y capturar el XHR ---------------------
        print("\n--- INTERACCION: region -> provincia -> distrito -> FILTRAR ---")
        (DATA / "actas_filtro.html").write_text(await page.content(), encoding="utf-8")
        (DATA / "actas_filtro.txt").write_text(await page.inner_text("body"), encoding="utf-8")
        await page.screenshot(path=str(DATA / "actas_filtro.png"), full_page=True)

        interacted = False
        for etiqueta in ("REGIÓN", "REGI", "Arequipa"):
            try:
                await page.click(f"text={etiqueta}", timeout=5000)
                await page.wait_for_timeout(2500)
                interacted = True
                print(f"   pulsado '{etiqueta}'")
                break
            except Exception:
                continue

        texto = await page.inner_text("body")
        (DATA / "actas_filtro_2.txt").write_text(texto, encoding="utf-8")
        print("--- TEXTO TRAS INTERACCION ---")
        print(texto[:2000])

        await ctx.close()

    (DATA / "contrato_actas.json").write_text(json.dumps({
        "generado_en": datetime.now(timezone.utc).isoformat(),
        "rutas_detectadas": contratos,
        "contexto_bundle": contexto,
        "peticiones": capturado,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n{len(contratos)} rutas, {len(capturado)} peticiones -> contrato_actas.json")
    for r in contratos:
        print("   ", r)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))