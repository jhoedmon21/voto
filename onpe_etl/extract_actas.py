#!/usr/bin/env python
"""PASO 2 — Extracción masiva de resultados y actas de Arequipa.

Estrategia (respetuosa y reanudable):
 * La JERARQUÍA no se pide al portal: se recorre el padrón local
   (padron_arequipa_oficial.csv, 4.193 mesas reales de la ERM 2026) ya
   importado en el sistema. Con eso, las peticiones al portal se reducen
   a los resultados por mesa (y la imagen del acta si existe endpoint).
 * El CAPTCHA lo resuelve una PERSONA, una vez, al inicio; el script
   espera. Si el WAF vuelve a aparecer en cualquier momento, el script
   SE DETIENE, AVISA en consola y espera de nuevo (nunca lo evade).
 * Ritmo: 1 petición cada ONPE_PAUSA_SEG (defecto 1.5 s). Reintentos con
   backoff exponencial 2^n. Timeouts configurables. UA identificable.
 * Checkpoint por mesa en data/checkpoint.json: re-ejecutar continúa
   donde quedó, sin repetir mesas ya descargadas.

Salidas:
 * data/raw/{mesa}/{nivel}.json   — respuesta cruda + parse normalizado
 * data/raw/{mesa}/imagen.*       — imagen/PDF del acta
 * data/checkpoint.json           — progreso y errores

Uso (desde la raíz del repo):
    backend\\venv\\Scripts\\python.exe onpe_etl\\extract_actas.py [--desde 005174]
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import (CHECKPOINT, DEPARTAMENTO, DIR_IMAGENES, DIR_RAW, ENDPOINTS_CFG,
                    ESPERA_CAPTCHA_SEG, NIVELES, ONPE_BASE, PADRON_CSV, PAUSA_SEG,
                    REINTENTOS, RUTA_ACTAS, TIMEOUT_SEG, UBIGEO_DEPT, USER_AGENT, log)
from parsers import MapeoPendiente, mapear_acta

# ---------------------------------------------------------------------------
# Padrón local: jerarquía completa sin tocar el portal
# ---------------------------------------------------------------------------
def cargar_padron() -> list[dict]:
    """[(mesa, ubigeo, distrito, local_codigo, local_nombre)] desde el CSV oficial."""
    if not PADRON_CSV.exists():
        raise SystemExit(f"[error] Padrón no encontrado: {PADRON_CSV}\n"
                         "Genera primero onpe-scraper/data/onpe/erm2026/padron_arequipa_oficial.csv")
    mesas: list[dict] = []
    with open(PADRON_CSV, encoding="utf-8") as fh:
        for fila in csv.DictReader(fh):
            mesa = (fila.get("mesa") or "").strip()
            ub = (fila.get("ubigeo") or "").strip()
            if mesa and ub.startswith(UBIGEO_DEPT):
                mesas.append({
                    "mesa": mesa,
                    "ubigeo": ub,
                    "distrito": fila.get("distrito", ""),
                    "local_codigo": fila.get("local_codigo", ""),
                    "local_nombre": fila.get("local_nombre", ""),
                })
    return mesas


# ---------------------------------------------------------------------------
# Checkpoint atómico (reanudable)
# ---------------------------------------------------------------------------
class Checkpoint:
    def __init__(self) -> None:
        self.datos: dict = {"mesas_completadas": [], "errores": {}, "inicio": None}
        if CHECKPOINT.exists():
            try:
                self.datos = json.loads(CHECKPOINT.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                log("[checkpoint] corrupto; se reinicia el progreso.")
        self._hechas = set(self.datos["mesas_completadas"])

    def pendiente(self, mesa: str) -> bool:
        return mesa not in self._hechas

    def marcar(self, mesa: str) -> None:
        self._hechas.add(mesa)
        self.datos["mesas_completadas"] = sorted(self._hechas)
        self._volcar()

    def error(self, mesa: str, mensaje: str) -> None:
        self.datos["errores"][mesa] = mensaje[:300]
        self._volcar()

    def _volcar(self) -> None:
        tmp = CHECKPOINT.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.datos, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(CHECKPOINT)  # atómico: nunca queda a medias


# ---------------------------------------------------------------------------
# Sesión ONPE (Playwright + reintentos + stop-on-captcha)
# ---------------------------------------------------------------------------
class SesionOnpe:
    def __init__(self, context, cfg_endpoints: dict) -> None:
        self.context = context
        self.page = None
        self.cfg = cfg_endpoints
        self._ultima = 0.0

    async def ritmo(self) -> None:
        """Máximo 1 petición cada PAUSA_SEG (+jitter), siempre."""
        espera = PAUSA_SEG + random.uniform(0, PAUSA_SEG * 0.3)
        delta = espera - (time.monotonic() - self._ultima)
        if delta > 0:
            await asyncio.sleep(delta)
        self._ultima = time.monotonic()

    async def _esperar_capcha(self, pagina) -> None:
        """Si el WAF reaparece: avisar y esperar resolución humana."""
        log("=" * 62)
        log("DETENIDO: el CAPTCHA/WAF volvió a aparecer.")
        log("Resuélvelo TÚ en la ventana del navegador para continuar.")
        log("=" * 62)
        for _ in range(ESPERA_CAPTCHA_SEG // 2):
            try:
                titulo = await pagina.title()
            except Exception:
                titulo = ""
            if "Human Verification" not in titulo:
                log("CAPTCHA resuelto; reanudando extracción.")
                return
            await asyncio.sleep(2)
        raise TimeoutError("CAPTCHA no resuelto; cierra y reanuda luego (checkpoint intacto).")

    async def pedir(self, url: str, metodo: str = "GET", cuerpo: dict | None = None,
                    binario: bool = False):
        """GET/POST con ritmo, reintentos exponenciales y detección de WAF."""
        ultimo_error = None
        for intento in range(REINTENTOS + 1):
            await self.ritmo()
            try:
                resp = await self.context.request.fetch(
                    url,
                    method=metodo,
                    data=json.dumps(cuerpo) if cuerpo else None,
                    headers={"User-Agent": USER_AGENT,
                             "Content-Type": "application/json"} if cuerpo else {"User-Agent": USER_AGENT},
                    timeout=TIMEOUT_SEG * 1000,
                )
                if resp.status in (403, 405) or (await resp.text())[:400].lstrip().startswith("<!DOCTYPE html>Human"):
                    await self._esperar_capcha(self.page)
                    continue
                if resp.status >= 500:
                    raise RuntimeError(f"HTTP {resp.status}")
                return resp
            except Exception as exc:  # red, timeout, 5xx
                ultimo_error = exc
                pausa = 2 ** intento + random.uniform(0, 1)
                log(f"  reintento {intento + 1}/{REINTENTOS} tras {pausa:.1f}s: {exc}")
                await asyncio.sleep(pausa)
        raise RuntimeError(f"Fallo permanente ({ultimo_error})")


# ---------------------------------------------------------------------------
# Resolución de endpoints (placeholders {mesa}, {ubigeo}, {nivel})
# ---------------------------------------------------------------------------
def _resolver(cfg: dict, **vals) -> tuple[str, str, dict | None]:
    url = cfg["url_patron"]
    for k, v in vals.items():
        url = url.replace("{" + k + "}", str(v))
    if any("{" in url for _ in [0]) and re_placeholders(url):
        raise SystemExit(f"[error] La URL aún tiene placeholders sin resolver: {url}\n"
                         "Edita data/endpoints.json con los valores correctos.")
    metodo = cfg.get("metodo", "GET").upper()
    cuerpo = cfg.get("cuerpo_post")
    if isinstance(cuerpo, dict):
        cuerpo = {k: (str(v).format(**vals) if isinstance(v, str) else v) for k, v in cuerpo.items()}
    return url, metodo, cuerpo


def re_placeholders(url: str) -> bool:
    import re
    return bool(re.search(r"\{(mesa|ubigeo|nivel|id)\}", url))


# ---------------------------------------------------------------------------
# Extracción por mesa
# ---------------------------------------------------------------------------
async def extraer_mesa(sesion: SesionOnpe, mesa_info: dict, niveles: tuple[str, ...]) -> dict:
    mesa, ubigeo = mesa_info["mesa"], mesa_info["ubigeo"]
    dir_mesa = DIR_RAW / mesa
    dir_mesa.mkdir(parents=True, exist_ok=True)
    resumen: dict = {"mesa": mesa, "ubigeo": ubigeo, "niveles": {}, "imagen": None}

    # --- resultados por nivel ----------------------------------------------
    cfg_res = sesion.cfg.get("resultado_mesa")
    if not cfg_res:
        raise SystemExit("[error] data/endpoints.json sin 'resultado_mesa'. "
                         "Ejecuta antes discover_endpoints.py y ajusta el borrador.")
    for nivel in niveles:
        url, metodo, cuerpo = _resolver(cfg_res, mesa=mesa, ubigeo=ubigeo, nivel=nivel)
        resp = await sesion.pedir(url, metodo, cuerpo)
        try:
            raw = await resp.json()
        except Exception:
            raw = {"_texto": (await resp.text())[:20_000]}

        (dir_mesa / f"{nivel}.json").write_text(
            json.dumps(raw, ensure_ascii=False, indent=1, default=str), encoding="utf-8")

        try:
            normalizado = mapear_acta(raw, numero_mesa=mesa, ubigeo=ubigeo, nivel=nivel)
        except MapeoPendiente as exc:
            log(f"[{mesa}] nivel={nivel}: mapeo pendiente ({exc}); continúa.")
            normalizado = {"numero_mesa": mesa, "ubigeo": ubigeo, "nivel": nivel,
                           "estado_onpe": "MAPEO_PENDIENTE", "votos": []}
        resumen["niveles"][nivel] = normalizado

    # --- imagen / PDF del acta --------------------------------------------
    cfg_img = sesion.cfg.get("imagen_acta")
    if cfg_img and cfg_img.get("url_patron"):
        try:
            url, metodo, cuerpo = _resolver(cfg_img, mesa=mesa, ubigeo=ubigeo)
            resp = await sesion.pedir(url, metodo, cuerpo)
            if resp.ok:
                cuerpo_bin = await resp.body()
                ctype = resp.headers.get("content-type", "")
                if len(cuerpo_bin) > 2000 and ("image" in ctype or "pdf" in ctype):
                    ext = ".pdf" if "pdf" in ctype else ".jpg"
                    nro_acta = next(
                        (n.get("nro_acta") for n in resumen["niveles"].values() if n.get("nro_acta")),
                        mesa,
                    )
                    destino = DIR_IMAGENES / f"{ubigeo}_{mesa}_{nro_acta}{ext}"
                    destino.write_bytes(cuerpo_bin)
                    resumen["imagen"] = str(destino.name)
        except Exception as exc:
            log(f"[{mesa}] imagen no descargada: {exc}")

    return resumen


# ---------------------------------------------------------------------------
# Principal
# ---------------------------------------------------------------------------
async def main() -> int:
    parser = argparse.ArgumentParser(description="Extracción ONPE Arequipa (ERM 2026)")
    parser.add_argument("--desde", default=None, help="n° de mesa desde el cual empezar (debug)")
    parser.add_argument("--solo", action="append", default=None,
                        help="procesar sólo estas mesas (repetible, debug)")
    parser.add_argument("--max", type=int, default=None, help="tope de mesas (debug)")
    parser.add_argument("--niveles", default=",".join(NIVELES),
                        help="subconjunto: regional,consejero,provincial,distrital")
    args = parser.parse_args()
    niveles = tuple(n.strip() for n in args.niveles.split(",") if n.strip())

    if not ENDPOINTS_CFG.exists():
        raise SystemExit("[error] Falta data/endpoints.json. Ejecuta primero:\n"
                         "  backend\\venv\\Scripts\\python.exe onpe_etl\\discover_endpoints.py")
    cfg_endpoints = json.loads(ENDPOINTS_CFG.read_text(encoding="utf-8"))

    padron = cargar_padron()
    if args.solo:
        padron = [m for m in padron if m["mesa"] in set(args.solo)]
    if args.desde:
        padron = [m for m in padron if m["mesa"] >= args.desde]
    if args.max:
        padron = padron[:args.max]

    checkpoint = Checkpoint()
    pendientes = [m for m in padron if checkpoint.pendiente(m["mesa"])]
    log(f"Padrón: {len(padron)} mesas en alcance | ya completadas: "
        f"{len(padron) - len(pendientes)} | pendientes: {len(pendientes)}")

    if not pendientes:
        log("Nada pendiente. Ejecuta load_database.py y validate_results.py.")
        return 0

    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        browser = await p.firefox.launch(headless=False)  # visible: el humano resuelve WAF
        context = await browser.new_context(user_agent=USER_AGENT, accept_downloads=True)
        sesion = SesionOnpe(context, cfg_endpoints)
        sesion.page = await context.new_page()

        log(f"Abriendo {ONPE_BASE}{RUTA_ACTAS}…")
        await sesion.page.goto(f"{ONPE_BASE}{RUTA_ACTAS}", wait_until="domcontentloaded",
                               timeout=90_000)
        await sesion._esperar_capcha(sesion.page)  # primera resolución humana
        await asyncio.sleep(3)

        log("Extrayendo (puedes cerrar el navegador para abortar; el checkpoint conserva lo hecho)…")
        hechas = errores = mapeo_pendiente = 0
        t0 = time.monotonic()
        try:
            for i, mesa_info in enumerate(pendientes, start=1):
                mesa = mesa_info["mesa"]
                try:
                    res = await extraer_mesa(sesion, mesa_info, niveles)
                    checkpoint.marcar(mesa)
                    hechas += 1
                    if any(n.get("estado_onpe") == "MAPEO_PENDIENTE" for n in res["niveles"].values()):
                        mapeo_pendiente += 1
                    if i % 10 == 0 or i == len(pendientes):
                        vel = i / max(time.monotonic() - t0, 1)
                        rest = (len(pendientes) - i) / max(vel, 0.01) / 60
                        log(f"  {i}/{len(pendientes)} mesas | {vel:.2f} mesa/s | "
                            f"ETA {rest:.0f} min | errores {errores}")
                except KeyboardInterrupt:
                    raise
                except Exception as exc:
                    errores += 1
                    checkpoint.error(mesa, str(exc))
                    log(f"[{mesa}] ERROR: {exc}")
        except KeyboardInterrupt:
            log("Interrumpido. El checkpoint quedó intacto; re-ejecuta para continuar.")
        except Exception as exc:
            if "Target" in type(exc).__name__ or "closed" in str(exc).lower():
                log("Navegador cerrado por el usuario. El checkpoint quedó intacto;")
                log("re-ejecuta extract_actas.py para continuar donde quedó.")
            else:
                log(f"Abortado por error: {exc}")

        log("=" * 62)
        log(f"Extracción terminada: {hechas} OK | {errores} errores | "
            f"{mapeo_pendiente} con mapeo pendiente (ver data/muestras/)")
        log(f"Checkpoint: {CHECKPOINT}")
        try:
            await browser.close()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
