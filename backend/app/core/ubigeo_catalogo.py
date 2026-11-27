"""Catálogo oficial de ubigeo — Región Arequipa (8 provincias, 109 distritos).

Generado desde ``backend/sql/seed_ubigeo_arequipa.sql`` (INEI). No editar
a mano: regenerar con ``temp/opencode/gen_catalogo.py``.
"""
from __future__ import annotations

# (ubigeo INEI, provincia, distrito)
DISTRITOS: list[tuple[str, str, str]] = [
    ("040101", "AREQUIPA", "AREQUIPA"),
    ("040102", "AREQUIPA", "ALTO SELVA ALEGRE"),
    ("040103", "AREQUIPA", "CAYMA"),
    ("040104", "AREQUIPA", "CERRO COLORADO"),
    ("040105", "AREQUIPA", "CHARACATO"),
    ("040106", "AREQUIPA", "CHIGUATA"),
    ("040107", "AREQUIPA", "JACOBO HUNTER"),
    ("040108", "AREQUIPA", "LA JOYA"),
    ("040109", "AREQUIPA", "MARIANO MELGAR"),
    ("040110", "AREQUIPA", "MIRAFLORES"),
    ("040111", "AREQUIPA", "MOLLEBAYA"),
    ("040112", "AREQUIPA", "PAUCARPATA"),
    ("040113", "AREQUIPA", "POCSI"),
    ("040114", "AREQUIPA", "POLOBAYA"),
    ("040115", "AREQUIPA", "QUEQUEÑA"),
    ("040116", "AREQUIPA", "SABANDIA"),
    ("040117", "AREQUIPA", "SACHACA"),
    ("040118", "AREQUIPA", "SAN JUAN DE SIGUAS"),
    ("040119", "AREQUIPA", "SAN JUAN DE TARUCANI"),
    ("040120", "AREQUIPA", "SANTA ISABEL DE SIGUAS"),
    ("040121", "AREQUIPA", "SANTA RITA DE SIGUAS"),
    ("040122", "AREQUIPA", "SOCABAYA"),
    ("040123", "AREQUIPA", "TIABAYA"),
    ("040124", "AREQUIPA", "UCHUMAYO"),
    ("040125", "AREQUIPA", "VITOR"),
    ("040126", "AREQUIPA", "YANAHUARA"),
    ("040127", "AREQUIPA", "YARABAMBA"),
    ("040128", "AREQUIPA", "YURA"),
    ("040129", "AREQUIPA", "JOSE LUIS BUSTAMANTE Y RIVERO"),
    ("040201", "CAMANA", "CAMANA"),
    ("040202", "CAMANA", "JOSE MARIA QUIMPER"),
    ("040203", "CAMANA", "MARIANO NICOLAS VALCARCEL"),
    ("040204", "CAMANA", "MARISCAL CACERES"),
    ("040205", "CAMANA", "NICOLAS DE PIEROLA"),
    ("040206", "CAMANA", "OCOÑA"),
    ("040207", "CAMANA", "QUILCA"),
    ("040208", "CAMANA", "SAMUEL PASTOR"),
    ("040301", "CARAVELI", "CARAVELI"),
    ("040302", "CARAVELI", "ACARI"),
    ("040303", "CARAVELI", "ATICO"),
    ("040304", "CARAVELI", "ATIQUIPA"),
    ("040305", "CARAVELI", "BELLA UNION"),
    ("040306", "CARAVELI", "CAHUACHO"),
    ("040307", "CARAVELI", "CHALA"),
    ("040308", "CARAVELI", "CHAPARRA"),
    ("040309", "CARAVELI", "HUANUHUANU"),
    ("040310", "CARAVELI", "JAQUI"),
    ("040311", "CARAVELI", "LOMAS"),
    ("040312", "CARAVELI", "QUICACHA"),
    ("040313", "CARAVELI", "YAUCA"),
    ("040401", "CASTILLA", "APLAO"),
    ("040402", "CASTILLA", "ANDAGUA"),
    ("040403", "CASTILLA", "AYO"),
    ("040404", "CASTILLA", "CHACHAS"),
    ("040405", "CASTILLA", "CHILCAYMARCA"),
    ("040406", "CASTILLA", "CHOCO"),
    ("040407", "CASTILLA", "HUANCARQUI"),
    ("040408", "CASTILLA", "MACHAGUAY"),
    ("040409", "CASTILLA", "ORCOPAMPA"),
    ("040410", "CASTILLA", "PAMPACOLCA"),
    ("040411", "CASTILLA", "TIPAN"),
    ("040412", "CASTILLA", "UÑON"),
    ("040413", "CASTILLA", "URACA"),
    ("040414", "CASTILLA", "VIRACO"),
    ("040501", "CAYLLOMA", "CHIVAY"),
    ("040502", "CAYLLOMA", "ACHOMA"),
    ("040503", "CAYLLOMA", "CABANACONDE"),
    ("040504", "CAYLLOMA", "CALLALLI"),
    ("040505", "CAYLLOMA", "CAYLLOMA"),
    ("040506", "CAYLLOMA", "COPORAQUE"),
    ("040507", "CAYLLOMA", "HUAMBO"),
    ("040508", "CAYLLOMA", "HUANCA"),
    ("040509", "CAYLLOMA", "ICHUPAMPA"),
    ("040510", "CAYLLOMA", "LARI"),
    ("040511", "CAYLLOMA", "LLUTA"),
    ("040512", "CAYLLOMA", "MACA"),
    ("040513", "CAYLLOMA", "MADRIGAL"),
    ("040514", "CAYLLOMA", "SAN ANTONIO DE CHUCA"),
    ("040515", "CAYLLOMA", "SIBAYO"),
    ("040516", "CAYLLOMA", "TAPAY"),
    ("040517", "CAYLLOMA", "TISCO"),
    ("040518", "CAYLLOMA", "TUTI"),
    ("040519", "CAYLLOMA", "YANQUE"),
    ("040520", "CAYLLOMA", "MAJES"),
    ("040601", "CONDESUYOS", "CHUQUIBAMBA"),
    ("040602", "CONDESUYOS", "ANDARAY"),
    ("040603", "CONDESUYOS", "CAYARANI"),
    ("040604", "CONDESUYOS", "CHICHAS"),
    ("040605", "CONDESUYOS", "IRAY"),
    ("040606", "CONDESUYOS", "RIO GRANDE"),
    ("040607", "CONDESUYOS", "SALAMANCA"),
    ("040608", "CONDESUYOS", "YANAQUIHUA"),
    ("040701", "ISLAY", "MOLLENDO"),
    ("040702", "ISLAY", "COCACHACRA"),
    ("040703", "ISLAY", "DEAN VALDIVIA"),
    ("040704", "ISLAY", "ISLAY"),
    ("040705", "ISLAY", "MEJIA"),
    ("040706", "ISLAY", "PUNTA DE BOMBON"),
    ("040801", "LA UNION", "COTAHUASI"),
    ("040802", "LA UNION", "ALCA"),
    ("040803", "LA UNION", "CHARCANA"),
    ("040804", "LA UNION", "HUAYNACOTAS"),
    ("040805", "LA UNION", "PAMPAMARCA"),
    ("040806", "LA UNION", "PUYCA"),
    ("040807", "LA UNION", "QUECHUALLA"),
    ("040808", "LA UNION", "SAYLA"),
    ("040809", "LA UNION", "TAURIA"),
    ("040810", "LA UNION", "TOMEPAMPA"),
    ("040811", "LA UNION", "TORO"),
]

