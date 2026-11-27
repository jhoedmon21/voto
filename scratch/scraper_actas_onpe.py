#!/usr/bin/env python
"""
Scraper de ACTAS desde https://resultadoelectoral.onpe.gob.pe/main/actas
Usa Playwright para navegar la SPA (AWS WAF + JavaScript).

Flujo:
1. Abre la página de actas
2. Selecciona departamento AREQUIPA (04)
3. Itera provincias -> distritos -> mesas
4. Descarga cada acta (imagen/PDF) a backend/whatsapp_actas_input/
5. El processor.py (ya existente) las procesa con OCR automáticamente
"""

import asyncio
import logging
import sys
from pathlib import Path
from urllib.parse import urljoin

# Añadir path del backend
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

# Mapeo de provincias de Arequipa (código UBIGEO -> nombre)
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


async def descargar_actas(page, max_actas: int | None = None, solo_provincia: str | None = None):
    """Navega la SPA y descarga actas."""
    from playwright.async_api import TimeoutError as PWTimeout

    LOG.info("Abriendo %s", ACTAS_URL)
    await page.goto(ACTAS_URL, wait_until="networkidle", timeout=60000)

    # Esperar a que cargue la SPA - buscar selectores típicos
    LOG.info("Esperando carga de la SPA...")
    try:
        # La página suele tener selects para departamento/provincia/distrito
        await page.wait_for_selector("select, .v-select, [role=combobox]", timeout=30000)
    except PWTimeout:
        LOG.warning("No se encontraron selects estándar, inspeccionando DOM...")
    
    # SIEMPRE guardar HTML para debug
    html = await page.content()
    debug_path = Path(__file__).parent / "debug_actas_page.html"
    debug_path.write_text(html, encoding="utf-8")
    LOG.info("HTML guardado en %s (%d chars)", debug_path, len(html))

    # === PASO 1: Seleccionar DEPARTAMENTO AREQUIPA ===
    LOG.info("Buscando selector de departamento...")
    # Probar varios selectores comunes en SPAs Vue/React/Angular
    dept_selectors = [
        "select[name*=departamento]",
        "select[id*=departamento]",
        "select >> text=AREQUIPA",
        "[role=combobox] >> text=AREQUIPA",
        ".v-select >> text=AREQUIPA",
        "text=Arequipa",
        "text=DEPARTAMENTO",
    ]

    dept_selected = False
    for sel in dept_selectors:
        try:
            if ">> text=" in sel:
                # Click en opción de texto
                await page.click(sel, timeout=5000)
            else:
                await page.select_option(sel, value="04", timeout=5000)
            LOG.info("Departamento seleccionado con: %s", sel)
            dept_selected = True
            break
        except Exception:
            continue

    if not dept_selected:
        LOG.error("No se pudo seleccionar departamento. Revisar debug_actas_page.html")
        return 0

    await page.wait_for_timeout(2000)  # espera carga de provincias

    # === PASO 2: Iterar PROVINCIAS ===
    provincias = [solo_provincia] if solo_provincia else list(PROVINCIAS_AREQUIPA.keys())
    total_descargadas = 0

    for prov_code in provincias:
        if max_actas and total_descargadas >= max_actas:
            break

        prov_name = PROVINCIAS_AREQUIPA.get(prov_code, prov_code)
        LOG.info("=== Provincia: %s (%s) ===", prov_name, prov_code)

        # Seleccionar provincia
        prov_selectors = [
            f"select[name*=provincia] >> value={prov_code}",
            f"select[id*=provincia] >> value={prov_code}",
            f"text={prov_name}",
            f"[role=option] >> text={prov_name}",
        ]

        prov_selected = False
        for sel in prov_selectors:
            try:
                if ">> value=" in sel:
                    parts = sel.split(" >> value=")
                    await page.select_option(parts[0], value=parts[1], timeout=5000)
                elif ">> text=" in sel:
                    await page.click(sel, timeout=5000)
                else:
                    await page.click(sel, timeout=5000)
                LOG.info("Provincia seleccionada con: %s", sel)
                prov_selected = True
                break
            except Exception:
                continue

        if not prov_selected:
            LOG.warning("No se pudo seleccionar provincia %s", prov_name)
            continue

        await page.wait_for_timeout(2000)

        # === PASO 3: Iterar DISTRITOS ===
        # Obtener lista de distritos del select
        try:
            distrito_options = await page.locator("select[name*=distrito] option, select[id*=distrito] option, [role=option]").all()
            distritos = []
            for opt in distrito_options:
                val = await opt.get_attribute("value")
                txt = await opt.inner_text()
                if val and val.isdigit() and val.startswith("04"):
                    distritos.append((val, txt.strip()))
            LOG.info("Distritos encontrados: %d", len(distritos))
        except Exception as e:
            LOG.warning("No se pudo leer distritos: %s", e)
            distritos = []

        for dist_code, dist_name in distritos:
            if max_actas and total_descargadas >= max_actas:
                break

            LOG.info("  Distrito: %s (%s)", dist_name, dist_code)

            # Seleccionar distrito
            try:
                await page.select_option("select[name*=distrito], select[id*=distrito]", value=dist_code, timeout=5000)
            except Exception:
                try:
                    await page.click(f"[role=option] >> text={dist_name}", timeout=5000)
                except Exception as e:
                    LOG.warning("    No se pudo seleccionar distrito: %s", e)
                    continue

            await page.wait_for_timeout(2000)

            # === PASO 4: Iterar MESAS / Descargar actas ===
            # Buscar botones/links de descarga de acta
            try:
                # Esperar a que aparezcan las mesas/actas
                await page.wait_for_selector(
                    "text=Ver Acta, text=Descargar, .btn_descargar_acta, a[href*='acta'], button:has-text('Acta')",
                    timeout=10000
                )
            except PWTimeout:
                LOG.info("    Sin actas visibles en este distrito")
                continue

            # Encontrar todos los links/botones de acta
            acta_links = await page.locator("a[href*='acta'], a[href*='escrutinio'], .btn_descargar_acta, button:has-text('Acta')").all()

            LOG.info("    Actas encontradas: %d", len(acta_links))

            for i, link in enumerate(acta_links):
                if max_actas and total_descargadas >= max_actas:
                    break

                try:
                    # Obtener URL o hacer click
                    href = await link.get_attribute("href")
                    if href:
                        # Descarga directa
                        abs_url = urljoin(page.url, href)
                        LOG.info("    Descargando acta %d/%d: %s", i+1, len(acta_links), abs_url[:80])
                        
                        # Usar el contexto del navegador para descargar (maneja cookies/WAF)
                        response = await page.request.get(abs_url)
                        if response.ok:
                            content_type = response.headers.get("content-type", "")
                            ext = ".pdf" if "pdf" in content_type else ".jpg"
                            filename = f"acta_{prov_code}_{dist_code}_mesa{i:04d}{ext}"
                            filepath = DEST_DIR / filename
                            filepath.write_bytes(await response.body())
                            LOG.info("      Guardado: %s (%d bytes)", filename, len(await response.body()))
                            total_descargadas += 1
                        else:
                            LOG.warning("      Error HTTP %d: %s", response.status, abs_url)
                    else:
                        # Click y esperar descarga
                        async with page.expect_download(timeout=30000) as download_info:
                            await link.click()
                        download = await download_info.value
                        filename = f"acta_{prov_code}_{dist_code}_mesa{i:04d}_{download.suggested_filename}"
                        filepath = DEST_DIR / filename
                        await download.save_as(filepath)
                        LOG.info("      Descargado via click: %s", filename)
                        total_descargadas += 1

                    await page.wait_for_timeout(1000)  # rate limit amable

                except Exception as e:
                    LOG.warning("    Error en acta %d: %s", i, e)
                    continue

    return total_descargadas


async def main():
    import argparse
    parser = argparse.ArgumentParser(description="Descargar actas ONPE Arequipa con Playwright")
    parser.add_argument("--max-actas", type=int, default=None, help="Límite de actas a descargar (debug)")
    parser.add_argument("--solo-provincia", default=None, help="Solo una provincia (código 0401-0408)")
    parser.add_argument("--headful", action="store_true", help="Mostrar navegador (debug)")
    args = parser.parse_args()

    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        browser = await p.firefox.launch(headless=not args.headful)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            viewport={"width": 1366, "height": 768},
            accept_downloads=True,
        )
        page = await context.new_page()

        try:
            n = await descargar_actas(page, max_actas=args.max_actas, solo_provincia=args.solo_provincia)
            LOG.info("=== TOTAL ACTAS DESCARGADAS: %d ===", n)
            LOG.info("Archivos en: %s", DEST_DIR)
            LOG.info("Ejecuta el processor.py para OCR: python backend/processor.py")
        finally:
            await browser.close()


if __name__ == "__main__":
    asyncio.run(main())