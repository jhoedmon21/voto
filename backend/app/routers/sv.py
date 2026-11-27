"""API de la SEGUNDA VUELTA REGIONAL — Arequipa 2026.

Diseño de acceso, alineado con la naturaleza pública del escrutinio:

* **Lectura pública** (`GET`): resultados, avance, actas y mapa. La ONPE
  publica el cómputo en abierto; la sala de cómputo del partido no puede ser
  menos transparente.
* **Escritura autenticada** (`POST`): sólo un usuario con sesión puede
  registrar o rectificar un acta. La rectificación de un acta ya contabilizada
  queda además restringida a SUPER_ADMIN / DIGITADOR_GLOBAL y auditada.

Todas las respuestas del cómputo se calculan al vuelo sobre actas
CONTABILIZADAS (ver `services/sv_computo.py`).
"""
from __future__ import annotations

import csv
import io
import json
import logging
import tempfile
import uuid
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import (APIRouter, Depends, File, HTTPException, Query, Request,
                    UploadFile)
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import String, case, cast, func, or_
from sqlalchemy.orm import Session

from app.core.auth import (alcance_ubigeos, es_rol_global, usuario_actual,
                           venues_en_alcance)
from app.services.sv_scope import ambito_de, describir_ambito
from app.core.config import settings
from app.core.database import get_db
from app.core.models import (ROLES_GLOBALES, AsignacionPersonero,
                             CheckinPersonero, Table, Usuario,
                             UsuarioAlcance, Venue)
from app.core.models_sv import (ESTADOS_ACTA_SV, SvActa, SvAuditoria,
                                SvCandidato, SvProceso, SvVoto)
from app.services import consulta_dni as consulta_dni_svc
from app.services import reporte_personeros as rep_personeros
from app.services import sv_computo as comp
from app.services.image_processing import estandarizar_imagen
from app.services.sv_validator import validar_acta_sv

router = APIRouter(prefix="/api/sv", tags=["segunda-vuelta"])

logger = logging.getLogger(__name__)

ROLES_RECTIFICACION = ("SUPER_ADMIN", "DIGITADOR_GLOBAL")
# Quién puede ver la cobertura de personeros (incluye correos del equipo).
ROLES_VER_PERSONEROS = ROLES_GLOBALES + (
    "COORD_PROVINCIAL", "RESPONSABLE_DISTRITAL", "COORD_LOCAL")
# Quién puede dar de alta cuentas de personero (los coordinadores, dentro de su
# alcance; los roles globales, en cualquier distrito de Arequipa).
ROLES_REGISTRAN_PERSONEROS = ROLES_GLOBALES + (
    "COORD_PROVINCIAL", "RESPONSABLE_DISTRITAL")
# A cargo de quiénes están los personeros: el responsable natural es el
# coordinador del territorio donde el personero trabaja.
ROLES_RESPONSABLE_TERRITORIAL = (
    "COORD_PROVINCIAL", "RESPONSABLE_DISTRITAL", "COORD_LOCAL")
# Quién puede quedar a cargo de un colegio: los roles de coordinación y,
# además, los personeros que trabajan en ese local. El día de la jornada el
# que abre la puerta es el personero, no siempre un coordinador territorial.
ROLES_COORDINAN_LOCAL = ROLES_RESPONSABLE_TERRITORIAL + ("PERSONERO",)
# Cuentas que aparecen en el registro del equipo de campo: el personero de mesa
# y el coordinador de local que se da de alta en la misma pantalla.
ROLES_EQUIPO_CAMPO = ("PERSONERO", "COORD_LOCAL")
# Desempate cuando dos coordinadores cubren el mismo distrito: manda el de
# ámbito más cercano al personero.
ORDEN_ROL_RESPONSABLE = {
    "RESPONSABLE_DISTRITAL": 3, "COORD_LOCAL": 2, "COORD_PROVINCIAL": 1}
# Estados que cuentan como personero activo en una mesa.
ESTADOS_PERSONERO_ACTIVO = ("ASIGNADO", "CONFIRMADO", "PRESENTE")


# ---------------------------------------------------------------------------
# Esquemas
# ---------------------------------------------------------------------------
class SvMesaIn(BaseModel):
    """Alta de una mesa que el padrón descargado no trae (mesa observada en campo)."""
    numero_mesa: str = Field(..., min_length=1, max_length=10)
    ubigeo: str = Field(..., min_length=6, max_length=6)
    local: str = Field(..., min_length=2, max_length=200)
    # Opcional: no se conocen los electores hábiles de cada mesa (el padrón
    # descargado no los publica). Se deja en blanco sin bloquear el alta.
    electores_habiles: int | None = Field(default=None, ge=0, le=5000)
    sector: str | None = Field(default=None, max_length=100)
    direccion: str | None = Field(default=None, max_length=240)
    # Local ya existente del distrito; si falta, se busca por nombre o se crea.
    venue_id: int | None = None


class SvActaIn(BaseModel):
    numero_mesa: str = Field(..., min_length=1, max_length=10)
    # {"<candidato_id>": votos}. Se aceptan claves string (JSON) o int.
    votos: dict[str, int] = Field(default_factory=dict)
    blancos: int = 0
    nulos: int = 0
    impugnados: int = 0
    total_votantes: int | None = None
    # Electores hábiles que imprime el acta física. El padrón ONPE descargado no
    # publica este dato por mesa (queda en 250 para todas), así que el acta
    # manda: si no llega, se usa el valor del padrón como referencia.
    electores_habiles: int | None = Field(default=None, ge=0, le=5000)
    imagen_url: str | None = None
    confirmada_doble: bool = False
    contabilizar: bool = True
    motivo: str | None = None


class SvPersoneroIn(BaseModel):
    """Alta de un personero desde el registro de personeros.

    El distrito es el ámbito de trabajo: define el alcance y, con él, el
    coordinador que queda a cargo (el «responsable»). No hay correo ni clave:
    el personero es un registro del equipo, no una cuenta que entra al
    sistema. Si alguna vez necesita acceso, se le crea una cuenta aparte.

    `cargo` distingue a quien cubre mesas (`PERSONERO`) de quien queda a cargo
    de un colegio entero (`COORDINADOR_LOCAL`). El coordinador de local se da
    de alta en el mismo formulario porque en campo se acredita a la misma
    persona para las dos cosas, y porque un colegio sin coordinador no tiene a
    quién llamar el día de la jornada: nace con `rol = COORD_LOCAL` y queda
    como `venues.coordinador_id` de su local.
    """
    nombres: str = Field(..., min_length=1, max_length=80)
    apellidos: str = Field(..., min_length=1, max_length=80)
    dni: str = Field(..., pattern=r"^[0-9]{8}$")
    telefono: str | None = Field(default=None, max_length=20)
    ubigeo: str = Field(..., pattern=r"^04[0-9]{4}$")
    # Cargo en la jornada. El coordinador de local exige local; el personero no.
    cargo: Literal["PERSONERO", "COORDINADOR_LOCAL"] = Field(
        default="PERSONERO",
        description="PERSONERO = cubre mesas; COORDINADOR_LOCAL = queda a "
                    "cargo del local indicado en `venue_id`")
    # Local y mesas donde trabajará: opcionales, pero si llegan la cuenta nace
    # ya asignada. En la puerta del colegio se dan de alta las dos cosas a la vez.
    venue_id: int | None = Field(
        default=None, description="Local de votación del distrito (opcional)")
    # Un coordinador de local puede además cubrir mesas, o no cubrir ninguna:
    # el cargo y las mesas son decisiones distintas. La lista vacía es «sin
    # mesas» y no hace falta decir nada más.
    numeros_mesa: list[str] = Field(
        default_factory=list, max_length=50,
        description="Mesas del local que cubrirá el personero (opcional)")
    # El local puede tener ya coordinador. Sin este permiso explícito el alta
    # no lo desplaza: reemplazar a alguien el día de la jornada no puede ser
    # un efecto colateral de escribir un DNI.
    reemplazar_coordinador: bool = Field(
        default=False,
        description="Autoriza mover el local a este coordinador aunque ya "
                    "tenga otro asignado")


class SvPersoneroEditarIn(BaseModel):
    """Lo que se corrige de una ficha ya creada.

    El DNI queda fuera a propósito: es la identidad de la persona. El destino
    (local y mesas) sí se toca aquí, porque el alta se hace en la puerta y a
    veces el colegio o los números salen mal; `mesas` ausente significa «no
    cambiar», y una lista vacía deja al personero sin mesas.

    `ubigeo` es el distrito del destino. Va aparte del local porque mover a
    alguien de colegio puede sacarlo de su distrito —el caso de la jornada,
    cuando una mesa se cae y hay que mandar gente al distrito de al lado—, y
    entonces el alcance del personero tiene que seguirlo: si se queda con el
    alcance viejo, desaparece del registro del coordinador que lo movió.
    """
    nombres: str | None = Field(default=None, min_length=1, max_length=80)
    apellidos: str | None = Field(default=None, min_length=1, max_length=80)
    telefono: str | None = Field(default=None, max_length=20)
    activo: bool | None = None
    ubigeo: str | None = Field(
        default=None, pattern=r"^04[0-9]{4}$",
        description="Distrito del destino: mueve el alcance del personero. "
                    "Si no viene, el distrito no se toca.")
    venue_id: int | None = Field(
        default=None, description="Local nuevo (obligatorio si se envían mesas)")
    mesas: list[str] | None = Field(
        default=None, max_length=50,
        description="Mesas del local que cubrirá; [] lo deja sin mesas. "
                    "Si no viene, el destino no se toca.")


class SvCoordinadorLocalIn(BaseModel):
    """Quién queda a cargo de un colegio.

    `usuario_id` nulo deja el local sin coordinador propio: es un estado
    válido —hay IE donde nadie se acreditó— y entonces responde el
    coordinador del distrito.
    """
    usuario_id: int | None = Field(
        default=None, description="Cuenta de coordinación; null = sin coordinador")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _proceso_o_404(db: Session, codigo: str | None = None) -> SvProceso:
    proceso = comp.proceso_actual(db, codigo)
    if proceso is None:
        raise HTTPException(
            status_code=404,
            detail="No hay proceso de segunda vuelta cargado. Ejecute "
                   "`python -m app.seed_sv`.",
        )
    return proceso


def _mesa_dict(mesa: Table, venue: Venue | None) -> dict:
    """Ficha mínima de una mesa del padrón que aún no tiene acta."""
    ubigeo = (venue.ubigeo if venue else "") or ""
    return {
        "numero_mesa": mesa.numero_mesa,
        "ubigeo": ubigeo,
        "distrito": comp.UBIGEO_DISTRITO.get(ubigeo, ""),
        "provincia": comp._nombre_provincia(ubigeo[:4]),
        "local": venue.name if venue else "",
        "sector": venue.sector if venue else None,
        # Siempre en blanco: el padrón descargado no publica los electores
        # hábiles por mesa (trae 250 de relleno) y el número real sólo lo
        # declara el acta física, que todavía no existe.
        "electores_habiles": None,
        "estado": "PENDIENTE",
    }


def _acta_dict(acta: SvActa, cands: dict[int, SvCandidato]) -> dict:
    votos = {int(v.candidato_id): int(v.votos) for v in acta.votos}
    validos = sum(votos.values())
    return {
        "id": acta.id,
        "numero_mesa": acta.numero_mesa,
        "ubigeo": acta.ubigeo,
        "distrito": comp.UBIGEO_DISTRITO.get(acta.ubigeo or "", ""),
        "provincia": comp._nombre_provincia((acta.ubigeo or "")[:4]),
        "local": acta.local_nombre,
        "electores_habiles": acta.electores_habiles,
        "total_votantes": acta.total_votantes,
        "blancos": acta.blancos,
        "nulos": acta.nulos,
        "impugnados": acta.impugnados,
        "votos_validos": validos,
        "votos": [
            {
                "candidato_id": cid,
                "nombre": cands[cid].nombre if cid in cands else "",
                "organizacion": cands[cid].organizacion if cid in cands else "",
                "color": cands[cid].color if cid in cands else "#94A3B8",
                "votos": n,
                "pct": round(100.0 * n / validos, 2) if validos else 0.0,
            }
            # La ficha reproduce el acta de papel: las casillas van en orden de
            # cédula (orden_cedula), no por cantidad de votos.
            for cid, n in sorted(
                votos.items(),
                key=lambda kv: (
                    cands[kv[0]].orden_cedula if kv[0] in cands else 999, kv[0]),
            )
        ],
        "estado": acta.estado,
        "diferencia": acta.diferencia,
        "observacion": acta.observacion,
        "imagen_url": acta.imagen_url,
        "confirmada_doble": acta.confirmada_doble,
        "digitador_email": acta.digitador_email,
        "digitada_at": acta.digitada_at.isoformat() if acta.digitada_at else None,
        "participacion_pct": round(100.0 * (acta.total_votantes or 0) / acta.electores_habiles, 2)
        if acta.electores_habiles else 0.0,
    }


# ---------------------------------------------------------------------------
# Personeros: responsables territoriales
# ---------------------------------------------------------------------------
def _activo(valor: str | None) -> bool:
    """`activo` es booleano real en PostgreSQL y texto ('t'/'f') en la base
    restaurada; el valor crudo es lo único que distingue ambos casos."""
    return valor in ("t", "true", "1")


def _prefijo_ubigeo(ubigeo: str) -> str:
    """Prefijo territorial de un ubigeo: 040100 → 0401 (toda la provincia)."""
    return (ubigeo or "").rstrip("0") or (ubigeo or "")


def _responsables_territoriales(db: Session) -> list[dict]:
    """Coordinadores vigentes con su ámbito, para resolver quién responde.

    Un personero no elige a su responsable: lo hereda del territorio. Se listan
    sólo cuentas activas con alcance; la inactiva (o sin alcance) no puede
    responder por nadie.
    """
    filas = (
        db.query(Usuario)
        .filter(Usuario.rol.in_(ROLES_RESPONSABLE_TERRITORIAL))
        .order_by(Usuario.apellidos, Usuario.nombres)
        .all()
    )
    if not filas:
        return []
    activo_txt = func.lower(cast(Usuario.activo, String))
    activos = dict(
        db.query(Usuario.id, activo_txt)
        .filter(Usuario.id.in_([u.id for u in filas]))
        .all()
    )
    catalogo: list[dict] = []
    for u in filas:
        if not _activo(activos.get(u.id)):
            continue
        prefijos = sorted({_prefijo_ubigeo(a.ubigeo) for a in u.alcance if a.ubigeo})
        if not prefijos:
            continue
        catalogo.append({
            "usuario_id": u.id,
            "nombre": u.nombre_completo,
            "email": u.email,
            "telefono": u.telefono,
            "rol": u.rol,
            "prefijos": prefijos,
        })
    return catalogo


def _responsables_de(ubigeos: list[str], catalogo: list[dict]) -> list[dict]:
    """Coordinadores que cubren los ubigeos, del más cercano al más amplio.

    Primero quien cubre más distritos del personero; a igual cobertura manda la
    especificidad del ámbito (distrito antes que provincia) y, por último, el
    rol. Así un responsable distrital queda por delante del coordinador
    provincial del mismo ámbito."""
    ubigeos = [u for u in dict.fromkeys(ubigeos) if u]
    if not ubigeos:
        return []
    puntuados: list[tuple[tuple[int, int, int], dict]] = []
    for c in catalogo:
        cubiertos = [u for u in ubigeos if any(u.startswith(p) for p in c["prefijos"])]
        if not cubiertos:
            continue
        especificidad = max(
            len(p) for p in c["prefijos"] if any(u.startswith(p) for u in cubiertos))
        puntuados.append((
            (len(cubiertos), especificidad, ORDEN_ROL_RESPONSABLE.get(c["rol"], 0)),
            c,
        ))
    puntuados.sort(key=lambda par: par[0], reverse=True)
    return [
        {clave: valor for clave, valor in c.items() if clave != "prefijos"}
        for _, c in puntuados
    ]


