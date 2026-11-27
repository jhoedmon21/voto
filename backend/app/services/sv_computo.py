"""Motor de cómputo de la SEGUNDA VUELTA REGIONAL (Arequipa 2026).

Todo lo que publica el tablero sale de aquí, y todo se calcula **sólo con
actas CONTABILIZADAS**. Las actas observadas, enviadas al JEE o anuladas
cuentan para el avance, pero nunca para el resultado: es el mismo criterio que
usa la ONPE al publicar el % de actas contabilizadas junto a los votos.

Definiciones (norma ONPE, ver docs/NORMAS_ONPE_SEGUNDA_VUELTA.md):

* **Votos emitidos** = total de ciudadanos que votaron (cabecera del acta).
* **Votos válidos**  = votos a las dos organizaciones. Blancos, nulos e
  impugnados NO son válidos.
* **% sobre votos válidos** = el porcentaje con el que se proclama al ganador.
* **Participación** = votantes / electores hábiles de las actas contabilizadas.
* **Ausentismo** = 100 − participación.

Nada de esto se persiste: se agrega en cada consulta para que el tablero no
pueda mostrar un total viejo.
"""
from __future__ import annotations

import math

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.core.models import Table, Venue
from app.core.models_sv import (ESTADOS_CON_ACTA, ESTADOS_QUE_SUMAN, SvActa,
                                SvCandidato, SvProceso, SvVoto)
from app.services.sv_scope import Ambito
from app.core.ubigeo_catalogo import (PROVINCIA_NOMBRE, UBIGEO_DISTRITO,
                                      UBIGEO_PROVINCIA)

PROVINCIA_POR_PREFIJO = {
    f"04{i:02d}00": p for i, p in enumerate(sorted(PROVINCIA_NOMBRE), start=1)
}
# El prefijo del ubigeo es la fuente de verdad; el dict de arriba sólo sirve de
# respaldo si el catálogo cambia de orden.
PREFIJO_A_PROVINCIA = {
    ubigeo[:4]: prov for ubigeo, prov in UBIGEO_PROVINCIA.items()
}


def _nombre_provincia(prefijo: str) -> str:
    crudo = PREFIJO_A_PROVINCIA.get(prefijo, "")
    return PROVINCIA_NOMBRE.get(crudo, crudo.title() or f"Provincia {prefijo}")


# ---------------------------------------------------------------------------
# Lectura del proceso
# ---------------------------------------------------------------------------
def proceso_actual(db: Session, codigo: str | None = None) -> SvProceso | None:
    q = db.query(SvProceso)
    if codigo:
        return q.filter(SvProceso.codigo == codigo).first()
    return q.order_by(SvProceso.id.desc()).first()


def candidatos_de(db: Session, proceso_id: int) -> list[SvCandidato]:
    return (
        db.query(SvCandidato)
        .filter(SvCandidato.proceso_id == proceso_id)
        .order_by(SvCandidato.orden_cedula, SvCandidato.id)
        .all()
    )


