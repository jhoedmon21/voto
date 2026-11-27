"""Padrón tolerante a mesas y colegios nuevos publicados por la ONPE.

El padrón local (`venues` + `tables`) se armó con una foto de la ONPE. Si la
ONPE publica después una mesa o un colegio que no estaban —cosa normal en una
jornada: mesas creadas por aumento de electores, locales de última hora— el
sistema no debe rechazar el acta ni inventar el local.

Reglas:

* La fuente de verdad es el **espejo ONPE** (``onpe_actas``), nunca el número
  que teclea el usuario. Una mesa que la ONPE no publica no se crea.
* Una mesa nueva se cuelga de un colegio **existente** del mismo ubigeo. Si el
  ubigeo tiene varios colegios se desambigua con ``local_nombre``; si no se
  puede, se devuelve ``ambiguo`` y decide el llamador (no se adivina).
* Un colegio nuevo solo se crea desde la sincronización explícita
  (``app.sincronizar_onpe``), nunca como efecto colateral de registrar un acta.
  Se le estima la ubicación con el centro de los colegios ya conocidos del
  mismo distrito para que el mapa no lo mande al mar.
"""
from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.core.models import OnpeActa, Table, Venue
from app.core.orden_cedula import normalizar

logger = logging.getLogger(__name__)

# Centro urbano de Arequipa, último recurso si no hay ningún colegio conocido
# en el distrito ni en la provincia.
CENTRO_AREQUIPA = (-16.4090, -71.5375)


def _acta_onpe(db: Session, numero_mesa: str) -> OnpeActa | None:
    """Acta ONPE de referencia para una mesa (el ubigeo es el mismo en niveles)."""
    return (db.query(OnpeActa)
            .filter(OnpeActa.numero_mesa == numero_mesa)
            .order_by(OnpeActa.nivel.desc())
            .first())


def _coincide_local(venue: Venue, local_nombre: str | None) -> bool:
    if not local_nombre:
        return False
    return normalizar(venue.name) == normalizar(local_nombre)


def venue_para_mesa(db: Session, acta: OnpeActa) -> Venue | None:
    """Colegio existente al que pertenece la mesa, o None si no se puede saber."""
    if not acta.ubigeo:
        return None
    candidatos = db.query(Venue).filter(Venue.ubigeo == acta.ubigeo).all()
    if not candidatos:
        return None
    if acta.local_nombre:
        por_nombre = [v for v in candidatos if _coincide_local(v, acta.local_nombre)]
        if len(por_nombre) == 1:
            return por_nombre[0]
    # Un solo colegio en el distrito: no hay ambigüedad posible.
    if len(candidatos) == 1:
        return candidatos[0]
    return None


def obtener_o_crear_mesa(db: Session, numero_mesa: str) -> tuple[Table | None, str]:
    """Devuelve (mesa, estado).

    estados: ``existe`` | ``creada`` | ``sin_onpe`` | ``sin_colegio`` | ``ambiguo``
    """
    table = db.query(Table).filter(Table.numero_mesa == numero_mesa).first()
    if table is not None:
        return table, "existe"

    acta = _acta_onpe(db, numero_mesa)
    if acta is None:
        return None, "sin_onpe"

    venue = venue_para_mesa(db, acta)
    if venue is None:
        colegios = (db.query(Venue).filter(Venue.ubigeo == acta.ubigeo).count()
                    if acta.ubigeo else 0)
        return None, "ambiguo" if colegios else "sin_colegio"

    table = Table(
        numero_mesa=numero_mesa,
        venue_id=venue.id,
        # El padrón de la ONPE es el tope real de la regla R2.
        electores_habiles=acta.electores_habiles,
        processed=False,
        requires_review=False,
        status="pending",
    )
    db.add(table)
    db.flush()
    logger.info("mesa nueva desde ONPE: %s -> %s (%s)",
                numero_mesa, venue.name, venue.ubigeo)
    return table, "creada"


def detalle_error(estado: str, numero_mesa: str) -> str:
    """Mensaje para el cliente según por qué no se pudo resolver la mesa."""
    return {
        "sin_onpe": f"La mesa {numero_mesa} no está en el padrón ni figura en "
                    "la ONPE. Verifica el número.",
        "sin_colegio": f"La mesa {numero_mesa} figura en la ONPE, pero su "
                       "colegio aún no está en el padrón. Ejecuta la "
                       "sincronización con la ONPE.",
        "ambiguo": f"La mesa {numero_mesa} figura en la ONPE, pero no se puede "
                   "saber a qué colegio del distrito pertenece.",
    }.get(estado, f"No se pudo resolver la mesa {numero_mesa}.")


def _centro(db: Session, ubigeo: str) -> tuple[float, float]:
    """Ubicación aproximada: promedio de los colegios del distrito, luego de la
    provincia, luego el centro de Arequipa."""
    for filtro in (Venue.ubigeo == ubigeo,
                   Venue.ubigeo.like(f"{(ubigeo or '')[:4]}%")):
        filas = db.query(Venue.latitude, Venue.longitude).filter(filtro).all()
        if filas:
            return (sum(f[0] for f in filas) / len(filas),
                    sum(f[1] for f in filas) / len(filas))
    return CENTRO_AREQUIPA


def crear_colegio_desde_onpe(db: Session, acta: OnpeActa) -> Venue | None:
    """Crea el colegio que la ONPE reporta y aún no existe. Idempotente por
    (ubigeo, nombre normalizado)."""
    if not acta.ubigeo or not acta.local_nombre:
        return None
    existentes = db.query(Venue).filter(Venue.ubigeo == acta.ubigeo).all()
    for v in existentes:
        if _coincide_local(v, acta.local_nombre):
            return v
    lat, lon = _centro(db, acta.ubigeo)
    venue = Venue(
        name=acta.local_nombre.strip(),
        sector="ONPE",
        address="Ubicación por confirmar",
        latitude=lat,
        longitude=lon,
        ubigeo=acta.ubigeo,
        total_tables=0,
    )
    db.add(venue)
    db.flush()
    logger.info("colegio nuevo desde ONPE: %s (%s)", venue.name, venue.ubigeo)
    return venue


def detectar_nuevos(db: Session) -> dict:
    """Reporte de lo que la ONPE publica y el padrón local no tiene.

    No escribe nada: lo usan ``app.sincronizar_onpe`` (para decidir) y los
    paneles para avisar de que hay padrón por sincronizar.
    """
    mesas_locales = {n for (n,) in db.query(Table.numero_mesa).all()}
    locales_conocidos = {(v.ubigeo, normalizar(v.name))
                         for v in db.query(Venue).all()}

    mesas_nuevas: dict[str, dict] = {}
    colegios_nuevos: dict[tuple[str, str], dict] = {}
    for a in db.query(OnpeActa).all():
        if a.numero_mesa in mesas_locales:
            continue
        mesas_nuevas[a.numero_mesa] = {
            "numero_mesa": a.numero_mesa,
            "ubigeo": a.ubigeo,
            "local": a.local_nombre,
            "electores_habiles": a.electores_habiles,
        }
        if a.ubigeo and a.local_nombre:
            clave = (a.ubigeo, normalizar(a.local_nombre))
            if clave not in locales_conocidos:
                colegios_nuevos[clave] = {
                    "ubigeo": a.ubigeo, "nombre": a.local_nombre,
                }

    return {
        "mesas_nuevas": sorted(mesas_nuevas.values(),
                               key=lambda m: (m["ubigeo"] or "", m["numero_mesa"])),
        "colegios_nuevos": sorted(colegios_nuevos.values(),
                                  key=lambda c: (c["ubigeo"], c["nombre"])),
    }
