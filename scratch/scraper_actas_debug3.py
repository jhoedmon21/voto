#!/usr/bin/env python
"""Debug: ver opciones reales de mat-select."""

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
            await page.goto(ACTAS_URL, wait_until="domcontentloaded", timeout=60000)
            
            print("=" * 60)
            print("PAUSA: Resuelve el CAPTCHA...")
            print("=" * 60)
            
            for _ in range(300):
                await asyncio.sleep(1)
                title = await page.title()
                if "Human Verification" not in title:
                    print(f"CAPTCHA OK: {title}")
                    break
            
            await asyncio.sleep(3)
            
            # Click en department mat-select
            print("\n--- Click en department mat-select ---")
            await page.click('mat-select[formcontrolname="department"]', timeout=10000)
            await asyncio.sleep(2)
            
            # Buscar TODOS los mat-option en la página (incluyendo overlays)
            print("Buscando mat-option...")
            all_options = await page.locator("mat-option").all()
            print(f"mat-option totales: {len(all_options)}")
            
            for i, opt in enumerate(all_options):
                val = await opt.get_attribute("value")
                txt = await opt.inner_text()
                id_ = await opt.get_attribute("id")
                class_ = await opt.get_attribute("class")
                print(f"  [{i}] value='{val}' text='{txt[:80]}' id='{id_}' class='{class_}'")
            
            # También buscar en .mat-select-panel
            panels = await page.locator(".mat-select-panel").all()
            print(f"\n.mat-select-panel encontrados: {len(panels)}")
            for p_idx, panel in enumerate(panels):
                opts = await panel.locator("mat-option").all()
                print(f"  Panel {p_idx}: {len(opts)} opciones")
                for i, opt in enumerate(opts[:10]):
                    val = await opt.get_attribute("value")
                    txt = await opt.inner_text()
                    print(f"    [{i}] value='{val}' text='{txt[:80]}'")
            
            # Cerrar con Escape
            await page.keyboard.press("Escape")
            await asyncio.sleep(1)
            
            # Ahora click en province
            print("\n--- Click en province mat-select ---")
            await page.click('mat-select[formcontrolname="province"]', timeout=10000)
            await asyncio.sleep(2)
            
            all_options2 = await page.locator("mat-option").all()
            print(f"mat-option totales (province): {len(all_options2)}")
            for i, opt in enumerate(all_options2):
                val = await opt.get_attribute("value")
                txt = await opt.inner_text()
                print(f"  [{i}] value='{val}' text='{txt[:80]}'")
            
            panels2 = await page.locator(".mat-select-panel").all()
            print(f"\n.mat-select-panel (province): {len(panels2)}")
            for p_idx, panel in enumerate(panels2):
                opts = await panel.locator("mat-option").all()
                print(f"  Panel {p_idx}: {len(opts)} opciones")
                for i, opt in enumerate(opts[:10]):
                    val = await opt.get_attribute("value")
                    txt = await opt.inner_text()
                    print(f"    [{i}] value='{val}' text='{txt[:80]}'")
            
            await page.keyboard.press("Escape")
            await asyncio.sleep(1)
            
            print("\nPresiona Enter para cerrar...")
            input()
            
        finally:
            await browser.close()

if __name__ == "__main__":
    asyncio.run(main())