# ---------------------------------------------------------------------------
# Totales
# ---------------------------------------------------------------------------
def totales(db: Session, proceso_id: int, ubigeo_prefijo: str | None = None,
            ambito: Ambito | None = None) -> dict:
    """Agregados del proceso (o de un ámbito: ``0401`` = provincia Arequipa).

    ``ambito`` aplica la visibilidad del usuario ANTES de agregar: un
    coordinador de local ve los totales de sus colegios, no los de la región.
    """
    filtros = [SvActa.proceso_id == proceso_id]
    if ubigeo_prefijo:
        filtros.append(SvActa.ubigeo.like(f"{ubigeo_prefijo}%"))
    if ambito is not None:
        filtros.append(SvActa.id.in_(ambito.actas(proceso_id)))

    agg = (
        db.query(
            func.count(SvActa.id),
            func.coalesce(func.sum(case((SvActa.estado == "CONTABILIZADA", 1), else_=0)), 0),
            func.coalesce(func.sum(case((SvActa.estado == "OBSERVADA", 1), else_=0)), 0),
            func.coalesce(func.sum(case((SvActa.estado == "ENVIADA_JEE", 1), else_=0)), 0),
            func.coalesce(func.sum(case((SvActa.estado == "ANULADA", 1), else_=0)), 0),
            func.coalesce(func.sum(case((SvActa.estado == "DIGITADA", 1), else_=0)), 0),
            func.coalesce(func.sum(case((SvActa.estado == "CONTABILIZADA", SvActa.total_votantes), else_=0)), 0),
            func.coalesce(func.sum(case((SvActa.estado == "CONTABILIZADA", SvActa.electores_habiles), else_=0)), 0),
            func.coalesce(func.sum(case((SvActa.estado == "CONTABILIZADA", SvActa.blancos), else_=0)), 0),
            func.coalesce(func.sum(case((SvActa.estado == "CONTABILIZADA", SvActa.nulos), else_=0)), 0),
            func.coalesce(func.sum(case((SvActa.estado == "CONTABILIZADA", SvActa.impugnados), else_=0)), 0),
        )
        .filter(*filtros)
        .one()
    )
    (con_acta, contab, observ, jee, anul, digit,
     votantes, electores, blancos, nulos, impugnados) = (int(x or 0) for x in agg)

    # Votos por candidato (sólo actas que suman)
    qv = (
        db.query(SvVoto.candidato_id, func.sum(SvVoto.votos))
        .join(SvActa, SvActa.id == SvVoto.acta_id)
        .filter(SvActa.proceso_id == proceso_id, SvActa.estado.in_(ESTADOS_QUE_SUMAN))
    )
    if ubigeo_prefijo:
        qv = qv.filter(SvActa.ubigeo.like(f"{ubigeo_prefijo}%"))
    if ambito is not None:
        qv = qv.filter(SvActa.id.in_(ambito.actas(proceso_id)))
    votos = {int(cid): int(v or 0) for cid, v in qv.group_by(SvVoto.candidato_id).all()}

    # Padrón del ámbito (mesas totales): manda el padrón, no lo digitado.
    qp = db.query(func.count(Table.id)).join(Venue, Venue.id == Table.venue_id)
    if ubigeo_prefijo:
        qp = qp.filter(Venue.ubigeo.like(f"{ubigeo_prefijo}%"))
    if ambito is not None:
        qp = ambito.filtrar_venues(qp)
    padron = int(qp.scalar() or 0)

    validos = sum(votos.values())
    emitidos = votantes
    no_validos = blancos + nulos + impugnados
    return {
        "padron": padron,
        "con_acta": con_acta,
        "contabilizadas": contab,
        "observadas": observ,
        "enviadas_jee": jee,
        "anuladas": anul,
        "digitadas": digit,
        "pendientes": max(padron - con_acta, 0),
        "votantes": votantes,
        "electores_habiles": electores,
        "votos_por_candidato": votos,
        "votos_validos": validos,
        "blancos": blancos,
        "nulos": nulos,
        "impugnados": impugnados,
        "no_validos": no_validos,
        "emitidos": emitidos,
        "participacion": round(100.0 * votantes / electores, 2) if electores else 0.0,
        "ausentismo": round(100.0 - (100.0 * votantes / electores), 2) if electores else 0.0,
        "avance_actas": round(100.0 * contab / padron, 2) if padron else 0.0,
        "avance_registradas": round(100.0 * con_acta / padron, 2) if padron else 0.0,
        "pct_blancos": round(100.0 * blancos / emitidos, 2) if emitidos else 0.0,
        "pct_nulos": round(100.0 * nulos / emitidos, 2) if emitidos else 0.0,
        "pct_impugnados": round(100.0 * impugnados / emitidos, 2) if emitidos else 0.0,
    }