def _coordinador_dict(usuario: Usuario) -> dict:
    """Ficha mínima del coordinador de un colegio.

    Es la misma forma que devuelve la lista de candidatos y la que se guarda en
    la ficha del personero: la pantalla pinta las tres igual.
    """
    return {
        "usuario_id": usuario.id,
        "nombre": usuario.nombre_completo,
        "telefono": usuario.telefono,
        "email": usuario.email,
        "rol": usuario.rol,
    }


def _personero_dict(usuario: Usuario, distritos: list[str],
                    catalogo: list[dict], *, mesas: int = 0,
                    asignaciones: int = 0, presencias: int = 0,
                    activo: bool = True) -> dict:
    """Ficha de una cuenta personero con su ámbito y sus responsables."""
    ubigeos = [u for u in dict.fromkeys(distritos) if u]
    return {
        "usuario_id": usuario.id,
        "nombre": usuario.nombre_completo,
        "email": usuario.email,
        "telefono": usuario.telefono,
        "activo": activo,
        "mesas": mesas,
        "asignaciones": asignaciones,
        "presencias": presencias,
        "distritos": [
            {"ubigeo": u, "distrito": comp.UBIGEO_DISTRITO.get(u, "")}
            for u in ubigeos
        ],
        "responsables": _responsables_de(ubigeos, catalogo),
    }


# ---------------------------------------------------------------------------
# Lectura
# ---------------------------------------------------------------------------
@router.get("/proceso")
def get_proceso(db: Session = Depends(get_db)):
    """Ficha del proceso + candidatos (lo primero que pinta el tablero)."""
    proceso = _proceso_o_404(db)
    cands = comp.candidatos_de(db, proceso.id)
    return {
        "proceso": comp._proceso_dict(proceso),
        "candidatos": [
            {
                "id": c.id,
                "nombre": c.nombre,
                "organizacion": c.organizacion,
                "dni": c.dni,
                "vice_nombre": c.vice_nombre,
                "cargo": c.cargo,
                "color": c.color,
                "symbol": c.symbol,
                "foto_url": c.foto_url,
                "orden_cedula": c.orden_cedula,
                "votos_primera_vuelta": c.votos_primera_vuelta,
                "pct_primera_vuelta": c.pct_primera_vuelta,
            }
            for c in cands
        ],
        "estados_acta": list(ESTADOS_ACTA_SV),
    }


@router.get("/resumen")
def get_resumen(provincia: str | None = Query(default=None, max_length=6),
                db: Session = Depends(get_db),
                usuario: Usuario = Depends(usuario_actual)):
    """KPIs y duelo de los dos candidatos.

    ``provincia`` acepta el ubigeo provincial (``040100``) o el prefijo de 4
    dígitos (``0401``); el tablero lo usa para el filtro territorial.

    El resultado se recorta al ámbito del usuario: un coordinador de local ve
    el duelo de sus colegios y un coordinador distrital el de su distrito.
    """
    proceso = _proceso_o_404(db)
    prefijo = None
    if provincia:
        limpio = "".join(ch for ch in provincia if ch.isdigit())
        if len(limpio) not in (4, 6):
            raise HTTPException(422, "Provincia debe ser ubigeo de 4 o 6 dígitos")
        prefijo = limpio[:4]
    ambito = ambito_de(db, usuario)
    if ambito is not None and prefijo and ambito.ubigeos is not None \
            and not ambito.permite_ubigeo(prefijo):
        raise HTTPException(403, "Esa provincia está fuera de tu alcance territorial.")
    datos = comp.resumen(db, proceso, prefijo, ambito)
    # El tablero declara el ámbito: un coordinador ve totales distintos de los
    # de la sala general y debe saber exactamente qué está mirando.
    datos["alcance"] = describir_ambito(db, usuario)
    datos["alcance"]["filtro_ubigeo"] = prefijo
    return datos


@router.get("/provincias")
def get_provincias(db: Session = Depends(get_db),
                   usuario: Usuario = Depends(usuario_actual)):
    return comp.por_provincia(db, _proceso_o_404(db), ambito_de(db, usuario))


@router.get("/distritos")
def get_distritos(db: Session = Depends(get_db),
                  usuario: Usuario = Depends(usuario_actual)):
    return comp.por_distrito(db, _proceso_o_404(db), ambito_de(db, usuario))


@router.get("/mapa")
def get_mapa(db: Session = Depends(get_db),
             usuario: Usuario = Depends(usuario_actual)):
    """Datos para el coroplético: ganador y avance por distrito."""
    proceso = _proceso_o_404(db)
    ambito = ambito_de(db, usuario)
    return [
        {
            "ubigeo": d["ubigeo"],
            "distrito": d["distrito"],
            "provincia": d["provincia"],
            "mesas": d["mesas"],
            "contabilizadas": d["contabilizadas"],
            "avance": d["avance"],
            "ganador": (
                {
                    "candidato_id": d["ganador"]["candidato_id"],
                    "nombre": d["ganador"]["nombre"],
                    "color": d["ganador"]["color"],
                    "votos": d["ganador"]["votos"],
                    "pct": d["ganador"]["pct"],
                }
                if d["ganador"] else None
            ),
            "diferencia": (d["ranking"][0]["votos"] - d["ranking"][1]["votos"])
            if len(d["ranking"]) > 1 else 0,
        }
        for d in comp.por_distrito(db, proceso, ambito)
    ]


@router.get("/cobertura")
def get_cobertura(db: Session = Depends(get_db),
                  usuario: Usuario = Depends(usuario_actual)):
    return comp.cobertura(db, _proceso_o_404(db), ambito_de(db, usuario))


