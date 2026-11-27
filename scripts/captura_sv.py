"""Captura de pantalla del tablero de segunda vuelta (verificación visual)."""
import os
import sys
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:3100"
SALIDA = sys.argv[1] if len(sys.argv) > 1 else "/tmp/sv"
CHROME = os.path.expandvars(
    r"%LOCALAPPDATA%\ms-playwright\chromium-1248\chrome-win64\chrome.exe"
)


def main() -> None:
    with sync_playwright() as p:
        navegador = p.chromium.launch(
            executable_path=CHROME if os.path.exists(CHROME) else None
        )
        pagina = navegador.new_page(viewport={"width": 1500, "height": 1000},
                                    device_scale_factor=1)
        errores: list[str] = []
        pagina.on("console", lambda m: errores.append(m.text) if m.type == "error" else None)
        pagina.on("pageerror", lambda e: errores.append(str(e)))

        pagina.goto(URL, wait_until="networkidle")
        # Login
        if pagina.locator("#login-email").count():
            pagina.fill("#login-email", "admin@computoarequipa.gob.pe")
            pagina.fill("#login-clave", "Admin.Arequipa2026")
            pagina.click("button[type=submit]")
            pagina.wait_for_timeout(3500)

        pagina.wait_for_timeout(1500)
        pagina.screenshot(path=f"{SALIDA}_sala.png", full_page=True)

        for tab, nombre in [("Actas", "actas"), ("Mapa", "mapa"), ("Normas ONPE", "normas")]:
            pagina.get_by_role("button", name=tab, exact=True).click()
            pagina.wait_for_timeout(2200)
            pagina.screenshot(path=f"{SALIDA}_{nombre}.png", full_page=True)

        print("errores consola:", errores[:10] if errores else "ninguno")
        navegador.close()


if __name__ == "__main__":
    main()