# ---------------------------------------------------------------------------
# Resumen para el tablero
# ---------------------------------------------------------------------------
def resumen(db: Session, proceso: SvProceso, ubigeo_prefijo: str | None = None,
            ambito: Ambito | None = None) -> dict:
    cands = candidatos_de(db, proceso.id)
    t = totales(db, proceso.id, ubigeo_prefijo, ambito)
    validos = t["votos_validos"]

    tabla = []
    for c in cands:
        v = t["votos_por_candidato"].get(c.id, 0)
        tabla.append({
            "candidato_id": c.id,
            "nombre": c.nombre,
            "organizacion": c.organizacion,
            "color": c.color,
            "symbol": c.symbol,
            "foto_url": c.foto_url,
            "orden_cedula": c.orden_cedula,
            "vice_nombre": c.vice_nombre,
            "votos": v,
            "pct_validos": round(100.0 * v / validos, 3) if validos else 0.0,
            "pct_emitidos": round(100.0 * v / t["emitidos"], 3) if t["emitidos"] else 0.0,
            "votos_primera_vuelta": c.votos_primera_vuelta,
            "pct_primera_vuelta": c.pct_primera_vuelta,
        })
    tabla.sort(key=lambda r: r["votos"], reverse=True)

    ganador = tabla[0] if tabla and tabla[0]["votos"] > 0 else None
    segundo = tabla[1] if len(tabla) > 1 else None
    diferencia = (tabla[0]["votos"] - tabla[1]["votos"]) if len(tabla) > 1 else 0
    pp = round(tabla[0]["pct_validos"] - tabla[1]["pct_validos"], 2) if len(tabla) > 1 else 0.0
    empate = bool(len(tabla) > 1 and tabla[0]["votos"] == tabla[1]["votos"] and tabla[0]["votos"] > 0)

    return {
        "proceso": _proceso_dict(proceso),
        "candidatos": tabla,
        "totales": t,
        "ganador": None if empate else (ganador and {k: ganador[k] for k in
                                                     ("candidato_id", "nombre", "organizacion", "color", "votos")}),
        "segundo": segundo and {k: segundo[k] for k in
                                ("candidato_id", "nombre", "organizacion", "color", "votos")},
        "diferencia": {"votos": diferencia, "pp": pp},
        "empate": empate,
        "proyeccion": proyeccion(db, proceso, t, tabla),
    }


def _proceso_dict(p: SvProceso) -> dict:
    return {
        "id": p.id,
        "codigo": p.codigo,
        "nombre": p.nombre,
        "tipo": p.tipo,
        "vuelta": p.vuelta,
        "ambito_ubigeo": p.ambito_ubigeo,
        "ambito_nombre": p.ambito_nombre,
        "fecha_jornada": p.fecha_jornada.isoformat() if p.fecha_jornada else None,
        "estado": p.estado,
        "modo": p.modo,
        "norma_ref": p.norma_ref,
    }


