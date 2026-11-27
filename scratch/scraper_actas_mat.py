#!/usr/bin/env python
"""
Scraper de ACTAS ONPE con Human-in-the-Loop para CAPTCHA.
USA Angular Material mat-select (formcontrolname: department, province, district)
"""

import asyncio
import logging
import sys
from pathlib import Path
from urllib.parse import urljoin

sys.path.insert(0, str(Path(__file__).resolve().parent / "backend"))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    datefmt="%H:%M:%S"
)
LOG = logging.getLogger("scraper_actas")

ACTAS_URL = "https://resultadoelectoral.onpe.gob.pe/main/actas"
DEST_DIR = Path(__file__).resolve().parent / "backend" / "whatsapp_actas_input"
DEST_DIR.mkdir(parents=True, exist_ok=True)


async def wait_for_onpe_app(page):
    """Espera a que la app Angular ONPE cargue completamente post-CAPTCHA."""
    LOG.info("Esperando carga de la app ONPE real...")
    
    for attempt in range(180):  # 3 minutos max
        await asyncio.sleep(1)
        try:
            title = await page.title()
            if "Human Verification" not in title and "ONPE" in title:
                LOG.info(f"Título de app detectado: {title}")
                
            # Verificar mat-selects presentes
            dept_select = await page.query_selector('mat-select[formcontrolname="department"]')
            prov_select = await page.query_selector('mat-select[formcontrolname="province"]')
            dist_select = await page.query_selector('mat-select[formcontrolname="district"]')
            
            if dept_select and prov_select and dist_select:
                LOG.info("Tres mat-selects detectados (department, province, district)")
                return True
                
        except Exception:
            pass
        
        if attempt % 15 == 0:
            LOG.info(f"  Esperando app ONPE... ({attempt}s)")
    
    LOG.error("Timeout: La app ONPE no cargó completamente")
    return False


async def select_mat_option_by_text(page, formcontrolname, target_text):
    """Selecciona una opción en un mat-select por formcontrolname y texto visible."""
    LOG.info(f"Seleccionando {formcontrolname} = {target_text}")
    
    try:
        selector = f'mat-select[formcontrolname="{formcontrolname}"]'
        await page.wait_for_selector(selector, state="visible", timeout=10000)
        await asyncio.sleep(1)
        
        await page.click(selector, timeout=10000, force=True)
        await asyncio.sleep(2)
        
        await page.wait_for_selector('mat-option', state="visible", timeout=10000)
        
        option_selector = f'mat-option:has-text("{target_text}")'
        await page.wait_for_selector(option_selector, timeout=10000)
        await page.click(option_selector, timeout=5000)
        
        LOG.info(f"  {formcontrolname} seleccionado: {target_text}")
        await asyncio.sleep(2.5)
        return True
        
    except Exception as e:
        LOG.error(f"  Error seleccionando {formcontrolname}={target_text}: {e}")
        return False


async def select_mat_option_by_index(page, formcontrolname, index):
    """Selecciona una opción en un mat-select por índice (0-based, saltando placeholder)."""
    LOG.info(f"Seleccionando {formcontrolname} índice {index}")
    
    try:
        selector = f'mat-select[formcontrolname="{formcontrolname}"]'
        # Esperar a que el elemento esté visible y estable
        await page.wait_for_selector(selector, state="visible", timeout=10000)
        await asyncio.sleep(1)
        
        await page.click(selector, timeout=10000, force=True)
        await asyncio.sleep(2)  # esperar animación panel
        
        # Obtener todas las opciones visibles
        await page.wait_for_selector('mat-option', state="visible", timeout=10000)
        options = await page.locator('mat-option').all()
        LOG.debug(f"  Opciones encontradas: {len(options)}")
        # Saltar placeholder (índice 0 suele ser "REGIÓN"/"PROVINCIA"/"DISTRITO")
        real_index = index + 1
        if real_index < len(options):
            await options[real_index].click(timeout=5000)
            LOG.info(f"  {formcontrolname} índice {index} seleccionado")
            await asyncio.sleep(2.5)  # esperar carga de siguiente nivel
            return True
        else:
            LOG.error(f"  Índice {index} fuera de rango ({len(options)} opciones)")
            return False
            
    except Exception as e:
        LOG.error(f"  Error seleccionando {formcontrolname} índice {index}: {e}")
        return False


