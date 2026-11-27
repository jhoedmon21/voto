#!/usr/bin/env python
"""PASO 1 — Grabadora de red: descubre los endpoints JSON del portal ONPE.

El portal es una SPA Angular detrás de AWS WAF con CAPTCHA. Esta herramienta
NO evade ningún control: el CAPTCHA lo resuelve una PERSONA, una sola vez, en
el navegador visible. Mientras tanto, el script graba TODAS las peticiones
XHR/fetch (método, URL, cuerpo POST y respuesta JSON) para documentar el
contrato que consume la página.

Modo SIN CONSOLA INTERACTIVA (diseñado para correr en background):
 * El CAPTCHA se detecta por el título de la página; se espera hasta 15 min.
 * Intenta seleccionar AREQUIPA solo; si falla, lo haces tú.
 * GRABA durante --minutos (default 7), volcando los datos CADA 15 s a
   data/endpoints_descubiertos.json + data/muestras/ (nada se pierde aunque
   cierres el navegador). CIERRA AUTOMÁTICAMENTE antes si detecta que ya
   navegaste una rama completa y dejaron de aparecer endpoints nuevos.

QUÉ DEBES HACER TÚ cuando se abra Firefox:
 1) Resuelve el CAPTCHA.
 2) Si no se seleccionó solo, elige departamento AREQUIPA.
 3) Navega UNA rama completa y con calma:
    provincia -> distrito -> local -> mesa -> abrir el acta,
    revisa los 4 niveles (regional/consejero/provincial/distrital)
    y también el visor/descarga de la IMAGEN del acta.
 4) No toques más: la grabación se cierra sola y vuelca todo.

Uso (desde la raíz del repo):
    backend\\venv\\Scripts\\python.exe onpe_etl\\discover_endpoints.py [--minutos 7]
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import (DEPARTAMENTO, DIR_MUESTRAS, ENDPOINTS_CFG, ENDPOINTS_DOC,
                    ESPERA_CAPTCHA_SEG, ONPE_BASE, RUTA_ACTAS, USER_AGENT, log)

CAPTURAS: list[dict] = []
MAX_CUERPO = 50_000
INSTRUCCIONES = Path(__file__).resolve().parent / "data" / "INSTRUCCIONES_NAVEGACION.txt"

TEXTO_INSTRUCCIONES = """\
=== QUÉ HACER EN EL NAVEGADOR (Firefox) ===
1. Resuelve el CAPTCHA si aparece.
2. Si el departamento no se selecciono solo, elige AREQUIPA.
3. Navega UNA rama completa, con calma:
     provincia -> distrito -> local -> mesa -> abrir el acta
   Revisa los 4 niveles (regional/consejero/provincial/distrital)
   y TAMBIEN abre el visor o descarga de la IMAGEN del acta.
4. Ya esta: la grabacion se cierra sola y vuelca todo en
   onpe_etl/data/endpoints_descubiertos.json