# ---------------------------------------------------------------------------
# Proyección y mesas para remontar
# ---------------------------------------------------------------------------
def proyeccion(db: Session, proceso: SvProceso, t: dict, tabla: list[dict]) -> dict:
    """Escenario simple y explícito: las mesas que faltan votan como las que ya
    se contabilizaron. No es un pronóstico estadístico: es la referencia
    operativa que usa la sala de cómputo para saber si la diferencia es
    reversible con las actas pendientes.
    """
    # Mesas que todavía pueden mover el resultado: sin acta, digitadas (tienen
    # votos pero aún no suman), observadas y enviadas al JEE. Antes faltaban las
    # digitadas y el universo pendiente quedaba subestimado.
    restantes = (t["pendientes"] + t.get("digitadas", 0)
                 + t["observadas"] + t["enviadas_jee"])
    contab = t["contabilizadas"]
    validos = t["votos_validos"]
    if not contab or not validos or len(tabla) < 2:
        return {
            "escenario": "sin_datos",
            "mesas_restantes": restantes,
            "mensaje": "Aún no hay actas contabilizadas suficientes para proyectar.",
        }

    promedio_validos = validos / contab
    # Reparto proporcional al resultado actual de las actas contabilizadas.
    proy = []
    for r in tabla:
        share = r["votos"] / validos if validos else 0.0
        proy.append({
            "candidato_id": r["candidato_id"],
            "nombre": r["nombre"],
            "votos_actuales": r["votos"],
            "votos_proyectados": int(round(r["votos"] + share * promedio_validos * restantes)),
        })
    proy.sort(key=lambda x: x["votos_proyectados"], reverse=True)
    margen = proy[0]["votos_proyectados"] - proy[1]["votos_proyectados"]

    # Mesas que necesita el segundo para empatar en el MEJOR escenario posible:
    # se lleva todos los votos válidos de cada mesa que falta y el primero no
    # suma ninguno, así que cada mesa cierra ``promedio_validos`` de brecha.
    #
    # Antes se calculaba ``brecha / (brecha / contab)``, que es algebraicamente
    # ``contab``: el resultado era siempre el número de mesas ya contabilizadas,
    # ignorando la brecha y las mesas pendientes.
    brecha = tabla[0]["votos"] - tabla[1]["votos"]
    votos_por_mesa = promedio_validos
    mesas_para_empatar = (
        math.ceil(brecha / votos_por_mesa)
        if (brecha > 0 and votos_por_mesa > 0) else 0
    )
    remontada_posible = brecha > 0 and mesas_para_empatar <= restantes
    return {
        "escenario": "proporcional",
        "mesas_restantes": restantes,
        "promedio_validos_por_mesa": round(promedio_validos, 1),
        "proyeccion": proy,
        "margen_proyectado": margen,
        "brecha_actual": brecha,
        "diferencia_neta_por_mesa": round(brecha / contab, 2) if contab else 0.0,
        "mesas_para_empatar": mesas_para_empatar,
        "remontada_posible": remontada_posible,
        "mensaje": (
            f"Con {restantes} mesas por contabilizar, la diferencia de {brecha:,} votos "
            f"({votos_por_mesa:.1f} válidos por mesa) "
            + (f"se cierra si el segundo se lleva {mesas_para_empatar} mesas."
               if remontada_posible
               else "no se cierra ni ganando todas las mesas que faltan.")
        ).replace(",", " "),
    }


# ---------------------------------------------------------------------------
# Desagregados territoriales
# ---------------------------------------------------------------------------
def _votos_por_grupo(db: Session, proceso_id: int, campo,
                     ambito: Ambito | None = None) -> dict:
    q = (
        db.query(campo, SvVoto.candidato_id, func.sum(SvVoto.votos))
        .join(SvActa, SvActa.id == SvVoto.acta_id)
        .filter(SvActa.proceso_id == proceso_id,
                SvActa.estado.in_(ESTADOS_QUE_SUMAN))
    )
    if ambito is not None:
        q = q.filter(SvActa.id.in_(ambito.actas(proceso_id)))
    rows = q.group_by(campo, SvVoto.candidato_id).all()
    salida: dict[str, dict[int, int]] = {}
    for clave, cid, votos in rows:
        salida.setdefault(str(clave), {})[int(cid)] = int(votos or 0)
    return salida