async def get_mat_options_by_text(page, formcontrolname):
    """Obtiene textos de todas las opciones de un mat-select."""
    try:
        selector = f'mat-select[formcontrolname="{formcontrolname}"]'
        await page.wait_for_selector(selector, state="visible", timeout=10000)
        await asyncio.sleep(1)
        
        await page.click(selector, timeout=10000, force=True)
        await asyncio.sleep(1.5)
        
        await page.wait_for_selector('mat-option', state="visible", timeout=10000)
        
        options = []
        option_elements = await page.locator('mat-option').all()
        for opt in option_elements:
            txt = (await opt.inner_text()).strip()
            val = await opt.get_attribute("value")
            if txt and txt not in ['REGIÓN', 'PROVINCIA', 'DISTRITO']:
                options.append((val, txt))
        
        await page.keyboard.press("Escape")
        await asyncio.sleep(0.5)
        
        return options
    except Exception as e:
        LOG.warning(f"Error leyendo opciones de {formcontrolname}: {e}")
        return []


async def download_actas_visible(page, prov_code, dist_code, max_actas=None):
    """Descarga actas visibles en la página actual."""
    downloaded = 0
    
    # Buscar botones/links de acta - patrones comunes en Angular Material
    acta_selectors = [
        'button:has-text("Ver Acta")',
        'button:has-text("Descargar")', 
        'a:has-text("Ver Acta")',
        'a:has-text("Descargar")',
        'button.mat-button:has-text("Acta")',
        'a[href*="acta"]',
        'a[href*="escrutinio"]',
        '[class*="btn_descargar"]',
    ]
    
    acta_elements = []
    for sel in acta_selectors:
        try:
            elements = await page.locator(sel).all()
            if elements:
                acta_elements = elements
                LOG.info(f"  Encontradas {len(elements)} actas con: {sel}")
                break
        except Exception:
            continue
    
    if not acta_elements:
        # Buscar cualquier botón/link que mencione acta
        all_buttons = await page.locator("button, a").all()
        for btn in all_buttons:
            txt = (await btn.inner_text()).strip().upper()
            href = await btn.get_attribute("href")
            if any(kw in txt for kw in ['ACTA', 'ESCRUTINIO', 'DESCARGA', 'VER']) or (href and 'acta' in href.lower()):
                acta_elements.append(btn)
        
        if acta_elements:
            LOG.info(f"  Encontradas {len(acta_elements)} actas por búsqueda de texto")
    
    if not acta_elements:
        LOG.info("  No hay actas visibles")
        return 0
    
    for i, elem in enumerate(acta_elements):
        if max_actas and downloaded >= max_actas:
            break
            
        try:
            href = await elem.get_attribute("href")
            if href:
                abs_url = urljoin(page.url, href)
                LOG.info(f"  Descargando acta {i+1}: {abs_url[:80]}...")
                
                response = await page.request.get(abs_url)
                if response.ok:
                    content_type = response.headers.get("content-type", "")
                    ext = ".pdf" if "pdf" in content_type else ".jpg"
                    filename = f"acta_{prov_code}_{dist_code}_mesa{i:04d}{ext}"
                    filepath = DEST_DIR / filename
                    body = await response.body()
                    filepath.write_bytes(body)
                    LOG.info(f"    Guardado: {filename} ({len(body)} bytes)")
                    downloaded += 1
                else:
                    LOG.warning(f"    HTTP {response.status}")
            else:
                # Click y esperar descarga
                try:
                    async with page.expect_download(timeout=30000) as download_info:
                        await elem.click()
                    download = await download_info.value
                    filename = f"acta_{prov_code}_{dist_code}_mesa{i:04d}_{download.suggested_filename}"
                    filepath = DEST_DIR / filename
                    await download.save_as(filepath)
                    LOG.info(f"    Descargado via click: {filename}")
                    downloaded += 1
                except Exception as e:
                    LOG.warning(f"    Click download failed: {e}")
            
            await asyncio.sleep(0.5)
            
        except Exception as e:
            LOG.warning(f"  Error en acta {i}: {e}")
            continue
    
    return downloaded


