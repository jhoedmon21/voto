#!/usr/bin/env python
"""Extracción AUTOMÁTICA de actas ERM 2026 — Arequipa (CAPTCHA humano 1 vez).

Intervención humana mínima: resolver el CAPTCHA cada vez que el log lo pida
(en la misma ventana de Firefox que el script deja abierta). Todo lo demás es
automático:

  A) Abre el portal en Firefox visible y espera el CAPTCHA.
  B) Espera PACIENTE (hasta 10 min) a que la app Angular termine de cargar
     (sesión 13:38-13:45 demostró que el WAF puede re-desafiar y la app tarda).
  C) EXPLORA SOLO una rama: AREQUIPA -> provincia AREQUIPA -> 1er distrito ->
     selects extra -> mesa -> pestañas de niveles -> imagen. Captura red
     continua + screenshots + DOM.
  D) Deriva la plantilla del endpoint de resultados y la valida (3 mesas).
  E) DESCARGA MASIVA de las 4.193 mesas del padrón (0.7 req/s, backoff,
     checkpoint reanudable, imágenes {ubigeo}_{mesa}_{nro_acta}).
     Si el WAF reaparece a mitad: se PAUSA, te avisa, espera que lo resuelvas
     en la ventana y CONTINÚA (no pierde nada).

Uso (desde la raíz del repo):
    backend\\venv\\Scripts\\python.exe onpe_etl\\extract_auto.py [--max-mesas N]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import random
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import (CHECKPOINT, DEPARTAMENTO, DIR_IMAGENES, DIR_MUESTRAS,
                    DIR_RAW, ESPERA_CAPTCHA_SEG, ONPE_BASE, PADRON_CSV,
                    PAUSA_SEG, REINTENTOS, RUTA_ACTAS, TIMEOUT_SEG,
                    USER_AGENT, log)

from extract_actas import Checkpoint, cargar_padron

CAPTURAS: list[dict] = []
DIR_PANTALLAS = DIR_MUESTRAS / "pantallas"
DIR_PANTALLAS.mkdir(parents=True, exist_ok=True)
ARCHIVO_CAPTURAS = Path(__file__).parent / "data" / "capturas_auto.json"

TEXTO_NIVELES = ("REGIONAL", "GOBERNADOR", "CONSEJERO", "PROVINCIAL", "ALCALDE",
                 "DISTRITAL")
MARCAS_ORG = ("UNIDAD", "PARTIDO", "MOVIMIENTO", "ALIANZA", "FRENTE",
              "ORGANIZACION", "VAMOS", "SOMOS", "PODEMOS", "AVANZA",
              "TRADICION", "POPULAR")


# ---------------------------------------------------------------------------
# Grabadora de red (JSON completo; imágenes/PDF sólo URL)
# ---------------------------------------------------------------------------
def instalar_grabadora(context) -> None:
    async def on_response(resp):
        try:
            req = resp.request
            rt = req.resource_type
            if rt not in ("xhr", "fetch", "image", "media", "document"):
                return
            ctype = resp.headers.get("content-type", "")
            cuerpo = None
            if rt in ("xhr", "fetch") and "json" in ctype:
                try:
                    cuerpo = await resp.json()
                except Exception:
                    cuerpo = None
            if ("awswaf" in resp.url or "analytics.google" in resp.url
                    or "googletagmanager" in resp.url):
                return  # ruido del challenge y analítica: fuera
            CAPTURAS.append({
                "metodo": req.method,
                "url": resp.url,
                "post_data": req.post_data,
                "status": resp.status,
                "resource_type": rt,
                "content_type": ctype,
                "respuesta": cuerpo,
                "ts": time.time(),
            })
        except Exception:
            pass

    context.on("response", on_response)


async def pantalla(page, nombre: str) -> None:
    try:
        await page.screenshot(path=str(DIR_PANTALLAS / f"{nombre}.png"), full_page=True)
    except Exception:
        pass


async def volcar_dom(page, nombre: str) -> None:
    try:
        (DIR_MUESTRAS / f"dom_{nombre}.html").write_text(
            await page.content(), encoding="utf-8")
    except Exception:
        pass


def volcar_capturas() -> None:
    ARCHIVO_CAPTURAS.write_text(
        json.dumps(CAPTURAS, ensure_ascii=False, indent=1, default=str),
        encoding="utf-8")
    log(f"Capturas: {len(CAPTURAS)} -> {ARCHIVO_CAPTURAS.name}")


# ---------------------------------------------------------------------------
# Esperas: detección de CAPTCHA por DOM+ítulo y de app lista (mat-select)
# ---------------------------------------------------------------------------
SELECTORES_CAPTCHA = (
    "#captcha-container", "#captcha", "iframe[src*='awswaf']",
    "div[id*='captcha']", ".amzn-captcha-modal", "amzn-captcha",
)


async def _challenge_visible(page) -> bool:
    try:
        if "Human Verification" in await page.title():
            return True
    except Exception:
        pass
    for sel in SELECTORES_CAPTCHA:
        try:
            loc = page.locator(sel).first
            if await loc.count() and await loc.is_visible():
                return True
        except Exception:
            continue
    return False


async def _texto_body(page) -> str:
    """Texto visible de la página (diagnóstico legible para el humano/agent)."""
    try:
        return (await page.locator("body").inner_text())[:800]
    except Exception:
        return ""


def _log_texto(texto: str) -> None:
    destino = Path(__file__).parent / "data" / "muestras" / "texto_espera.log"
    with open(destino, "a", encoding="utf-8") as fh:
        fh.write(f"\n===== {time.strftime('%H:%M:%S')} =====\n{texto}\n")


async def _pagina_viva(page) -> bool:
    try:
        if page.is_closed():
            return False
        await page.evaluate("1")
        return True
    except Exception:
        return False


async def esperar_app(page, context, max_seg: int = 900) -> None:
    """Espera UNIFICADA con diagnóstico completo.

    * bring_to_front() periódico: la ventana de Firefox se trae al frente
      para que el humano la vea (puede abrirse detrás de otras ventanas).
    * Volcado del TEXTO de la página cada ~15 s a texto_espera.log.
    * Si la página se cierra (crash o cierre manual), se RECREA y reintenta.
    * Detecta el challenge por título, por DOM y por TEXTO visible.
    """
    log("Esperando la app (si aparece un CAPTCHA en Firefox, RESUÉLVELO; "
        "el script sigue solo).")
    texto_destino = Path(__file__).parent / "data" / "muestras" / "texto_espera.log"
    texto_destino.write_text("", encoding="utf-8")  # limpiar log de la sesión
    t0 = time.monotonic()
    ultimo_log = ultimo_frente = 0.0
    recreaciones = 0

    while time.monotonic() - t0 < max_seg:
        # 1) página viva (si murió, se recrea)
        if not await _pagina_viva(page):
            if recreaciones >= 3:
                raise TimeoutError("La ventana de Firefox se cerró varias veces; "
                                   "abortando (no cierres la ventana durante el proceso).")
            recreaciones += 1
            log(f"[aviso] la página murió; recreando (intento {recreaciones}/3)…")
            try:
                page = await context.new_page()
                await page.goto(f"{ONPE_BASE}{RUTA_ACTAS}",
                                wait_until="domcontentloaded", timeout=90_000)
                await page.bring_to_front()
            except Exception as exc:
                log(f"[aviso] recreación falló: {exc}")
                await asyncio.sleep(3)
                continue

        # 2) app lista
        if await _app_lista(page):
            log("App cargada y lista (selectores visibles).")
            return

        # 3) challenge por DOM / título / TEXTO
        texto = await _texto_body(page)
        tl = texto.lower()
        if (await _challenge_visible(page) or "human verification" in tl
                or "captcha" in tl or ("verificar" in tl and "robot" in tl)):
            await esperar_capcha_resuelto(page, " | " + primeras_lineas(texto, 60))
            continue

        # 4) diagnóstico: texto + screenshot + bring_to_front
        ahora = time.monotonic()
        if ahora - ultimo_log > 15:
            ultimo_log = ahora
            _log_texto(texto)
            await pantalla(page, f"espera_{int(ahora - t0)}s")
        if ahora - ultimo_frente > 60:
            ultimo_frente = ahora
            try:
                await page.bring_to_front()
            except Exception:
                pass
            log(f"  esperando app… ({int(ahora - t0)}s / máx {max_seg}s) "
                f"| en pantalla: {primeras_lineas(texto, 60)!r}")
        await asyncio.sleep(2)
    await pantalla(page, "timeout_app")
    await volcar_dom(page, "timeout_app")
    raise TimeoutError("La app no quedó lista; revisa pantallas/timeout_app.png "
                       "y data/muestras/texto_espera.log")


def primeras_lineas(texto: str, n: int = 90) -> str:
    plano = " / ".join(linea.strip() for linea in texto.splitlines()
                      if linea.strip())
    return plano[:n]


async def _app_lista(page) -> bool:
    try:
        return await page.locator("mat-select").first.is_visible()
    except Exception:
        return False


async def esperar_capcha_resuelto(page, aviso: str = "") -> None:
    """Espera a que el humano resuelva el challenge (overlay o página)."""
    log("=" * 62)
    log(f">>> CAPTCHA DETECTADO: resuélvelo TÚ en la ventana de Firefox. <<<{aviso}")
    log("=" * 62)
    estable = 0
    ultimo_aviso = 0.0
    while True:
        if not await _challenge_visible(page):
            estable += 1
            if estable >= 2:
                log("CAPTCHA superado. Continuando…")
                return
        else:
            estable = 0
            if time.monotonic() - ultimo_aviso > 20:
                ultimo_aviso = time.monotonic()
                log(">>> (sigue pendiente: resuelve el CAPTCHA en Firefox) <<<")
        await asyncio.sleep(2)


# ---------------------------------------------------------------------------
# Exploración automática de una rama
# ---------------------------------------------------------------------------
async def abrir_mat_select(page, formcontrolname: str):
    sel = f'mat-select[formcontrolname="{formcontrolname}"]'
    await page.wait_for_selector(sel, state="visible", timeout=30_000)
    await page.click(sel, timeout=10_000)
    await asyncio.sleep(1.5)
    await page.wait_for_selector("mat-option", state="visible", timeout=10_000)
    opciones = []
    for o in await page.locator("mat-option").all():
        try:
            txt = (await o.inner_text()).strip()
        except Exception:
            continue
        if txt and txt.upper() not in ("REGIÓN", "REGIÒN", "PROVINCIA", "DISTRITO",
                                       "LOCAL", "MESA"):
            opciones.append((txt, o))
    return opciones


async def elegir(opciones, *preferidos: str):
    if not opciones:
        raise RuntimeError("select sin opciones")
    for pref in preferidos:
        for txt, loc in opciones:
            if pref.upper() in txt.upper():
                return txt, loc
    return opciones[0]


async def explorar_rama(page) -> str:
    ops = await abrir_mat_select(page, "department")
    log(f"Departamentos visibles: {len(ops)}")
    txt, loc = await elegir(ops, DEPARTAMENTO)
    await loc.click()
    await asyncio.sleep(2.5)
    await pantalla(page, "01_departamento")
    log(f"Departamento seleccionado: {txt}")

    ops = await abrir_mat_select(page, "province")
    log(f"Provincias visibles: {len(ops)}: " + ", ".join(t for t, _ in ops[:10]))
    txt, loc = await elegir(ops, "AREQUIPA")
    await loc.click()
    await asyncio.sleep(2.5)
    await pantalla(page, "02_provincia")
    log(f"Provincia seleccionada: {txt}")

    ops = await abrir_mat_select(page, "district")
    log(f"Distritos visibles: {len(ops)}")
    txt, loc = await elegir(ops)  # primera opción real
    distrito = txt
    await loc.click()
    await asyncio.sleep(3)
    await pantalla(page, "03_distrito")
    await volcar_dom(page, "tras_distrito")
    log(f"Distrito seleccionado: {distrito}")

    # selects extra que aparezcan (local, etc.)
    for extra in ("local", "localvotacion", "venue", "mesa"):
        try:
            ops = await abrir_mat_select(page, extra)
            txt, loc = await elegir(ops)
            await loc.click()
            await asyncio.sleep(2.5)
            await pantalla(page, f"03b_{extra}")
            log(f"Select extra '{extra}': {txt}")
        except Exception:
            break

    await abrir_primera_acta(page)
    await click_niveles(page)
    await buscar_imagen(page)
    return distrito


async def abrir_primera_acta(page) -> None:
    for sel in ('button:has-text("Ver Acta")', 'a:has-text("Ver Acta")',
                'button:has-text("Ver")', 'a:has-text("Ver")',
                'button:has-text("Descargar")', 'a:has-text("Descargar")',
                'button:has-text("Acta")', 'a:has-text("Acta")',
                "table tbody tr td button", "table tbody tr",
                '[class*="mesa"]', '[class*="acta"]'):
        try:
            els = await page.locator(sel).all()
            if els:
                log(f"Mesa/acta localizada con: {sel} ({len(els)} elementos)")
                await els[0].click(timeout=8_000)
                await asyncio.sleep(3)
                await pantalla(page, "04_acta_abierta")
                await volcar_dom(page, "acta_detalle")
                log("Acta (o su equivalente) abierta.")
                return
        except Exception:
            continue
    log("[aviso] no encontré botón/fila de acta; continúo con lo capturado.")


async def click_niveles(page) -> None:
    hechos = 0
    for palabra in TEXTO_NIVELES:
        for sel in (f'[role="tab"]:has-text("{palabra}")',
                    f'button:has-text("{palabra}")',
                    f'a:has-text("{palabra}")',
                    f'div[class*="tab"]:has-text("{palabra}")'):
            try:
                loc = page.locator(sel).first
                if await loc.count() and await loc.is_visible():
                    await loc.click(timeout=5_000)
                    await asyncio.sleep(2)
                    hechos += 1
                    await pantalla(page, f"05_nivel_{hechos}_{palabra}")
                    break
            except Exception:
                continue
    log(f"Pestañas de nivel capturadas: {hechos}")


async def buscar_imagen(page) -> None:
    try:
        for img in await page.locator("img").all():
            try:
                w = await img.evaluate("el => el.naturalWidth || el.width")
                if w and int(w) > 300:
                    src = await img.get_attribute("src")
                    if src and "awswaf" not in src:
                        log(f"Imagen de acta: {src[:100]}")
                        await pantalla(page, "06_imagen_acta")
                        return
            except Exception:
                continue
    except Exception:
        pass
    for sel in ('a[href*=".pdf"]', 'button:has-text("Descargar")',
                'button:has-text("PDF")', 'a[href*="acta"]'):
        try:
            loc = page.locator(sel).first
            if await loc.count():
                await loc.click(timeout=5_000)
                await asyncio.sleep(3)
                await pantalla(page, "06_imagen_descarga")
                log("Descarga de imagen de acta disparada.")
                return
        except Exception:
            continue
    log("[aviso] sin imagen visible; el replay la intentará por URL.")


# ---------------------------------------------------------------------------
# Plantillas y replay
# ---------------------------------------------------------------------------
def _es_resultados(c: dict) -> bool:
    if not c.get("respuesta"):
        return False
    texto = json.dumps(c["respuesta"], ensure_ascii=False, default=str).lower()
    tiene_votos = any(k in texto for k in ("votos", "votacion", "totalvotos"))
    tiene_org = any(k in texto for k in MARCAS_ORG) or "organizacion" in texto
    return tiene_votos and tiene_org


def plantillas_candidatas(mesas_distrito: set[str]) -> list[dict]:
    vistos, out = set(), []
    for c in CAPTURAS:
        if not _es_resultados(c):
            continue
        if not any(m in c["url"] for m in mesas_distrito):
            continue
        clave = f"{c['metodo']} {c['url']}"
        if clave in vistos:
            continue
        vistos.add(clave)
        plantilla = c["url"]
        post = c.get("post_data")
        for m in mesas_distrito:
            plantilla = plantilla.replace(m, "{mesa}")
            if post:
                post = post.replace(m, "{mesa}")
        out.append({"metodo": c["metodo"], "url_plantilla": plantilla,
                    "url_original": c["url"], "post_data": post})
    return out


def materializar(plantilla: dict, mesa: str) -> tuple[str, str | None]:
    """URL y cuerpo POST con la mesa inyectada en ambas partes."""
    url = plantilla["url_plantilla"].replace("{mesa}", mesa)
    post = plantilla.get("post_data")
    if post:
        post = post.replace("{mesa}", mesa)
    return url, post


class Ritmo:
    def __init__(self):
        self._ultima = 0.0

    async def esperar(self):
        espera = PAUSA_SEG + random.uniform(0, PAUSA_SEG * 0.3)
        resto = espera - (time.monotonic() - self._ultima)
        if resto > 0:
            await asyncio.sleep(resto)
        self._ultima = time.monotonic()


async def pedir_json(request_ctx, ritmo: Ritmo, url: str, metodo: str,
                     post_data: str | None, page=None):
    """GET/POST con ritmo+backoff; si el WAF responde, espera al humano."""
    ultimo = None
    for intento in range(REINTENTOS + 1):
        await ritmo.esperar()
        try:
            resp = await request_ctx.fetch(
                url, method=metodo, data=post_data,
                headers={"User-Agent": USER_AGENT,
                         **({"Content-Type": "application/json"} if post_data else {})},
                timeout=TIMEOUT_SEG * 1000)
            texto = (await resp.text())[:300]
            if resp.status in (403, 405) or "Human Verification" in texto:
                if page is None:
                    return None, "WAF"
                log("El WAF volvió (descarga pausada).")
                await esperar_capcha_resuelto(page, " Luego la descarga continúa sola.")
                continue  # reintenta con la sesión renovada
            if resp.status >= 500:
                raise RuntimeError(f"HTTP {resp.status}")
            try:
                return await resp.json(), None
            except Exception:
                return None, "no-json"
        except Exception as exc:
            ultimo = exc
            await asyncio.sleep(2 ** intento + random.uniform(0, 1))
    return None, f"fallo-permanente: {ultimo}"


async def descargar_binario(request_ctx, ritmo: Ritmo, url: str, destino: Path):
    await ritmo.esperar()
    try:
        resp = await request_ctx.fetch(url, method="GET",
                                       headers={"User-Agent": USER_AGENT},
                                       timeout=TIMEOUT_SEG * 1000)
        if not resp.ok:
            return False
        cuerpo = await resp.body()
        if len(cuerpo) < 2000:
            return False
        destino.write_bytes(cuerpo)
        return True
    except Exception:
        return False


def detectar_imagen_plantilla(mesas_distrito: set[str]) -> str | None:
    for c in reversed(CAPTURAS):
        ct = (c.get("content_type") or "").lower()
        if c.get("resource_type") in ("image", "media") or "pdf" in ct:
            url = c["url"]
            if any(tok in url for tok in ("awswaf", ".js", ".css", ".svg", "favicon")):
                continue
            if any(m in url for m in mesas_distrito):
                plantilla = url
                for m in mesas_distrito:
                    plantilla = plantilla.replace(m, "{mesa}")
                return plantilla
    return None


async def descarga_masiva(request_ctx, page, plantilla: dict, padron: list[dict],
                           checkpoint: Checkpoint, max_mesas: int | None) -> None:
    ritmo = Ritmo()
    pendientes = [m for m in padron if checkpoint.pendiente(m["mesa"])]
    if max_mesas:
        pendientes = pendientes[:max_mesas]
    log(f"Descarga masiva: {len(pendientes)} mesas pendientes de {len(padron)} del padrón.")

    ok = errores = 0
    t0 = time.monotonic()
    for i, info in enumerate(pendientes, start=1):
        mesa, ubigeo = info["mesa"], info["ubigeo"]
        url, post = materializar(plantilla, mesa)
        dir_mesa = DIR_RAW / mesa
        try:
            dir_mesa.mkdir(parents=True, exist_ok=True)
            data, error = await pedir_json(request_ctx, ritmo, url,
                                           plantilla["metodo"], post, page=page)
            if error:
                errores += 1
                checkpoint.error(mesa, error)
                continue
            (dir_mesa / "auto.json").write_text(
                json.dumps(data, ensure_ascii=False, indent=1, default=str),
                encoding="utf-8")
            img_plantilla = plantilla.get("url_imagen")
            if img_plantilla:
                img_url = img_plantilla.replace("{mesa}", mesa)
                ext = ".pdf" if ".pdf" in img_url.lower() else ".jpg"
                destino = DIR_IMAGENES / f"{ubigeo}_{mesa}_{mesa}{ext}"
                if await descargar_binario(request_ctx, ritmo, img_url, destino):
                    (dir_mesa / "imagen.txt").write_text(destino.name)
            checkpoint.marcar(mesa)
            ok += 1
            if i % 10 == 0 or i == len(pendientes):
                vel = i / max(time.monotonic() - t0, 1)
                log(f"  {i}/{len(pendientes)} | {vel:.2f} mesa/s | "
                    f"ETA {(len(pendientes) - i) / max(vel, .01) / 60:.0f} min | ok {ok} err {errores}")
        except Exception as exc:
            errores += 1
            checkpoint.error(mesa, str(exc)[:200])
    log(f"Descarga masiva terminada: OK {ok} | errores {errores}")
    log(f"Checkpoint: {CHECKPOINT}")


# ---------------------------------------------------------------------------
# Principal
# ---------------------------------------------------------------------------
async def main() -> int:
    parser = argparse.ArgumentParser(description="Extracción automática ONPE")
    parser.add_argument("--max-mesas", type=int, default=None,
                        help="tope de mesas en la masiva (debug)")
    args = parser.parse_args()

    padron = cargar_padron()
    log(f"Padrón local: {len(padron)} mesas de Arequipa.")
    checkpoint = Checkpoint()

    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        browser = await p.firefox.launch(headless=False)
        context = await browser.new_context(user_agent=USER_AGENT,
                                            accept_downloads=True,
                                            viewport={"width": 1440, "height": 900})
        page = await context.new_page()
        instalar_grabadora(context)

        log(f"Abriendo {ONPE_BASE}{RUTA_ACTAS} …")
        await page.goto(f"{ONPE_BASE}{RUTA_ACTAS}", wait_until="domcontentloaded",
                        timeout=90_000)

        # A) CAPTCHA humano + espera unificada de la app (hasta 15 min)
        try:
            await page.bring_to_front()
        except Exception:
            pass
        await esperar_app(page, context, max_seg=900)

        # C) exploración automática
        log("EXPLORACIÓN AUTOMÁTICA: no toques nada salvo que el log lo pida.")
        distrito = ""
        try:
            distrito = await explorar_rama(page)
        except Exception as exc:
            log(f"[aviso] exploración parcial: {exc}")
        volcar_capturas()

        # C2) plantilla + smoke test
        mesas_distrito = {m["mesa"] for m in padron
                          if m["distrito"].strip().upper() == (distrito or "").upper()} \
            or {m["mesa"] for m in padron[:20]}
        log(f"Mesas de referencia (distrito {distrito or '?'}): {len(mesas_distrito)}")
        plantillas = plantillas_candidatas(mesas_distrito)
        if not plantillas:
            log("Sin plantilla derivable. Vuelco capturas+ pantallas para calibrar:")
            log(f"  {ARCHIVO_CAPTURAS} | {DIR_PANTALLAS}")
            await pantalla(page, "final_sin_plantilla")
            volcar_capturas()
            try:
                await browser.close()
            except Exception:
                pass
            return 1
        for pl in plantillas[:6]:
            log(f"  candidato: {pl['metodo']} {pl['url_plantilla'][:110]}")

        ritmo = Ritmo()
        elegida = None
        for pl in plantillas[:3]:
            muestra = sorted(mesas_distrito)[:3]
            aciertos = 0
            for mesa in muestra:
                url, post = materializar(pl, mesa)
                data, error = await pedir_json(context.request, ritmo, url,
                                               pl["metodo"], post, page=page)
                if error:
                    log(f"  smoke {mesa}: {error}")
                    break
                if _es_resultados({"respuesta": data}):
                    aciertos += 1
            if aciertos == len(muestra) == 3:
                elegida = pl
                break
        if elegida is None:
            log("Smoke test fallido. Vuelco todo para calibrar offline.")
            volcar_capturas()
            try:
                await browser.close()
            except Exception:
                pass
            return 1
        log("Smoke test OK (3 mesas).")

        elegida["url_imagen"] = detectar_imagen_plantilla(mesas_distrito)
        if elegida.get("url_imagen"):
            log(f"Imagen de acta: {elegida['url_imagen'][:100]}")

        # D) masiva
        await descarga_masiva(context.request, page, elegida, padron, checkpoint,
                              args.max_mesas)
        volcar_capturas()
        log("Listo. Calibrar parsers con data/capturas_auto.json -> load_database.py")
        try:
            await browser.close()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
