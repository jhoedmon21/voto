#!/usr/bin/env python
"""Extracción del portal resultadoelectoral.onpe.gob.pe (presentacion-backend).

Descubre en sesión 2026-10-09 (Paso 1 con navegador real):
  * GET /presentacion-backend/actas?pagina=N&tamanio=100&idAmbitoGeografico=1&idUbigeo={distrito}
      → {data: {totalRegistros, totalPaginas, content: [{id, idMesa, codigoMesa,
        idUbigeo, idEleccion, descripcionEstadoActa, numeroCopia}]}}
      idUbigeo SOLO acepta ubigeo de DISTRITO (6 dígitos, sin el 0 inicial:
      040109 → 40109). Elecciones: 1=Regional 2=Consejero 3=Prov. 4=Distrital.
  * GET /presentacion-backend/actas/{id}   (id = idMesa|ubigeo6|eleccion)
      → detalle con detalle:[{descripcion, nVotos, nPosicion, ...}] (incluye
      filas VOTOS NULOS / EN BLANCO / IMPUGNADOS), totales y archivos (PDFs).

El WAF de AWS exige la cookie aws-waf-token + cabeceras completas del
navegador (una petición con cabeceras mínimas recibe 202). La sesión vive en
data/.waf_sesion.json ({cookie, ua}) y se refresca desde el navegador abierto
en el portal (el challenge se auto-resuelve allí); ante 202 el script re-lee
el archivo y espera resolución.

Estrategia respetuosa: 1 petición cada ~1 s (+jitter), reintentos con
backoff, checkpoint atómico reanudable por fase:
  * fase "listas":  por distrito → data/portal/listas_arequipa.json
  * fase "detalles": por acta → data/raw/{mesa}/{nivel}.json (formato que
    parsers.mapear_acta re-parsea; la carga usa load_database.py igualmente)

Uso (desde la raíz del repo):
    backend\\venv\\Scripts\\python.exe onpe_etl\\extract_portal.py --fase listas
    backend\\venv\\Scripts\\python.exe onpe_etl\\extract_portal.py --fase detalles
    backend\\venv\\Scripts\\python.exe onpe_etl\\extract_portal.py --fase todas --max-detalles 10
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import DIR_DATA, DIR_RAW, UBIGEO_DEPT, log

DIR_PORTAL = DIR_DATA / "portal"
DIR_PORTAL.mkdir(parents=True, exist_ok=True)
LISTAS = DIR_PORTAL / "listas_arequipa.json"
CHECKPOINT = DIR_PORTAL / "checkpoint.json"
SESION = DIR_DATA / ".waf_sesion.json"
UBIGEOS_CAT = DIR_DATA / "ubigeos_v1.json"

BASE = "https://resultadoelectoral.onpe.gob.pe"
ACTAS_LISTA = BASE + "/presentacion-backend/actas?pagina={pagina}&tamanio=100&idAmbitoGeografico=1&idUbigeo={ubigeo}"
ACTA_DETALLE = BASE + "/presentacion-backend/actas/{id}"

PAUSA_SEG = float(__import__("os").environ.get("ONPE_PAUSA_PORTAL_SEG", "1.5"))
JITTER = 0.25
REINTENTOS_202 = 5          # (referencial) la espera real la limita ESPERA_TOTAL_202
ESPERA_TOTAL_202 = 12 * 3600  # espera cookie fresca indefinidamente (reanuda solo)

ELECCION_A_NIVEL = {1: "regional", 2: "consejero", 3: "provincial", 4: "distrital"}

# ---------------------------------------------------------------------------
# Sesión WAF: cookie + cabeceras completas del navegador (obligatorio)
# ---------------------------------------------------------------------------
def cabeceras() -> dict:
    ses = json.loads(SESION.read_text(encoding="utf-8"))
    return {
        "User-Agent": ses["ua"],
        "Cookie": ses["cookie"],
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip, deflate, br",
        "Referer": BASE + "/main/actas",
        "Origin": BASE,
        "Sec-Fetch-Dest": "empty", "Sec-Fetch-Mode": "cors", "Sec-Fetch-Site": "same-origin",
        "sec-ch-ua": '"Chromium";v="146", "Not-A.Brand";v="24"',
        "sec-ch-ua-mobile": "?0", "sec-ch-ua-platform": '"Windows"',
    }


def pedir(url: str, metodo: str = "GET") -> dict | bytes | None:
    """GET con ritmo, backoff ante 202/429/5xx y re-lectura de sesión WAF.

    Ante 202 (token WAF vencido) espera y relee data/.waf_sesion.json hasta
    ESPERA_TOTAL_202; si no aparece cookie fresca, aborta reanudable.
    """
    intento = 0
    t_primer_202: float | None = None
    while True:
        time.sleep(PAUSA_SEG + random.uniform(0, JITTER))
        req = urllib.request.Request(url, headers=cabeceras(), method=metodo)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                crudo = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    import gzip
                    crudo = gzip.decompress(crudo)
                ctype = r.headers.get("Content-Type", "")
                if "json" in ctype:
                    return json.loads(crudo.decode("utf-8"))
                return crudo
        except urllib.error.HTTPError as e:
            if e.code in (202, 429) or e.code >= 500:
                t_primer_202 = t_primer_202 or time.monotonic()
                if time.monotonic() - t_primer_202 > ESPERA_TOTAL_202:
                    log("SIN COOKIE FRESCA tras esperar; abre el navegador en el "
                        "portal, refresca data/.waf_sesion.json y re-ejecuta (checkpoint intacto).")
                    raise SystemExit(2)
                pausa = min(30 * (intento + 1), 300)
                intento += 1
                log(f"  [{e.code}] token WAF vencido; espera {pausa}s y relee "
                    f"data/.waf_sesion.json (intento {intento})")
                time.sleep(pausa)
                continue
            raise
        except Exception as exc:
            intento += 1
            if intento > 6:
                raise
            log(f"  error de red ({exc}); reintento {intento}")
            time.sleep(2 ** intento)


# ---------------------------------------------------------------------------
# Checkpoint atómico
# ---------------------------------------------------------------------------
class Checkpoint:
    def __init__(self) -> None:
        self.datos: dict = {"listas_hechas": [], "detalles_hechos": []}
        if CHECKPOINT.exists():
            try:
                self.datos = json.loads(CHECKPOINT.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                log("[checkpoint] corrupto; se reinicia.")
        self._listas = set(self.datos["listas_hechas"])
        self._detalles = set(self.datos["detalles_hechos"])

    def lista_hecha(self, ubigeo: str) -> bool:
        return ubigeo in self._listas

    def marcar_lista(self, ubigeo: str) -> None:
        self._listas.add(ubigeo)
        self._volcar()

    def detalle_hecho(self, id_acta: int) -> bool:
        return id_acta in self._detalles

    def marcar_detalle(self, id_acta: int) -> None:
        self._detalles.add(id_acta)
        if len(self._detalles) % 25 == 0:
            self._volcar()

    def _volcar(self) -> None:
        self.datos["listas_hechas"] = sorted(self._listas)
        self.datos["detalles_hechos"] = sorted(self._detalles)
        tmp = CHECKPOINT.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.datos), encoding="utf-8")
        tmp.replace(CHECKPOINT)


# ---------------------------------------------------------------------------
# Normalización del detalle → formato que parsers.mapear_acta re-parsea
# ---------------------------------------------------------------------------
_ESPECIALES = (
    (r"VOTO(S)?\s+EN\s+BLANCO", "blancos"),
    (r"VOTO(S)?\s+NULOS?", "nulos"),
    (r"VOTO(S)?\s+IMPUGNADOS?", "impugnados"),
)


def normalizar_estado(texto: str) -> str:
    import unicodedata
    t = "".join(c for c in unicodedata.normalize("NFKD", str(texto or ""))
                if not unicodedata.combining(c)).strip().upper()
    if "CONTABILIZAD" in t:
        return "CONTABILIZADA"
    if "OBSERVAD" in t:
        return "OBSERVADA"
    if "ANULAD" in t or "EXCLUID" in t:
        return "ANULADA"
    if "JEE" in t or "ENVIAD" in t:
        return "ENVIADA_A_JEE"
    return t.replace(" ", "_") or "DESCONOCIDO"


def detalle_a_acta(det: dict, entrada_lista: dict) -> dict:
    """Convierte el JSON del portal al diccionario normalizado del ETL.

    Las claves imitan los alias de parsers.py (estado, totalVotantes,
    electoresHabiles, votos=[{organizacion, votos, columna}]) para que
    load_database.py los re-parse tal cual.
    """
    mesa = (entrada_lista.get("codigoMesa") or det.get("codigoMesa") or "").strip()
    ubigeo = f"{int(entrada_lista['idUbigeo']):06d}"
    nivel = ELECCION_A_NIVEL[int(entrada_lista["idEleccion"])]

    blancos = nulos = impugnados = 0
    votos = []
    for item in det.get("detalle") or []:
        desc = str(item.get("descripcion") or "").strip()
        num = item.get("nVotos") or 0
        campo = next((c for patron, c in _ESPECIALES if re.search(patron, desc.upper())), None)
        if campo:
            if campo == "blancos":
                blancos = num
            elif campo == "nulos":
                nulos = num
            else:
                impugnados = num
            continue
        if desc:
            votos.append({"organizacion": desc, "votos": num,
                          "columna": item.get("nPosicion")})

    return {
        "numero_mesa": mesa,
        "ubigeo": ubigeo,
        "nivel": nivel,
        "idEleccion": entrada_lista["idEleccion"],
        "idActaOnpe": entrada_lista["id"],
        "estado": normalizar_estado(det.get("descripcionEstadoActa")
                                    or entrada_lista.get("descripcionEstadoActa")),
        "electoresHabiles": det.get("totalElectoresHabiles"),
        "totalVotantes": det.get("totalVotosEmitidos"),
        "blancos": blancos,
        "nulos": nulos,
        "impugnados": impugnados,
        "votos": votos,
        "localVotacion": det.get("nombreLocalVotacion"),
        "numeroCopia": entrada_lista.get("numeroCopia"),
        "participacion": det.get("porcentajeParticipacionCiudadana"),
        "archivos": [a.get("nombre") for a in (det.get("archivos") or [])],
    }


# ---------------------------------------------------------------------------
# Fases
# ---------------------------------------------------------------------------
def ubigeos_distritos() -> list[dict]:
    cat = json.loads(UBIGEOS_CAT.read_text(encoding="utf-8"))
    salida = []
    for e in cat:
        u = e.get("c_ubigeo") or ""
        if (u.startswith(UBIGEO_DEPT) and len(u) == 6 and not u.endswith("00")
                and e.get("c_departamento") == "AREQUIPA"):
            salida.append({"ubigeo": u, "nombre": e.get("c_distrito")})
    salida.sort(key=lambda x: x["ubigeo"])
    return salida


def fase_listas(cp: Checkpoint, solo: str | None) -> None:
    listas = json.loads(LISTAS.read_text(encoding="utf-8")) if LISTAS.exists() else []
    indice = {e["id"]: e for e in listas}
    distritos = ubigeos_distritos()
    if solo:
        distritos = [d for d in distritos if d["ubigeo"].startswith(solo)]
    log(f"Fase LISTAS: {len(distritos)} distritos | ya hechos: "
        f"{len([d for d in distritos if cp.lista_hecha(d['ubigeo'])])}")
    for i, d in enumerate(distritos, 1):
        if cp.lista_hecha(d["ubigeo"]):
            continue
        total_paginas, total_reg = 1, 0
        pagina = 0
        nuevas = 0
        while pagina < total_paginas:
            j = pedir(ACTAS_LISTA.format(pagina=pagina, ubigeo=str(int(d["ubigeo"]))))
            data = (j or {}).get("data") or {}
            total_paginas = data.get("totalPaginas") or 0
            total_reg = data.get("totalRegistros") or total_reg
            for e in data.get("content") or []:
                if e.get("id") not in indice:
                    entrada = {k: e.get(k) for k in
                               ("id", "idMesa", "codigoMesa", "idUbigeo", "idEleccion",
                                "descripcionEstadoActa", "numeroCopia")}
                    entrada["distrito"] = d["nombre"]
                    indice[e["id"]] = entrada
                    nuevas += 1
            pagina += 1
        cp.marcar_lista(d["ubigeo"])
        listas = sorted(indice.values(), key=lambda x: x["id"])
        tmp = LISTAS.with_suffix(".tmp")
        tmp.write_text(json.dumps(listas, ensure_ascii=False), encoding="utf-8")
        tmp.replace(LISTAS)
        log(f"  [{i}/{len(distritos)}] {d['nombre']} ({d['ubigeo']}): "
            f"{total_reg} actas (+{nuevas} nuevas)")
    log(f"Listas completas: {len(indice)} actas en {LISTAS}")


def fase_detalles(cp: Checkpoint, max_detalles: int | None, desde_id: int | None) -> None:
    if not LISTAS.exists():
        raise SystemExit("[error] No existe listas_arequipa.json; corre --fase listas.")
    listas = json.loads(LISTAS.read_text(encoding="utf-8"))
    pendientes = [e for e in listas
                  if not cp.detalle_hecho(e["id"])
                  and (desde_id is None or e["id"] >= desde_id)]
    log(f"Fase DETALLES: {len(listas)} actas | ya hechas: {len(listas) - len(pendientes)} "
        f"| pendientes: {len(pendientes)}")
    if max_detalles:
        pendientes = pendientes[:max_detalles]
    errores = 0
    t0 = time.monotonic()
    for i, entrada in enumerate(pendientes, 1):
        id_acta = entrada["id"]
        try:
            det = pedir(ACTA_DETALLE.format(id=id_acta))
            if not isinstance(det, dict) or not det.get("data"):
                log(f"[{id_acta}] sin data; se voltea a checkpoint como hecha-vacía")
                cp.marcar_detalle(id_acta)
                continue
            acta = detalle_a_acta(det["data"], entrada)
            dir_mesa = DIR_RAW / acta["numero_mesa"]
            dir_mesa.mkdir(parents=True, exist_ok=True)
            (dir_mesa / f"{acta['nivel']}.json").write_text(
                json.dumps(acta, ensure_ascii=False, indent=1), encoding="utf-8")
            cp.marcar_detalle(id_acta)
        except SystemExit:
            raise
        except Exception as exc:
            errores += 1
            log(f"[{id_acta}] ERROR: {exc}")
            if errores > 50:
                log("Demasiados errores; aborta (checkpoint intacto).")
                raise SystemExit(3)
        if i % 25 == 0 or i == len(pendientes):
            vel = i / max(time.monotonic() - t0, 1)
            resta = (len(pendientes) - i) / max(vel, 0.01) / 3600
            log(f"  {i}/{len(pendientes)} detalles | {vel:.2f}/s | ETA {resta:.1f} h | errores {errores}")
    cp._volcar()
    log("Detalles terminados.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Extracción del portal ONPE (presentacion-backend)")
    parser.add_argument("--fase", choices=["listas", "detalles", "todas"], default="todas")
    parser.add_argument("--solo-ubigeo", default=None, help="prefijo de ubigeo (p. ej. 040109)")
    parser.add_argument("--max-detalles", type=int, default=None, help="tope de detalles (debug)")
    parser.add_argument("--desde-id", type=int, default=None, help="detalle desde este id (debug)")
    args = parser.parse_args()

    cp = Checkpoint()
    if args.fase in ("listas", "todas"):
        fase_listas(cp, args.solo_ubigeo)
    if args.fase in ("detalles", "todas"):
        fase_detalles(cp, args.max_detalles, args.desde_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