PROVINCIAS: list[str] = sorted({p for _, p, _ in DISTRITOS})

DISTRITOS_POR_PROVINCIA: dict[str, list[tuple[str, str]]] = {}
for _u, _p, _d in DISTRITOS:
    DISTRITOS_POR_PROVINCIA.setdefault(_p, []).append((_u, _d))

UBIGEO_PROVINCIA: dict[str, str] = {u: p for u, p, _ in DISTRITOS}

UBIGEO_DISTRITO: dict[str, str] = {u: d for u, _, d in DISTRITOS}

# Nombres para mostrar (el seed oficial va en mayúsculas sin tildes).
PROVINCIA_NOMBRE: dict[str, str] = {
    "AREQUIPA": "Arequipa",
    "CAMANA": "Camaná",
    "CARAVELI": "Caravelí",
    "CASTILLA": "Castilla",
    "CAYLLOMA": "Caylloma",
    "CONDESUYOS": "Condesuyos",
    "ISLAY": "Islay",
    "LA UNION": "La Unión",
}

# ===========================================================================
#  Resolucion ONPE (RENIEC) -> INEI por NOMBRE
# ===========================================================================
#  La ONPE publica sus actas con ``idUbigeo`` en codigo **RENIEC**, no INEI:
#  para Quequena devuelve 40112, mientras el INEI (y este catalogo) la tiene
#  en 040115. Los codigos NO son comparables; lo que si coincide es el
#  ``ubigeoNivel03`` que trae la propia acta.
#
#  Por eso el cruce de mesas se hace por NOMBRE (PROYECTO.md: "el padron ONPE
#  viene en RENIEC; el importador resuelve por nombre") y nunca por codigo.
#  Intentar igualar 40112 con 040115 daria cero coincidencias y, peor, haria
#  parecer que las mesas no existen cuando si existen.

