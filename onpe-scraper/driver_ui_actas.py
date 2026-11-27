#!/usr/bin/env python
"""Conduce la UI real de Actas y captura las peticiones EXACTAS que hace la SPA.

No adivina parametros: selecciona AREQUIPA -> provincia -> distrito -> FILTRAR
con los `mat-select` de Angular y graba cada URL pedida a
`presentacion-backend`, con su respuesta. Ese trazo es la verdad de terreno
para construir el cargador masivo.
"""
from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # pragma: no cover
    pass

sys.path.insert(0, str(Path(__file__).resolve().parent))
from onpe_client import OnpeClient  # noqa: E402

DATA = Path(__file__).resolve().parent / "data"
CAPTURA: list[dict] = []


async def main() -> int:
    objetivo_ubigeo = sys.argv[1] if len(sys.argv) > 1 else "040112"
    objetivo_nombre = sys.argv[2] if len(sys.argv) > 2 else "PAUCARPATA"

    async with OnpeClient(headless=False, pausa=0.3) as onpe:
        page = onpe._page  # noqa: SLF001 - instrumentacion, mismo script

        async def on_response(resp):
            if "presentacion-backend" not in resp.url:
                return
            try:
                cuerpo = await resp.text()
            except Exception:
                cuerpo = ""
            CAPTURA.append({"url": resp.url, "metodo": resp.request.method,
                            "status": resp.status, "resp": cuerpo[:30000]})
            print(f"  [{resp.status}] {resp.url}")
        page.on("response", on_response)

        print("\n### 1. elegir eleccion")
        # Los `mat-select` de la pantalla de alcance: 0=REGIÓN 1=PROVINCIA 2=DISTRITO
        await page.click("#mat-select-0", timeout=20000)
        await page.wait_for_timeout(1500)
        await page.click("text=AREQUIPA", timeout=15000)
        await page.wait_for_timeout(3000)

        await page.click("#mat-select-1", timeout=20000)
        await page.wait_for_timeout(1500)
        opciones = await page.evaluate(
            "() => Array.from(document.querySelectorAll('mat-option')).map(o => o.innerText.trim())")
        print("   provincias:", opciones[:12])
        if not opciones:
            await page.keyboard.press("Escape")
            raise SystemExit("No se listaron provincias")
        await page.click("text=AREQUIPA", timeout=15000)
        await page.wait_for_timeout(3000)

        await page.click("#mat-select-2", timeout=20000)
        await page.wait_for_timeout(1500)
        distritos = await page.evaluate(
            "() => Array.from(document.querySelectorAll('mat-option')).map(o => o.innerText.trim())")
        print("   distritos:", len(distritos), distritos[:8])
        idx = next((i for i, d in enumerate(distritos) if objetivo_nombre in d.upper()), 0)
        await page.click(f"mat-option:nth-of-type({idx + 1})", timeout=15000)
        await page.wait_for_timeout(3000)

        print("   -> FILTRAR")
        try:
            await page.click("text=FILTRAR", timeout=15000)
        except Exception:
            await page.click("button:has-text('FILTRAR')", timeout=15000)
        await page.wait_for_timeout(12000)

        texto = await page.inner_text("body")
        (DATA / "actas_filtrado.txt").write_text(texto, encoding="utf-8")
        print("\n--- TEXTO DE LA PANTALLA DE ACTAS ---")
        print(texto[:4000])
        await page.screenshot(path=str(DATA / "actas_filtrado.png"), full_page=True)

        # Si hay detalle de acta, abrir el primero para ver el formato del voto.
        for etiqueta in ("VER ACTA", "Ver Acta", "DETALLE", "Ver detalle"):
            try:
                await page.click(f"text={etiqueta}", timeout=5000)
                await page.wait_for_timeout(8000)
                break
            except Exception:
                continue

    (DATA / "captura_ui_actas.json").write_text(json.dumps({
        "generado_en": datetime.now(timezone.utc).isoformat(),
        "distrito_objetivo": objetivo_ubigeo,
        "peticiones": CAPTURA,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n{len(CAPTURA)} peticiones -> captura_ui_actas.json")
    for c in CAPTURA:
        print(f"  {c['metodo']} {c['url']}  [{c['status']}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))