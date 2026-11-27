"""Semilla de la SEGUNDA VUELTA REGIONAL — Arequipa, 6 de diciembre de 2026.

Qué siembra
-----------
1. El **proceso electoral** (``sv_procesos``): segunda elección regional de
   Arequipa, ámbito ``040000``, jornada del 06-12-2026.
2. Las **dos fórmulas** que disputan el balotaje (``sv_candidatos``), tomadas
   del padrón de candidatos que ya tiene el sistema (``regional_candidates``):

   ======  ==========================================  ==========================
   Orden   Fórmula                                      Organización
   ======  ==========================================  ==========================
   1       Jenry Federico Huisa Calapuja                Ahora Nación — AN
   2       Florentino Alfredo Zegarra Tejada            Fuerza Arequipeña
   ======  ==========================================  ==========================

   El orden de la cédula del balotaje lo fija la lista de abajo: primero
   Huisa y después Zegarra. No es el sorteo de la primera cédula ni el orden
   de la votación de la primera vuelta.

3. Opcionalmente (``--demo``) un **conteo de simulación** sobre el padrón real
   de 4.194 mesas, para poder operar y probar el tablero antes de la jornada.
   El modo queda marcado como ``DEMO`` en la base y el frontend muestra el
   aviso: nunca se presenta como resultado oficial.

Modelo de la simulación (documentado, no aleatorio)
---------------------------------------------------
Para cada mesa se parte de los votos REALES de la primera vuelta regional
importados en ``onpe_votos`` (1.586 mesas con acta). Los votos de las listas
que no pasaron al balotaje se reparten 36 % a Zegarra y 30 % a Huisa; el resto
engrosa el voto en blanco, que históricamente se dispara en la segunda vuelta
regional de Arequipa (26 % en 2014 y 27,6 % en 2018). El resultado se comprime
hacia el centro (factor 0,55) porque el balotaje borra parte de la ventaja
inicial, y se aplica un sesgo provincial: Zegarra en la capital, Huisa en
Caylloma (Majes) y provincias. Todo con ruido determinista por número de mesa:
la misma semilla produce siempre el mismo conteo.

Uso
---
    cd backend
    venv/Scripts/python.exe -m app.seed_sv                # sólo proceso + fórmulas
    venv/Scripts/python.exe -m app.seed_sv --demo         # + conteo simulado
    venv/Scripts/python.exe -m app.seed_sv --demo --reset # borra y regenera
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from datetime import date

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import Base, engine
from app.core.models import RegionalCandidate, Table, Venue
from app.core.models_sv import SvActa, SvCandidato, SvProceso, SvVoto

CODIGO_PROCESO = "ERM2026-SV-AREQUIPA"
FECHA_JORNADA = date(2026, 12, 6)

# Datos de la primera vuelta tomados del conteo propio del sistema
# (tabla `onpe_votos`, nivel regional) para las dos fórmulas que pasan.
# El porcentaje se recalcula al vuelo en la semilla sobre el total de votos
# válidos de ese mismo conteo, así no queda un número escrito a mano.
ORGANIZACIONES_FINALISTAS = (
    {
        "organizacion": "AHORA NACIÓN - AN",
        # El logo de AN también es rojo (casco blanco sobre rojo), así que en el
        # tablero se usa un ámbar de contraste: el rojo queda reservado al
        # partido y las dos series se distinguen en el mapa y en las barras.
        "color": "#D97706",
        "orden_cedula": 1,
        "nombre_fallback": "JENRY FEDERICO HUISA CALAPUJA",
        "vice_nombre": "WENDY GABRIELA GUILLÉN MEZA",
        "foto_url": "/storage/candidatos/candidato_72308954.jpg",
        "symbol": "/storage/partidos/partido_ahora_nacion_an.png",
    },
    {
        "organizacion": "FUERZA AREQUIPEÑA",
        # Rojo medido sobre el logo oficial del partido (no una aproximación).
        "color": "#EC2D25",
        "orden_cedula": 2,
        "nombre_fallback": "FLORENTINO ALFREDO ZEGARRA TEJADA",
        # Fórmula inscrita ante el JNE para el periodo 2027-2030.
        "vice_nombre": "ANGELINA NORMA FALCONI HERRERA",
        # Material oficial ya descargado del JNE y servido por /storage.
        "foto_url": "/storage/candidatos/candidato_29276388.jpg",
        "symbol": "/storage/partidos/partido_fuerza_arequipe_a.png",
    },
)

# Sesgo provincial del balotaje (puntos de share que se suman a Zegarra).
# Positivo = favorece a Zegarra; negativo = favorece a Huisa.
SESGO_PROVINCIA = {
    "0401": +0.035,   # Arequipa (capital)
    "0402": -0.015,   # Camaná
    "0403": -0.025,   # Caravelí
    "0404": +0.005,   # Castilla
    "0405": -0.055,   # Caylloma (Majes: gestión municipal de Huisa)
    "0406": -0.020,   # Condesuyos
    "0407": -0.030,   # Islay
    "0408": -0.035,   # La Unión
}

NORMA_REF = (
    "Ley N° 27683 (Ley de Elecciones Regionales): segunda elección entre las dos "
    "listas más votadas cuando ninguna alcanza el 30 % de los votos válidos. "
    "Ley N° 26859 (Ley Orgánica de Elecciones): jornada, escrutinio en acto público "
    "y acta electoral. Resultado por mayoría simple de votos válidos; no hay tercera "
    "vuelta."
)


# ---------------------------------------------------------------------------
# Utilidades deterministas
# ---------------------------------------------------------------------------
def _hash_pct(semilla: str) -> int:
    """Entero 0..9999 estable para una cadena (misma mesa, mismo valor)."""
    return int(hashlib.sha1(semilla.encode("utf-8")).hexdigest()[:8], 16) % 10000


def _ruido(numero_mesa: str) -> float:
    """Ruido determinista en [-0.035, +0.035] para el share de Zegarra."""
    return (_hash_pct(f"ruido:{numero_mesa}") / 9999.0 - 0.5) * 0.07


def _estado_demo(numero_mesa: str) -> str | None:
    """Estado simulado del acta. ``None`` = mesa aún sin acta (pendiente)."""
    r = _hash_pct(f"estado:{numero_mesa}") / 100.0  # 0..100
    if r < 71.0:
        return "CONTABILIZADA"
    if r < 75.0:
        return "OBSERVADA"
    if r < 77.0:
        return "ENVIADA_JEE"
    if r < 77.4:
        return "ANULADA"
    if r < 79.0:
        return "DIGITADA"
    return None


# ---------------------------------------------------------------------------
# Conteo real de la primera vuelta, por mesa
# ---------------------------------------------------------------------------
def _primera_vuelta_por_mesa(db: Session) -> dict[str, tuple[int, int, int]]:
    """``numero_mesa -> (votos_zegarra, votos_huisa, otros)`` de la 1.ª vuelta."""
    from app.core.models import OnpeActa, OnpeVoto

    filas = (
        db.query(OnpeActa.numero_mesa, OnpeVoto.organizacion,
                 func.sum(OnpeVoto.votos))
        .join(OnpeVoto, OnpeVoto.acta_id == OnpeActa.id)
        .filter(OnpeActa.nivel == "regional")
        .group_by(OnpeActa.numero_mesa, OnpeVoto.organizacion)
        .all()
    )
    datos: dict[str, list[int]] = {}
    for mesa, org, votos in filas:
        org_n = (org or "").upper()
        celda = datos.setdefault(mesa, [0, 0, 0])
        if org_n.startswith("FUERZA AREQUIPE"):
            celda[0] += int(votos or 0)
        elif org_n.startswith("AHORA NACI"):
            celda[1] += int(votos or 0)
        else:
            celda[2] += int(votos or 0)
    return {m: (v[0], v[1], v[2]) for m, v in datos.items()}


def _promedios(db: Session) -> tuple[dict[str, float], float]:
    """Share medio de Zegarra por distrito y a nivel regional (respaldo)."""
    from app.core.models import OnpeActa, OnpeVoto

    filas = (
        db.query(OnpeActa.ubigeo, OnpeVoto.organizacion, func.sum(OnpeVoto.votos))
        .join(OnpeVoto, OnpeVoto.acta_id == OnpeActa.id)
        .filter(OnpeActa.nivel == "regional")
        .group_by(OnpeActa.ubigeo, OnpeVoto.organizacion)
        .all()
    )
    por_distrito: dict[str, list[int]] = {}
    total = [0, 0]
    for ubigeo, org, votos in filas:
        org_n = (org or "").upper()
        v = int(votos or 0)
        celda = por_distrito.setdefault(ubigeo, [0, 0])
        if org_n.startswith("FUERZA AREQUIPE"):
            celda[0] += v
            total[0] += v
        elif org_n.startswith("AHORA NACI"):
            celda[1] += v
            total[1] += v
    shares = {
        u: (c[0] / (c[0] + c[1])) for u, c in por_distrito.items() if (c[0] + c[1]) > 0
    }
    regional = total[0] / (total[0] + total[1]) if (total[0] + total[1]) else 0.5
    return shares, regional


# ---------------------------------------------------------------------------
# Semilla
# ---------------------------------------------------------------------------
def _asegurar_proceso(db: Session, modo: str, forzar_modo: bool = False) -> SvProceso:
    proceso = db.query(SvProceso).filter(SvProceso.codigo == CODIGO_PROCESO).first()
    padron = int(
        db.query(func.count(Table.id)).join(Venue, Venue.id == Table.venue_id)
        .filter(Venue.ubigeo.like("04%")).scalar() or 0
    )
    if proceso is None:
        proceso = SvProceso(codigo=CODIGO_PROCESO)
        db.add(proceso)
    else:
        # Cambiar el modo sin borrar las actas etiquetaría votos simulados como
        # resultados reales. Se respeta el modo vigente y se avisa.
        actas = int(
            db.query(func.count(SvActa.id))
            .filter(SvActa.proceso_id == proceso.id).scalar() or 0
        )
        if actas and proceso.modo != modo and not forzar_modo:
            print(f"AVISO: el proceso ya tiene {actas} actas en modo "
                  f"{proceso.modo}; no se cambia a {modo}. Para cambiar de modo "
                  "borre las actas con --reset.")
            modo = proceso.modo
    proceso.nombre = ("Segunda Elección Regional 2026 — Gobernador y Vicegobernador "
                      "de Arequipa")
    proceso.tipo = "REGIONAL"
    proceso.vuelta = 2
    proceso.ambito_ubigeo = "040000"
    proceso.ambito_nombre = "Arequipa"
    proceso.fecha_jornada = FECHA_JORNADA
    proceso.estado = "EN_CURSO"
    proceso.modo = modo
    proceso.norma_ref = NORMA_REF
    proceso.acta_total_padron = padron
    db.flush()
    return proceso


def _asegurar_candidatos(db: Session, proceso: SvProceso) -> list[SvCandidato]:
    """Toma nombre/DNI del padrón de candidatos ya cargado (regional_candidates)."""
    total_validos = 0
    votos_por_org: dict[str, int] = {}
    from app.core.models import OnpeActa, OnpeVoto

    for org, total in (
        db.query(OnpeVoto.organizacion, func.sum(OnpeVoto.votos))
        .join(OnpeActa, OnpeActa.id == OnpeVoto.acta_id)
        .filter(OnpeActa.nivel == "regional")
        .group_by(OnpeVoto.organizacion)
        .all()
    ):
        votos_por_org[(org or "").upper()] = int(total or 0)
        total_validos += int(total or 0)

    salida: list[SvCandidato] = []
    for datos in ORGANIZACIONES_FINALISTAS:
        org = datos["organizacion"]
        # El padrón de primera vuelta trae la fórmula completa: se reutiliza.
        base = (
            db.query(RegionalCandidate)
            .filter(func.upper(RegionalCandidate.party) == org)
            .first()
        )
        votos_fv = next(
            (v for k, v in votos_por_org.items() if k.startswith(org[:14])), 0
        )
        cand = (
            db.query(SvCandidato)
            .filter(SvCandidato.proceso_id == proceso.id,
                    SvCandidato.organizacion == org)
            .first()
        )
        if cand is None:
            cand = SvCandidato(proceso_id=proceso.id, organizacion=org)
            db.add(cand)
        cand.nombre = (base.name if base and base.name else datos["nombre_fallback"])
        cand.dni = None  # el padrón de candidatos no expone DNI
        cand.cargo = "GOBERNADOR_REGIONAL"
        cand.vice_nombre = datos["vice_nombre"]
        cand.color = datos["color"]
        # Prioriza el material local: el padrón de primera vuelta puede traer
        # URLs externas (blob del JNE) que fallan en la red del local de
        # votación. Las fotos y símbolos oficiales viven en /storage.
        cand.symbol = datos.get("symbol") or (base.symbol if base else None)
        cand.foto_url = datos.get("foto_url") or (base.photo_url if base else None)
        cand.orden_cedula = datos["orden_cedula"]
        cand.sort_order = datos["orden_cedula"]
        cand.votos_primera_vuelta = votos_fv
        cand.pct_primera_vuelta = (
            round(100.0 * votos_fv / total_validos, 2) if total_validos else None
        )
        salida.append(cand)
    db.flush()
    return salida


def _generar_demo(db: Session, proceso: SvProceso,
                  candidatos: list[SvCandidato]) -> dict:
    """Conteo simulado sobre el padrón real (ver docstring del módulo)."""
    # El modelo de la simulación está escrito en función de Zegarra (share y
    # sesgo provincial), así que cada fórmula se resuelve por organización y no
    # por posición: el orden de la cédula no debe alterar el conteo.
    cand_z = next(c for c in candidatos if "FUERZA" in (c.organizacion or "").upper())
    cand_h = next(c for c in candidatos if "AHORA" in (c.organizacion or "").upper())
    datos_fv = _primera_vuelta_por_mesa(db)
    shares_distrito, share_regional = _promedios(db)

    mesas = (
        db.query(Table, Venue)
        .join(Venue, Venue.id == Table.venue_id)
        .filter(Venue.ubigeo.like("04%"))
        .order_by(Table.numero_mesa)
        .all()
    )

    creadas = 0
    for mesa, venue in mesas:
        estado = _estado_demo(mesa.numero_mesa)
        if estado is None:
            continue

        pref = (venue.ubigeo or "0401")[:4]
        fv = datos_fv.get(mesa.numero_mesa)
        if fv and (fv[0] + fv[1] + fv[2]) > 0:
            z, h, otros = fv
            # Transferencia de los votos de las listas que no pasaron: 34 % a
            # Zegarra, 28 % a Huisa; el 38 % restante engrosa blanco/nulo.
            share_fv = (z + 0.34 * otros) / (z + h + 0.62 * otros)
            emitidos = max(int(z + h + otros), 1)
        else:
            share_fv = shares_distrito.get(venue.ubigeo, share_regional)
            emitidos = int(round((mesa.electores_habiles or 250) * 0.72))

        # Compresión hacia el centro + sesgo provincial + ruido determinista
        share = 0.5 + 0.15 * (share_fv - 0.5)
        share += SESGO_PROVINCIA.get(pref, 0.0)
        share += _ruido(mesa.numero_mesa)
        share = min(max(share, 0.05), 0.95)

        # Voto en blanco alto de la segunda vuelta regional (26-28 % histórico)
        blancos = int(round(emitidos * 0.17))
        nulos = int(round(emitidos * 0.05))
        impugnados = int(round(emitidos * 0.004))
        validos = max(emitidos - blancos - nulos - impugnados, 0)
        votos_z = int(round(validos * share))
        votos_h = max(validos - votos_z, 0)

        total_votantes = votos_z + votos_h + blancos + nulos + impugnados
        diferencia = 0
        observacion = None
        if estado in ("OBSERVADA", "ENVIADA_JEE"):
            # Descuadre deliberado de 1 a 3 votos: el acta declara un total de
            # votantes distinto a la suma de sus casillas, que es exactamente
            # lo que la regla S1 debe detectar y sacar del cómputo.
            diferencia = 1 + _hash_pct(f"dif:{mesa.numero_mesa}") % 3
            if _hash_pct(f"signo:{mesa.numero_mesa}") % 2:
                diferencia = -diferencia
            total_votantes = max(total_votantes + diferencia, 0)
            observacion = (
                f"Descuadre de {diferencia:+d} votos entre el total de votantes y "
                "la suma de casillas del acta. Pendiente de cotejo con el papel."
            )
        if estado == "ANULADA":
            observacion = "Acta anulada por el JEE: no suma al cómputo."

        acta = SvActa(
            proceso_id=proceso.id,
            mesa_id=mesa.id,
            numero_mesa=mesa.numero_mesa,
            ubigeo=venue.ubigeo,
            local_nombre=venue.name,
            electores_habiles=mesa.electores_habiles or 0,
            total_votantes=total_votantes,
            blancos=blancos, nulos=nulos, impugnados=impugnados,
            estado=estado,
            diferencia=diferencia,
            observacion=observacion,
            confirmada_doble=False,
            digitador_email="demo@computoarequipa.gob.pe",
        )
        db.add(acta)
        db.flush()
        db.add(SvVoto(acta_id=acta.id, candidato_id=cand_z.id, votos=votos_z))
        db.add(SvVoto(acta_id=acta.id, candidato_id=cand_h.id, votos=votos_h))
        creadas += 1
        if creadas % 500 == 0:
            db.flush()

    db.commit()
    return {"actas_creadas": creadas}


def sembrar(demo: bool = False, reset: bool = False) -> dict:
    Base.metadata.create_all(bind=engine)
    with Session(bind=engine) as db:
        proceso = _asegurar_proceso(db, "DEMO" if demo else "REAL", forzar_modo=reset)
        candidatos = _asegurar_candidatos(db, proceso)
        db.commit()

        resumen = {
            "proceso": proceso.codigo,
            "modo": proceso.modo,
            "padron": proceso.acta_total_padron,
            "candidatos": [
                {
                    "orden": c.orden_cedula,
                    "nombre": c.nombre,
                    "organizacion": c.organizacion,
                    "pct_primera_vuelta": c.pct_primera_vuelta,
                }
                for c in candidatos
            ],
        }

        if reset:
            # SQLite no aplica ON DELETE CASCADE por defecto: se borran los
            # votos primero para no dejar huérfanos ni chocar con la UK.
            ids = [
                a.id for a in db.query(SvActa.id)
                .filter(SvActa.proceso_id == proceso.id).all()
            ]
            if ids:
                db.query(SvVoto).filter(SvVoto.acta_id.in_(ids)).delete(
                    synchronize_session=False)
            # Barrido de huérfanos de ejecuciones anteriores interrumpidas.
            vivos = {a.id for a in db.query(SvActa.id).all()}
            for (voto_id, acta_id) in db.query(SvVoto.id, SvVoto.acta_id).all():
                if acta_id not in vivos:
                    db.query(SvVoto).filter(SvVoto.id == voto_id).delete(
                        synchronize_session=False)
            borradas = (
                db.query(SvActa)
                .filter(SvActa.proceso_id == proceso.id)
                .delete(synchronize_session=False)
            )
            db.commit()
            resumen["actas_borradas"] = borradas

        if demo:
            ya = (
                db.query(func.count(SvActa.id))
                .filter(SvActa.proceso_id == proceso.id)
                .scalar() or 0
            )
            if ya and not reset:
                resumen["demo"] = {
                    "omitido": True,
                    "actas_existentes": int(ya),
                    "nota": "Use --reset para regenerar el conteo simulado.",
                }
            else:
                resumen["demo"] = _generar_demo(db, proceso, candidatos)
        return resumen


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Semilla de la segunda vuelta regional")
    parser.add_argument("--demo", action="store_true",
                        help="generar un conteo simulado sobre el padrón real")
    parser.add_argument("--reset", action="store_true",
                        help="borrar las actas de segunda vuelta antes de sembrar")
    args = parser.parse_args(argv)

    resumen = sembrar(demo=args.demo, reset=args.reset)
    print("Segunda vuelta sembrada:")
    for k, v in resumen.items():
        print(f"  {k}: {v}")
    if args.demo:
        print("\nATENCIÓN: modo DEMO. Los votos son una simulación sobre el padrón "
              "real; no son resultados oficiales.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
