#!/usr/bin/env python
"""Debug: ver HTML real post-CAPTCHA para encontrar selectores correctos."""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "backend"))

from playwright.async_api import async_playwright

ACTAS_URL = "https://resultadoelectoral.onpe.gob.pe/main/actas"

async def main():
    async with async_playwright() as p:
        browser = await p.firefox.launch(headless=False)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            viewport={"width": 1366, "height": 768},
        )
        page = await context.new_page()

        try:
            print(f"Abriendo {ACTAS_URL}")
            await page.goto(ACTAS_URL, wait_until="networkidle", timeout=60000)
            
            print("=" * 60)
            print("PAUSA: Resuelve el CAPTCHA en el navegador...")
            print("=" * 60)
            
            # Esperar CAPTCHA
            await page.wait_for_selector("#captcha-container", state="detached", timeout=300000)
            print("CAPTCHA resuelto!")
            
            # Esperar a que la navegación post-CAPTCHA termine y la red esté idle
            print("Esperando carga completa post-CAPTCHA...")
            await page.wait_for_load_state("networkidle", timeout=60000)
            await page.wait_for_timeout(3000)
            
            # GUARDAR HTML REAL PARA DEBUG
            html = await page.content()
            debug_path = Path(__file__).parent / "debug_post_captcha.html"
            debug_path.write_text(html, encoding="utf-8")
            print(f"HTML guardado en: {debug_path} ({len(html)} chars)")
            await page.wait_for_timeout(3000)
            
            # Buscar TODOS los selects, inputs, combobox
            print("\n--- BUSCANDO SELECTORES ---")
            
            # Todos los selects
            selects = await page.locator("select").all()
            print(f"\nSELECTs encontrados: {len(selects)}")
            for i, sel in enumerate(selects):
                name = await sel.get_attribute("name")
                id_ = await sel.get_attribute("id")
                class_ = await sel.get_attribute("class")
                options = await sel.locator("option").all()
                print(f"  [{i}] name='{name}' id='{id_}' class='{class_}' options={len(options)}")
                for opt in options[:5]:
                    val = await opt.get_attribute("value")
                    txt = await opt.inner_text()
                    print(f"      option: value='{val}' text='{txt[:50]}'")
                if len(options) > 5:
                    print(f"      ... y {len(options)-5} más")
            
            # Todos los combobox/role
            combos = await page.locator("[role=combobox]").all()
            print(f"\n[role=combobox] encontrados: {len(combos)}")
            for i, cb in enumerate(combos):
                name = await cb.get_attribute("name")
                id_ = await cb.get_attribute("id")
                aria = await cb.get_attribute("aria-label")
                print(f"  [{i}] name='{name}' id='{id_}' aria-label='{aria}'")
            
            # Buscar texto AREQUIPA
            arequipa_elements = await page.locator("text=AREQUIPA").all()
            print(f"\nElementos con texto 'AREQUIPA': {len(arequipa_elements)}")
            
            # Buscar botones/links de acta
            acta_btns = await page.locator("button, a").all()
            acta_related = []
            for btn in acta_btns:
                txt = (await btn.inner_text()).strip().upper()
                href = await btn.get_attribute("href")
                if any(kw in txt for kw in ['ACTA', 'ESCRUTINIO', 'DESCARGA', 'VER']) or (href and 'acta' in href.lower()):
                    acta_related.append((txt[:50], href))
            print(f"\nBotones/links relacionados con actas: {len(acta_related)}")
            for txt, href in acta_related[:10]:
                print(f"  text='{txt}' href='{href}'")
            
            print("\nNavegador abierto para inspección manual. Presiona Enter para cerrar...")
            input()
            
        finally:
            await browser.close()

if __name__ == "__main__":
    asyncio.run(main())