@router.get("/actas")
def get_actas(
    estado: str | None = None,
    provincia: str | None = None,
    distrito: str | None = None,
    q: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Lista paginada de actas registradas (las pendientes no tienen fila)."""
    proceso = _proceso_o_404(db)
    qry = db.query(SvActa).filter(SvActa.proceso_id == proceso.id)
    ambito = ambito_de(db, usuario)
    if ambito is not None:
        qry = ambito.filtrar_actas(qry)
    if estado:
        if estado.upper() not in ESTADOS_ACTA_SV:
            raise HTTPException(422, f"Estado inválido. Use: {', '.join(ESTADOS_ACTA_SV)}")
        qry = qry.filter(SvActa.estado == estado.upper())
    if provincia:
        limpio = "".join(ch for ch in provincia if ch.isdigit())[:4]
        qry = qry.filter(SvActa.ubigeo.like(f"{limpio}%"))
    if distrito:
        qry = qry.filter(SvActa.ubigeo == distrito)
    if q:
        texto = q.strip()
        qry = qry.filter(
            or_(
                SvActa.numero_mesa.like(f"%{texto}%"),
                SvActa.local_nombre.ilike(f"%{texto}%"),
            )
        )

    total = qry.count()
    # Orden operativo: primero lo que exige acción (observadas y enviadas al
    # JEE), después lo que ya suma y al final lo anulado.
    prioridad = case(
        (SvActa.estado == "OBSERVADA", 0),
        (SvActa.estado == "ENVIADA_JEE", 1),
        (SvActa.estado == "DIGITADA", 2),
        (SvActa.estado == "CONTABILIZADA", 3),
        else_=4,
    )
    filas = (
        qry.order_by(prioridad, SvActa.numero_mesa)
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    cands = {c.id: c for c in comp.candidatos_de(db, proceso.id)}
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "paginas": (total + page_size - 1) // page_size,
        "items": [_acta_dict(a, cands) for a in filas],
    }


@router.get("/pendientes")
def get_pendientes(
    provincia: str | None = None,
    distrito: str | None = None,
    q: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Mesas del padrón que todavía no tienen acta en este proceso.

    Es la bandeja de trabajo del digitador: sin esta lista, «cargar acta»
    obliga a conocer de memoria el número de mesa. Se filtra por provincia,
    distrito, texto libre y —siempre— por el ámbito del usuario.
    """
    proceso = _proceso_o_404(db)
    con_acta = db.query(SvActa.mesa_id).filter(SvActa.proceso_id == proceso.id)
    qry = (
        db.query(Table, Venue)
        .join(Venue, Venue.id == Table.venue_id)
        .filter(Venue.ubigeo.like("04%"))
        .filter(~Table.id.in_(con_acta))
    )
    ambito = ambito_de(db, usuario)
    if ambito is not None:
        qry = ambito.filtrar_venues(qry)
    if provincia:
        limpio = "".join(ch for ch in provincia if ch.isdigit())[:4]
        qry = qry.filter(Venue.ubigeo.like(f"{limpio}%"))
    if distrito:
        limpio = "".join(ch for ch in distrito if ch.isdigit())[:6]
        qry = qry.filter(Venue.ubigeo == limpio)
    if q:
        texto = q.strip()
        qry = qry.filter(
            or_(
                Table.numero_mesa.like(f"%{texto}%"),
                Venue.name.ilike(f"%{texto}%"),
            )
        )

    total = qry.count()
    filas = (
        qry.order_by(Table.numero_mesa)
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "paginas": (total + page_size - 1) // page_size,
        "items": [_mesa_dict(mesa, venue) for mesa, venue in filas],
    }


@router.get("/personeros")
def get_personeros(db: Session = Depends(get_db),
                   usuario: Usuario = Depends(usuario_actual)):
    """Cobertura de personeros: cuántos hay, qué mesas cubren y cuántas faltan.

    La pregunta operativa del día es una sola: *¿me alcanzan los personeros?*
    De ahí las tres cifras del resumen —personeros asignados, mesas cubiertas y
    mesas sin personero— y el desglose por provincia, que es donde se decide
    a quién mover. Sólo cuentan asignaciones activas (ASIGNADO, CONFIRMADO o
    PRESENTE) sobre mesas del ámbito de Arequipa.
    """
    if usuario.rol not in ROLES_VER_PERSONEROS:
        raise HTTPException(
            403, "Tu rol no tiene acceso a la cobertura de personeros.")

    mesas_q = (
        db.query(Table.id, Venue.ubigeo)
        .join(Venue, Venue.id == Table.venue_id)
        .filter(Venue.ubigeo.like("04%"))
    )
    # El alcance territorial también manda aquí: un COORD_LOCAL veía el
    # listado completo de la región, con teléfonos y correos de todos los
    # personeros. Los roles globales siguen viendo todo.
    if not es_rol_global(usuario):
        permitidos = [v.id for v in venues_en_alcance(db, usuario)] or [-1]
        mesas_q = mesas_q.filter(Venue.id.in_(permitidos))
    mesas = mesas_q.all()
    ubigeo_por_mesa = {int(mid): (ubigeo or "") for mid, ubigeo in mesas}
    total_mesas = len(ubigeo_por_mesa)

    asignaciones = [
        a for a in db.query(AsignacionPersonero)
        .filter(AsignacionPersonero.estado.in_(ESTADOS_PERSONERO_ACTIVO))
        .all()
        if a.mesa_id in ubigeo_por_mesa
    ]
    cubiertas = {a.mesa_id for a in asignaciones}
    presencias = sum(1 for a in asignaciones if a.estado == "PRESENTE")

    por_usuario: dict[int, dict] = {}
    for a in asignaciones:
        fila = por_usuario.setdefault(
            a.usuario_id, {"mesas": set(), "asignaciones": 0, "presencias": 0})
        fila["mesas"].add(a.mesa_id)
        fila["asignaciones"] += 1
        if a.estado == "PRESENTE":
            fila["presencias"] += 1

    usuarios = {
        u.id: u for u in db.query(Usuario)
        .filter(Usuario.id.in_(por_usuario.keys())).all()
    } if por_usuario else {}

    # El padrón restaurado guarda los booleanos como texto ('t'/'f'). Un filtro
    # `activo IS TRUE` no encuentra esas filas y el ORM convierte 'f' en True,
    # así que se evalúa el valor crudo para no contar cuentas desactivadas.
    activo_txt = func.lower(cast(Usuario.activo, String))
    cuentas = sum(
        1
        for (valor,) in db.query(activo_txt)
        .filter(Usuario.rol == "PERSONERO")
        .all()
        if valor in ("t", "true", "1")
    )
    activo_por_usuario = (
        dict(
            db.query(Usuario.id, activo_txt)
            .filter(Usuario.id.in_(por_usuario.keys()))
            .all()
        )
        if por_usuario
        else {}
    )

    personeros = sorted(
        (
            {
                "usuario_id": uid,
                "nombre": usuarios[uid].nombre_completo if uid in usuarios else f"Usuario {uid}",
                "email": usuarios[uid].email if uid in usuarios else "",
                "telefono": usuarios[uid].telefono if uid in usuarios else None,
                "activo": activo_por_usuario.get(uid) in ("t", "true", "1"),
                "mesas": len(fila["mesas"]),
                "asignaciones": fila["asignaciones"],
                "presencias": fila["presencias"],
            }
            for uid, fila in por_usuario.items()
        ),
        key=lambda p: (-p["mesas"], p["nombre"]),
    )

    por_provincia: dict[str, dict] = {}
    por_distrito: dict[str, dict] = {}
    for mesa_id, ubigeo in ubigeo_por_mesa.items():
        cubierta = mesa_id in cubiertas
        fila = por_provincia.setdefault(ubigeo[:4], {"mesas": 0, "cubiertas": 0})
        fila["mesas"] += 1
        if cubierta:
            fila["cubiertas"] += 1
        distrito = por_distrito.setdefault(ubigeo, {"mesas": 0, "cubiertas": 0})
        distrito["mesas"] += 1
        if cubierta:
            distrito["cubiertas"] += 1

    cubiertas_n = len(cubiertas)

    return {
        "resumen": {
            "cuentas_personero": cuentas,
            "personeros_asignados": len(por_usuario),
            "asignaciones": len(asignaciones),
            "mesas_total": total_mesas,
            "mesas_cubiertas": cubiertas_n,
            "mesas_sin_personero": max(total_mesas - cubiertas_n, 0),
            "cobertura": round(100.0 * cubiertas_n / total_mesas, 2) if total_mesas else 0.0,
            "presencias": presencias,
        },
        "personeros": personeros,
        "por_provincia": [
            {
                "ubigeo": ubigeo,
                "provincia": comp._nombre_provincia(ubigeo),
                "mesas": fila["mesas"],
                "cubiertas": fila["cubiertas"],
                "faltan": fila["mesas"] - fila["cubiertas"],
                "cobertura": round(100.0 * fila["cubiertas"] / fila["mesas"], 2)
                if fila["mesas"] else 0.0,
            }
            for ubigeo, fila in sorted(por_provincia.items())
        ],
        # Mismo dato un nivel más abajo: el distrito es la unidad con la que se
        # mueve gente el día de la jornada. Se ordena por lo que falta, no por
        # nombre, para que el gráfico señale dónde actuar.
        "por_distrito": sorted(
            (
                {
                    "ubigeo": ubigeo,
                    "distrito": comp.UBIGEO_DISTRITO.get(ubigeo, ubigeo),
                    "provincia": comp._nombre_provincia(ubigeo[:4]),
                    "mesas": fila["mesas"],
                    "cubiertas": fila["cubiertas"],
                    "faltan": fila["mesas"] - fila["cubiertas"],
                    "cobertura": round(100.0 * fila["cubiertas"] / fila["mesas"], 2)
                    if fila["mesas"] else 0.0,
                }
                for ubigeo, fila in por_distrito.items()
            ),
            key=lambda d: (-d["faltan"], -d["mesas"], d["distrito"]),
        ),
    }


@router.get("/locales")
def get_locales(
    ubigeo: str | None = Query(
        default=None,
        description="Ubigeo del distrito (6 dígitos) o de la provincia (4). "
                    "Vacío = toda la región"),
    q: str | None = Query(
        default=None, description="Colegio, distrito o nombre del coordinador"),
    sin_coordinador: bool = Query(
        default=False,
        description="Sólo los colegios que todavía no tienen coordinador"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Los colegios del ámbito y quién responde por cada uno.

    La pestaña «Coordinadores» no lista personas sino **locales**: la pregunta
    del día es *¿qué colegio quedó sin coordinador?*. Por eso esta vista parte
    del padrón de locales —no de las cuentas— y cruza tres datos que ya existen:
    el coordinador asignado (`venues.coordinador_id`), las mesas del padrón y
    los personeros activos que las cubren.

    El `resumen` se calcula sobre el ámbito (ubigeo) y **no** sobre la página ni
    sobre la búsqueda: los contadores de «con / sin coordinador» no deben
    cambiar mientras se escribe. `sin_coordinador` sí filtra la lista, porque
    es la acción que se busca.
    """
    if usuario.rol not in ROLES_VER_PERSONEROS:
        raise HTTPException(
            403, "Tu rol no tiene acceso a la cobertura de personeros.")

    limpio = "".join(ch for ch in (ubigeo or "") if ch.isdigit())[:6]
    if limpio:
        if len(limpio) not in (4, 6):
            raise HTTPException(
                422, "El ubigeo debe tener 4 (provincia) o 6 (distrito) dígitos.")
        if len(limpio) == 6 and limpio not in comp.UBIGEO_DISTRITO:
            raise HTTPException(
                404, f"El ubigeo {limpio} no es un distrito de Arequipa.")
        if len(limpio) == 4 and not any(
                u.startswith(limpio) for u in comp.UBIGEO_DISTRITO):
            raise HTTPException(
                404, f"El ubigeo {limpio} no es una provincia de Arequipa.")
        if _fuera_de_alcance(usuario, limpio):
            raise HTTPException(
                403, "Ese ámbito está fuera de tu alcance territorial.")

    qry = venues_en_alcance(db, usuario).filter(Venue.ubigeo.like("04%"))
    if limpio:
        qry = qry.filter(Venue.ubigeo.like(f"{limpio}%"))
    venues = qry.order_by(Venue.name).all()
    ids = [v.id for v in venues]

    mesas_por_local: dict[int, int] = defaultdict(int)
    cubiertas_por_local: dict[int, set[int]] = defaultdict(set)
    personeros_por_local: dict[int, set[int]] = defaultdict(set)
    if ids:
        mesas = (
            db.query(Table.id, Table.venue_id)
            .filter(Table.venue_id.in_(ids))
            .all()
        )
        local_de_mesa = {mesa_id: venue_id for mesa_id, venue_id in mesas}
        for venue_id in local_de_mesa.values():
            mesas_por_local[venue_id] += 1

        asignaciones = (
            db.query(AsignacionPersonero.mesa_id, AsignacionPersonero.usuario_id)
            .filter(
                AsignacionPersonero.estado.in_(ESTADOS_PERSONERO_ACTIVO),
                AsignacionPersonero.mesa_id.in_(local_de_mesa.keys()),
            )
            .all()
        )
        for mesa_id, usuario_id in asignaciones:
            venue_id = local_de_mesa[mesa_id]
            # Una mesa con dos personeros sigue siendo una mesa cubierta.
            cubiertas_por_local[venue_id].add(mesa_id)
            personeros_por_local[venue_id].add(usuario_id)

    ids_coord = {v.coordinador_id for v in venues if v.coordinador_id}
    coordinadores = {
        u.id: _coordinador_dict(u)
        for u in db.query(Usuario).filter(Usuario.id.in_(ids_coord)).all()
    } if ids_coord else {}

    filas = []
    for venue in venues:
        ub = venue.ubigeo or ""
        mesas_local = mesas_por_local.get(venue.id, 0)
        cubiertas_local = len(cubiertas_por_local.get(venue.id, ()))
        filas.append({
            "venue_id": venue.id,
            "local": venue.name or "",
            "sector": venue.sector,
            "direccion": venue.address,
            "ubigeo": ub,
            "distrito": comp.UBIGEO_DISTRITO.get(ub, ub),
            "provincia": comp._nombre_provincia(ub[:4]),
            "mesas": mesas_local,
            "cubiertas": cubiertas_local,
            "faltan": max(mesas_local - cubiertas_local, 0),
            "personeros": len(personeros_por_local.get(venue.id, ())),
            "coordinador": (coordinadores.get(venue.coordinador_id)
                            if venue.coordinador_id else None),
        })

    total_mesas = sum(f["mesas"] for f in filas)
    total_cubiertas = sum(f["cubiertas"] for f in filas)
    resumen = {
        "locales": len(filas),
        "con_coordinador": sum(1 for f in filas if f["coordinador"]),
        "sin_coordinador": sum(1 for f in filas if not f["coordinador"]),
        "mesas": total_mesas,
        "cubiertas": total_cubiertas,
        "faltan": max(total_mesas - total_cubiertas, 0),
    }

    texto = (q or "").strip().lower()
    if texto:
        filas = [
            f for f in filas
            if texto in (
                f"{f['local']} {f['distrito']} {f['provincia']} "
                f"{(f['coordinador'] or {}).get('nombre', '')}"
            ).lower()
        ]
    if sin_coordinador:
        filas = [f for f in filas if not f["coordinador"]]

    # Primero los colegios sin nadie a cargo —lo urgente—, y dentro de cada
    # grupo por distrito y nombre, que es como se recorre la provincia.
    filas.sort(key=lambda f: (
        f["coordinador"] is not None,
        f["distrito"].lower(),
        f["local"].lower(),
    ))

    total = len(filas)
    pagina = filas[(page - 1) * page_size:(page - 1) * page_size + page_size]

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "paginas": max(1, (total + page_size - 1) // page_size),
        "ubigeo": limpio,
        "resumen": resumen,
        "locales": pagina,
    }


@router.get("/personeros/mesas")
def personeros_mesas(
    ubigeo: str | None = Query(
        default=None,
        description="Ubigeo del distrito (6 dígitos) o de la provincia (4). "
                    "Vacío = toda la región"),
    solo_faltan: bool = Query(
        default=True,
        description="Sólo las mesas que todavía no tienen personero"),
    q: str | None = Query(default=None, description="Número de mesa o local"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Las mesas concretas que quedan sin personero, agrupadas por local.

    El mapa y el desglose por distrito responden *dónde* falta gente; esta
    lista responde *qué mesa*. Es el último paso del embudo —distrito → local →
    mesa— y por eso viene agrupada por local: así se lee como se camina un
    colegio el día de la jornada.

    **Se pagina por local, no por mesa.** Cada local trae sus totales reales
    (`mesas`, `cubiertas`, `faltan`) y, en `items`, las mesas que cumplen el
    filtro. Paginar por mesa partía un colegio en dos páginas y hacía que los
    números de la cabecera no sumaran el total del distrito.

    Se puede pedir el distrito entero (`ubigeo` de 6 dígitos), una provincia
    (4) o la región (sin `ubigeo`), y acotar con `q` sobre mesa o local. Los
    totales describen siempre el ámbito consultado: con `q`, el «total» es lo
    que coincide con la búsqueda, de modo que cabeceras y totales suman.
    """
    if usuario.rol not in ROLES_VER_PERSONEROS:
        raise HTTPException(
            403, "Tu rol no tiene acceso a la cobertura de personeros.")

    limpio = "".join(ch for ch in (ubigeo or "") if ch.isdigit())[:6]
    prefijo = limpio or "04"

    qry = (
        db.query(Table, Venue)
        .join(Venue, Venue.id == Table.venue_id)
        .filter(Venue.ubigeo.like(f"{prefijo}%"))
    )
    # Mismo criterio que /personeros: nadie lista mesas fuera de su ámbito.
    if not es_rol_global(usuario):
        permitidos = [v.id for v in venues_en_alcance(db, usuario)] or [-1]
        qry = qry.filter(Venue.id.in_(permitidos))
    if q and q.strip():
        texto = q.strip()
        qry = qry.filter(
            or_(
                Table.numero_mesa.like(f"%{texto}%"),
                Venue.name.ilike(f"%{texto}%"),
            )
        )

    # El ámbito entero (un distrito son cientos de mesas; la región, 4 194):
    # se agrupa en memoria para poder dar los totales reales de cada local.
    filas = qry.order_by(Venue.name, Table.numero_mesa).all()
    ids = [mesa.id for mesa, _ in filas]

    cobertura: dict[int, int] = {}
    # El id de la asignación viaja con la cobertura: la lista de mesas lo usa
    # para ofrecer «Quitar» sin otra consulta (POST /v1/campo/desasignar).
    cobertura_asign: dict[int, int] = {}
    if ids:
        for asignacion in (
            db.query(AsignacionPersonero)
            .filter(
                AsignacionPersonero.mesa_id.in_(ids),
                AsignacionPersonero.estado.in_(ESTADOS_PERSONERO_ACTIVO),
            )
            .order_by(AsignacionPersonero.id)
            .all()
        ):
            cobertura.setdefault(asignacion.mesa_id, asignacion.usuario_id)
            cobertura_asign.setdefault(asignacion.mesa_id, asignacion.id)
    nombres = {
        u.id: u.nombre_completo
        for u in db.query(Usuario).filter(Usuario.id.in_(set(cobertura.values()))).all()
    } if cobertura else {}

    # El coordinador del colegio viaja con el local: es la persona a la que se
    # llama si el personero no aparece, y cambia por IE aunque compartan
    # distrito.
    ids_coord = {v.coordinador_id for _, v in filas if v.coordinador_id}
    coordinadores = {
        u.id: _coordinador_dict(u)
        for u in db.query(Usuario).filter(Usuario.id.in_(ids_coord)).all()
    } if ids_coord else {}

    locales: dict[int, dict] = {}
    for mesa, venue in filas:
        cubierta = mesa.id in cobertura
        fila = locales.setdefault(venue.id, {
            "venue_id": venue.id,
            "local": venue.name or "",
            "sector": venue.sector,
            "direccion": venue.address,
            "ubigeo": venue.ubigeo or "",
            "distrito": comp.UBIGEO_DISTRITO.get(venue.ubigeo or "", ""),
            "provincia": comp._nombre_provincia((venue.ubigeo or "")[:4]),
            "mesas": 0,
            "cubiertas": 0,
            "coordinador": coordinadores.get(venue.coordinador_id),
            "items": [],
        })
        fila["mesas"] += 1
        if cubierta:
            fila["cubiertas"] += 1
        if solo_faltan and cubierta:
            continue
        fila["items"].append({
            "mesa_id": mesa.id,
            "numero_mesa": mesa.numero_mesa,
            "electores_habiles": mesa.electores_habiles,
            "cubierta": cubierta,
            "personero": nombres.get(cobertura.get(mesa.id, -1)),
            "asignacion_id": cobertura_asign.get(mesa.id),
        })

    # Sólo los locales que tienen algo que mostrar (con «sólo faltan», un colegio
    # copado no entra en la lista) y con los faltantes primero.
    agrupados = [f for f in locales.values() if f["items"]]
    for fila in agrupados:
        fila["faltan"] = fila["mesas"] - fila["cubiertas"]
    agrupados.sort(key=lambda f: (-f["faltan"], f["local"].lower()))

    total_locales = len(agrupados)
    pagina = agrupados[(page - 1) * page_size:(page - 1) * page_size + page_size]

    mesas_ambito = sum(f["mesas"] for f in agrupados)
    cubiertas_ambito = sum(f["cubiertas"] for f in agrupados)

    return {
        "total": total_locales,
        "page": page,
        "page_size": page_size,
        "paginas": max(1, (total_locales + page_size - 1) // page_size),
        "ubigeo": limpio,
        "mesas": mesas_ambito,
        "cubiertas": cubiertas_ambito,
        "faltan": max(mesas_ambito - cubiertas_ambito, 0),
        "locales": pagina,
    }


@router.get("/locales/coordinadores")
def coordinadores_para_local(
    ubigeo: str = Query(..., min_length=6, max_length=6,
                        description="Ubigeo INEI del distrito del colegio"),
    venue_id: int | None = Query(
        default=None,
        description="Local cuyos personeros también pueden coordinar"),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Quién puede quedar a cargo de un colegio de ese distrito.

    Los candidatos naturales son las cuentas de coordinación que ya existen y
    cuyo alcance cubre el distrito. Se listan las activas —un coordinador
    desactivado no puede responder por el local— y se devuelve el rol para que
    la pantalla distinga a un COORD_LOCAL de un responsable distrital que hace
    de coordinador porque no hay otro.

    Si llega `venue_id`, se suman los **personeros activos del distrito**: un
    colegio también puede quedar a cargo de uno de ellos, aunque todavía no
    tenga mesas en esa IE. Los que ya trabajan en el local van primero y la
    etiqueta dice de qué colegio vienen. Sin `venue_id` la lista sigue siendo
    sólo de coordinación para no volcar todo el padrón de personeros.
    """
    if usuario.rol not in ROLES_VER_PERSONEROS:
        raise HTTPException(
            403, "Tu rol no tiene acceso a la cobertura de personeros.")
    if ubigeo not in comp.UBIGEO_DISTRITO:
        raise HTTPException(
            404, f"El ubigeo {ubigeo} no es un distrito de Arequipa.")
    if _fuera_de_alcance(usuario, ubigeo):
        raise HTTPException(
            403, "Ese distrito está fuera de tu alcance territorial.")

    venue: Venue | None = None
    if venue_id is not None:
        venue = db.get(Venue, venue_id)
        if venue is None:
            raise HTTPException(404, "El local de votación no existe.")
        if (venue.ubigeo or "")[:6] != ubigeo:
            raise HTTPException(
                422, "El local de votación no pertenece al distrito indicado.")

    filas = (
        db.query(Usuario)
        .filter(Usuario.rol.in_(ROLES_RESPONSABLE_TERRITORIAL))
        .order_by(Usuario.apellidos, Usuario.nombres)
        .all()
    )
    activo_txt = func.lower(cast(Usuario.activo, String))
    activos = dict(
        db.query(Usuario.id, activo_txt)
        .filter(Usuario.id.in_([u.id for u in filas])).all()
    ) if filas else {}

    candidatos = [
        _coordinador_dict(u)
        for u in filas
        if _activo(activos.get(u.id)) and not _fuera_de_alcance(u, ubigeo)
    ]

    if venue is not None:
        # Todos los personeros activos del distrito, no sólo los que ya tienen
        # mesas en este local: el colegio puede quedar a cargo de cualquiera de
        # ellos (por ejemplo, uno que todavía no tiene destino). Los del propio
        # local van primero y la etiqueta dice de qué colegio vienen.
        filas_personero = (
            db.query(Usuario)
            .filter(Usuario.rol == "PERSONERO")
            .order_by(Usuario.apellidos, Usuario.nombres)
            .all()
        )
        personeros = [
            p for p in filas_personero
            if _activo_booleano(p.activo) and not _fuera_de_alcance(p, ubigeo)
        ]

        local_de: dict[int, tuple[int, str]] = {}
        if personeros:
            asignaciones = (
                db.query(AsignacionPersonero.usuario_id, Venue.id, Venue.name)
                .join(Table, Table.id == AsignacionPersonero.mesa_id)
                .join(Venue, Venue.id == Table.venue_id)
                .filter(
                    AsignacionPersonero.usuario_id.in_([p.id for p in personeros]),
                    AsignacionPersonero.estado.in_(ESTADOS_PERSONERO_ACTIVO),
                )
                .order_by(Venue.name)
                .all()
            )
            for usuario_id, venue_destino, local in asignaciones:
                # Si el personero tiene mesas en varios locales, manda el que
                # se está editando; así la etiqueta no cambia al abrir otro.
                if (usuario_id not in local_de
                        or venue_destino == venue.id):
                    local_de[usuario_id] = (venue_destino, local)

        personeros.sort(key=lambda p: (
            0 if local_de.get(p.id, (None,))[0] == venue.id else 1,
            0 if p.id in local_de else 1,
            p.apellidos or "", p.nombres or "",
        ))
        candidatos += [
            {**_coordinador_dict(p),
             "local": local_de.get(p.id, (None, None))[1]}
            for p in personeros
        ]

    return {
        "ubigeo": ubigeo,
        # Quién responde hoy por el colegio. El alta de un coordinador lo usa
        # para avisar antes de reemplazarlo, en vez de descubrirlo por un 409.
        "actual": (_coordinador_dict(venue.coordinador)
                   if venue is not None and venue.coordinador else None),
        "coordinadores": candidatos,
    }


@router.patch("/locales/{venue_id}/coordinador")
def asignar_coordinador_local(venue_id: int, body: SvCoordinadorLocalIn,
                              db: Session = Depends(get_db),
                              usuario: Usuario = Depends(usuario_actual)):
    """Pone —o saca— al coordinador de un colegio.

    Es del local, no del personero: se asigna una vez y todos los personeros
    de esa IE lo heredan. Puede ser una cuenta de coordinación o uno de los
    personeros del local. `usuario_id: null` deja el colegio sin coordinador,
    que es un estado válido: hay locales donde nadie se acreditó y el
    responsable es el del distrito.
    """
    if usuario.rol not in ROLES_REGISTRAN_PERSONEROS:
        raise HTTPException(
            403, "Tu rol no puede asignar coordinadores de local.")

    venue = db.get(Venue, venue_id)
    if venue is None:
        raise HTTPException(404, "El local de votación no existe.")
    if _fuera_de_alcance(usuario, venue.ubigeo or ""):
        raise HTTPException(
            403, "Ese local está fuera de tu alcance territorial.")

    coordinador: Usuario | None = None
    if body.usuario_id is not None:
        coordinador = db.get(Usuario, body.usuario_id)
        if coordinador is None:
            raise HTTPException(404, "La cuenta indicada no existe.")
        if coordinador.rol not in ROLES_COORDINAN_LOCAL:
            raise HTTPException(
                422, f"{coordinador.nombre_completo} tiene rol "
                     f"{coordinador.rol}: no puede coordinar un local.")
        if not _activo_booleano(coordinador.activo):
            raise HTTPException(
                422, f"{coordinador.nombre_completo} está desactivado.")
        if _fuera_de_alcance(coordinador, venue.ubigeo or ""):
            raise HTTPException(
                422, f"{coordinador.nombre_completo} no tiene "
                     f"{comp.UBIGEO_DISTRITO.get(venue.ubigeo or '', venue.ubigeo)} "
                     "en su alcance.")

    venue.coordinador_id = coordinador.id if coordinador else None
    db.commit()
    db.refresh(venue)
    logger.info("coordinador del local %s: %s (por %s)", venue.name,
                coordinador.nombre_completo if coordinador else "sin asignar",
                usuario.email)

    return {
        "venue_id": venue.id,
        "local": venue.name,
        "ubigeo": venue.ubigeo,
        "coordinador": _coordinador_dict(coordinador) if coordinador else None,
    }


@router.get("/personeros/cobertura.pdf")
def personeros_cobertura_pdf(
    ubigeo: str = Query(..., min_length=6, max_length=6,
                        description="Ubigeo INEI del distrito (040112 = Paucarpata)"),
    solo_faltantes: bool = Query(
        default=False,
        description="Deja sólo los colegios con mesas sin personero"),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """PDF A4 de la cobertura de personeros de un distrito.

    El documento responde tres preguntas de la reunión de campo: cuántos
    colegios están copados, cuántos siguen vacíos y cuántos personeros faltan
    (uno por mesa sin cubrir). Va una línea por colegio, con las mesas y los
    nombres asignados, y al final el equipo del distrito con DNI y teléfono.

    Se pide al servidor, no al navegador, porque la impresión tiene que salir
    igual desde cualquier equipo de la sala y sin depender de la hoja de
    estilos: el PDF es texto vectorial en A4.
    """
    if usuario.rol not in ROLES_VER_PERSONEROS:
        raise HTTPException(
            403, "Tu rol no tiene acceso a la cobertura de personeros.")
    if ubigeo not in comp.UBIGEO_DISTRITO:
        raise HTTPException(
            404, f"El ubigeo {ubigeo} no es un distrito de Arequipa.")
    if _fuera_de_alcance(usuario, ubigeo):
        raise HTTPException(
            403, "Ese distrito está fuera de tu alcance territorial.")

    try:
        datos = rep_personeros.cobertura_distrito(db, ubigeo)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e

    pdf = rep_personeros.pdf_cobertura_distrito(
        datos, solo_faltantes=solo_faltantes)
    nombre = f"cobertura-personeros-{ubigeo}.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{nombre}"',
            # Cada corte es distinto: el navegador no debe reusar el anterior.
            "Cache-Control": "no-store",
        },
    )


@router.get("/personeros/cobertura-provincia.pdf")
def personeros_cobertura_provincia_pdf(
    provincia: str = Query(..., min_length=4, max_length=4,
                           description="Prefijo INEI de la provincia (0401 = Arequipa)"),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """PDF A4 horizontal de la provincia: una fila por distrito.

    Responde la pregunta del comité provincial —a qué distrito hay que mandar
    gente y a cuál no— sin abrir un documento por distrito. Las cifras salen
    del mismo cálculo que la hoja del distrito, así que las dos coinciden.
    """
    if usuario.rol not in ROLES_VER_PERSONEROS:
        raise HTTPException(
            403, "Tu rol no tiene acceso a la cobertura de personeros.")
    if not _cubre_provincia(usuario, provincia):
        raise HTTPException(
            403, "Esa provincia está fuera de tu alcance territorial.")

    try:
        datos = rep_personeros.cobertura_provincia(db, provincia)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e

    pdf = rep_personeros.pdf_cobertura_provincia(datos)
    nombre = f"cobertura-personeros-{provincia}.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{nombre}"',
            "Cache-Control": "no-store",
        },
    )


# ---------------------------------------------------------------------------
# Registro de personeros: alta de la cuenta + foto del DNI
# ---------------------------------------------------------------------------
#
# El alta de un personero es un acto de campo: se hace en la puerta del local,
# con el DNI en la mano. Por eso el formulario pide los datos mínimos —el
# servidor completa nombres y apellidos desde RENIEC— y archiva las dos caras
# del DNI como evidencia. No crea credenciales: el personero no inicia sesión.


def _prefijos_territoriales(usuario: Usuario) -> list[str]:
    """Prefijos de alcance del usuario ('0401' cubre los distritos 0401xx)."""
    return sorted({(u or "").rstrip("0") or u for u in alcance_ubigeos(usuario)})


def _fuera_de_alcance(usuario: Usuario, ubigeo: str) -> bool:
    """True si el ubigeo cae fuera de la jurisdicción del usuario."""
    if usuario.rol in ROLES_GLOBALES:
        return False
    return not any((ubigeo or "").startswith(p)
                   for p in _prefijos_territoriales(usuario))


def _cubre_provincia(usuario: Usuario, prefijo: str) -> bool:
    """True si el alcance del usuario abarca la provincia entera.

    Un responsable distrital tiene alcance de un solo distrito (040112) y no
    puede imprimir el consolidado provincial: la hoja incluiría distritos que
    no le tocan. Lo hacen los roles globales y quien coordina la provincia o
    la región (prefijo 0401 o 04).
    """
    if usuario.rol in ROLES_GLOBALES:
        return True
    return any(prefijo.startswith(p) for p in _prefijos_territoriales(usuario))


def _activo_booleano(valor) -> bool:
    """El padrón restaurado guarda `activo` como texto ('t'/'f')."""
    return valor in (True, 1, "1", "t", "true", "True")


def _ficha_personero(fila: dict) -> dict:
    """Ficha plana del personero para la pantalla de registro."""
    ubigeo = fila["ubigeo"] or ""
    return {
        "usuario_id": fila["id"],
        "nombre": fila["nombre"],
        # Separados para el formulario de edición: el nombre completo no se
        # puede partir con seguridad en dos apellidos.
        "nombres": fila.get("nombres"),
        "apellidos": fila.get("apellidos"),
        "dni": fila["dni"],
        "email": fila["email"],
        "telefono": fila["telefono"],
        "activo": _activo_booleano(fila["activo"]),
        "ubigeo": ubigeo or None,
        "distrito": comp.UBIGEO_DISTRITO.get(ubigeo) if ubigeo else None,
        "provincia": comp._nombre_provincia(ubigeo[:4]) if ubigeo else None,
        "foto_dni_url": fila["foto_dni_url"],
        "foto_dni_reverso_url": fila["foto_dni_reverso_url"],
        "dni_foto_registrada_at": (
            fila["dni_foto_registrada_at"].isoformat()
            if fila["dni_foto_registrada_at"] else None
        ),
        "mesas": fila["mesas"],
        "local": fila.get("local"),
        "venue_id": fila.get("venue_id"),
        "mesas_numeros": fila.get("mesas_numeros", []),
        # El coordinador del colegio se hereda del local: el personero no lo
        # elige, lo comparte con los demás de su misma IE.
        "coordinador_local": fila.get("coordinador_local"),
        # Cargo en la jornada y colegios que tiene a cargo. Un coordinador de
        # local puede no cubrir ninguna mesa: el cargo y las mesas son datos
        # distintos y la pantalla los muestra por separado.
        "rol": fila.get("rol"),
        "cargo": fila.get("cargo", "PERSONERO"),
        "coordina_locales": fila.get("coordina_locales", []),
        "debe_cambiar_clave": bool(fila["debe_cambiar_clave"]),
        "creado_at": fila["creado_at"].isoformat() if fila["creado_at"] else None,
    }


@router.get("/personeros/registro")
def personeros_registrados(db: Session = Depends(get_db),
                           usuario: Usuario = Depends(usuario_actual)):
    """Fichas de los personeros dados de alta, con sus fotos del DNI.

    A diferencia de `/personeros` (que mide cobertura y sólo lista a quienes
    tienen mesas), aquí se listan todas las cuentas del equipo del alcance
    —personeros y coordinadores de local—, tengan o no mesas, porque el
    objetivo es verificar el alta y el DNI.
    """
    if usuario.rol not in ROLES_VER_PERSONEROS:
        raise HTTPException(
            403, "Tu rol no tiene acceso al registro de personeros.")

    activo_txt = func.lower(cast(Usuario.activo, String))
    filas = (
        db.query(
            Usuario.id, Usuario.email, Usuario.dni, Usuario.nombres,
            Usuario.apellidos, Usuario.telefono, Usuario.rol,
            activo_txt.label("activo"),
            Usuario.foto_dni_url, Usuario.foto_dni_reverso_url,
            Usuario.dni_foto_registrada_at, Usuario.debe_cambiar_clave,
            Usuario.created_at.label("creado_at"),
        )
        .filter(Usuario.rol.in_(ROLES_EQUIPO_CAMPO))
        .order_by(Usuario.apellidos, Usuario.nombres)
        .all()
    )

    ids = [f.id for f in filas]
    # Las fichas incluyen DNI y fotos: un coordinador solo ve a su equipo.
    if not es_rol_global(usuario):
        prefijos = sorted({(u or "").rstrip("0") or u
                           for u in alcance_ubigeos(usuario)})
        visibles = {usuario.id}
        if prefijos:
            for uid, ub in db.query(UsuarioAlcance.usuario_id,
                                    UsuarioAlcance.ubigeo).all():
                if any((ub or "").startswith(p) for p in prefijos):
                    visibles.add(uid)
        filas = [f for f in filas if f.id in visibles]
        ids = [f.id for f in filas]
    alcance_por_usuario: dict[int, list[str]] = defaultdict(list)
    mesas_por_usuario: dict[int, int] = {}
    local_por_usuario: dict[int, str] = {}
    venue_por_usuario: dict[int, int] = {}
    coord_por_usuario: dict[int, int] = {}
    mesas_numeros_por_usuario: dict[int, list[str]] = defaultdict(list)
    coordina_por_usuario: dict[int, list[str]] = defaultdict(list)
    if ids:
        # Colegios que esta persona tiene a cargo: el dato que distingue a un
        # coordinador de local de un personero de mesa.
        for fila in (db.query(Venue.coordinador_id, Venue.name)
                     .filter(Venue.coordinador_id.in_(ids))
                     .order_by(Venue.name).all()):
            coordina_por_usuario[fila.coordinador_id].append(fila.name)
        for fila in (db.query(UsuarioAlcance.usuario_id, UsuarioAlcance.ubigeo)
                     .filter(UsuarioAlcance.usuario_id.in_(ids))
                     .order_by(UsuarioAlcance.ubigeo).all()):
            alcance_por_usuario[fila.usuario_id].append(fila.ubigeo)
        mesas_por_usuario = dict(
            db.query(AsignacionPersonero.usuario_id,
                     func.count(AsignacionPersonero.id))
            .filter(AsignacionPersonero.estado.in_(ESTADOS_PERSONERO_ACTIVO))
            .group_by(AsignacionPersonero.usuario_id)
            .all()
        )
        # Local y mesas concretas de cada ficha: la lista tiene que decir dónde
        # está la gente, no sólo cuántas mesas tiene.
        for fila in (db.query(AsignacionPersonero.usuario_id, Venue.id,
                              Venue.name, Venue.coordinador_id,
                              Table.numero_mesa)
                     .join(Table, Table.id == AsignacionPersonero.mesa_id)
                     .join(Venue, Venue.id == Table.venue_id)
                     .filter(AsignacionPersonero.usuario_id.in_(ids),
                             AsignacionPersonero.estado.in_(ESTADOS_PERSONERO_ACTIVO))
                     .order_by(AsignacionPersonero.usuario_id, Venue.name,
                               Table.numero_mesa)
                     .all()):
            local_por_usuario.setdefault(fila.usuario_id, fila.name)
            venue_por_usuario.setdefault(fila.usuario_id, fila.id)
            if fila.coordinador_id:
                coord_por_usuario.setdefault(fila.usuario_id, fila.coordinador_id)
            mesas_numeros_por_usuario[fila.usuario_id].append(fila.numero_mesa)

    coordinadores = {
        u.id: _coordinador_dict(u)
        for u in db.query(Usuario)
        .filter(Usuario.id.in_(set(coord_por_usuario.values()))).all()
    } if coord_por_usuario else {}

    fichas = []
    for f in filas:
        ubigeos = alcance_por_usuario.get(f.id, [])
        if ubigeos and all(_fuera_de_alcance(usuario, u) for u in ubigeos):
            continue
        fichas.append(_ficha_personero({
            # Un personero no tiene correo: se devuelve None, no la cadena
            # "None" que saldría de str().
            "id": f.id, "email": f.email, "dni": f.dni,
            "nombre": f"{f.nombres} {f.apellidos}".strip(),
            "nombres": f.nombres, "apellidos": f.apellidos,
            "telefono": f.telefono, "activo": f.activo,
            "ubigeo": ubigeos[0] if ubigeos else None,
            "foto_dni_url": f.foto_dni_url,
            "foto_dni_reverso_url": f.foto_dni_reverso_url,
            "dni_foto_registrada_at": f.dni_foto_registrada_at,
            "mesas": mesas_por_usuario.get(f.id, 0),
            "local": local_por_usuario.get(f.id),
            "venue_id": venue_por_usuario.get(f.id),
            "mesas_numeros": mesas_numeros_por_usuario.get(f.id, []),
            "coordinador_local": coordinadores.get(coord_por_usuario.get(f.id, -1)),
            "rol": f.rol,
            "cargo": ("COORDINADOR_LOCAL" if f.rol == "COORD_LOCAL"
                      else "PERSONERO"),
            "coordina_locales": coordina_por_usuario.get(f.id, []),
            "debe_cambiar_clave": f.debe_cambiar_clave,
            "creado_at": f.creado_at,
        }))

    con_foto = sum(1 for p in fichas if p["foto_dni_url"])
    return {
        "resumen": {
            "registrados": len(fichas),
            "con_foto": con_foto,
            "sin_foto": len(fichas) - con_foto,
            "activos": sum(1 for p in fichas if p["activo"]),
        },
        "personeros": fichas,
    }


@router.get("/personeros/consulta-dni")
def consulta_dni_personero(
    dni: str = Query(..., min_length=8, max_length=8, pattern=r"^\d{8}$"),
    usuario: Usuario = Depends(usuario_actual),
):
    """Nombre y apellidos de un DNI, para no escribirlos a mano en el alta.

    Tres respuestas posibles, y ninguna inventa datos. Siempre 200: el alta no
    debe romperse porque un tercero esté caído, y el cliente distingue el caso
    por `disponible` y `motivo`.

    * `disponible: true` con `nombres` y `apellidos` — lo normal.
    * `disponible: false, motivo: "no_encontrado"` — el DNI no existe.
    * `disponible: false, motivo: "sin_proveedor" | "proveedor_caido" |
      "limite"` — no se pudo consultar; el alta sigue a mano.

    Lo piden los roles que dan de alta personeros y los que crean cuentas en
    Usuarios: es un dato de identidad, no de cobertura, y el personero no lo
    necesita para nada. La pantalla que lo usa completa nombres y apellidos y
    deja el resto a mano si el proveedor no responde.
    """
    if usuario.rol not in ROLES_REGISTRAN_PERSONEROS:
        raise HTTPException(
            403, "Tu rol no puede dar de alta personeros.")

    try:
        datos = consulta_dni_svc.consultar(dni)
    except consulta_dni_svc.DniSinProveedor:
        return {"disponible": False, "dni": dni, "nombres": None,
                "apellidos": None, "motivo": "sin_proveedor"}
    except consulta_dni_svc.DniNoEncontrado:
        return {"disponible": False, "dni": dni, "nombres": None,
                "apellidos": None, "motivo": "no_encontrado"}
    except consulta_dni_svc.DniLimite as exc:
        logger.info("Consulta de DNI %s sin cuota: %s", dni, exc)
        return {"disponible": False, "dni": dni, "nombres": None,
                "apellidos": None, "motivo": "limite"}
    except consulta_dni_svc.DniProveedorCaido as exc:
        logger.warning("Consulta de DNI %s caída: %s", dni, exc)
        return {"disponible": False, "dni": dni, "nombres": None,
                "apellidos": None, "motivo": "proveedor_caido"}

    # Sólo identidad: el domicilio no lo entrega ningún proveedor de DNI (es
    # dato protegido, no público), así que la dirección se escribe en el alta.
    return {
        "disponible": True, "dni": dni,
        "nombres": datos["nombres"],
        "apellido_paterno": datos["apellido_paterno"],
        "apellido_materno": datos["apellido_materno"],
        "apellidos": datos["apellidos"],
    }


@router.post("/personeros", status_code=201)
def registrar_personero(body: SvPersoneroIn, db: Session = Depends(get_db),
                        usuario: Usuario = Depends(usuario_actual)):
    """Da de alta la cuenta de un personero para un distrito.

    El personero pertenece a un distrito (su alcance) y sólo lo crean los roles
    de `ROLES_REGISTRAN_PERSONEROS` dentro de su jurisdicción. El correo y la
    clave se generan si no vienen; la clave se devuelve **una sola vez** para
    entregársela al personero.

    Si el alta incluye `venue_id` (y opcionalmente `numeros_mesa`), la cuenta
    nace con esas mesas asignadas: el alta se hace en la puerta del local y no
    tiene sentido pedir la asignación en una segunda pantalla. Las mesas se
    validan contra el local antes de crear la cuenta, para no dejar altas a
    medias si un número viene mal.

    Con `cargo = COORDINADOR_LOCAL` la cuenta nace como COORD_LOCAL y queda a
    cargo del local (`venues.coordinador_id`). Ese local es obligatorio y, si
    ya tiene coordinador, el alta se niega salvo `reemplazar_coordinador`: no
    se desplaza a nadie por accidente. Las mesas siguen siendo opcionales —
    un coordinador puede o no cubrir mesa—, igual que para un personero.
    """
    if usuario.rol not in ROLES_REGISTRAN_PERSONEROS:
        raise HTTPException(403, "Tu rol no puede registrar personeros.")
    if body.ubigeo not in comp.UBIGEO_DISTRITO:
        raise HTTPException(422, "El distrito indicado no pertenece a Arequipa.")
    if _fuera_de_alcance(usuario, body.ubigeo):
        raise HTTPException(403, "El distrito está fuera de tu alcance territorial.")

    dni = body.dni.strip()
    if db.query(Usuario.id).filter(Usuario.dni == dni).first():
        raise HTTPException(409, f"El DNI {dni} ya tiene una cuenta registrada.")

    es_coordinador = body.cargo == "COORDINADOR_LOCAL"

    # Local y mesas: se valida todo ANTES de crear la cuenta, así un número de
    # mesa equivocado no deja un personero a medio asignar.
    venue: Venue | None = None
    mesas: list[Table] = []
    if body.venue_id is not None:
        venue = db.get(Venue, body.venue_id)
        if venue is None:
            raise HTTPException(404, "El local de votación no existe.")
        if (venue.ubigeo or "")[:6] != body.ubigeo:
            raise HTTPException(
                422, "El local de votación no pertenece al distrito elegido.")
        numeros = sorted({n.strip() for n in body.numeros_mesa if n.strip()})
        if numeros:
            if any(not n.isdigit() or len(n) != 6 for n in numeros):
                raise HTTPException(422, "Los números de mesa deben tener 6 dígitos.")
            encontradas = {
                t.numero_mesa: t for t in
                db.query(Table).filter(Table.venue_id == venue.id,
                                       Table.numero_mesa.in_(numeros)).all()
            }
            faltan = [n for n in numeros if n not in encontradas]
            if faltan:
                raise HTTPException(
                    422, f"Estas mesas no son del local {venue.name}: "
                         f"{', '.join(faltan)}")
            mesas = [encontradas[n] for n in numeros]

    # Un coordinador de local sin local no coordina nada: el cargo manda.
    if es_coordinador:
        if venue is None:
            raise HTTPException(
                422, "Un coordinador de local necesita el local que va a coordinar.")
        if venue.coordinador_id is not None and not body.reemplazar_coordinador:
            actual = db.get(Usuario, venue.coordinador_id)
            raise HTTPException(
                409,
                f"El local {venue.name} ya tiene coordinador: "
                f"{actual.nombre_completo if actual else 'otra cuenta'}. "
                "Confirmá el reemplazo para poner a esta persona a cargo.")

    # El personero es un registro del equipo, no una cuenta: no se le inventa
    # correo ni clave. Si algún día necesita entrar al sistema, se le crea una
    # cuenta aparte desde Usuarios, con las credenciales que elija el
    # coordinador. Aquí sólo se guarda a quién cubre qué mesa.
    nuevo = Usuario(
        email=None, dni=dni,
        nombres=body.nombres.strip(), apellidos=body.apellidos.strip(),
        telefono=(body.telefono or "").strip() or None,
        rol="COORD_LOCAL" if es_coordinador else "PERSONERO",
        password_hash=None,
        debe_cambiar_clave=False, activo=True,
    )
    db.add(nuevo)
    db.flush()
    db.add(UsuarioAlcance(usuario_id=nuevo.id, ubigeo=body.ubigeo))
    for mesa in mesas:
        db.add(AsignacionPersonero(
            usuario_id=nuevo.id, mesa_id=mesa.id, tipo="TITULAR",
            estado="ASIGNADO", asignado_por=usuario.id,
            notas="Asignada en el alta"))
    # El coordinador es del local, no de la persona: se guarda en el colegio y
    # lo heredan todos los personeros de esa IE.
    if es_coordinador and venue is not None:
        venue.coordinador_id = nuevo.id
    db.commit()
    db.refresh(nuevo)
    logger.info("%s registrado: DNI %s distrito %s, local %s, %d mesas, por %s",
                "coordinador de local" if es_coordinador else "personero",
                dni, body.ubigeo, venue.name if venue else "—",
                len(mesas), usuario.email)

    return {
        "usuario_id": nuevo.id,
        "nombre": nuevo.nombre_completo,
        "dni": nuevo.dni,
        "email": nuevo.email,
        "telefono": nuevo.telefono,
        "rol": nuevo.rol,
        "cargo": body.cargo,
        "ubigeo": body.ubigeo,
        "distrito": comp.UBIGEO_DISTRITO.get(body.ubigeo),
        "provincia": comp._nombre_provincia(body.ubigeo[:4]),
        "venue_id": venue.id if venue else None,
        "local": venue.name if venue else None,
        # Local que quedó a su cargo, o None si es personero de mesa.
        "coordina_local": venue.name if es_coordinador and venue else None,
        "mesas_asignadas": len(mesas),
        "sin_acceso": True,     # no se creó correo ni clave: no hay credenciales
        "foto_dni_url": None,
        "foto_dni_reverso_url": None,
    }


@router.post("/personeros/{usuario_id}/dni")
async def subir_foto_dni(usuario_id: int, file: UploadFile = File(...),
                         cara: str = Query("anverso", pattern="^(anverso|reverso)$"),
                         db: Session = Depends(get_db),
                         usuario: Usuario = Depends(usuario_actual)):
    """Archiva una cara del DNI del personero (anverso o reverso).

    Se llama justo después del alta y también al reemplazar una foto mala. La
    imagen se estandariza a 1200 px y JPEG ≤ 300 KB: es una foto de documento,
    no hace falta más resolución y así el archivo no crece.
    """
    if usuario.rol not in ROLES_REGISTRAN_PERSONEROS:
        raise HTTPException(403, "Tu rol no puede subir fotos de DNI.")
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(400, "El archivo debe ser una imagen (JPG o PNG).")

    objetivo = db.get(Usuario, usuario_id)
    if objetivo is None or objetivo.rol not in (*ROLES_EQUIPO_CAMPO, "DELEGADO_MESA"):
        raise HTTPException(404, "El personero no existe.")
    ubigeos = [a.ubigeo for a in objetivo.alcance]
    if ubigeos and all(_fuera_de_alcance(usuario, u) for u in ubigeos):
        raise HTTPException(403, "El personero está fuera de tu alcance territorial.")

    destino_dir = Path(settings.storage_local_dir) / "personeros_dni"
    destino_dir.mkdir(parents=True, exist_ok=True)
    nombre = (f"dni_{objetivo.dni}_{cara}_{datetime.now():%Y%m%d_%H%M%S}"
              f"_{uuid.uuid4().hex[:6]}.jpg")
    destino = destino_dir / nombre

    tmp_path = None
    try:
        contenido = await file.read()
        if len(contenido) > 12 * 1024 * 1024:
            raise HTTPException(413, "La imagen supera los 12 MB.")
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
            tmp.write(contenido)
            tmp_path = tmp.name
        destino.write_bytes(
            estandarizar_imagen(tmp_path, max_dimension=1200, calidad=82, max_kb=300))
    except HTTPException:
        raise
    except Exception as exc:  # imagen corrupta o formato no soportado
        raise HTTPException(422, f"No se pudo procesar la imagen: {exc}") from exc
    finally:
        if tmp_path:
            Path(tmp_path).unlink(missing_ok=True)

    columna = "foto_dni_url" if cara == "anverso" else "foto_dni_reverso_url"
    anterior = getattr(objetivo, columna)
    url = f"/storage/personeros_dni/{nombre}"
    setattr(objetivo, columna, url)
    objetivo.dni_foto_registrada_at = datetime.now()
    db.commit()

    # La foto reemplazada se borra del disco local para no acumular basura.
    if (anterior and settings.storage_backend == "local"
            and anterior.startswith("/storage/personeros_dni/")):
        (Path(settings.storage_local_dir)
         / anterior.replace("/storage/", "", 1)).unlink(missing_ok=True)

    logger.info("foto DNI %s de %s actualizada por %s",
                cara, objetivo.email, usuario.email)
    return {
        "usuario_id": objetivo.id,
        "cara": cara,
        "foto_url": url,
        "bytes": destino.stat().st_size,
        "registrada_at": objetivo.dni_foto_registrada_at.isoformat(),
    }


def _personero_gestionable(usuario: Usuario, usuario_id: int,
                           db: Session) -> Usuario:
    """El personero, si este usuario puede tocarlo. Si no, 403/404.

    Se reutiliza para editar y para eliminar: las dos son escrituras sobre una
    cuenta ajena y merecen la misma comprobación de rol y de territorio.
    """
    objetivo = db.get(Usuario, usuario_id)
    if objetivo is None or objetivo.rol not in ROLES_EQUIPO_CAMPO:
        raise HTTPException(404, "El personero no existe.")
    if usuario.rol not in ROLES_REGISTRAN_PERSONEROS:
        raise HTTPException(403, "Tu rol no puede modificar personeros.")

    distritos = alcance_ubigeos(objetivo) or []
    if usuario.rol in ROLES_GLOBALES:
        return objetivo
    if not distritos:
        raise HTTPException(403, "El personero no tiene distrito asignado.")
    if any(_fuera_de_alcance(usuario, u) for u in distritos):
        raise HTTPException(403, "El personero está fuera de tu alcance territorial.")
    return objetivo


def _reasignar_mesas(db: Session, objetivo: Usuario, venue_id: int | None,
                     numeros: list[str], usuario: Usuario,
                     ubigeo: str | None = None) -> int:
    """Deja al personero cubriendo exactamente las mesas indicadas.

    Reemplaza el destino entero (local + mesas): así se corrige un alta hecha a
    las apuradas, donde el colegio o los números salieron mal. Devuelve cuántas
    mesas quedaron asignadas.

    `ubigeo` es el distrito del destino cuando el editor lo cambió: el local se
    valida contra ese distrito y no contra el alcance viejo del personero, que
    es justo lo que se está corrigiendo.

    **No toca asignaciones con check-in.** Ese registro es la prueba de que la
    persona estuvo en la mesa el día de la jornada y no se puede reconstruir;
    si ya hay uno, se responde 409 y el camino es desactivar, no reasignar.
    """
    mesas: list[Table] = []
    if venue_id is not None:
        venue = db.get(Venue, venue_id)
        if venue is None:
            raise HTTPException(404, "El local de votación no existe.")
        if ubigeo:
            if (venue.ubigeo or "")[:6] != ubigeo:
                raise HTTPException(
                    422, "El local de votación no pertenece al distrito elegido.")
        else:
            distritos = alcance_ubigeos(objetivo) or []
            if distritos and (venue.ubigeo or "")[:6] not in distritos:
                raise HTTPException(
                    422, "El local no pertenece al distrito del personero.")

        limpios = sorted({n.strip() for n in numeros if n.strip()})
        if any(not n.isdigit() or len(n) != 6 for n in limpios):
            raise HTTPException(422, "Los números de mesa deben tener 6 dígitos.")
        if limpios:
            encontradas = {
                t.numero_mesa: t for t in
                db.query(Table).filter(Table.venue_id == venue.id,
                                       Table.numero_mesa.in_(limpios)).all()
            }
            faltan = [n for n in limpios if n not in encontradas]
            if faltan:
                raise HTTPException(
                    422, f"Estas mesas no son del local {venue.name}: "
                         f"{', '.join(faltan)}")
            mesas = [encontradas[n] for n in limpios]
    elif numeros:
        raise HTTPException(422, "Indicá el local de votación de esas mesas.")

    actuales = (db.query(AsignacionPersonero)
                .filter(AsignacionPersonero.usuario_id == objetivo.id).all())
    if actuales:
        ids = [a.id for a in actuales]
        con_checkin = (db.query(CheckinPersonero.id)
                       .filter(CheckinPersonero.asignacion_id.in_(ids))
                       .first())
        if con_checkin:
            raise HTTPException(
                409, "Este personero ya tiene un check-in en una de sus mesas: "
                     "cambiar el destino borraría esa evidencia. Desactivalo si "
                     "ya no cubre, o dejá sus mesas como están.")
        for asignacion in actuales:
            db.delete(asignacion)
        db.flush()

    for mesa in mesas:
        db.add(AsignacionPersonero(
            usuario_id=objetivo.id, mesa_id=mesa.id, tipo="TITULAR",
            estado="ASIGNADO", asignado_por=usuario.id,
            notas="Reasignada al editar la ficha"))
    return len(mesas)


def _mover_alcance(db: Session, objetivo: Usuario, ubigeo: str,
                   usuario: Usuario) -> str:
    """Muda al personero de distrito, con su alcance.

    El alcance es lo que hace que la ficha aparezca en el registro del
    coordinador correcto y lo que permite moverlo otra vez después. Si sólo se
    cambiaran las mesas, el personero seguiría colgado del distrito viejo y el
    coordinador nuevo no podría ni verlo.
    """
    if ubigeo not in comp.UBIGEO_DISTRITO:
        raise HTTPException(422, "El distrito indicado no pertenece a Arequipa.")
    if _fuera_de_alcance(usuario, ubigeo):
        raise HTTPException(403, "El distrito está fuera de tu alcance territorial.")

    actuales = {a.ubigeo for a in objetivo.alcance}
    if actuales == {ubigeo}:
        return ubigeo

    for fila in list(objetivo.alcance):
        db.delete(fila)
    db.flush()     # la PK es (usuario_id, ubigeo): borrar antes de insertar
    db.add(UsuarioAlcance(usuario_id=objetivo.id, ubigeo=ubigeo))
    return ubigeo


@router.patch("/personeros/{usuario_id}")
def editar_personero(usuario_id: int, body: SvPersoneroEditarIn,
                     db: Session = Depends(get_db),
                     usuario: Usuario = Depends(usuario_actual)):
    """Corrige los datos de la ficha y, si hace falta, sus mesas y su distrito.

    Sirve para lo que siempre pasa en el local: el nombre llegó mal del DNI,
    el teléfono se dictó con un dígito cambiado, el personero ya no va a
    trabajar —o le tocó otro colegio y hay que mover sus mesas sin borrar la
    ficha y volver a empezar—. El colegio nuevo puede estar en otro distrito:
    en ese caso `ubigeo` lo mueve también de alcance.
    """
    objetivo = _personero_gestionable(usuario, usuario_id, db)

    if body.nombres is not None:
        objetivo.nombres = body.nombres.strip()
    if body.apellidos is not None:
        objetivo.apellidos = body.apellidos.strip()
    if body.telefono is not None:
        objetivo.telefono = body.telefono.strip() or None
    if body.activo is not None:
        objetivo.activo = body.activo
        if not body.activo:
            # Desactivar es también cortar el acceso: sin esto, un token vivo
            # seguiría entrando con la cuenta "inactiva".
            objetivo.intentos_fallidos = 0
            # Y si coordinaba un colegio, el colegio no puede quedar a cargo de
            # alguien que ya no está: se libera para que se asigne a otro.
            db.query(Venue).filter(Venue.coordinador_id == objetivo.id).update(
                {Venue.coordinador_id: None}, synchronize_session=False)

    mesas_asignadas: int | None = None
    # El distrito se valida antes de tocar mesas: si el que edita no llega a
    # ese distrito, el 403 tiene que salir sin haber borrado una asignación.
    if body.ubigeo is not None:
        if body.ubigeo not in comp.UBIGEO_DISTRITO:
            raise HTTPException(
                422, "El distrito indicado no pertenece a Arequipa.")
        if _fuera_de_alcance(usuario, body.ubigeo):
            raise HTTPException(
                403, "El distrito está fuera de tu alcance territorial.")

    if body.mesas is not None:
        mesas_asignadas = _reasignar_mesas(
            db, objetivo, body.venue_id, body.mesas, usuario, body.ubigeo)

    # Después de reasignar: si el local es de otro distrito, el alcance se muda
    # con él. Hacerlo al final deja que un error de mesas no mueva a nadie.
    distrito = objetivo.alcance[0].ubigeo if objetivo.alcance else None
    if body.ubigeo is not None:
        distrito = _mover_alcance(db, objetivo, body.ubigeo, usuario)

    db.commit()
    db.refresh(objetivo)
    logger.info("personero %s editado por %s", objetivo.dni, usuario.email)

    return {
        "usuario_id": objetivo.id,
        "nombre": objetivo.nombre_completo,
        "dni": objetivo.dni,
        "email": objetivo.email,
        "telefono": objetivo.telefono,
        "activo": _activo_booleano(objetivo.activo),
        "mesas_asignadas": mesas_asignadas,
        "ubigeo": distrito,
    }


@router.delete("/personeros/{usuario_id}")
def eliminar_personero(usuario_id: int, db: Session = Depends(get_db),
                       usuario: Usuario = Depends(usuario_actual)):
    """Borra la cuenta del personero y sus asignaciones. Sólo SUPER_ADMIN.

    El borrado es administrativo: los coordinadores dan de alta, editan y
    desactivan (eso saca al personero del equipo conservando su historial),
    pero eliminar fichas —y con ellas asignaciones y evidencia— lo decide el
    Super Admin.

    Se niega si la cuenta tiene check-ins: esos registros son la prueba de que
    la persona estuvo en la mesa el día de la elección y no se pueden
    recuperar después. En ese caso el camino es desactivarla.
    """
    if usuario.rol != "SUPER_ADMIN":
        raise HTTPException(
            403, "Sólo el Super Admin elimina personeros. Para sacarlo del "
                 "equipo sin perder su historial, desactivalo.")
    objetivo = _personero_gestionable(usuario, usuario_id, db)

    ids_asignacion = [fila.id for fila in
                      db.query(AsignacionPersonero.id)
                      .filter(AsignacionPersonero.usuario_id == objetivo.id).all()]
    checkins = 0
    if ids_asignacion:
        checkins = (db.query(func.count(CheckinPersonero.id))
                    .filter(CheckinPersonero.asignacion_id.in_(ids_asignacion))
                    .scalar() or 0)
    if checkins:
        raise HTTPException(
            409,
            f"{objetivo.nombre_completo} tiene {checkins} check-in(s) registrados. "
            "Desactivalo en vez de eliminarlo: los check-ins son la prueba de "
            "que estuvo en la mesa.")

    nombre, email = objetivo.nombre_completo, objetivo.email
    if ids_asignacion:      # sin asignaciones no hay check-ins que borrar
        db.query(CheckinPersonero).filter(
            CheckinPersonero.asignacion_id.in_(ids_asignacion)).delete(
                synchronize_session=False)
    db.query(AsignacionPersonero).filter(
        AsignacionPersonero.usuario_id == objetivo.id).delete(
            synchronize_session=False)
    # Un personero puede coordinar su colegio (`venues.coordinador_id`). En
    # SQLite no hay FK que lo pase a NULL al borrar la ficha; se limpia a mano
    # para que el local no quede apuntando a alguien que ya no existe.
    db.query(Venue).filter(Venue.coordinador_id == objetivo.id).update(
        {Venue.coordinador_id: None}, synchronize_session=False)
    # Alcance y sesiones cuelgan del usuario con delete-orphan: el ORM los
    # borra al eliminar la cuenta, así que no se tocan a mano.
    db.delete(objetivo)
    db.commit()

    logger.info("personero %s (%s) eliminado por %s", email, nombre, usuario.email)
    return {"ok": True, "eliminado": nombre, "mesas_liberadas": len(ids_asignacion)}


@router.get("/catalogo-distritos")
def catalogo_distritos():
    """Los 109 distritos de Arequipa, para dar de alta una mesa huérfana."""
    return [
        {
            "ubigeo": ubigeo,
            "distrito": distrito,
            "provincia": comp._nombre_provincia(ubigeo[:4]),
        }
        for ubigeo, distrito in sorted(comp.UBIGEO_DISTRITO.items())
    ]


@router.post("/mesas", status_code=201)
def crear_mesa(body: SvMesaIn, db: Session = Depends(get_db),
               usuario: Usuario = Depends(usuario_actual)):
    """Da de alta una mesa que no está en el padrón (sólo roles globales).

    El padrón ONPE descargado puede no traer una mesa que sí existe en el
    local (mesa nueva, cambio de local o error de la relación). El alta crea la
    mesa en `tables` para que se pueda digitar su acta; si el local no existe
    en el distrito, lo crea reutilizando las coordenadas de un local vecino.
    """
    if usuario.rol not in ROLES_GLOBALES:
        raise HTTPException(
            403, "Sólo SUPER_ADMIN o DIGITADOR_GLOBAL pueden dar de alta mesas.")

    numero = "".join(ch for ch in body.numero_mesa if ch.isdigit())
    if not 1 <= len(numero) <= 6:
        raise HTTPException(422, "El número de mesa debe tener hasta 6 dígitos.")
    numero = numero.zfill(6)

    if db.query(Table).filter(Table.numero_mesa == numero).first() is not None:
        raise HTTPException(409, f"La mesa {numero} ya existe en el padrón.")
    if body.ubigeo not in comp.UBIGEO_DISTRITO:
        raise HTTPException(422, "El distrito indicado no pertenece a Arequipa.")

    venue = None
    if body.venue_id is not None:
        venue = db.query(Venue).filter(Venue.id == body.venue_id).first()
        if venue is None:
            raise HTTPException(404, "El local indicado no existe.")
        if (venue.ubigeo or "") != body.ubigeo:
            raise HTTPException(422, "El local pertenece a otro distrito.")
    else:
        venue = (
            db.query(Venue)
            .filter(
                Venue.ubigeo == body.ubigeo,
                func.lower(Venue.name) == body.local.strip().lower(),
            )
            .first()
        )

    if venue is None:
        # Sin coordenadas propias, se hereda el punto de un local del distrito
        # para que el mapa siga ubicando la mesa en su territorio.
        referencia = (
            db.query(Venue).filter(Venue.ubigeo == body.ubigeo).first()
            or db.query(Venue).first()
        )
        venue = Venue(
            name=body.local.strip(),
            sector=(body.sector or "SIN SECTOR").strip() or "SIN SECTOR",
            address=(body.direccion or "").strip() or None,
            latitude=referencia.latitude if referencia else -16.3989,
            longitude=referencia.longitude if referencia else -71.5350,
            ubigeo=body.ubigeo,
            total_tables=0,
        )
        db.add(venue)
        db.flush()

    mesa = Table(
        venue_id=venue.id,
        numero_mesa=numero,
        electores_habiles=body.electores_habiles or None,
        status="pending",
    )
    db.add(mesa)
    venue.total_tables = (venue.total_tables or 0) + 1
    db.commit()
    db.refresh(mesa)
    return _mesa_dict(mesa, venue)


# ---------------------------------------------------------------------------
# Excel de actas: plantilla para capturar fuera del sistema y su importación
# ---------------------------------------------------------------------------

@router.get("/actas/plantilla.xlsx")
def plantilla_actas_excel(ubigeo: str | None = Query(
                              default=None, max_length=6,
                              description="Prefijo INEI para recortar el "
                                          "padrón (0403 = provincia Camaná)"),
                          db: Session = Depends(get_db),
                          usuario: Usuario = Depends(usuario_actual)):
    """Excel con una fila por mesa para capturar votos fuera del sistema.

    Es el plan B de la jornada: si la app de campo o la red fallan, el
    personero anota los votos en la hoja (o en papel y luego al Excel) y el
    coordinador los carga con POST /actas/importar. Las columnas de votos
    llevan los nombres de las dos fórmulas en orden de cédula; el importador
    las empareja por posición, no por texto.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    proceso = _proceso_o_404(db)
    candidatos = sorted(comp.candidatos_de(db, proceso.id),
                        key=lambda c: c.orden_cedula)

    limpio = "".join(ch for ch in (ubigeo or "") if ch.isdigit())[:6]
    ambito = ambito_de(db, usuario)
    qry = (
        db.query(Table, Venue)
        .join(Venue, Venue.id == Table.venue_id)
        .order_by(Venue.ubigeo, Venue.name, Table.numero_mesa)
    )
    if limpio:
        qry = qry.filter(Venue.ubigeo.like(f"{limpio}%"))
    # Mismo recorte que el tablero: un coordinador no descarga el padrón de
    # locales que no le tocan, ni siquiera en Excel.
    if ambito is not None:
        qry = ambito.filtrar_venues(qry)
    filas = qry.all()

    # Estado de cada mesa en este proceso: la plantilla no sólo lista el
    # padrón, también dice qué falta. Se calcula de una sola consulta.
    estados: dict[int, str] = {}
    if filas:
        q_estados = db.query(SvActa.mesa_id, SvActa.estado).filter(
            SvActa.proceso_id == proceso.id,
            SvActa.mesa_id.in_([m.id for m, _ in filas]),
        )
        if ambito is not None:
            q_estados = ambito.filtrar_actas(q_estados)
        estados = {int(mid): est for mid, est in q_estados.all()}

    wb = Workbook()
    ws = wb.active
    ws.title = "actas"
    ws.append(
        ["NUMERO_MESA", "LOCAL", "DISTRITO", "PROVINCIA",
         "ELECTORES_HABILES", "ESTADO"]
        + [f"VOTOS {c.nombre} ({c.organizacion})" for c in candidatos]
        + ["BLANCOS", "NULOS", "IMPUGNADOS", "VOTANTES", "IMAGEN_URL"]
    )
    # Dos tonos de cabecera: el negro es lo que se llena, el gris es lo que el
    # sistema ya sabe (ubicación y estado) y no se debe tocar.
    informativas = {2, 3, 4, 6}
    for i, celda in enumerate(ws[1], start=1):
        celda.font = Font(bold=True, color="FFFFFF", size=9)
        celda.fill = PatternFill(
            "solid", fgColor="6E6E73" if i in informativas else "1D1D1F")
        celda.alignment = Alignment(wrap_text=True, vertical="center")
    ws.row_dimensions[1].height = 32

    banda = PatternFill("solid", fgColor="F4F4F6")
    filete = Border(bottom=Side(style="hair", color="D6D6D6"))
    ultima_col = 6 + len(candidatos) + 5
    local_previo: int | None = None
    alterna = False
    for mesa, venue in filas:
        if venue.id != local_previo:
            # Cada colegio es un bloque: la banda alterna lo hace visible de un
            # vistazo al bajar la hoja, sin leer el nombre repetido en 40 filas.
            alterna = not alterna if local_previo is not None else False
            local_previo = venue.id
        estado = estados.get(mesa.id)
        ws.append([
            mesa.numero_mesa,
            venue.name or "",
            comp.UBIGEO_DISTRITO.get(venue.ubigeo or "", ""),
            comp._nombre_provincia((venue.ubigeo or "")[:4]),
            # En blanco: el padrón no publica los electores hábiles por mesa y
            # un 250 de relleno se confundiría con el número real del acta.
            None,
            estado or "PENDIENTE",
            # Las casillas de votos nacen vacías: llenar sólo lo contado.
            None, None,
            None, None, None, None, None,
        ])
        fila = ws.max_row
        for col in range(1, ultima_col + 1):
            celda = ws.cell(fila, col)
            celda.border = filete
            if alterna:
                celda.fill = banda

    anchos = ([13, 36, 20, 16, 15, 15] + [22] * len(candidatos)
              + [10, 10, 12, 10, 30])
    for i, ancho in enumerate(anchos, start=1):
        ws.column_dimensions[get_column_letter(i)].width = ancho
    # Congela mesa + local: al correr a la derecha para escribir votos, la
    # ubicación de la fila sigue a la vista.
    ws.freeze_panes = "C2"
    # Con el filtro puesto, ubicar una mesa es elegir su local o su distrito en
    # la flecha del encabezado, sin recorrer miles de filas.
    ws.auto_filter.ref = f"A1:{get_column_letter(ultima_col)}{ws.max_row}"
    ws.sheet_properties.tabColor = "EC2D25"

    hoja = wb.create_sheet("LEEME")
    hoja.column_dimensions["A"].width = 110
    for linea in [
        "Captura de votos en Excel — Cómputo Rápido Arequipa 2026",
        "",
        "CÓMO UBICAR UNA MESA:",
        "  · La hoja viene ordenada por provincia → distrito → local → mesa.",
        "  · Usá la flecha del encabezado (fila 1) para filtrar por LOCAL,",
        "    DISTRITO o ESTADO, o Ctrl+B para buscar el número de mesa.",
        "  · NUMERO_MESA y LOCAL quedan fijos al correr a la derecha.",
        f"  · Esta plantilla trae {len(filas)} mesas: sólo las de tu alcance.",
        "",
        "CÓMO LLENAR LA HOJA «actas»:",
        "  1. Una fila por mesa (ya vienen todas del padrón; no cambiar NUMERO_MESA).",
        "  2. Llenar SOLO las mesas contadas: una fila vacía se salta.",
        "  3. VOTOS: dos casillas, en el orden de la cédula (izquierda = casilla 1).",
        "  4. BLANCOS, NULOS, IMPUGNADOS y VOTANTES: tal cual el acta física.",
        "     Si VOTANTES queda vacío se calcula: votos + blancos + nulos + impugnados.",
        "  5. ELECTORES_HABILES: sólo si el acta lo imprime. Puede quedar vacío:",
        "     el padrón no publica este dato y el sistema no lo exige.",
        "  6. IMAGEN_URL (opcional): ruta de la foto ya subida al sistema",
        "     (/storage/actas_sv/…). La foto es OPCIONAL: el acta se contabiliza",
        "     igual sin ella (regla S5) y la imagen se agrega después.",
        "",
        "COLUMNAS GRISES (no se editan):",
        "  LOCAL, DISTRITO, PROVINCIA y ESTADO las pone el sistema. ESTADO dice",
        "  si la mesa ya tiene acta (CONTABILIZADA, OBSERVADA, ENVIADA_JEE…) o si",
        "  sigue PENDIENTE; se ignora al cargar el Excel.",
        "",
        "CÓMO CARGARLO: Actas → «Cargar Excel», donde se pueden elegir VARIOS",
        "archivos a la vez (uno por distrito o provincia): el resumen se abre",
        "consolidado por distrito. El sistema aplica las mismas",
        "reglas ONPE que la digitación manual (cuadre de votantes, casillas",
        "en ceros, padrón) y reporta fila por fila lo que no pudo registrar.",
        "Una mesa ya CONTABILIZADA no se toca desde el Excel: la rectificación",
        "es manual y queda auditada.",
    ]:
        hoja.append([linea])
    # Título y encabezados en negrita sin contar filas a mano: al agregar una
    # instrucción las referencias fijas (A4, A11…) apuntaban a otro renglón.
    for celda in hoja["A"]:
        texto = str(celda.value or "")
        if celda.row == 1 or (texto and texto == texto.upper()):
            celda.font = Font(bold=True)

    etiqueta = limpio or "arequipa"
    nombre = f"actas_{etiqueta}_{datetime.now().strftime('%Y%m%d-%H%M')}.xlsx"
    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    logger.info("plantilla de actas generada (%s mesas, ubigeo=%s) por %s",
                len(filas), limpio or "todo", usuario.email)
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


@router.post("/actas/importar")
async def importar_actas_excel(request: Request,
                               archivo: UploadFile = File(...),
                               db: Session = Depends(get_db),
                               usuario: Usuario = Depends(usuario_actual)):
    """Registro en lote desde el Excel de captura (plan B de la jornada).

    Cada fila con datos pasa por el MISMO núcleo que la digitación manual
    (_guardar_acta): validación ONPE, auditoría y regla de contabilización
    incluidas. Una fila con error no aborta las demás; el resumen cuenta
    registradas y detalla los errores por número de fila.

    El archivo puede traer mesas de varios distritos: el resumen los abre en
    `por_distrito` para consolidar la carga de la jornada sin depender de qué
    distrito se esté mirando en la pantalla.
    """
    from openpyxl import load_workbook

    if (archivo.filename or "").lower().endswith(".xlsx") is False:
        raise HTTPException(422, "El archivo debe ser .xlsx (la plantilla de actas).")
    datos = await archivo.read()
    if len(datos) > 5 * 1024 * 1024:
        raise HTTPException(422, "El Excel supera los 5 MB.")
    try:
        wb = load_workbook(io.BytesIO(datos), read_only=True, data_only=True)
    except Exception as e:
        raise HTTPException(422, f"No se pudo leer el Excel: {e}") from e

    ws = wb["actas"] if "actas" in wb.sheetnames else wb[wb.sheetnames[0]]
    filas_iter = ws.iter_rows(values_only=True)
    try:
        cabecera = next(filas_iter)
    except StopIteration:
        raise HTTPException(422, "El Excel está vacío.") from None

    def texto_celda(valor) -> str:
        if valor is None:
            return ""
        if isinstance(valor, float) and valor.is_integer():
            return str(int(valor))
        return str(valor).strip()

    def entero_celda(valor) -> int | None:
        """Número de casilla; '' o texto no numérico → None (se salta)."""
        if valor is None or (isinstance(valor, str) and not valor.strip()):
            return None
        try:
            n = int(float(valor))
        except (TypeError, ValueError):
            raise ValueError(f"«{valor}» no es un número de votos válido")
        if n < 0:
            raise ValueError("no se aceptan votos negativos")
        return n

    # Columnas fijas y columnas de votos (por posición: el orden de la
    # cédula en la plantilla es el orden de los candidatos del proceso).
    cabeceras = [texto_celda(c).upper() for c in cabecera]
    try:
        col_mesa = cabeceras.index("NUMERO_MESA")
    except ValueError:
        raise HTTPException(
            422, "Falta la columna NUMERO_MESA (usá la plantilla que genera "
                 "«Plantilla Excel»).") from None

    def col_de(nombre: str) -> int | None:
        return cabeceras.index(nombre) if nombre in cabeceras else None

    col_electores = col_de("ELECTORES_HABILES")
    col_blancos = col_de("BLANCOS")
    col_nulos = col_de("NULOS")
    col_impugnados = col_de("IMPUGNADOS")
    col_votantes = col_de("VOTANTES")
    col_imagen = col_de("IMAGEN_URL")
    cols_votos = [i for i, h in enumerate(cabeceras) if h.startswith("VOTOS")]

    proceso = _proceso_o_404(db)
    candidatos = sorted(comp.candidatos_de(db, proceso.id),
                        key=lambda c: c.orden_cedula)
    if len(cols_votos) != len(candidatos):
        raise HTTPException(
            422, f"La plantilla trae {len(cols_votos)} columnas de votos y la "
                 f"cédula tiene {len(candidatos)} candidatos: descargá la "
                 "plantilla de nuevo («Plantilla Excel»).")

    resumen: dict = {"registradas": 0, "contabilizadas": 0,
                     "omitidas": 0, "errores": []}
    # Consolidado por distrito: la carga de la jornada llega en varios
    # archivos y cada uno puede traer mesas de más de un distrito.
    por_distrito: dict[str, dict] = {}

    def _bucket(ubigeo: str, distrito: str) -> dict:
        return por_distrito.setdefault(ubigeo or "?", {
            "ubigeo": ubigeo or "",
            "distrito": distrito or "Sin distrito",
            "registradas": 0, "contabilizadas": 0, "omitidas": 0,
            "errores": 0,
        })

    for n_fila, fila in enumerate(filas_iter, start=2):
        if not any(texto_celda(v) for v in fila):
            continue
        numero = texto_celda(fila[col_mesa]) if col_mesa < len(fila) else ""
        # La mesa se resuelve ANTES de leer las cifras: una fila con una
        # casilla ilegible también tiene distrito y debe contarse ahí.
        mesa = venue = None
        if numero:
            fila_padron = (
                db.query(Table, Venue)
                .join(Venue, Venue.id == Table.venue_id)
                .filter(Table.numero_mesa == numero.strip())
                .first()
            )
            if fila_padron is not None:
                mesa, venue = fila_padron
        ubigeo = (venue.ubigeo if venue else "") or ""
        distrito = (comp.UBIGEO_DISTRITO.get(ubigeo, "") if ubigeo
                    else "") or "Sin distrito"
        bucket = _bucket(ubigeo, distrito)
        try:
            casillas: list[int | None] = []
            for i in cols_votos:
                casillas.append(entero_celda(fila[i]) if i < len(fila) else None)
            blancos = entero_celda(fila[col_blancos]) if col_blancos is not None and col_blancos < len(fila) else None
            nulos = entero_celda(fila[col_nulos]) if col_nulos is not None and col_nulos < len(fila) else None
            impugnados = entero_celda(fila[col_impugnados]) if col_impugnados is not None and col_impugnados < len(fila) else None
            votantes = entero_celda(fila[col_votantes]) if col_votantes is not None and col_votantes < len(fila) else None
            electores = entero_celda(fila[col_electores]) if col_electores is not None and col_electores < len(fila) else None
            imagen = texto_celda(fila[col_imagen]) if col_imagen is not None and col_imagen < len(fila) else ""

            if not numero and all(v is None for v in casillas):
                # Fila suelta sin número: no hay mesa a la que asignarla.
                resumen["omitidas"] += 1
                bucket["omitidas"] += 1
                continue

            # Fila de padrón sin contar todavía: se salta en silencio, pero
            # queda contada en su distrito para ver la cobertura de la carga.
            if all(v is None for v in casillas) and all(
                    v is None for v in (blancos, nulos, impugnados, votantes)):
                resumen["omitidas"] += 1
                bucket["omitidas"] += 1
                continue

            if not numero:
                raise ValueError("fila sin NUMERO_MESA")
            if mesa is None:
                raise ValueError(f"la mesa {numero} no está en el padrón")

            existente = (
                db.query(SvActa)
                .filter(SvActa.proceso_id == proceso.id, SvActa.mesa_id == mesa.id)
                .first()
            )
            if existente is not None and existente.estado == "CONTABILIZADA":
                raise ValueError(
                    "ya está CONTABILIZADA: la rectificación es manual "
                    "(con motivo) y queda auditada")

            body = SvActaIn(
                numero_mesa=numero.strip(),
                votos={str(c.id): v for c, v in zip(candidatos, casillas)
                       if v is not None},
                blancos=blancos or 0,
                nulos=nulos or 0,
                impugnados=impugnados or 0,
                total_votantes=votantes,
                electores_habiles=electores,
                imagen_url=imagen or None,
                contabilizar=True,
            )
            resultado = _guardar_acta(body, request, db, usuario)
            resumen["registradas"] += 1
            bucket["registradas"] += 1
            if resultado["contabilizada"]:
                resumen["contabilizadas"] += 1
                bucket["contabilizadas"] += 1
        except (HTTPException, ValueError) as e:
            db.rollback()
            detalle = e.detail if isinstance(e, HTTPException) else str(e)
            bucket["errores"] += 1
            resumen["errores"].append({
                "fila": n_fila, "mesa": numero, "ubigeo": ubigeo,
                "distrito": distrito, "error": str(detalle)})
        except Exception as e:  # noqa: BLE001 — una fila no tumba la carga
            db.rollback()
            logger.exception("fila %s del Excel de actas: %s", n_fila, e)
            bucket["errores"] += 1
            resumen["errores"].append({
                "fila": n_fila, "mesa": numero, "ubigeo": ubigeo,
                "distrito": distrito,
                "error": f"error inesperado: {e}"})

    wb.close()
    resumen["por_distrito"] = sorted(
        por_distrito.values(), key=lambda d: d["distrito"].lower())
    logger.info("importación de actas: %s registradas (%s contabilizadas), "
                "%s omitidas, %s errores, %s distritos (por %s)",
                resumen["registradas"], resumen["contabilizadas"],
                resumen["omitidas"], len(resumen["errores"]),
                len(resumen["por_distrito"]), usuario.email)
    return resumen


def _venue_de_mesa(db: Session, mesa: Table) -> Venue | None:
    return db.query(Venue).filter(Venue.id == mesa.venue_id).first()


def _exigir_mesa_en_alcance(db: Session, usuario: Usuario, mesa: Table) -> None:
    """403 si la mesa queda fuera del ámbito del usuario.

    Lo usan las ESCRITURAS (alta o rectificación de acta y subida de foto):
    leer recortado no sirve de nada si después se puede cargar el acta de una
    mesa ajena tecleando su número.
    """
    ambito = ambito_de(db, usuario)
    if ambito is None:
        return
    if not ambito.permite_venue(_venue_de_mesa(db, mesa)):
        raise HTTPException(
            403, f"La mesa {mesa.numero_mesa} está fuera de tu alcance territorial.")


def _acta_visible(db: Session, ambito, acta: SvActa) -> bool:
    """¿El acta cae dentro del ámbito del usuario? (fichas puntuales)."""
    if ambito is None:
        return True
    if ambito.venues is not None:
        mesa = db.query(Table).filter(Table.id == acta.mesa_id).first()
        return mesa is not None and mesa.venue_id in ambito.venues
    return ambito.permite_ubigeo(acta.ubigeo or "")


@router.get("/actas/{numero_mesa}")
def get_acta(numero_mesa: str, db: Session = Depends(get_db),
             usuario: Usuario = Depends(usuario_actual)):
    proceso = _proceso_o_404(db)
    ambito = ambito_de(db, usuario)
    acta = (
        db.query(SvActa)
        .filter(SvActa.proceso_id == proceso.id, SvActa.numero_mesa == numero_mesa)
        .first()
    )
    if acta is not None and not _acta_visible(db, ambito, acta):
        raise HTTPException(403, "Esa mesa está fuera de tu alcance territorial.")
    if acta is None:
        mesa = db.query(Table).filter(Table.numero_mesa == numero_mesa).first()
        if mesa is None:
            raise HTTPException(404, "La mesa no existe en el padrón")
        venue = db.query(Venue).filter(Venue.id == mesa.venue_id).first()
        if ambito is not None and not ambito.permite_venue(venue):
            raise HTTPException(403, "Esa mesa está fuera de tu alcance territorial.")
        ubigeo = (venue.ubigeo if venue else "") or ""
        # Se devuelve la ficha del padrón (no sólo un 404) porque la app móvil
        # necesita local, distrito y electores hábiles antes de digitar.
        return {
            "numero_mesa": numero_mesa,
            "ubigeo": ubigeo,
            "distrito": comp.UBIGEO_DISTRITO.get(ubigeo, ""),
            "provincia": comp._nombre_provincia(ubigeo[:4]),
            "local": venue.name if venue else None,
            # En blanco hasta que el acta lo declare: el 250 del padrón es un
            # relleno y no debe leerse como dato de esta mesa.
            "electores_habiles": None,
            "total_votantes": 0,
            "blancos": 0,
            "nulos": 0,
            "impugnados": 0,
            "votos": [],
            "estado": "PENDIENTE",
            "mensaje": "Mesa del padrón sin acta registrada.",
        }
    cands = {c.id: c for c in comp.candidatos_de(db, proceso.id)}
    detalle = _acta_dict(acta, cands)
    detalle["auditoria"] = [
        {
            "accion": a.accion,
            "usuario_email": a.usuario_email,
            "usuario_rol": a.usuario_rol,
            "motivo": a.motivo,
            "created_at": a.created_at.isoformat() if a.created_at else None,
            "anteriores": json.loads(a.valores_anteriores or "{}"),
            "nuevos": json.loads(a.valores_nuevos or "{}"),
        }
        for a in db.query(SvAuditoria)
        .filter(SvAuditoria.acta_id == acta.id)
        .order_by(SvAuditoria.id.desc())
        .all()
    ]
    return detalle


@router.get("/normas")
def get_normas(db: Session = Depends(get_db)):
    """Checklist operativo de la jornada y base normativa del balotaje."""
    proceso = comp.proceso_actual(db)
    return {
        "proceso": comp._proceso_dict(proceso) if proceso else None,
        "base_legal": [
            {
                "norma": "Ley N° 26859 — Ley Orgánica de Elecciones",
                "aporte": "Regula la jornada: instalación de mesas, sufragio de 07:00 a 17:00, "
                          "escrutinio en acto público y entrega de actas.",
            },
            {
                "norma": "Ley N° 27683 — Ley de Elecciones Regionales",
                "aporte": "Establece la segunda elección para gobernador y vicegobernador "
                          "regional entre las dos listas más votadas cuando ninguna alcanza "
                          "el 30 % de los votos válidos.",
            },
            {
                "norma": "Ley N° 29490 / Ley de Organizaciones Políticas",
                "aporte": "Personería y representación de personeros ante la mesa.",
            },
            {
                "norma": "Reglamento de Elecciones Regionales (ONPE/JNE)",
                "aporte": "Cédula de sufragio, acta electoral, cómputo y publicación de "
                          "resultados en el portal de la ONPE.",
            },
        ],
        "reglas_acta": [
            {"codigo": "S0", "regla": "Acta en ceros", "severidad": "BLOQUEANTE"},
            {"codigo": "S1", "regla": "Σ votos + blancos + nulos + impugnados = total de votantes",
             "severidad": "ADVERTENCIA"},
            {"codigo": "S2", "regla": "Total de votantes ≤ electores hábiles", "severidad": "BLOQUEANTE"},
            {"codigo": "S3", "regla": "Sin casillas negativas", "severidad": "BLOQUEANTE"},
            {"codigo": "S4", "regla": "Una sola acta contabilizada por mesa", "severidad": "BLOQUEANTE"},
            {"codigo": "S5", "regla": "Fotografía del acta (opcional, evidencia recomendada)", "severidad": "ADVERTENCIA"},
            {"codigo": "S6", "regla": "Concentración > 90 % exige doble confirmación", "severidad": "ADVERTENCIA"},
            {"codigo": "S7", "regla": "Empate exacto: no se proclama en mesa", "severidad": "ADVERTENCIA"},
            {"codigo": "S8", "regla": "Participación < 25 % del padrón", "severidad": "ADVERTENCIA"},
        ],
        "checklist_jornada": [
            "Instalación de mesa con los tres miembros (presidente, secretario y tercer miembro) y personeros acreditados.",
            "Sufragio de 07:00 a 17:00; se cierra la mesa si no quedan electores en la fila.",
            "Escrutinio público: se abren las ánforas y se cuenta voto por voto ante los personeros.",
            "Se consigna en el acta: electores hábiles, ciudadanos que votaron, votos por organización, blancos, nulos e impugnados.",
            "El acta se firma por los tres miembros de mesa y los personeros que lo deseen; las observaciones van por escrito.",
            "La mesa entrega el acta al personal de la ONPE para su transmisión; el personero conserva su copia.",
            "Las actas observadas o impugnadas se elevan al Jurado Electoral Especial (JEE) para su resolución.",
        ],
        "plazos": [
            "Publicación de resultados: en tiempo real en el portal de la ONPE, acta por acta.",
            "Proclamación: el JNE proclama al ganador tras el cómputo y la resolución de actas observadas.",
            "No existe tercera vuelta: el balotaje se define por mayoría simple de votos válidos.",
        ],
    }


@router.get("/export/actas.csv")
def export_actas(db: Session = Depends(get_db),
                 usuario: Usuario = Depends(usuario_actual)):
    """CSV de actas contabilizadas para el acta de cómputo y el JEE."""
    proceso = _proceso_o_404(db)
    cands = {c.id: c for c in comp.candidatos_de(db, proceso.id)}
    qry = db.query(SvActa).filter(SvActa.proceso_id == proceso.id)
    ambito = ambito_de(db, usuario)
    if ambito is not None:
        qry = ambito.filtrar_actas(qry)
    actas = qry.order_by(SvActa.numero_mesa).all()
    buffer = io.StringIO()
    w = csv.writer(buffer, delimiter=";", lineterminator="\n")
    w.writerow(["numero_mesa", "ubigeo", "distrito", "provincia", "estado",
                "electores_habiles", "total_votantes", "blancos", "nulos",
                "impugnados", "diferencia"]
                + [f"votos_{c.organizacion}" for c in cands.values()])
    for a in actas:
        votos = {int(v.candidato_id): int(v.votos) for v in a.votos}
        w.writerow([
            a.numero_mesa, a.ubigeo,
            comp.UBIGEO_DISTRITO.get(a.ubigeo or "", ""),
            comp._nombre_provincia((a.ubigeo or "")[:4]),
            a.estado, a.electores_habiles, a.total_votantes,
            a.blancos, a.nulos, a.impugnados, a.diferencia,
        ] + [votos.get(cid, 0) for cid in cands])
    buffer.seek(0)
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="actas_segunda_vuelta.csv"'},
    )


# ---------------------------------------------------------------------------
# Escritura (autenticada)
# ---------------------------------------------------------------------------
@router.post("/actas/validar")
def validar(body: SvActaIn, db: Session = Depends(get_db),
            usuario: Usuario = Depends(usuario_actual)):
    """Validación previa (dry-run): la usa el formulario antes de enviar."""
    proceso = _proceso_o_404(db)
    mesa = db.query(Table).filter(Table.numero_mesa == body.numero_mesa).first()
    if mesa is None:
        raise HTTPException(404, "La mesa no existe en el padrón de Arequipa")
    _exigir_mesa_en_alcance(db, usuario, mesa)
    existente = (
        db.query(SvActa)
        .filter(SvActa.proceso_id == proceso.id, SvActa.mesa_id == mesa.id)
        .first()
    )
    votos = {int(k): int(v) for k, v in body.votos.items()}
    # La cédula del balotaje tiene exactamente dos casillas: cualquier otro id
    # es un error de integración (p. ej. la app móvil de la primera vuelta) y
    # debe verse en la validación previa, no sólo al guardar.
    ids_validos = {c.id for c in comp.candidatos_de(db, proceso.id)}
    ajenos = set(votos) - ids_validos
    if ajenos:
        raise HTTPException(
            422, f"Los candidatos {sorted(ajenos)} no compiten en este proceso. "
                 f"Válidos: {sorted(ids_validos)}")
    total = body.total_votantes if body.total_votantes is not None else (
        sum(votos.values()) + body.blancos + body.nulos + body.impugnados
    )
    # Electores hábiles: sólo lo que declara el acta. El padrón trae 250
    # genéricos por mesa (ONPE no publica el dato), así que usarlos como tope
    # inventaría un S2 y una participación falsos. Sin dato → 0 = no declarado
    # y las reglas que dependen del padrón no se aplican.
    electores = body.electores_habiles or 0
    resultado = validar_acta_sv(
        electores_habiles=electores,
        total_votantes=total,
        votos=votos,
        blancos=body.blancos,
        nulos=body.nulos,
        impugnados=body.impugnados,
        foto_presente=bool(body.imagen_url),
        acta_ya_contabilizada=bool(existente and existente.estado == "CONTABILIZADA"),
        confirmada_doble=body.confirmada_doble,
        para_contabilizar=body.contabilizar,
    )
    return {
        "numero_mesa": body.numero_mesa,
        "electores_habiles": electores,
        "electores_habiles_padron": mesa.electores_habiles,
        "estado_actual": existente.estado if existente else "PENDIENTE",
        **resultado.to_dict(),
    }


@router.post("/actas/{numero_mesa}/foto")
async def subir_foto_acta(numero_mesa: str, file: UploadFile = File(...),
                          db: Session = Depends(get_db),
                          usuario: Usuario = Depends(usuario_actual)):
    """Guarda la foto del acta física y devuelve la URL para `imagen_url`.

    La foto es la evidencia recomendada del registro, pero es opcional: la
    regla S5 sólo avisa y no impide contabilizar.
    La imagen se estandariza (1600 px, JPEG ≤ 450 KB) para que quepa en la
    conexión de un local de votación.
    """
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(400, "El archivo debe ser una imagen (JPG o PNG).")

    mesa = db.query(Table).filter(Table.numero_mesa == numero_mesa.strip()).first()
    if mesa is None:
        raise HTTPException(404, "La mesa no existe en el padrón de Arequipa")
    _exigir_mesa_en_alcance(db, usuario, mesa)

    destino_dir = Path(settings.storage_local_dir) / "actas_sv"
    destino_dir.mkdir(parents=True, exist_ok=True)
    nombre = f"{mesa.numero_mesa}_{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:6]}.jpg"
    destino = destino_dir / nombre

    tmp_path = None
    try:
        contenido = await file.read()
        if len(contenido) > 12 * 1024 * 1024:
            raise HTTPException(413, "La imagen supera los 12 MB.")
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
            tmp.write(contenido)
            tmp_path = tmp.name
        datos = estandarizar_imagen(tmp_path, max_dimension=1600, calidad=80,
                                    max_kb=450)
        destino.write_bytes(datos)
    except HTTPException:
        raise
    except Exception as exc:  # imagen corrupta o formato no soportado
        raise HTTPException(422, f"No se pudo procesar la imagen: {exc}") from exc
    finally:
        if tmp_path:
            Path(tmp_path).unlink(missing_ok=True)

    return {
        "numero_mesa": mesa.numero_mesa,
        "imagen_url": f"/storage/actas_sv/{nombre}",
        "bytes": destino.stat().st_size,
    }


@router.post("/actas")
def registrar(body: SvActaIn, request: Request, db: Session = Depends(get_db),
              usuario: Usuario = Depends(usuario_actual)):
    """Registra o rectifica el acta de una mesa.

    Regla de oro: el acta se guarda siempre; la contabilización sólo ocurre si
    el validador la autoriza. Una rectificación de acta ya contabilizada exige
    rol global y deja rastro en `sv_auditoria`.
    """
    return _guardar_acta(body, request, db, usuario)


def _guardar_acta(body: SvActaIn, request: Request, db: Session,
                  usuario: Usuario) -> dict:
    """Núcleo de registro: lo comparten la digitación manual (POST /actas) y
    el importador de Excel (POST /actas/importar). Mismas reglas, misma
    auditoría: el Excel es sólo otra forma de teclear lo mismo."""
    proceso = _proceso_o_404(db)
    mesa = (
        db.query(Table).filter(Table.numero_mesa == body.numero_mesa.strip()).first()
    )
    if mesa is None:
        raise HTTPException(404, "La mesa no existe en el padrón de Arequipa")
    _exigir_mesa_en_alcance(db, usuario, mesa)

    votos = {int(k): int(v) for k, v in body.votos.items()}
    ids_validos = {c.id for c in comp.candidatos_de(db, proceso.id)}
    ajenos = set(votos) - ids_validos
    if ajenos:
        raise HTTPException(
            422, f"Los candidatos {sorted(ajenos)} no compiten en este proceso. "
                 f"Válidos: {sorted(ids_validos)}")

    existente = (
        db.query(SvActa)
        .filter(SvActa.proceso_id == proceso.id, SvActa.mesa_id == mesa.id)
        .first()
    )
    if existente is not None and existente.estado == "CONTABILIZADA":
        if usuario.rol not in ROLES_RECTIFICACION:
            raise HTTPException(
                403,
                "El acta ya está CONTABILIZADA. Sólo SUPER_ADMIN o DIGITADOR_GLOBAL "
                "pueden rectificarla, y la rectificación queda auditada.",
            )
        if not body.motivo:
            raise HTTPException(422, "Una rectificación exige `motivo` (sustento).")

    total = body.total_votantes if body.total_votantes is not None else (
        sum(votos.values()) + body.blancos + body.nulos + body.impugnados
    )
    # Igual que en la validación previa: sin electores en el acta no hay tope
    # de padrón ni participación que calcular (los 250 del padrón son relleno).
    electores = body.electores_habiles or 0
    resultado = validar_acta_sv(
        electores_habiles=electores,
        total_votantes=total,
        votos=votos,
        blancos=body.blancos,
        nulos=body.nulos,
        impugnados=body.impugnados,
        foto_presente=bool(body.imagen_url) or bool(existente and existente.imagen_url),
        acta_ya_contabilizada=False,   # ya se validó el permiso arriba
        confirmada_doble=body.confirmada_doble,
        para_contabilizar=body.contabilizar,
    )

    estado = "CONTABILIZADA" if (body.contabilizar and resultado.puede_contabilizar) \
        else resultado.estado_sugerido

    venue = db.query(Venue).filter(Venue.id == mesa.venue_id).first()
    anteriores: dict = {}
    if existente is None:
        acta = SvActa(
            proceso_id=proceso.id, mesa_id=mesa.id, numero_mesa=mesa.numero_mesa,
            ubigeo=venue.ubigeo if venue else None,
            local_nombre=venue.name if venue else None,
        )
        db.add(acta)
        db.flush()
        accion = "CREAR"
    else:
        acta = existente
        anteriores = {
            "estado": acta.estado, "total_votantes": acta.total_votantes,
            "electores_habiles": acta.electores_habiles,
            "blancos": acta.blancos, "nulos": acta.nulos,
            "impugnados": acta.impugnados,
            "votos": {int(v.candidato_id): int(v.votos) for v in acta.votos},
        }
        accion = "MODIFICAR"

    acta.electores_habiles = electores
    acta.total_votantes = total
    acta.blancos = body.blancos
    acta.nulos = body.nulos
    acta.impugnados = body.impugnados
    acta.estado = estado
    acta.diferencia = resultado.diferencia
    acta.observacion = "; ".join(
        h.mensaje for h in resultado.hallazgos if h.severidad != "INFO"
    ) or None
    if body.imagen_url:
        acta.imagen_url = body.imagen_url
    acta.confirmada_doble = body.confirmada_doble
    acta.digitador_email = usuario.email

    # Reemplazo completo de votos (idempotente por acta)
    db.query(SvVoto).filter(SvVoto.acta_id == acta.id).delete()
    for cid, n in votos.items():
        db.add(SvVoto(acta_id=acta.id, candidato_id=cid, votos=n))

    db.add(SvAuditoria(
        acta_id=acta.id, numero_mesa=mesa.numero_mesa, accion=accion,
        usuario_email=usuario.email, usuario_rol=usuario.rol,
        ip=request.client.host if request.client else None,
        valores_anteriores=json.dumps(anteriores, ensure_ascii=False),
        valores_nuevos=json.dumps({
            "estado": estado, "total_votantes": total, "blancos": body.blancos,
            "nulos": body.nulos, "impugnados": body.impugnados, "votos": votos,
        }, ensure_ascii=False),
        motivo=body.motivo,
    ))
    db.commit()
    db.refresh(acta)

    cands = {c.id: c for c in comp.candidatos_de(db, proceso.id)}
    return {
        "acta": _acta_dict(acta, cands),
        "validacion": resultado.to_dict(),
        "contabilizada": estado == "CONTABILIZADA",
    }
