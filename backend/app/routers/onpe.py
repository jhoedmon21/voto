"""Comparación de actas contra los resultados oficiales de la ONPE (zona onpe_*).

La validación NUNCA modifica nuestra acta: solo LEE ``tables``/``records``/
``acta_metadata``, compara con ``onpe_actas``/``onpe_votos`` y registra el
resultado en ``onpe_validaciones`` (append-only). Las correcciones se hacen por
el flujo normal (PUT /api/actas/{id} con su auditoría).

Permisos: roles del sistema con alcance territorial respetado
(``venues_en_alcance``); los roles globales (``es_rol_global``) ven todo.

Resultado de una comparación:
    COINCIDE | DIFIERE | ONPE_NO_DISPONIBLE | ONPE_OBSERVADA | LOCAL_INCOMPLETA
    (ONPE_OBSERVADA cubre OBSERVADA/ANULADA/ENVIADA_A_JEE: no se compara en duro)
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.auth import es_rol_global, requerir_rol, venues_en_alcance
from app.core.config import settings
from app.core.database import get_db
from app.core.models import (ActaMetadata, ConsejeroCandidate, DistrictCandidate,
                             OnpeActa, OnpeValidacion, OnpeVoto, ProvincialCandidate,
                             Record, RegionalCandidate, Table, Usuario, Venue)
from app.core.schemas import (OnpeActaDetalleOut, OnpeActaItem, OnpeActaListaOut,
                              OnpeComparacionOut, OnpeEstadoOut, OnpeNivelEstado,
                              OnpePieComparado, OnpeValidacionReciente,
                              OnpeValidarIn, OnpeVotoComparado, OnpeVotoDetalle)
from app.core.ubigeo_catalogo import DISTRITOS
from app.core.orden_cedula import normalizar
from app.onpe_keys import NIVEL_A_CANDIDATE_TYPE, NIVELES

router = APIRouter(prefix="/api/onpe", tags=["onpe"])

ROL_VALIDADOR = requerir_rol(*[
    "SUPER_ADMIN", "DIGITADOR_GLOBAL", "COORD_PROVINCIAL", "RESPONSABLE_DISTRITAL",
    "COORD_LOCAL", "DELEGADO_MESA", "PERSONERO",
])

MODELO_POR_NIVEL = {
    "regional": RegionalCandidate,
    "provincial": ProvincialCandidate,
    "distrital": DistrictCandidate,
    "consejero": ConsejeroCandidate,
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolver_mesa(db: Session, numero_mesa: str) -> Table:
    table = db.query(Table).filter(Table.numero_mesa == numero_mesa).first()
    if table is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail=f"Mesa {numero_mesa} no está en el padrón")
    return table


def _verificar_alcance(db: Session, usuario: Usuario, table: Table) -> None:
    """403 si la mesa cae fuera del alcance territorial del usuario (no global)."""
    if es_rol_global(usuario):
        return
    venue = venues_en_alcance(db, usuario).filter(Venue.id == table.venue_id).first()
    if venue is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="La mesa está fuera de tu alcance territorial")


def _validar_nivel(nivel: str) -> str:
    nivel_n = (nivel or "").strip().lower()
    if nivel_n not in NIVEL_A_CANDIDATE_TYPE:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail=f"nivel inválido: usa uno de {', '.join(NIVELES)}")
    return nivel_n


def _nombre_organizacion_local(db: Session, nivel: str, candidato_id: int) -> str:
    modelo = MODELO_POR_NIVEL[nivel]
    c = db.query(modelo).filter(modelo.id == candidato_id).first()
    if c is None:
        return f"candidato {candidato_id}"
    return c.party or c.name or f"candidato {candidato_id}"


def _pie_comparado(table: Table, meta: ActaMetadata | None, acta_onpe: OnpeActa,
                   nivel: str) -> list[dict]:
    """Pie por columna (norma ONPE): el local sale de las columnas del nivel."""
    suf = nivel  # blancos_distrital / blancos_provincial / blancos_consejero / blancos_regional
    pares = [
        ("total_votantes", meta.total_votantes if meta else None, acta_onpe.total_votantes),
        ("blancos", getattr(meta, f"blancos_{suf}", None) if meta else None, acta_onpe.blancos),
        ("nulos", getattr(meta, f"nulos_{suf}", None) if meta else None, acta_onpe.nulos),
        ("impugnados", getattr(meta, f"impugnados_{suf}", None) if meta else None, acta_onpe.impugnados),
        # Electores hábiles: la cifra real de la ONPE SOLO se reporta (PROYECTO.md §10).
        ("electores_habiles", table.electores_habiles, acta_onpe.electores_habiles),
    ]
    return [{"concepto": c, "local": l, "onpe": o,
             "diferencia": (l - o) if (l is not None and o is not None) else None}
            for c, l, o in pares]


def _votos_comparados(db: Session, table: Table, acta_onpe: OnpeActa, nivel: str) -> list[dict]:
    """Une votos locales y ONPE por candidato y, si falta, por organización.

    ``OnpeVoto.candidato_id`` solo viene resuelto cuando el importador pudo
    cruzar ubigeo + ``party``; en la práctica casi todas las filas llegan NULL
    (81.352 de 81.357 en la base real). Emparejar únicamente por id dejaba
    TODAS las actas en ``DIFIERE`` con ``diferencia=None``. El nombre
    normalizado de la organización (``orden_cedula.normalizar``) sí cruza:
    sobre la mesa 005289 empareja 15 de 15 sin ambigüedad.
    """
    ct = NIVEL_A_CANDIDATE_TYPE[nivel]
    modelo = MODELO_POR_NIVEL[nivel]
    records = (db.query(Record)
               .filter(Record.table_id == table.id, Record.candidate_type == ct).all())
    ids = [r.candidate_id for r in records if r.candidate_id is not None]
    candidatos = ({c.id: c for c in db.query(modelo).filter(modelo.id.in_(ids)).all()}
                  if ids else {})

    local_por_id = {r.candidate_id: (r.votes or 0) for r in records}
    # nombre normalizado -> candidato local (el primero gana si hubiera empate)
    local_por_nombre: dict[str, int] = {}
    for r in records:
        c = candidatos.get(r.candidate_id)
        if c is None:
            continue
        local_por_nombre.setdefault(normalizar(c.party or c.name), r.candidate_id)

    usados: set[int] = set()
    filas: list[dict] = []
    for v in acta_onpe.votos:  # orden estable por id
        cid = v.candidato_id
        local_v = None
        if cid is not None and cid in local_por_id and cid not in usados:
            local_v = local_por_id[cid]
            usados.add(cid)
        else:
            # Sin id resuelto (o id que no es de esta acta): cruzar por nombre.
            candidato_local = local_por_nombre.get(normalizar(v.organizacion))
            if candidato_local is not None and candidato_local not in usados:
                local_v = local_por_id[candidato_local]
                usados.add(candidato_local)
        filas.append({
            "organizacion": v.organizacion, "candidato_id": cid,
            "local": local_v, "onpe": v.votos or 0,
            "diferencia": (local_v - (v.votos or 0)) if local_v is not None else None,
        })
    for cid, votos_l in local_por_id.items():
        if cid in usados:
            continue
        filas.append({"organizacion": _nombre_organizacion_local(db, nivel, cid),
                      "candidato_id": cid, "local": votos_l, "onpe": None,
                      "diferencia": None})
    return filas


def _es_coincidente(votos: list[dict], pie: list[dict]) -> bool:
    """COINCIDE exige par completo (diferencia no None) y 0 en votos y pie.

    ``electores_habiles`` se reporta pero no decide (la cifra real es de la
    ONPE). Antes, si el pie no traía ningún concepto comparable, ``all()`` sobre
    un generador vacío devolvía True y el acta se declaraba COINCIDE sin haber
    comparado la cabecera.
    """
    if not votos or any(f["diferencia"] is None or f["diferencia"] != 0 for f in votos):
        return False
    conceptos = [p for p in pie if p["concepto"] != "electores_habiles"]
    if not conceptos:
        return False
    return all(p["diferencia"] == 0 for p in conceptos)


def comparar_acta(db: Session, table: Table, nivel: str) -> dict:
    """Núcleo de comparación (usado por GET comparar y POST validar)."""
    acta_onpe = (db.query(OnpeActa)
                 .filter(OnpeActa.numero_mesa == table.numero_mesa,
                         OnpeActa.nivel == nivel).first())
    meta = db.query(ActaMetadata).filter(ActaMetadata.table_id == table.id).first()
    base = {"numero_mesa": table.numero_mesa, "nivel": nivel, "votos": [],
            "pie": [], "imagen_onpe": None, "onpe_validacion_id": None}
    if acta_onpe is None:
        return {**base, "resultado": "ONPE_NO_DISPONIBLE"}
    base["imagen_onpe"] = acta_onpe.imagen_ref
    pie = _pie_comparado(table, meta, acta_onpe, nivel)
    # El estado de la ONPE manda: si su acta está observada/anulada/en JEE no
    # hay comparación dura posible, aunque a nosotros nos falten datos.
    if acta_onpe.estado_onpe != "CONTABILIZADA":
        return {**base, "resultado": "ONPE_OBSERVADA", "pie": pie}
    ct = NIVEL_A_CANDIDATE_TYPE[nivel]
    hay_votos_locales = db.query(Record.id).filter(
        Record.table_id == table.id, Record.candidate_type == ct).first() is not None
    if not hay_votos_locales:
        return {**base, "resultado": "LOCAL_INCOMPLETA", "pie": pie}
    if meta is None:
        # Sin cabecera local no hay pie que comparar: no se puede afirmar
        # COINCIDE ni DIFIERE, el acta está incompleta.
        return {**base, "resultado": "LOCAL_INCOMPLETA", "pie": pie}
    votos = _votos_comparados(db, table, acta_onpe, nivel)
    resultado = "COINCIDE" if _es_coincidente(votos, pie) else "DIFIERE"
    return {**base, "resultado": resultado, "votos": votos, "pie": pie}


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/actas/{numero_mesa}/comparar", response_model=OnpeComparacionOut)
def comparar(numero_mesa: str, nivel: str = Query(..., description="regional|provincial|distrital|consejero"),
             db: Session = Depends(get_db), usuario: Usuario = Depends(ROL_VALIDADOR)):
    """Compara nuestra acta con la ONPE: valor local, valor ONPE y diferencia."""
    nivel_n = _validar_nivel(nivel)
    table = _resolver_mesa(db, numero_mesa)
    _verificar_alcance(db, usuario, table)
    return comparar_acta(db, table, nivel_n)


@router.post("/actas/{numero_mesa}/validar", response_model=OnpeComparacionOut)
def validar(numero_mesa: str, payload: OnpeValidarIn | None = None,
            nivel: str = Query(...), db: Session = Depends(get_db),
            usuario: Usuario = Depends(ROL_VALIDADOR)):
    """Igual que comparar y ADEMÁS registra el resultado en onpe_validaciones.

    Append-only: solo INSERT; nunca modifica el acta local.
    """
    nivel_n = _validar_nivel(nivel)
    table = _resolver_mesa(db, numero_mesa)
    _verificar_alcance(db, usuario, table)
    comp = comparar_acta(db, table, nivel_n)
    registro = OnpeValidacion(
        acta_id=table.id, nivel=nivel_n, resultado=comp["resultado"],
        diff_json=json.dumps({"votos": comp["votos"], "pie": comp["pie"]},
                             ensure_ascii=False),
        usuario_id=usuario.id, usuario_email=usuario.email,
    )
    db.add(registro)
    db.commit()
    db.refresh(registro)
    comp["onpe_validacion_id"] = registro.id
    return comp


@router.get("/resultados")
def resultados(mesas: str = Query(..., description="números de mesa separados por coma (máx. 200)"),
               db: Session = Depends(get_db), usuario: Usuario = Depends(ROL_VALIDADOR)):
    """Estado ONPE por mesa (lote): para el indicador por acta y el filtro de
    diferencias del panel. Devuelve solo mesas CON acta ONPE importada:
        [{numero_mesa, estado_onpe, resultado}]  # resultado = última validación o null
    """
    lista = [m.strip() for m in mesas.split(",") if m.strip()][:200]
    if not lista:
        return []
    global_user = es_rol_global(usuario)
    # Alcance: solo mesas del propio listado que caen en venues del usuario.
    permitidas: set[str] | None = None
    if not global_user:
        venue_ids = [v.id for v in venues_en_alcance(db, usuario)]
        permitidas = {n for (n,) in db.query(Table.numero_mesa)
                      .filter(Table.venue_id.in_(venue_ids or [-1]),
                              Table.numero_mesa.in_(lista)).all()}
    actas = db.query(OnpeActa).filter(OnpeActa.numero_mesa.in_(lista)).all()
    if permitidas is not None:
        actas = [a for a in actas if a.numero_mesa in permitidas]
    salida = []
    for a in actas:
        ultima = (db.query(OnpeValidacion)
                  .filter(OnpeValidacion.acta_id.in_(
                      db.query(Table.id).filter(Table.numero_mesa == a.numero_mesa)),
                      OnpeValidacion.nivel == a.nivel)
                  .order_by(OnpeValidacion.id.desc()).first())
        salida.append({"numero_mesa": a.numero_mesa, "estado_onpe": a.estado_onpe,
                       "resultado": ultima.resultado if ultima else None})
    return salida


@router.get("/estado", response_model=OnpeEstadoOut)
def estado(db: Session = Depends(get_db), usuario: Usuario = Depends(ROL_VALIDADOR)):
    """Cobertura de la zona ONPE: mesas importadas por nivel y coincidencia."""
    global_user = es_rol_global(usuario)
    mesas_alcance: dict[str, int] = {}
    if not global_user:
        venue_ids = [v.id for v in venues_en_alcance(db, usuario)]
        filas = (db.query(Table.numero_mesa, Table.id)
                 .filter(Table.venue_id.in_(venue_ids or [-1])).all())
        mesas_alcance = {n: i for n, i in filas}
    acta_ids_alcance = list(mesas_alcance.values())

    por_nivel: list[dict] = []
    total_onpe = total_con_local = diferencias = sin_cruce = 0
    for nivel in NIVELES:
        actas = db.query(OnpeActa).filter(OnpeActa.nivel == nivel).all()
        con_local = sum(1 for a in actas
                        if global_user or a.numero_mesa in mesas_alcance)
        q = db.query(OnpeValidacion).filter(OnpeValidacion.nivel == nivel)
        if not global_user:
            q = q.filter(OnpeValidacion.acta_id.in_(acta_ids_alcance or [-1]))
        validaciones = q.all()
        coinciden = sum(1 for v in validaciones if v.resultado == "COINCIDE")
        difieren = sum(1 for v in validaciones if v.resultado == "DIFIERE")
        base = coinciden + difieren
        por_nivel.append({
            "nivel": nivel, "actas_onpe": len(actas), "con_mesa_local": con_local,
            "con_validacion": len(validaciones), "coinciden": coinciden,
            "difieren": difieren,
            "pct_coincidencia": round(100.0 * coinciden / base, 1) if base else 0.0,
        })
        total_onpe += len(actas)
        total_con_local += con_local
        diferencias += difieren
        sin_cruce += len(actas) - con_local
    return {
        "por_nivel": por_nivel, "mesas_con_diferencias": diferencias,
        "mesas_sin_cruce": sin_cruce,
        "generado_at": datetime.now(timezone.utc).isoformat(),
    }

# ===========================================================================
#  Sala de Computo OFICIAL (datos de la ONPE, en solo lectura)
# ===========================================================================
#  Estas rutas leen UNICAMENTE la zona espejo ``onpe_actas``/``onpe_votos``.
#  No tocan ``records`` ni ``acta_metadata``: los resultados que el sistema
#  computa como propios son los digitados en campo, y mezclarlos haria que un
#  conteo ajeno pareciera propio. Por eso esta vista va aparte y se rotula
#  como oficial.
#
#  Es la unica via de ver resultados reales mientras no haya digitacion: el
#  portal de la ONPE solo publica el agregado, y lo bajamos a la zona onpe_*.


@router.get("/sala")
def sala(nivel: str = Query(..., description="regional|consejero|provincial|distrital"),
         db: Session = Depends(get_db), usuario: Usuario = Depends(ROL_VALIDADOR)):
    """Agregados oficiales por organizacion y por distrito, para un nivel."""
    nivel = _validar_nivel(nivel)

    actas = db.query(OnpeActa).filter(OnpeActa.nivel == nivel).all()
    if not actas:
        return {"nivel": nivel, "actas": 0, "mesas": 0, "candidatos": [],
                "por_distrito": [], "mensaje": "Sin datos oficiales para este nivel."}

    ids = [a.id for a in actas]

    # --- cabecera ------------------------------------------------------
    electorado = sum(a.electores_habiles or 0 for a in actas)
    emitidos = sum(a.total_votantes or 0 for a in actas)
    blancos = sum(a.blancos or 0 for a in actas)
    nulos = sum(a.nulos or 0 for a in actas)
    impugnados = sum(a.impugnados or 0 for a in actas)
    validos = emitidos - blancos - nulos - impugnados
    mesas = len({a.numero_mesa for a in actas})

    # --- ranking por organizacion --------------------------------------
    votos_por_org: dict[str, int] = {}
    for v in db.query(OnpeVoto).filter(OnpeVoto.acta_id.in_(ids)).all():
        votos_por_org[v.organizacion] = votos_por_org.get(v.organizacion, 0) + (v.votos or 0)
    total_votos = sum(votos_por_org.values()) or 1
    candidatos = [
        {"organizacion": org, "votos": v, "porcentaje": round(100.0 * v / total_votos, 2)}
        for org, v in sorted(votos_por_org.items(), key=lambda kv: -kv[1])
    ]

    # --- por distrito, para el mapa -------------------------------------
    # El ubigeo que trae la ONPE es RENIEC y el local INEI, asi que el distrito
    # se saca de la mesa LOCAL (ver ``ubigeo_catalogo``): aqui no se traduce.
    por_mesa: dict[str, list] = {}
    for a in actas:
        por_mesa.setdefault(a.numero_mesa, []).append(a)

    mesas_locales = {t.numero_mesa: t for t in db.query(Table).filter(
        Table.numero_mesa.in_(list(por_mesa))).all()}

    # Ubigeo de cada acta, tomado de la mesa LOCAL (el ubigeo ONPE es RENIEC).
    acta_ubigeo: dict[int, str] = {}
    for num, lista in por_mesa.items():
        t = mesas_locales.get(num)
        if t is None or t.venue is None or not t.venue.ubigeo:
            continue
        for a in lista:
            acta_ubigeo[a.id] = t.venue.ubigeo

    # Agregado por (distrito, organización). Antes se comparaba el máximo de
    # una fila suelta contra el acumulado y el "ganador" era la organización de
    # la mesa con más votos, no la más votada del distrito (3 de 10 distritos
    # salían con ganador equivocado).
    votos_distrito: dict[str, dict[str, int]] = {}
    total_distrito: dict[str, int] = {}
    if acta_ubigeo:
        for v in db.query(OnpeVoto).filter(
                OnpeVoto.acta_id.in_(list(acta_ubigeo))).all():
            ub = acta_ubigeo.get(v.acta_id)
            if ub is None:
                continue
            votos_distrito.setdefault(ub, {})
            votos_distrito[ub][v.organizacion] = (
                votos_distrito[ub].get(v.organizacion, 0) + (v.votos or 0))
            total_distrito[ub] = total_distrito.get(ub, 0) + (v.votos or 0)

    por_distrito: dict[str, dict] = {}
    for ub, orgs in votos_distrito.items():
        ganador, votos_ganador = max(orgs.items(), key=lambda kv: kv[1])
        por_distrito[ub] = {
            "ubigeo": ub,
            "votos": total_distrito.get(ub, 0),
            "organizacion": ganador,
            "votos_ganador": votos_ganador,
        }

    distritos = sorted(por_distrito.values(), key=lambda d: -d["votos"])
    for d in distritos:
        d["porcentaje"] = round(100.0 * d["votos"] / total_votos, 2) if total_votos else 0.0

    return {
        "nivel": nivel,
        "actas": len(actas),
        "mesas": mesas,
        "electorado": electorado,
        "votos_emitidos": emitidos,
        "votos_validos": validos,
        "blancos": blancos,
        "nulos": nulos,
        "impugnados": impugnados,
        "participacion": round(100.0 * emitidos / electorado, 2) if electorado else 0.0,
        "candidatos": candidatos,
        "por_distrito": distritos,
        "fuente": "ONPE - resultadoelectoral.onpe.gob.pe (espejo oficial, solo lectura)",
        "generado_at": datetime.now(timezone.utc).isoformat(),
    }


# ===========================================================================
#  Seccion "Actas ONPE": navegacion del espejo oficial POR MESA
# ===========================================================================
#  Listado paginado de ``onpe_actas`` (una fila por mesa x nivel) y ficha del
#  acta ONPE con las mismas caracteristicas de una acta del sistema: pie de
#  acta (electores/votantes/blancos/nulos/impugnados), votos por organizacion
#  en orden de cedula, imagen escaneada si la ONPE ya la publico e historial
#  de validaciones. Solo LECTURA de la zona espejo; la comparacion/validacion
#  sigue siendo ``comparar``/``validar`` de arriba.

_ORDEN_NIVEL = {n: i for i, n in enumerate(("regional", "consejero", "provincial", "distrital"))}
_CATALOGO = {u: (p, d) for u, p, d in DISTRITOS}


def _imagen_url(imagen_ref: str | None) -> str | None:
    """Ruta local de la figura -> URL pública ``/storage/...``; URLs pasan tal cual."""
    if not imagen_ref:
        return None
    ref = str(imagen_ref)
    if ref.startswith(("http://", "https://")):
        return ref
    raiz = Path(settings.storage_local_dir).resolve()
    try:
        rel = Path(ref).resolve().relative_to(raiz)
    except ValueError:
        return None
    return "/storage/" + rel.as_posix()


def _territorio(ubigeo: str | None) -> tuple[str | None, str | None]:
    """(provincia, distrito) del catálogo INEI para el código dado."""
    if not ubigeo:
        return None, None
    par = _CATALOGO.get(ubigeo)
    if par:
        return par
    pref = ubigeo[:4] + "00" if len(ubigeo) >= 4 else ubigeo  # provincias '040700'
    par = _CATALOGO.get(pref)
    return (par[0], None) if par else (None, None)


def _mesas_permiso(db: Session, usuario: Usuario) -> set[str] | None:
    """None = rol global (ve todo); set = numeros de mesa dentro del alcance."""
    if es_rol_global(usuario):
        return None
    venue_ids = [v.id for v in venues_en_alcance(db, usuario)]
    return {n for (n,) in db.query(Table.numero_mesa)
            .filter(Table.venue_id.in_(venue_ids or [-1])).all()}


def _ultimas_validaciones(db: Session, mesas_nivel: list[tuple[str, str]]) -> dict[tuple[str, str], OnpeValidacion]:
    """Última validación por (numero_mesa, nivel) de la página consultada."""
    if not mesas_nivel:
        return {}
    mesas = {m for m, _ in mesas_nivel}
    niveles = {n for _, n in mesas_nivel}
    tabla_mesas = db.query(Table.id, Table.numero_mesa).filter(
        Table.numero_mesa.in_(mesas)).all()
    por_id = {tid: num for tid, num in tabla_mesas}
    filas = (db.query(OnpeValidacion)
             .filter(OnpeValidacion.acta_id.in_(list(por_id) or [-1]),
                     OnpeValidacion.nivel.in_(niveles))
             .order_by(OnpeValidacion.id.desc()).all())
    ultimas: dict[tuple[str, str], OnpeValidacion] = {}
    for v in filas:
        clave = (por_id.get(v.acta_id), v.nivel)
        if clave[0] is not None and clave not in ultimas:
            ultimas[clave] = v
    return ultimas


@router.get("/actas", response_model=OnpeActaListaOut)
def listar_actas(mesa: str | None = Query(default=None, description="contiene (p. ej. '0091')"),
                 ubigeo: str | None = Query(default=None, description="prefijo INEI, p. ej. '0407'"),
                 nivel: str | None = Query(default=None),
                 estado: str | None = Query(default=None),
                 con_imagen: bool = Query(default=False),
                 validacion: str | None = Query(default=None,
                                                description="COINCIDE|DIFIERE|...|SIN_VALIDAR"),
                 pagina: int = Query(default=1, ge=1),
                 page_size: int = Query(default=50, ge=1, le=200),
                 db: Session = Depends(get_db), usuario: Usuario = Depends(ROL_VALIDADOR)):
    """Lista el espejo oficial ONPE por mesa (paginado), con su última validación."""
    permitidas = _mesas_permiso(db, usuario)
    q = db.query(OnpeActa)
    if nivel:
        q = q.filter(OnpeActa.nivel == _validar_nivel(nivel))
    if estado:
        q = q.filter(OnpeActa.estado_onpe == estado.strip().upper())
    if ubigeo:
        q = q.filter(OnpeActa.ubigeo.like(f"{ubigeo.strip()}%"))
    if mesa:
        q = q.filter(OnpeActa.numero_mesa.like(f"%{mesa.strip()}%"))
    if con_imagen:
        q = q.filter(OnpeActa.imagen_ref.isnot(None), OnpeActa.imagen_ref != "")
    actas = q.all()
    if permitidas is not None:
        actas = [a for a in actas if a.numero_mesa in permitidas]

    # datos del padrón local para la fila (nombre del local) + orden por nivel
    mapa_mesas = {t.numero_mesa: t for t in db.query(Table).filter(
        Table.numero_mesa.in_({a.numero_mesa for a in actas} or ["-"])).all()}
    actas.sort(key=lambda a: (a.numero_mesa, _ORDEN_NIVEL.get(a.nivel, 9)))

    ultimas = _ultimas_validaciones(db, [(a.numero_mesa, a.nivel) for a in actas])

    items: list[OnpeActaItem] = []
    for a in actas:
        val = ultimas.get((a.numero_mesa, a.nivel))
        prov, dist = _territorio(a.ubigeo)
        t = mapa_mesas.get(a.numero_mesa)
        items.append(OnpeActaItem(
            numero_mesa=a.numero_mesa, nivel=a.nivel, estado_onpe=a.estado_onpe,
            ubigeo=a.ubigeo, distrito=dist, provincia=prov,
            local=(t.venue.name if t and t.venue else None),
            en_padron=t is not None,
            electores_habiles=a.electores_habiles, total_votantes=a.total_votantes,
            blancos=a.blancos, nulos=a.nulos, impugnados=a.impugnados,
            tiene_imagen=bool(a.imagen_ref),
            validacion=val.resultado if val else None,
            validado_at=val.created_at if val else None,
            validado_por=val.usuario_email if val else None,
        ))

    if validacion:
        f = validacion.strip().upper()
        if f == "SIN_VALIDAR":
            items = [i for i in items if i.validacion is None]
        else:
            items = [i for i in items if i.validacion == f]

    total = len(items)
    ini = (pagina - 1) * page_size
    return OnpeActaListaOut(total=total, pagina=pagina, page_size=page_size,
                            items=items[ini:ini + page_size])


@router.get("/actas/{numero_mesa}/detalle", response_model=OnpeActaDetalleOut)
def detalle_acta(numero_mesa: str, nivel: str = Query(...),
                 db: Session = Depends(get_db), usuario: Usuario = Depends(ROL_VALIDADOR)):
    """Ficha del acta ONPE (mesa, nivel): cabecera, votos por organización,
    imagen escaneada si existe e historial de validaciones. Solo lectura."""
    nivel_n = _validar_nivel(nivel)
    table = db.query(Table).filter(Table.numero_mesa == numero_mesa).first()
    if table is not None:
        _verificar_alcance(db, usuario, table)
    elif not es_rol_global(usuario):
        # sin mesa local no hay cómo comprobar el alcance del distrito
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="La mesa está fuera de tu alcance territorial")

    acta = (db.query(OnpeActa)
            .filter(OnpeActa.numero_mesa == numero_mesa, OnpeActa.nivel == nivel_n)
            .first())
    if acta is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail=f"Sin acta ONPE de la mesa {numero_mesa} en nivel {nivel_n}")

    emitidos = acta.total_votantes
    validos = None
    if emitidos is not None:
        validos = emitidos - (acta.blancos or 0) - (acta.nulos or 0) - (acta.impugnados or 0)
    participacion = (round(100.0 * emitidos / acta.electores_habiles, 2)
                     if emitidos is not None and acta.electores_habiles else None)
    prov, dist = _territorio(acta.ubigeo)

    modelo = MODELO_POR_NIVEL[nivel_n]
    votos = []
    for v in sorted(acta.votos, key=lambda x: x.id):  # orden de cédula ONPE
        nombre = None
        if v.candidato_id is not None:
            c = db.query(modelo).filter(modelo.id == v.candidato_id).first()
            nombre = c.name if c else None
        votos.append(OnpeVotoDetalle(organizacion=v.organizacion,
                                     candidato_id=v.candidato_id,
                                     candidato_nombre=nombre,
                                     votos=v.votos or 0))

    validaciones: list[OnpeValidacionReciente] = []
    if table is not None:
        validaciones = [OnpeValidacionReciente(
            id=v.id, resultado=v.resultado, usuario_email=v.usuario_email,
            created_at=v.created_at)
            for v in (db.query(OnpeValidacion)
                      .filter(OnpeValidacion.acta_id == table.id,
                              OnpeValidacion.nivel == nivel_n)
                      .order_by(OnpeValidacion.id.desc()).limit(10).all())]

    return OnpeActaDetalleOut(
        numero_mesa=numero_mesa, nivel=nivel_n, estado_onpe=acta.estado_onpe,
        ubigeo=acta.ubigeo, distrito=dist, provincia=prov,
        local=(table.venue.name if table and table.venue else None),
        en_padron=table is not None,
        electores_habiles=acta.electores_habiles, total_votantes=emitidos,
        votos_validos=validos, blancos=acta.blancos, nulos=acta.nulos,
        impugnados=acta.impugnados, participacion=participacion,
        imagen_url=_imagen_url(acta.imagen_ref), fuente=acta.fuente,
        descargado_at=acta.descargado_at, hash_origen=acta.hash_origen,
        votos=votos, validaciones=validaciones)