async def scrape_arequipa(page, max_actas=None, solo_provincia=None):
    """Recorre Arequipa: department=AREQUIPA -> provincias -> distritos -> actas."""
    total = 0
    
    # 1. Seleccionar DEPARTAMENTO = AREQUIPA (índice 4, saltando placeholder "REGIÓN")
    LOG.info("Seleccionando DEPARTAMENTO = AREQUIPA (índice 4)")
    if not await select_mat_option_by_index(page, "department", 4):
        return 0
    
    await asyncio.sleep(2)
    
    # 2. Obtener PROVINCIAS
    prov_options = await get_mat_options_by_text(page, "province")
    LOG.info(f"Provincias disponibles: {len(prov_options)}")
    for val, txt in prov_options:
        LOG.info(f"  {val}: {txt}")
    
    # Filtrar si solo_provincia
    if solo_provincia:
        prov_options = [(v, t) for v, t in prov_options if solo_provincia.upper() in t.upper() or v == solo_provincia]
    
    for prov_val, prov_txt in prov_options:
        if max_actas and total >= max_actas:
            break
            
        LOG.info(f"\n{'='*50}")
        LOG.info(f"PROVINCIA: {prov_txt}")
        LOG.info(f"{'='*50}")
        
        if not await select_mat_option_by_text(page, "province", prov_txt):
            continue
        
        await asyncio.sleep(2)
        
        # 3. Obtener DISTRITOS
        dist_options = await get_mat_options_by_text(page, "district")
        LOG.info(f"  Distritos: {len(dist_options)}")
        
        for dist_val, dist_txt in dist_options:
            if max_actas and total >= max_actas:
                break
                
            LOG.info(f"  -> Distrito: {dist_txt}")
            
            if not await select_mat_option_by_text(page, "district", dist_txt):
                continue
            
            await asyncio.sleep(2)
            
            # 4. Descargar actas de este distrito
            n = await download_actas_visible(page, prov_txt[:4], dist_txt[:6], 
                                              max_actas - total if max_actas else None)
            total += n
            LOG.info(f"    Actas descargadas: {n} (total: {total})")
            
            await asyncio.sleep(1)
    
    return total


async def main():
    import argparse
    parser = argparse.ArgumentParser(description="Descargar actas ONPE Arequipa (mat-select)")
    parser.add_argument("--max-actas", type=int, default=None)
    parser.add_argument("--solo-provincia", default=None)
    args = parser.parse_args()

    from playwright.async_api import async_playwright

    LOG.info("Iniciando navegador (headful)...")
    
    async with async_playwright() as p:
        browser = await p.firefox.launch(headless=False)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            viewport={"width": 1366, "height": 768},
            accept_downloads=True,
        )
        page = await context.new_page()

        try:
            LOG.info(f"Abriendo {ACTAS_URL}")
            await page.goto(ACTAS_URL, wait_until="domcontentloaded", timeout=60000)
            
            # PAUSA: CAPTCHA humano
            LOG.info("=" * 60)
            LOG.info("PAUSA: Resuelve el CAPTCHA en el navegador abierto")
            LOG.info("=" * 60)
            
            # Esperar a que desaparezca el título de CAPTCHA
            for _ in range(300):
                await asyncio.sleep(1)
                try:
                    title = await page.title()
                    if "Human Verification" not in title:
                        LOG.info(f"CAPTCHA superado - Título: {title}")
                        break
                except Exception:
                    # Si falla el title, la página pudo haber navegado
                    LOG.info("Página cambió durante CAPTCHA")
                    break
            else:
                LOG.error("Timeout en CAPTCHA")
                return 1
            
            # NAVEGACIÓN FRESCA POST-CAPTCHA (cookies persisten en context)
            LOG.info("Navegando fresco a actas con cookies de CAPTCHA...")
            await page.goto(ACTAS_URL, wait_until="networkidle", timeout=60000)
            await asyncio.sleep(3)
            
            # DEBUG: guardar HTML para ver qué llega
            html = await page.content()
            debug_path = Path(__file__).parent / "debug_post_captcha_fresh.html"
            debug_path.write_text(html, encoding="utf-8")
            LOG.info(f"HTML guardado en: {debug_path} ({len(html)} chars)")
            
            # Verificar si hay app-root con contenido
            app_root = await page.query_selector("app-root")
            if app_root:
                inner = await app_root.inner_html()
                LOG.info(f"app-root innerHTML length: {len(inner)}")
                if len(inner.strip()) < 100:
                    LOG.warning("app-root VACÍO - Angular no bootstrap")
            
            # Esperar app ONPE real
            if not await wait_for_onpe_app(page):
                return 1
            
            # Scraping automatizado
            n = await scrape_arequipa(page, max_actas=args.max_actas, solo_provincia=args.solo_provincia)
            
            LOG.info(f"\n{'='*60}")
            LOG.info(f"COMPLETADO: {n} actas descargadas")
            LOG.info(f"Archivos en: {DEST_DIR}")
            LOG.info(f"Ejecuta OCR: python backend/processor.py")
            LOG.info(f"{'='*60}")
            
        finally:
            await browser.close()


if __name__ == "__main__":
    asyncio.run(main())