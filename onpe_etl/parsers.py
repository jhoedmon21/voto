"""Normalización de respuestas del portal ONPE -> modelo interno del ETL.

Diseño tolerante y fail-fast:
 * Las respuestas reales se descubren con discover_endpoints.py (muestras en
   data/muestras/). Como las formas exactas no se conocen hasta esa corrida,
   este módulo usa un mapeo HEURÍSTICO recursivo por alias de claves
   (camelCase / snake_case / español-ONPE).
 * Si un campo requerido no aparece, lanza MapeoPendiente y vuelca la
   respuesta completa a data/muestras/error_<hash>.json para calibrar el
   mapeo SIN perder el resto del lote (el extractor la captura y sigue).

Salida normalizada por (mesa, nivel):
  {
    "numero_mesa": "005174",
    "ubigeo": "040101",
    "nivel": "distrital",
    "estado_onpe": "CONTABILIZADA",
    "electores_habiles": 250,
    "total_votantes": 200,
    "blancos": 5, "nulos": 3, "impugnados": 2,
    "votos": [{"organizacion": "...", "votos": 85, "columna": 1}],
    "acta_pdf_url": "..." | None,
    "nro_acta": "..." | None,
  }
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from config import DIR_MUESTRAS, log


class MapeoPendiente(Exception):
    """La respuesta no matchea los alias conocidos: hay que calibrar el mapeo."""


# Alias de claves que la ONPE usa históricamente en sus SPAs (camel/snake).
AL_MESA = ("numero_mesa", "nro_mesa", "numeroMesa", "nroMesa", "mesa", "numeroMesaSufragio")
AL_ACTA = ("nro_acta", "nroActa", "numero_acta", "numeroActa", "acta", "codigoActa")
AL_ESTADO = ("estado", "estadoActa", "estado_acta", "descEstado", "descripcionEstado")
AL_ELECTORES = ("electores", "electoresHabiles", "electores_habiles", "totalElectores", "habilitados")
AL_VOTANTES = ("totalVotantes", "total_votantes", "votantes", "cantidadVotantes")
AL_BLANCOS = ("blancos", "votosBlancos", "votos_blancos", "totalBlancos")
AL_NULOS = ("nulos", "votosNulos", "votos_nulos", "totalNulos")
AL_IMPUGNADOS = ("impugnados", "votosImpugnados", "votos_impugnados", "totalImpugnados")
AL_ORG = ("organizacion", "organizacionPolitica", "organizacion_politica", "orgPolitica",
          "nombreOrganizacion", "agrupacion", "agrupacionPolitica", "partido")
AL_VOTOS_NUM = ("votos", "totalVotos", "total_votos", "cantidadVotos", "votacion")
AL_NIVEL = ("nivel", "tipoEleccion", "tipo_eleccion", "descTipoEleccion", "cargo", "proceso")
AL_IMG = ("urlActa", "url_acta", "imagenActa", "imagen", "pdf", "urlImagen", "rutaActa", "href")

_NIVEL_MAPA = {
    "regional": "regional", "consejero": "consejero", "consejeros": "consejero",
    "provincial": "provincial", "distrital": "distrital",
    "presidencial": "regional",  # si el portal usara nomenclatura GE; ERM usa los 4 de arriba
}


def quitar_tildes(t: str) -> str:
    import unicodedata
    n = unicodedata.normalize("NFKD", t or "")
    return "".join(c for c in n if not unicodedata.combining(c))


def normalizar_nivel(texto: str) -> str:
    t = quitar_tildes(str(texto or "")).strip().upper()
    for clave, valor in _NIVEL_MAPA.items():
        if clave.upper() in t:
            return valor
    raise MapeoPendiente(f"Nivel no reconocido: {texto!r}")


def normalizar_estado(texto: str) -> str:
    t = quitar_tildes(str(texto or "")).strip().upper()
    if "CONTABILIZADA" in t or "CONTABILIZADO" in t:
        return "CONTABILIZADA"
    if "OBSERVADA" in t or "OBSERVADO" in t:
        return "OBSERVADA"
    if "ANULADA" in t or "ANULADO" in t:
        return "ANULADA"
    if "ENVIADA" in t or "JEE" in t or "JURADO" in t:
        return "ENVIADA_A_JEE"
    if "PENDIENTE" in t or "EXTRAIDA" in t or "DIGITALIZADA" in t:
        return "EN_PROCESO"
    return t.replace(" ", "_") or "DESCONOCIDO"


def _entero(v) -> int | None:
    try:
        return int(float(str(v).replace(",", "").strip()))
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Búsqueda recursiva por alias
# ---------------------------------------------------------------------------
def _buscar(obj, *alias: str, _prof: int = 0):
    """DFS que devuelve el primer valor cuya clave (normalizada) matchee un alias."""
    if _prof > 12 or obj is None:
        return None
    if isinstance(obj, dict):
        norm = {quitar_tildes(k).lower().replace("_", "").replace(" ", ""): k for k in obj}
        for a in alias:
            clave = a.lower().replace("_", "")
            if clave in norm:
                return obj[norm[clave]]
        for v in obj.values():
            r = _buscar(v, *alias, _prof=_prof + 1)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = _buscar(v, *alias, _prof=_prof + 1)
            if r is not None:
                return r
    return None


def _lista_de_votos(obj, _prof: int = 0):
    """Encuentra la primera lista de dicts con (organización, votos)."""
    if _prof > 12 or obj is None:
        return None
    if isinstance(obj, list):
        if obj and all(isinstance(i, dict) for i in obj[:3]):
            muestra = json.dumps(obj[:3], ensure_ascii=False, default=str).lower()
            tiene_org = any(quitar_tildes(a).lower().replace("_", "") in muestra
                            for a in AL_ORG)
            tiene_num = any(a.lower().replace("_", "") in muestra for a in AL_VOTOS_NUM)
            if tiene_org and tiene_num:
                return obj
        for v in obj:
            r = _lista_de_votos(v, _prof + 1)
            if r:
                return r
    elif isinstance(obj, dict):
        for v in obj.values():
            r = _lista_de_votos(v, _prof + 1)
            if r:
                return r
    return None


def _volcar_muestra(nivel: str, raw) -> None:
    digest = hashlib.sha1(json.dumps(raw, ensure_ascii=False, default=str)
                          .encode()).hexdigest()[:10]
    destino = DIR_MUESTRAS / f"error_{nivel}_{digest}.json"
    destino.write_text(json.dumps(raw, ensure_ascii=False, indent=1, default=str),
                       encoding="utf-8")
    log(f"[parser] MapeoPendiente nivel={nivel}: muestra volcada en {destino}")


# ---------------------------------------------------------------------------
# API principal
# ---------------------------------------------------------------------------
def mapear_acta(raw, *, numero_mesa: str, ubigeo: str, nivel: str) -> dict:
    """Convierte la respuesta cruda de un (mesa, nivel) al modelo interno.

    `nivel` es el solicitado: si la respuesta trae su propio nivel y difiere,
    se reporta en `nivel_detectado` para auditar, pero se respeta el pedido.
    """
    try:
        votos_raw = _lista_de_votos(raw) or []
        if not votos_raw:
            raise MapeoPendiente("no se encontró lista de (organización, votos)")

        acta: dict = {
            "numero_mesa": numero_mesa,
            "ubigeo": ubigeo,
            "nivel": nivel,
            "estado_onpe": normalizar_estado(_buscar(raw, *AL_ESTADO) or "CONTABILIZADA"),
            "electores_habiles": _entero(_buscar(raw, *AL_ELECTORES)),
            "total_votantes": _entero(_buscar(raw, *AL_VOTANTES)),
            "blancos": _entero(_buscar(raw, *AL_BLANCOS)) or 0,
            "nulos": _entero(_buscar(raw, *AL_NULOS)) or 0,
            "impugnados": _entero(_buscar(raw, *AL_IMPUGNADOS)) or 0,
            "votos": [],
            "acta_pdf_url": None,
            "nro_acta": None,
            "nivel_detectado": None,
        }

        img = _buscar(raw, *AL_IMG)
        if isinstance(img, str) and (img.startswith("http") or img.startswith("/")):
            acta["acta_pdf_url"] = img
        nro = _buscar(raw, *AL_ACTA)
        if nro is not None:
            acta["nro_acta"] = str(nro)
        niv = _buscar(raw, *AL_NIVEL)
        if niv is not None:
            try:
                acta["nivel_detectado"] = normalizar_nivel(str(niv))
            except MapeoPendiente:
                acta["nivel_detectado"] = str(niv)

        for pos, item in enumerate(votos_raw, start=1):
            org = _buscar(item, *AL_ORG)
            num = _buscar(item, *AL_VOTOS_NUM)
            if org is None or num is None:
                raise MapeoPendiente(f"item de votos sin organización/votos: {item!r}")
            acta["votos"].append({
                "organizacion": str(org).strip(),
                "votos": _entero(num) or 0,
                "columna": _entero(_buscar(item, "columna", "posicion", "pos", "orden")) or pos,
            })
        return acta

    except MapeoPendiente as exc:
        _volcar_muestra(nivel, raw)
        raise MapeoPendiente(f"{exc} (mesa={numero_mesa}, nivel={nivel})") from exc