import unicodedata


def _norm(texto: str) -> str:
    """Mayusculas, sin tildes y sin signos: para comparar nombres."""
    s = unicodedata.normalize("NFKD", str(texto or ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.replace("\u2019", "'")
    return " ".join(s.upper().replace("-", " ").replace(".", " ").split())


# Indice inverso: nombre de distrito normalizado -> ubigeo INEI.
UBIGEO_POR_NOMBRE_DISTRITO: dict[str, str] = {}
for _u, _p, _d in DISTRITOS:
    UBIGEO_POR_NOMBRE_DISTRITO.setdefault(_norm(_d), _u)

# Indice por (provincia, distrito), para desambiguar nombres repetidos.
UBIGEO_POR_PROVINCIA_Y_DISTRITO: dict[tuple[str, str], str] = {}
for _u, _p, _d in DISTRITOS:
    UBIGEO_POR_PROVINCIA_Y_DISTRITO.setdefault((_norm(_p), _norm(_d)), _u)


def ubigeo_inei_por_distrito(nombre_distrito: str,
                             nombre_provincia: str | None = None) -> str | None:
    """Nombre de distrito de la ONPE -> ubigeo INEI. ``""`` si no se reconoce.

    Con provincia se desambigua (hay distritos homonimos entre provincias).
    """
    if nombre_provincia:
        clave = (_norm(nombre_provincia), _norm(nombre_distrito))
        if clave in UBIGEO_POR_PROVINCIA_Y_DISTRITO:
            return UBIGEO_POR_PROVINCIA_Y_DISTRITO[clave]
    return UBIGEO_POR_NOMBRE_DISTRITO.get(_norm(nombre_distrito), "")


def ubigeo_inei_por_ubigeo_onpe(id_ubigeo_onpe, nombres=()) -> str:
    """`idUbigeo` de la ONPE (RENIEC) -> INEI, usando los nombres del acta.

    La ONPE manda ademas ``ubigeoNivel01/02/03`` (AREQUIPA / AREQUIPA /
    QUEQUENA), que es lo unico comparable con nuestro padron. Si por lo que sea
    no vienen, se cae a la busqueda por nombre de distrito y, en ultimo termino,
    se devuelve "" para que el cruce NO se dé por bueno por error.
    """
    n1, n2, n3 = (list(nombres) + [None, None, None])[:3]
    cod = ubigeo_inei_por_distrito(n3, n2)
    if cod:
        return cod
    cod = ubigeo_inei_por_distrito(n1)
    if cod:
        return cod
    # Sin nombres NO se inventa nada: los codigos RENIEC e INEI no son
    # comparables y "arreglarlo" por aritmetica devuelve un ubigeo de 7
    # digitos que no existe. Para el caso sin nombres esta el mapa explicito
    # RENIEC -> INEI (`ubigeo_reniec`), construido con `ubigeos/distritos`.
    return ""

# Mapa explicito RENIEC(ONPE) -> INEI. Se llena con lo que publica la ONPE en
# `ubigeos/distritos`: los 4 primeros digitos (departamento+provincia) SI son
# iguales en ambos esquemas, el distrito NO. Se carga desde
# ``onpe-scraper/data/mapa_ubigeos_reniec.json`` si existe.
def cargar_mapa_reniec(ruta) -> dict[str, str]:
    """Carga INEI -> RENIEC desde el JSON que deja `cargar_resumen_arequipa.py`."""
    import json
    from pathlib import Path as _P

    try:
        datos = json.loads(_P(ruta).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    mapa = {}
    for k, v in (datos.get("inei_a_reniec") or {}).items():
        if k and v:
            mapa[str(k)] = str(v)
    return mapa


def resolver_ubigeo_onpe(id_ubigeo_onpe, mapa_reniec: dict[str, str] | None = None) -> str:
    """`idUbigeo` RENIEC de la ONPE -> INEI, usando el mapa cargado."""
    if not mapa_reniec:
        return ""
    cod = str(id_ubigeo_onpe or "").strip()
    if not cod:
        return ""
    for v in mapa_reniec.values():
        if str(v) == cod:
            return next(k for k, vv in mapa_reniec.items() if vv == v)
    return ""