"""


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------
def patron_url(url: str) -> str:
    base, _, query = url.partition("?")
    base = re.sub(r"/\d{2,}", "/{id}", base)
    base = re.sub(r"/\d{1,}(?=/|$)", "/{id}", base)
    params = ",".join(sorted({k for k, _ in parse_qsl(query)}))
    return base + (f"?{params}" if params else "")


def recortar(obj, tope: int = MAX_CUERPO):
    if isinstance(obj, str):
        return obj[:tope] + ("…[recortado]" if len(obj) > tope else obj)
    if isinstance(obj, dict):
        return {k: recortar(v, tope) for k, v in obj.items()}
    if isinstance(obj, list):
        return [recortar(v, tope) for v in obj[:200]] + (
            [f"…(+{len(obj) - 200} ítems)"] if len(obj) > 200 else []
        )
    return obj


def volcar_muestras() -> int:
    vistos: set[str] = set()
    nuevos = 0
    for c in CAPTURAS:
        pat = patron_url(c["url"])
        if pat in vistos:
            continue
        vistos.add(pat)
        digest = hashlib.sha1(f"{c['metodo']}{pat}".encode()).hexdigest()[:10]
        destino = DIR_MUESTRAS / f"{digest}.json"
        destino.write_text(json.dumps({
            "metodo": c["metodo"],
            "url": c["url"],
            "post_data": c.get("post_data"),
            "status": c["status"],
            "content_type": c.get("content_type"),
            "respuesta": recortar(c.get("respuesta")),
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        nuevos += 1
    return len(vistos)


def clasificar_borrador() -> dict:
    grupos: dict[str, list[dict]] = {}
    for c in CAPTURAS:
        clave = f"{c['metodo']} {patron_url(c['url'])}"
        grupos.setdefault(clave, []).append(c)

    borrador: dict[str, dict] = {}
    for clave, items in grupos.items():
        muestra = items[-1]
        url_pat = patron_url(muestra["url"])
        texto = json.dumps(muestra.get("respuesta"), ensure_ascii=False,
                           default=str)[:4_000].lower() if muestra.get("respuesta") else ""
        url_l = url_pat.lower()

        tipo = "otros"
        if "image/" in (muestra.get("content_type") or "") or "pdf" in url_l:
            tipo = "imagen_acta"
        elif any(k in url_l for k in ("acta", "resultado", "voto", "escrutinio", "mesa")):
            tipo = "resultado_mesa"
        elif any(k in url_l for k in ("ubigeo", "departamento", "provincia", "distrito", "local")):
            tipo = "ubigeo_local"
        elif any(k in texto for k in ("organizacion", "votos", "electores", "contabilizada")):
            tipo = "resultado_mesa"

        borrador.setdefault(tipo, {
            "metodo": muestra["metodo"],
            "url_patron": url_pat,
            "ejemplo_url": muestra["url"],
            "ejemplo_post_data": muestra.get("post_data"),
            "peticiones_capturadas": 0,
        })
        borrador[tipo]["peticiones_capturadas"] += len(items)

    for datos in borrador.values():
        datos["_nota"] = ("Borrador autogenerado. Ajusta los {placeholders} "
                          "({mesa}, {ubigeo}, {nivel}) según data/muestras/.")
    return borrador


def volcar_todo(parcial: bool = False) -> None:
    ENDPOINTS_DOC.write_text(
        json.dumps(recortar(CAPTURAS), ensure_ascii=False, indent=1), encoding="utf-8")
    ENDPOINTS_CFG.write_text(
        json.dumps(clasificar_borrador(), ensure_ascii=False, indent=2), encoding="utf-8")
    n = volcar_muestras()
    sufijo = " (parcial)" if parcial else ""
    log(f"Volcado{sufijo}: {len(CAPTURAS)} capturas | {n} muestras únicas")


# ---------------------------------------------------------------------------
# Grabadora de respuestas
# ---------------------------------------------------------------------------
def instalar_grabadora(context) -> None:
    async def on_response(resp):
        try:
            req = resp.request
            if req.resource_type not in ("xhr", "fetch"):
                return
            ctype = resp.headers.get("content-type", "")
            cuerpo = None
            if "json" in ctype:
                try:
                    cuerpo = await resp.json()
                except Exception:
                    cuerpo = None
            if cuerpo is None and ("image/" in ctype or "pdf" in ctype):
                cuerpo = f"<binario {ctype}>"
            CAPTURAS.append({
                "metodo": req.method,
                "url": req.url,
                "post_data": req.post_data,
                "status": resp.status,
                "content_type": ctype,
                "respuesta": cuerpo,
                "capturado_at": datetime.now(timezone.utc).isoformat(),
            })
        except Exception:
            pass

    context.on("response", on_response)


# ---------------------------------------------------------------------------
# Espera de CAPTCHA (lo resuelve un humano; el script sólo observa el título)
# ---------------------------------------------------------------------------
async def esperar_capcha_resuelto(page) -> None:
    for intento in range(ESPERA_CAPTCHA_SEG // 2):
        try:
            titulo = await page.title()
        except Exception:
            titulo = ""
        if "Human Verification" not in titulo and "ONPE" in titulo.upper():
            log("CAPTCHA resuelto por el usuario. Continuando…")
            return
        if intento == 0:
            log("=" * 62)
            log("DETENIDO: el portal pide CAPTCHA (AWS WAF).")
            log("Resuélvelo TÚ en la ventana de Firefox abierta.")
            log("=" * 62)
        await asyncio.sleep(2)
    raise TimeoutError("El CAPTCHA no se resolvió dentro del tiempo de espera.")


async def seleccionar_departamento(page) -> None:
    """Intenta elegir AREQUIPA con reintentos; si no puede, lo hace el humano."""
    for intento in range(3):
        try:
            await page.wait_for_selector("mat-select", state="visible", timeout=20_000)
            await page.click('mat-select[formcontrolname="department"]', timeout=10_000)
            await asyncio.sleep(1.5)
            await page.click(f'mat-option:has-text("{DEPARTAMENTO}")', timeout=10_000)
            await asyncio.sleep(2)
            log(f"Departamento {DEPARTAMENTO} seleccionado automáticamente.")
            return
        except Exception as exc:
            log(f"[aviso] intento {intento + 1} de seleccionar {DEPARTAMENTO}: {exc}")
            await asyncio.sleep(5)
    log(f"Selecciónalo TÚ ({DEPARTAMENTO}) en el navegador; la grabación sigue igual.")


# ---------------------------------------------------------------------------
# Ventana de grabación SIN consola interactiva
# ---------------------------------------------------------------------------
async def grabar(minutos: int) -> None:
    INSTRUCCIONES.write_text(TEXTO_INSTRUCCIONES, encoding="utf-8")
    log("=" * 62)
    log("MODO GRABADORA ACTIVADO")
    log("1) Si aún no lo hiciste: CAPTCHA + departamento AREQUIPA")
    log("2) Navega UNA rama: provincia -> distrito -> local -> mesa -> acta")
    log("   (revisa los 4 niveles Y la IMAGEN del acta)")
    log(f"3) La grabación dura {minutos} min y se cierra sola; también se")
    log("   detendrá antes si dejaron de aparecer endpoints nuevos.")
    log(f"(Instrucciones también en: {INSTRUCCIONES})")
    log("=" * 62)

    t_fin = time.monotonic() + minutos * 60
    patrones_previos: set[str] = set()
    ultima_novedad = time.monotonic()

    while time.monotonic() < t_fin:
        await asyncio.sleep(15)
        volcar_todo(parcial=True)

        patrones = {patron_url(c["url"]) for c in CAPTURAS}
        hay_imagen = any("image/" in (c.get("content_type") or "")
                         or "pdf" in (c.get("content_type") or "") for c in CAPTURAS)
        if patrones != patrones_previos:
            patrones_previos = patrones
            ultima_novedad = time.monotonic()

        sin_novedad = time.monotonic() - ultima_novedad
        if (len(patrones) >= 4 and sin_novedad >= 150
                and (hay_imagen or len(patrones) >= 6)):
            log("Rama completa capturada y sin endpoints nuevos: cerrando solos.")
            break

        restan = int((t_fin - time.monotonic()) / 60)
        log(f"  grabando… {len(CAPTURAS)} capturas, {len(patrones)} endpoints únicos, "
            f"quedan ~{restan + 1} min")

    volcar_todo(parcial=False)
    borrador = clasificar_borrador()
    log(f"Borrador clasificado -> {ENDPOINTS_CFG}")
    for tipo, datos in borrador.items():
        log(f"  [{tipo}] {datos['metodo']} {datos['url_patron']} "
            f"({datos['peticiones_capturadas']} capturas)")


# ---------------------------------------------------------------------------
# Principal
# ---------------------------------------------------------------------------
async def main() -> int:
    parser = argparse.ArgumentParser(description="Grabadora de endpoints ONPE")
    parser.add_argument("--minutos", type=int, default=7,
                        help="minutos de grabación (default 7)")
    args = parser.parse_args()

    from playwright.async_api import async_playwright

    log("Abriendo el portal en un navegador VISIBLE (Playwright + Firefox)…")
    async with async_playwright() as p:
        browser = await p.firefox.launch(headless=False)
        context = await browser.new_context(
            user_agent=USER_AGENT,
            viewport={"width": 1440, "height": 900},
            accept_downloads=True,
        )
        page = await context.new_page()
        instalar_grabadora(context)

        await page.goto(f"{ONPE_BASE}{RUTA_ACTAS}", wait_until="domcontentloaded",
                        timeout=90_000)
        await esperar_capcha_resuelto(page)
        await asyncio.sleep(5)
        await seleccionar_departamento(page)

        await grabar(args.minutos)

        log("Cerrando navegador. Revisa data/muestras/ y data/endpoints.json;")
        log("después: backend\\venv\\Scripts\\python.exe onpe_etl\\extract_actas.py")
        try:
            await browser.close()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
