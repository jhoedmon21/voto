"""Llaves y normalización del importador de resultados de la ONPE.

Funciones puras, sin dependencias: las usan el importador
(``app.importar_onpe_actas``), el comparador (``app/routers/onpe.py``) y los
tests. Decide la única fuente de verdad del mapeo nivel ↔ candidate_type.

* ``numero_mesa``: la ONPE suele publicar el número de mesa con guion o con
  prefijo (p. ej. ``A-023001``). Nuestro padrón real (``app/seed_padron_real.py``)
  guarda mesas sin guion (``"023001"``). Aquí solo se normaliza mecánicamente
  (mayúsculas, sin guion/espacios); el cruce fino contra el padrón vive en el
  importador.
* ``nivel`` → ``candidate_type``: regional→regional (gobernador, ubigeo 040000),
  provincial→provincial, distrital→district, consejero→consejero.
* ``organizacion``: la fila guarda el texto ONPE tal cual; la normalización
  ES SOLO llave de comparación (ubigeo + ``party`` normalizado, verificado con
  ``sort_order``).
* ``ubigeo``: siempre INEI de 6 dígitos (04xxxx para Arequipa).
* ``hash_origen``: SHA-1 del renglón normalizado para detectar cambios entre
  tirajes de la misma acta.
"""
from __future__ import annotations

import hashlib
import unicodedata

# ---------------------------------------------------------------------------
# Niveles (única fuente de verdad del mapeo; fuera de alcance: ninguno)
# ---------------------------------------------------------------------------

NIVEL_A_CANDIDATE_TYPE = {
    "regional": "regional",
    "provincial": "provincial",
    "distrital": "district",
    "consejero": "consejero",
}

NIVELES = tuple(NIVEL_A_CANDIDATE_TYPE)

# Estados normalizados que puede publicar la ONPE por acta.
ESTADO_ONPE_VALIDOS = ("CONTABILIZADA", "OBSERVADA", "ANULADA", "ENVIADA_A_JEE")

_ESTADOS_ALIASES = {
    "CONTABILIZADA": "CONTABILIZADA",
    "CONTABILIZADO": "CONTABILIZADA",
    "ORDINARIA": "CONTABILIZADA",
    "NORMAL": "CONTABILIZADA",
    "OBSERVADA": "OBSERVADA",
    "OBSERVADO": "OBSERVADA",
    "ANULADA": "ANULADA",
    "ANULADO": "ANULADA",
    "EXCLUIDA": "ANULADA",
    "ENVIADA A JEE": "ENVIADA_A_JEE",
    "ENVIADA_JEE": "ENVIADA_A_JEE",
    "ENVIADO A JEE": "ENVIADA_A_JEE",
}


def quitar_acentos(texto: str) -> str:
    """NFKD y quita marcas de acento (para comparar con/sin tilde)."""
    sin = unicodedata.normalize("NFKD", texto)
    return "".join(ch for ch in sin if not unicodedata.combining(ch))


def normalizar_numero_mesa(bruto: str) -> str:
    """Llave de mesa: MAYÚSCULAS y sin guion ni espacios.

    ``"023001"`` → ``"023001"``; ``"A-023001"`` → ``"A023001"``. Si el tramo
    final debe mapear a la mesa del padrón local, lo decide el importador por
    cruce contra ``tables.numero_mesa``, no esta función.
    """
    s = quitar_acentos((bruto or "").strip().upper())
    return s.replace(" ", "").replace("-", "")


def normalizar_nivel(bruto: str) -> str:
    """Acepta variantes publicadas y devuelve el nivel canónico (``""`` desconocido)."""
    s = quitar_acentos((bruto or "").strip().lower())
    if s in ("regional", "gore", "gobernador"):
        return "regional"
    if s in ("provincial", "alcalde provincial"):
        return "provincial"
    if s in ("distrital", "district", "alcalde distrital", "distrito"):
        return "distrital"
    if s in ("consejero", "consejero regional", "cre"):
        return "consejero"
    return ""


def normalizar_estado_onpe(bruto: str) -> str:
    """Devuelve uno de ``ESTADO_ONPE_VALIDOS`` (``""`` si no se reconoce)."""
    s = quitar_acentos((bruto or "").strip().upper())
    return _ESTADOS_ALIASES.get(s, "")


def normalizar_organizacion(bruto: str) -> str:
    """Llave DE COMPARACIÓN de organizaciones: mayúsculas, sin acentos,
    separadores comunes (``, - / |``) convertidos en espacio, conectores
    vacíos fuera. Ej.: ``FUERZA AREQUIPEÑA - FARENA`` → ``FUERZA AREQUIPENA FARENA``.
    """
    s = quitar_acentos(str(bruto or "")).upper()
    for sep in (",", "-", "/", "|", "\t"):
        s = s.replace(sep, " ")
    palabras = [p for p in s.split() if p and p not in ("Y", "O", "DE", "LA", "EL", "LOS", "LAS")]
    return " ".join(palabras)


def hash_origen(*partes: object) -> str:
    """SHA-1 de las partes para detectar cambios del mismo acta entre tirajes."""
    crudo = "|".join(str(p) for p in partes)
    return hashlib.sha1(crudo.encode("utf-8")).hexdigest()


def es_ubigeo_arequipa(ubigeo: str) -> bool:
    """Arequipa = ubigeo INEI 04xxxx (objetivo de la consigna)."""
    u = str(ubigeo or "").strip()
    return len(u) == 6 and u.startswith("04")
