"""Ámbito de visibilidad de los resultados (segunda vuelta).

Las lecturas de `/api/sv` no pueden devolver siempre toda la región: un
coordinador de local responde por sus colegios y un coordinador distrital por
su distrito. El ámbito se resuelve aquí, **en el servidor**, y cada consulta de
cómputo lo aplica *antes* de agregar: filtrar después de sumar escondería filas
y dejaría los totales de toda la región a la vista.

Reglas (jerarquía del esquema: SUPER_ADMIN → COORD_PROVINCIAL →
COORD_DISTRITAL/RESPONSABLE_DISTRITAL → COORD_LOCAL → DELEGADO_MESA):

* roles globales .......... sin restricción (``None``)
* COORD_LOCAL ............. sólo los locales que coordina (``venues.coordinador_id``)
* PERSONERO / DELEGADO .... sólo los locales de sus mesas asignadas
* resto ................... su alcance territorial por prefijo de ubigeo

Un ámbito con listas vacías no ve nada: es el caso de una cuenta territorial a
la que le falta el alcance, y es preferible a mostrarle toda la región. En
particular, un coordinador de local sin colegio a cargo **no** hereda el
distrito: su responsabilidad son sus locales, y ver el distrito entero sería
justo lo que este ámbito evita.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import false, or_, select
from sqlalchemy.orm import Session

from app.core.auth import alcance_ubigeos, es_rol_global
from app.core.models import AsignacionPersonero, Table, Usuario, Venue
from app.core.models_sv import SvActa
from app.core.ubigeo_catalogo import (PROVINCIA_NOMBRE, UBIGEO_DISTRITO,
                                     UBIGEO_PROVINCIA)

# Sólo ven los colegios donde tienen mesas asignadas.
ROLES_SOLO_MESAS = ("PERSONERO", "DELEGADO_MESA")
# El coordinador de local manda en sus colegios, no en el distrito entero.
ROLES_LOCAL = ("COORD_LOCAL",)


def _prefijo(ubigeo: str) -> str:
    """Prefijo jerárquico de un ubigeo: 040100 → 0401, 040000 → 04."""
    limpio = (ubigeo or "").rstrip("0")
    return limpio if len(limpio) >= 2 else (ubigeo or "")


@dataclass(frozen=True)
class Ambito:
    """Filtro territorial ya resuelto para un usuario.

    ``None`` en un campo significa «no restringir por ese criterio»; una tupla
    vacía significa «no hay nada visible». Los dos casos no son lo mismo.
    """

    ubigeos: tuple[str, ...] | None = None
    venues: tuple[int, ...] | None = None

    # -- consultas ---------------------------------------------------------
    def actas(self, proceso_id: int):
        """Subconsulta con los ids de acta visibles en el proceso."""
        return self.filtrar_actas(
            select(SvActa.id).where(SvActa.proceso_id == proceso_id)
        )

    def filtrar_actas(self, q):
        """Aplica el ámbito a una consulta sobre ``sv_actas``."""
        if self.venues is not None:
            if not self.venues:
                return q.where(false())
            mesas = select(Table.id).where(Table.venue_id.in_(self.venues))
            return q.where(SvActa.mesa_id.in_(mesas))
        if self.ubigeos is not None:
            if not self.ubigeos:
                return q.where(false())
            return q.where(
                or_(*[SvActa.ubigeo.like(f"{p}%") for p in self.ubigeos])
            )
        return q

    def filtrar_venues(self, q):
        """Aplica el ámbito a una consulta sobre ``venues`` (padrón)."""
        if self.venues is not None:
            return q.where(Venue.id.in_(self.venues)) if self.venues else q.where(false())
        if self.ubigeos is not None:
            if not self.ubigeos:
                return q.where(false())
            return q.where(
                or_(*[Venue.ubigeo.like(f"{p}%") for p in self.ubigeos])
            )
        return q

    def permite_ubigeo(self, ubigeo: str) -> bool:
        """¿El usuario puede ver este distrito? (fichas puntuales)."""
        if self.venues is None and self.ubigeos is None:
            return True
        if self.ubigeos is not None:
            return any((ubigeo or "").startswith(p) for p in self.ubigeos)
        return bool(self.venues)

    def permite_venue(self, venue: Venue | None) -> bool:
        if venue is None:
            return True
        if self.venues is not None:
            return venue.id in self.venues
        return self.permite_ubigeo(venue.ubigeo or "")

    @property
    def vacio(self) -> bool:
        if self.venues is not None:
            return not self.venues
        return self.ubigeos is not None and not self.ubigeos


def ambito_de(db: Session, usuario: Usuario | None) -> Ambito | None:
    """Resuelve el ámbito de un usuario. ``None`` = ve todo el sistema."""
    if usuario is None or es_rol_global(usuario):
        return None

    rol = usuario.rol or ""

    if rol in ROLES_SOLO_MESAS:
        venues = [
            v for (v,) in db.query(Table.venue_id)
            .join(AsignacionPersonero, AsignacionPersonero.mesa_id == Table.id)
            .filter(AsignacionPersonero.usuario_id == usuario.id)
            .distinct()
            .all()
        ]
        return Ambito(venues=tuple(v for v in venues if v is not None))

    if rol in ROLES_LOCAL:
        venues = [
            v for (v,) in db.query(Venue.id)
            .filter(Venue.coordinador_id == usuario.id)
            .all()
        ]
        # Sin colegio asignado devuelve un ámbito vacío: no ve la región ni el
        # distrito, y la pantalla lo explica en vez de mostrar ceros opacos.
        return Ambito(venues=tuple(venues))

    prefijos = tuple(sorted({_prefijo(u) for u in alcance_ubigeos(usuario)}))
    return Ambito(ubigeos=prefijos)


def describir_ambito(db: Session, usuario: Usuario | None) -> dict:
    """Etiqueta legible del ámbito activo, para que la pantalla lo declare.

    Un coordinador ve totales distintos de los de la sala general y debe saber
    por qué: el encabezado dice exactamente qué territorio está mirando.
    """
    if usuario is None or es_rol_global(usuario):
        return {"alcance": "TOTAL", "etiqueta": "Toda la región Arequipa",
                "locales": None, "ubigeos": []}

    rol = usuario.rol or ""
    if rol in ROLES_LOCAL:
        nombres = [n for (n,) in db.query(Venue.name)
                   .filter(Venue.coordinador_id == usuario.id)
                   .order_by(Venue.name).all()]
        if not nombres:
            return {"alcance": "SIN_LOCAL", "locales": 0, "ubigeos": [],
                    "etiqueta": "Sin colegio asignado todavía"}
        etiqueta = (nombres[0] if len(nombres) == 1
                    else f"{len(nombres)} colegios a tu cargo")
        return {"alcance": "LOCALES", "locales": len(nombres),
                "locales_nombres": nombres, "ubigeos": [], "etiqueta": etiqueta}

    prefijos = sorted({_prefijo(u) for u in alcance_ubigeos(usuario)})
    if not prefijos:
        return {"alcance": "SIN_ALCANCE", "locales": None, "ubigeos": [],
                "etiqueta": "Sin distrito asignado todavía"}
    if len(prefijos) == 1 and len(prefijos[0]) == 6:
        nombre = UBIGEO_DISTRITO.get(prefijos[0], prefijos[0])
        return {"alcance": "DISTRITO", "locales": None, "ubigeos": prefijos,
                "etiqueta": f"Distrito de {nombre}"}
    if len(prefijos) == 1 and len(prefijos[0]) == 4:
        crudo = UBIGEO_PROVINCIA.get(f"{prefijos[0]}00", "")
        nombre = PROVINCIA_NOMBRE.get(crudo, crudo.title()
                                      or f"Provincia {prefijos[0]}")
        return {"alcance": "PROVINCIA", "locales": None, "ubigeos": prefijos,
                "etiqueta": f"Provincia de {nombre}"}
    return {"alcance": "TERRITORIO", "locales": None, "ubigeos": prefijos,
            "etiqueta": f"{len(prefijos)} territorios asignados"}