def _actas_por_grupo(db: Session, proceso_id: int, campo,
                     ambito: Ambito | None = None) -> dict:
    q = (
        db.query(
            campo,
            func.count(SvActa.id),
            func.coalesce(func.sum(case((SvActa.estado == "CONTABILIZADA", 1), else_=0)), 0),
            func.coalesce(func.sum(case((SvActa.estado == "OBSERVADA", 1), else_=0)), 0),
            func.coalesce(func.sum(case((SvActa.estado == "ENVIADA_JEE", 1), else_=0)), 0),
            func.coalesce(func.sum(case((SvActa.estado == "ANULADA", 1), else_=0)), 0),
            func.coalesce(func.sum(case((SvActa.estado == "CONTABILIZADA", SvActa.total_votantes), else_=0)), 0),
        )
        .filter(SvActa.proceso_id == proceso_id)
    )
    if ambito is not None:
        q = q.filter(SvActa.id.in_(ambito.actas(proceso_id)))
    rows = q.group_by(campo).all()
    return {
        str(r[0]): {
            "con_acta": int(r[1] or 0), "contabilizadas": int(r[2] or 0),
            "observadas": int(r[3] or 0), "enviadas_jee": int(r[4] or 0),
            "anuladas": int(r[5] or 0), "votantes": int(r[6] or 0),
        }
        for r in rows
    }


def _padron_por_grupo(db: Session, campo, prefijo: str = "04",
                      ambito: Ambito | None = None) -> dict:
    q = (
        db.query(campo, func.count(Table.id))
        .join(Venue, Venue.id == Table.venue_id)
        .filter(Venue.ubigeo.like(f"{prefijo}%"))
    )
    if ambito is not None:
        q = ambito.filtrar_venues(q)
    rows = q.group_by(campo).all()
    return {str(k): int(v or 0) for k, v in rows}


def por_provincia(db: Session, proceso: SvProceso,
                  ambito: Ambito | None = None) -> list[dict]:
    cands = {c.id: c for c in candidatos_de(db, proceso.id)}
    prefijo = func.substr(SvActa.ubigeo, 1, 4)
    votos = _votos_por_grupo(db, proceso.id, prefijo, ambito)
    actas = _actas_por_grupo(db, proceso.id, prefijo, ambito)
    padron = _padron_por_grupo(db, func.substr(Venue.ubigeo, 1, 4), ambito=ambito)

    salida = []
    for pref, total_mesas in sorted(padron.items()):
        v = votos.get(pref, {})
        a = actas.get(pref, {})
        validos = sum(v.values())
        ranking = sorted(
            ({"candidato_id": cid, "nombre": cands[cid].nombre if cid in cands else "",
              "organizacion": cands[cid].organizacion if cid in cands else "",
              "color": cands[cid].color if cid in cands else "#94A3B8",
              "votos": n,
              "pct": round(100.0 * n / validos, 2) if validos else 0.0}
             for cid, n in v.items()),
            key=lambda x: x["votos"], reverse=True,
        )
        # Un empate en la provincia no tiene ganador: mismo criterio que el
        # cómputo del proceso (línea ~173), para no pintar de rojo un empate.
        ganador = ranking[0] if ranking and ranking[0]["votos"] > 0 else None
        if ganador and len(ranking) > 1 and ranking[1]["votos"] == ganador["votos"]:
            ganador = None
        contab = a.get("contabilizadas", 0)
        salida.append({
            "ubigeo": f"{pref}00",
            "provincia": _nombre_provincia(pref),
            "mesas": total_mesas,
            "contabilizadas": contab,
            "observadas": a.get("observadas", 0),
            "enviadas_jee": a.get("enviadas_jee", 0),
            "anuladas": a.get("anuladas", 0),
            "pendientes": max(total_mesas - a.get("con_acta", 0), 0),
            "avance": round(100.0 * contab / total_mesas, 1) if total_mesas else 0.0,
            "votos_validos": validos,
            "ranking": ranking,
            "ganador": ganador,
            "diferencia": (ranking[0]["votos"] - ranking[1]["votos"]) if len(ranking) > 1 else 0,
        })
    return salida


