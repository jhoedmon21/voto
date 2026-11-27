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
            await page.goto(ACTAS_URL, wait_until="domcontentloaded", timeout=60000)
            
            print("=" * 60)
            print("PAUSA: Resuelve el CAPTCHA en el navegador...")
            print("=" * 60)
            
            # Esperar a que la app Angular REAL cargue (no solo que desaparezca el CAPTCHA)
            # Buscar indicadores de que la app ONPE está renderizada
            print("Esperando carga de la app ONPE real...")
            app_loaded = False
            for attempt in range(180):  # 3 minutos max
                await asyncio.sleep(1)
                try:
                    # Verificar si ya no estamos en la página de CAPTCHA
                    title = await page.title()
                    if "Human Verification" not in title and "ONPE" in title:
                        print(f"Título cambió a: {title}")
                        app_loaded = True
                        break
                    
                    # Verificar si app-root tiene contenido renderizado
                    app_root = await page.query_selector("app-root")
                    if app_root:
                        inner_html = await app_root.inner_html()
                        if inner_html and len(inner_html.strip()) > 100:
                            print("app-root tiene contenido renderizado!")
                            app_loaded = True
                            break
                    
                    # Verificar si hay selects de departamento/provincia
                    selects = await page.locator("select").all()
                    for sel in selects:
                        options = await sel.locator("option").all()
                        if len(options) > 5:  # select real tiene muchas opciones
                            texts = []
                            for opt in options[:10]:
                                txt = (await opt.inner_text()).strip()
                                if txt:
                                    texts.append(txt)
                            if any('AREQUIPA' in t.upper() or 'DEPARTAMENTO' in t.upper() for t in texts):
                                print("Select de departamento detectado!")
                                app_loaded = True
                                break
                    
                    if app_loaded:
                        break
                        
                except Exception as e:
                    pass
                
                if attempt % 10 == 0:
                    print(f"  Esperando app ONPE... ({attempt}s)")
            
            if not app_loaded:
                print("Timeout: La app ONPE no cargó. Posible problema con CAPTCHA/cookies.")
                # Intentar reload manual
                print("Intentando reload manual...")
                await page.reload(wait_until="networkidle", timeout=60000)
                await asyncio.sleep(5)
            
            # GUARDAR HTML REAL PARA DEBUG
            html = await page.content()
            debug_path = Path(__file__).parent / "debug_post_captcha.html"
            debug_path.write_text(html, encoding="utf-8")
            print(f"HTML guardado en: {debug_path} ({len(html)} chars)")
            
            # Buscar TODOS los selects, combobox, etc.
            print("\n--- BUSCANDO SELECTORES EN PÁGINA RENDERIZADA ---")
            
            # Todos los selects
            selects = await page.locator("select").all()
            print(f"\nSELECTs encontrados: {len(selects)}")
            for i, sel in enumerate(selects):
                name = await sel.get_attribute("name")
                id_ = await sel.get_attribute("id")
                class_ = await sel.get_attribute("class")
                options = await sel.locator("option").all()
                print(f"  [{i}] name='{name}' id='{id_}' class='{class_}' options={len(options)}")
                for opt in options[:8]:
                    val = await opt.get_attribute("value")
                    txt = await opt.inner_text()
                    print(f"      option: value='{val}' text='{txt[:60]}'")
                if len(options) > 8:
                    print(f"      ... y {len(options)-8} más")
            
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
            for txt, href in acta_related[:15]:
                print(f"  text='{txt}' href='{href}'")
            
            # Buscar mat-select (Angular Material)
            mat_selects = await page.locator("mat-select").all()
            print(f"\nmat-select (Angular Material) encontrados: {len(mat_selects)}")
            for i, ms in enumerate(mat_selects):
                print(f"  [{i}] {await ms.get_attribute('formcontrolname') or await ms.get_attribute('id') or 'sin id'}")
            
            print("\nNavegador abierto para inspección manual. Presiona Enter para cerrar...")
            input()
            
        finally:
            await browser.close()

if __name__ == "__main__":
    asyncio.run(main())