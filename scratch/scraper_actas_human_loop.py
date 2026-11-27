#!/usr/bin/env python
"""
Scraper de ACTAS ONPE con Human-in-the-Loop para CAPTCHA.

Flujo:
1. Abre https://resultadoelectoral.onpe.gob.pe/main/actas en navegador visible
2. PAUSA: Tú resuelves el CAPTCHA manualmente en el navegador
3. Script detecta que pasaste el CAPTCHA (página cambia)
4. Navega automáticamente: Departamento=AREQUIPA → Provincias → Distritos → Mesas
5. Descarga cada acta a backend/whatsapp_actas_input/
6. El processor.py (ya corriendo o lanzado aparte) las OCR automáticamente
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
LOG = logging.getLogger("scraper_actas_human")

ACTAS_URL = "https://resultadoelectoral.onpe.gob.pe/main/actas"
DEST_DIR = Path(__file__).resolve().parent / "backend" / "whatsapp_actas_input"
DEST_DIR.mkdir(parents=True, exist_ok=True)

PROVINCIAS_AREQUIPA = {
    "0401": "AREQUIPA",
    "0402": "CAMANA", 
    "0403": "CARAVELI",
    "0404": "CASTILLA",
    "0405": "CAYLLOMA",
    "0406": "CONDESUYOS",
    "0407": "ISLAY",
    "0408": "LA UNION",
}


async def wait_for_captcha_solved(page, timeout=300000):
    """Espera a que el usuario resuelva el CAPTCHA manualmente.
    
    Detecta cuando la página ya no muestra el contenedor del CAPTCHA.
    """
    LOG.info("=" * 60)
    LOG.info("⏸  PAUSA: Resuelve el CAPTCHA en el navegador abierto")
    LOG.info("   El script esperará hasta que desaparezca el challenge...")
    LOG.info("=" * 60)
    
    # Esperar a que desaparezca el contenedor del CAPTCHA
    try:
        await page.wait_for_selector("#captcha-container", state="detached", timeout=timeout)
        LOG.info("✅ CAPTCHA resuelto detectado - continuando...")
        await page.wait_for_timeout(2000)  # esperar carga completa
        return True
    except Exception:
        # Fallback: verificar si hay contenido de actas
        try:
            await page.wait_for_selector("select, .v-select, [role=combobox], text=ACTAS, text=Actas", timeout=10000)
            LOG.info("✅ Contenido de actas detectado - continuando...")
            return True
        except Exception:
            LOG.error("❌ Timeout esperando CAPTCHA")
            return False


async def select_departamento(page):
    """Selecciona AREQUIPA (04) en el selector de departamento."""
    LOG.info("Seleccionando departamento AREQUIPA...")
    
    # Intentar varios selectores comunes
    selectors = [
        "select[name*='departamento']",
        "select[id*='departamento']", 
        "select >> nth=0",  # primer select de la página
        "[role=combobox] >> nth=0",
    ]
    
    for sel in selectors:
        try:
            if ">> nth=" in sel:
                await page.locator(sel).select_option(value="04")
            else:
                await page.select_option(sel, value="04")
            LOG.info(f"  Departamento seleccionado con: {sel}")
            await page.wait_for_timeout(2000)
            return True
        except Exception as e:
            LOG.debug(f"  Selector {sel} falló: {e}")
            continue
    
    # Fallback: click en texto AREQUIPA
    try:
        await page.click("text=AREQUIPA", timeout=5000)
        await page.wait_for_timeout(2000)
        return True
    except Exception:
        pass
    
    LOG.error("No se pudo seleccionar departamento")
    return False


async def get_provincias(page):
    """Obtiene lista de provincias disponibles del selector."""
    try:
        # Buscar options en select de provincia
        options = await page.locator("select[name*='provincia'] option, select[id*='provincia'] option").all()
        provincias = []
        for opt in options:
            val = await opt.get_attribute("value")
            txt = await opt.inner_text()
            if val and val.startswith("04") and len(val) == 4:
                provincias.append((val, txt.strip()))
        return provincias
    except Exception as e:
        LOG.warning(f"No se pudieron leer provincias: {e}")
        return []


async def get_distritos(page):
    """Obtiene lista de distritos disponibles del selector."""
    try:
        options = await page.locator("select[name*='distrito'] option, select[id*='distrito'] option").all()
        distritos = []
        for opt in options:
            val = await opt.get_attribute("value")
            txt = await opt.inner_text()
            if val and val.startswith("04") and len(val) == 6:
                distritos.append((val, txt.strip()))
        return distritos
    except Exception as e:
        LOG.warning(f"No se pudieron leer distritos: {e}")
        return []


async def select_option(page, label, value):
    """Selecciona una opción en un select por value."""
    selectors = [
        f"select[name*='{label}']",
        f"select[id*='{label}']",
    ]
    for sel in selectors:
        try:
            await page.select_option(sel, value=value, timeout=5000)
            return True
        except Exception:
            continue
    return False


async def download_actas_from_page(page, prov_code, dist_code, max_actas=None):
    """Descarga todas las actas visibles en la página actual."""
    downloaded = 0
    
    # Buscar botones/links de acta
    acta_selectors = [
        "a[href*='acta']",
        "a[href*='escrutinio']", 
        ".btn_descargar_acta",
        "button:has-text('Ver Acta')",
        "button:has-text('Descargar')",
        "a:has-text('Ver Acta')",
        "a:has-text('Descargar Acta')",
    ]
    
    acta_elements = []
    for sel in acta_selectors:
        try:
            elements = await page.locator(sel).all()
            if elements:
                acta_elements = elements
                LOG.info(f"  Encontradas {len(elements)} actas con selector: {sel}")
                break
        except Exception:
            continue
    
    if not acta_elements:
        LOG.info("  No hay actas visibles en esta página")
        return 0
    
    for i, elem in enumerate(acta_elements):
        if max_actas and downloaded >= max_actas:
            break
            
        try:
            # Intentar obtener href para descarga directa
            href = await elem.get_attribute("href")
            if href:
                abs_url = urljoin(page.url, href)
                LOG.info(f"  Descargando acta {i+1}: {abs_url[:80]}...")
                
                # Usar contexto del navegador para mantener cookies/session
                response = await page.request.get(abs_url)
                if response.ok:
                    content_type = response.headers.get("content-type", "")
                    ext = ".pdf" if "pdf" in content_type else ".jpg"
                    filename = f"acta_{prov_code}_{dist_code}_mesa{i:04d}{ext}"
                    filepath = DEST_DIR / filename
                    filepath.write_bytes(await response.body())
                    LOG.info(f"    ✅ Guardado: {filename} ({len(await response.body())} bytes)")
                    downloaded += 1
                else:
                    LOG.warning(f"    ❌ HTTP {response.status}")
            else:
                # Click y esperar descarga
                try:
                    async with page.expect_download(timeout=30000) as download_info:
                        await elem.click()
                    download = await download_info.value
                    filename = f"acta_{prov_code}_{dist_code}_mesa{i:04d}_{download.suggested_filename}"
                    filepath = DEST_DIR / filename
                    await download.save_as(filepath)
                    LOG.info(f"    ✅ Descargado via click: {filename}")
                    downloaded += 1
                except Exception as e:
                    LOG.warning(f"    ❌ Click download failed: {e}")
            
            await page.wait_for_timeout(500)  # rate limit amable
            
        except Exception as e:
            LOG.warning(f"  Error en acta {i}: {e}")
            continue
    
    return downloaded


async def scrape_arequipa(page, max_actas=None, solo_provincia=None):
    """Recorre Arequipa: provincias -> distritos -> descarga actas."""
    total = 0
    
    # Seleccionar departamento
    if not await select_departamento(page):
        return 0
    
    await page.wait_for_timeout(3000)
    
    # Obtener provincias
    provincias = await get_provincias(page)
    if not provincias:
        LOG.warning("No se detectaron provincias, usando lista conocida")
        provincias = list(PROVINCIAS_AREQUIPA.items())
    
    LOG.info(f"Provincias a procesar: {len(provincias)}")
    
    for prov_code, prov_name in provincias:
        if max_actas and total >= max_actas:
            break
        if solo_provincia and prov_code != solo_provincia:
            continue
            
        LOG.info(f"\n{'='*50}")
        LOG.info(f"PROVINCIA: {prov_name} ({prov_code})")
        LOG.info(f"{'='*50}")
        
        # Seleccionar provincia
        if not await select_option(page, "provincia", prov_code):
            LOG.warning(f"  No se pudo seleccionar provincia {prov_name}")
            continue
        
        await page.wait_for_timeout(3000)
        
        # Obtener distritos
        distritos = await get_distritos(page)
        LOG.info(f"  Distritos encontrados: {len(distritos)}")
        
        for dist_code, dist_name in distritos:
            if max_actas and total >= max_actas:
                break
                
            LOG.info(f"  -> Distrito: {dist_name} ({dist_code})")
            
            # Seleccionar distrito
            if not await select_option(page, "distrito", dist_code):
                LOG.warning(f"    No se pudo seleccionar distrito {dist_name}")
                continue
            
            await page.wait_for_timeout(3000)
            
            # Descargar actas de este distrito
            n = await download_actas_from_page(page, prov_code, dist_code, 
                                                max_actas - total if max_actas else None)
            total += n
            LOG.info(f"    Actas descargadas: {n} (total: {total})")
            
            # Pequeña pausa entre distritos
            await page.wait_for_timeout(1000)
    
    return total


async def main():
    import argparse
    parser = argparse.ArgumentParser(description="Descargar actas ONPE Arequipa (human-in-the-loop CAPTCHA)")
    parser.add_argument("--max-actas", type=int, default=None, help="Límite de actas (debug)")
    parser.add_argument("--solo-provincia", default=None, help="Solo una provincia (0401-0408)")
    args = parser.parse_args()

    from playwright.async_api import async_playwright

    LOG.info("Iniciando navegador (headful - visible)...")
    
    async with async_playwright() as p:
        browser = await p.firefox.launch(headless=False)  # VISIBLE para CAPTCHA
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            viewport={"width": 1366, "height": 768},
            accept_downloads=True,
        )
        page = await context.new_page()

        try:
            LOG.info(f"Abriendo {ACTAS_URL}")
            await page.goto(ACTAS_URL, wait_until="networkidle", timeout=60000)
            
            # PASO CRÍTICO: Esperar CAPTCHA humano
            if not await wait_for_captcha_solved(page):
                LOG.error("No se resolvió el CAPTCHA a tiempo")
                return 1
            
            # Ahora sí: scraping automatizado
            n = await scrape_arequipa(page, max_actas=args.max_actas, solo_provincia=args.solo_provincia)
            
            LOG.info(f"\n{'='*60}")
            LOG.info(f"✅ COMPLETADO: {n} actas descargadas")
            LOG.info(f"📁 Archivos en: {DEST_DIR}")
            LOG.info(f"🔄 Ejecuta processor.py para OCR: python backend/processor.py")
            LOG.info(f"{'='*60}")
            
        finally:
            await browser.close()


if __name__ == "__main__":
    asyncio.run(main())