def por_distrito(db: Session, proceso: SvProceso,
                 ambito: Ambito | None = None) -> list[dict]:
    """Una fila por distrito: avance, votos y ganador (alimenta el mapa)."""
    cands = {c.id: c for c in candidatos_de(db, proceso.id)}
    votos = _votos_por_grupo(db, proceso.id, SvActa.ubigeo, ambito)
    actas = _actas_por_grupo(db, proceso.id, SvActa.ubigeo, ambito)
    padron = _padron_por_grupo(db, Venue.ubigeo, ambito=ambito)

    salida = []
    for ubigeo, total_mesas in sorted(padron.items()):
        v = votos.get(ubigeo, {})
        a = actas.get(ubigeo, {})
        validos = sum(v.values())
        ranking = sorted(
            ({"candidato_id": cid,
              "nombre": cands[cid].nombre if cid in cands else "",
              "color": cands[cid].color if cid in cands else "#94A3B8",
              "votos": n,
              "pct": round(100.0 * n / validos, 2) if validos else 0.0}
             for cid, n in v.items()),
            key=lambda x: x["votos"], reverse=True,
        )
        # Igual que en provincia: empate = distrito sin color de ganador.
        ganador = ranking[0] if ranking and ranking[0]["votos"] > 0 else None
        if ganador and len(ranking) > 1 and ranking[1]["votos"] == ganador["votos"]:
            ganador = None
        contab = a.get("contabilizadas", 0)
        salida.append({
            "ubigeo": ubigeo,
            "distrito": UBIGEO_DISTRITO.get(ubigeo, ubigeo),
            "provincia": _nombre_provincia(ubigeo[:4]),
            "mesas": total_mesas,
            "contabilizadas": contab,
            "observadas": a.get("observadas", 0),
            "pendientes": max(total_mesas - a.get("con_acta", 0), 0),
            "avance": round(100.0 * contab / total_mesas, 1) if total_mesas else 0.0,
            "votos_validos": validos,
            "votos": {str(cid): n for cid, n in v.items()},
            "ranking": ranking,
            "ganador": ganador,
        })
    return salida


def cobertura(db: Session, proceso: SvProceso,
              ambito: Ambito | None = None) -> list[dict]:
    """Mesas por local con su estado, ordenadas por lo que falta digitar."""
    q = (
        db.query(
            Venue.id, Venue.name, Venue.ubigeo, Venue.sector,
            func.count(Table.id),
            func.coalesce(func.sum(case((SvActa.id.isnot(None), 1), else_=0)), 0),
            func.coalesce(func.sum(case((SvActa.estado == "CONTABILIZADA", 1), else_=0)), 0),
            func.coalesce(func.sum(case((SvActa.estado == "OBSERVADA", 1), else_=0)), 0),
        )
        .join(Table, Table.venue_id == Venue.id)
        .outerjoin(SvActa, (SvActa.mesa_id == Table.id) & (SvActa.proceso_id == proceso.id))
        .filter(Venue.ubigeo.like("04%"))
    )
    if ambito is not None:
        q = ambito.filtrar_venues(q)
    rows = q.group_by(Venue.id).all()
    salida = []
    for vid, nombre, ubigeo, sector, mesas, con_acta, contab, observ in rows:
        mesas = int(mesas or 0)
        contab = int(contab or 0)
        salida.append({
            "local_id": vid,
            "nombre": nombre,
            "ubigeo": ubigeo,
            "distrito": UBIGEO_DISTRITO.get(ubigeo, ""),
            "provincia": _nombre_provincia((ubigeo or "")[:4]),
            "sector": sector,
            "mesas": mesas,
            "con_acta": int(con_acta or 0),
            "contabilizadas": contab,
            "observadas": int(observ or 0),
            "pendientes": max(mesas - int(con_acta or 0), 0),
            "avance": round(100.0 * contab / mesas, 1) if mesas else 0.0,
            "nivel": ("ROJO" if contab == 0 else "AMARILLO" if contab < mesas else "VERDE"),
        })
    salida.sort(key=lambda r: (r["avance"], -r["pendientes"]))
    return salida
