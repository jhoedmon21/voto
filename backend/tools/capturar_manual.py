"""Captura las pantallas del manual y graba el recorrido de la aplicación.

Abre la sala de cómputo con una cuenta real (por variables de entorno), navega
las siete secciones, abre el formulario del acta sobre una mesa por cargar y
guarda una captura por pantalla. El contexto de Playwright graba la sesión
completa en video, que después se copia a `docs/manual/video/`.

Uso (desde `backend/`):

    MANUAL_EMAIL=... MANUAL_PASS=... python tools/capturar_manual.py

No escribe nada en la base: sólo navega y lee. Las capturas de las pantallas
con datos personales (usuarios y personeros) difuminan DNI, correos y
teléfonos antes del disparo.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

RAIZ = Path(__file__).resolve().parents[2]
IMG = RAIZ / "docs" / "manual" / "img"
VIDEO = RAIZ / "docs" / "manual" / "video"
URL = os.environ.get("MANUAL_URL", "http://localhost:3000/")
EMAIL = os.environ.get("MANUAL_EMAIL", "")
CLAVE = os.environ.get("MANUAL_PASS", "")
# Mesa que se abre en la captura del teléfono (debe existir en el padrón).
MESA_MOVIL = os.environ.get("MANUAL_MESA", "005177")

# Difumina los datos personales de las tablas antes de la captura: la manual
# es documentación interna, no un listado de ciudadanos.
DIFUMINAR = """
() => {
  const disimular = (el) => {
    el.style.filter = 'blur(4px)';
    el.style.userSelect = 'none';
  };
  document.querySelectorAll('td, dd, p, span').forEach((el) => {
    const t = (el.textContent || '').trim();
    if (/^\\d{8}$/.test(t) || /^\\d{9}$/.test(t) || /^[^@\\s]+@[^@\\s]+\\.[a-z]{2,}$/i.test(t)) {
      disimular(el);
    }
  });
}
"""


def esperar(page, ms: int = 900) -> None:
    page.wait_for_timeout(ms)


def lanzar(pw):
    """Abre Chromium con el binario que ya está instalado en la máquina.

    La versión de Playwright del venv puede no coincidir con la build
    descargada; en ese caso se usa el `chrome.exe` de `ms-playwright` en vez
    de bajar otro navegador sólo para la captura.
    """
    bases = []
    if os.environ.get("PLAYWRIGHT_BROWSERS_PATH"):
        bases.append(Path(os.environ["PLAYWRIGHT_BROWSERS_PATH"]))
    if os.environ.get("LOCALAPPDATA"):
        bases.append(Path(os.environ["LOCALAPPDATA"]) / "ms-playwright")
    for base in bases:
        for patron in ("chromium-*/chrome-win64/chrome.exe",
                       "chromium-*/chrome-win/chrome.exe",
                       "chromium-*/chrome-linux/chrome"):
            for exe in sorted(base.glob(patron), reverse=True):
                try:
                    return pw.chromium.launch(executable_path=str(exe))
                except Exception:  # noqa: BLE001 — se prueba el siguiente
                    continue
    return pw.chromium.launch()


def captura(page, nombre: str) -> None:
    page.screenshot(path=str(IMG / nombre))
    print(f"  · {nombre}")


def deslizar(page, alto: int = 520, pasos: int = 2, pausa: int = 900) -> None:
    """Baja la página a pasos para que el video muestre lo que hay abajo."""
    for _ in range(pasos):
        page.mouse.wheel(0, alto)
        page.wait_for_timeout(pausa)
    page.evaluate("window.scrollTo({top: 0, behavior: 'smooth'})")
    page.wait_for_timeout(700)


def ir_a(page, etiqueta: str) -> None:
    """Navega por el menú lateral (los ítems son botones con su etiqueta)."""
    page.locator("aside nav").get_by_role("button", name=etiqueta, exact=False).first.click()
    esperar(page, 1400)


def main() -> int:
    if not EMAIL or not CLAVE:
        print("Faltan MANUAL_EMAIL / MANUAL_PASS en el entorno.", file=sys.stderr)
        return 2
    if not IMG.is_dir():
        print(f"No existe {IMG}", file=sys.stderr)
        return 2
    VIDEO.mkdir(parents=True, exist_ok=True)
    grabaciones = VIDEO / "_crudo"
    if grabaciones.exists():
        shutil.rmtree(grabaciones)
    grabaciones.mkdir(parents=True)

    with sync_playwright() as pw:
        navegador = lanzar(pw)
        contexto = navegador.new_context(
            viewport={"width": 1440, "height": 900},
            locale="es-PE",
            timezone_id="America/Lima",
            record_video_dir=str(grabaciones),
            record_video_size={"width": 1440, "height": 900},
        )
        page = contexto.new_page()
        page.goto(URL, wait_until="domcontentloaded")
        page.get_by_role("heading", name="Iniciar sesión").wait_for(timeout=30000)
        esperar(page, 800)
        # El aviso de sesión vencida de una visita anterior tapa el formulario.
        aviso = page.get_by_role("button", name="Descartar aviso")
        if aviso.count():
            aviso.first.click()
        captura(page, "01-acceso.png")

        page.get_by_label("Correo institucional").fill(EMAIL)
        page.locator("#login-clave").fill(CLAVE)
        page.get_by_role("button", name="Entrar al cómputo").click()
        page.locator("aside nav").wait_for(timeout=30000)
        page.get_by_text("Sala de cómputo", exact=False).first.wait_for()
        esperar(page, 2600)
        captura(page, "02-sala-computo.png")
        deslizar(page, 560, 2)

        ir_a(page, "Actas")
        # Bandeja de trabajo: las mesas que todavía no tienen acta.
        page.locator("button").filter(has_text="Por cargar").first.click()
        esperar(page, 1800)
        captura(page, "03-actas-por-cargar.png")

        # Formulario del acta: se abre sobre la primera mesa por cargar y se
        # cierra sin guardar (Escape), porque el recorrido sólo documenta.
        # Sólo la fila de la bandeja abre el acta: el «Cargar acta» del
        # formulario de arriba está deshabilitado hasta escribir una mesa.
        cargar = page.locator("tbody").get_by_role("button", name="Cargar acta", exact=False)
        if cargar.count():
            cargar.first.click()
            esperar(page, 2200)
            captura(page, "04-formulario-acta.png")
            page.keyboard.press("Escape")
            esperar(page, 700)
        else:
            print("  (sin mesas por cargar: no se capturó el formulario)")

        ir_a(page, "Cobertura")
        captura(page, "05-cobertura.png")
        deslizar(page, 480, 1)

        ir_a(page, "Personeros")
        page.evaluate(DIFUMINAR)
        esperar(page, 500)
        captura(page, "06-personeros.png")

        ir_a(page, "Mapa")
        esperar(page, 1800)
        captura(page, "07-mapa.png")

        ir_a(page, "Normas ONPE")
        captura(page, "08-normas.png")

        ir_a(page, "Usuarios")
        page.evaluate(DIFUMINAR)
        esperar(page, 500)
        captura(page, "09-usuarios.png")

        # Acta móvil: la misma sesión, en el tamaño de un teléfono. Es la vía
        # de digitación en el local de votación.
        movil = contexto.new_page()
        movil.set_viewport_size({"width": 430, "height": 900})
        movil.goto(URL.rstrip("/") + "/actas-sv.html", wait_until="domcontentloaded")
        esperar(movil, 2200)
        # Buscar una mesa real deja la ficha y la cédula a la vista, que es lo
        # que el manual tiene que mostrar (la pantalla inicial es sólo el campo).
        movil.locator("#mesa").fill(MESA_MOVIL)
        movil.locator("#btn-buscar").click()
        esperar(movil, 2600)
        movil.screenshot(path=str(IMG / "10-acta-movil.png"))
        print("  · 10-acta-movil.png")
        movil.close()

        contexto.close()   # cierra el video
        navegador.close()

    # Playwright graba un video por página: el del recorrido principal es el
    # más pesado y el del acta móvil va aparte.
    videos = sorted(grabaciones.glob("*.webm"), key=lambda p: p.stat().st_size,
                    reverse=True)
    if not videos:
        print("Playwright no dejó video.", file=sys.stderr)
        return 3
    destino = VIDEO / "recorrido.webm"
    shutil.move(str(videos[0]), destino)
    if len(videos) > 1:
        shutil.move(str(videos[1]), VIDEO / "acta-movil.webm")
    shutil.rmtree(grabaciones, ignore_errors=True)
    print(f"Video: {destino.relative_to(RAIZ)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
