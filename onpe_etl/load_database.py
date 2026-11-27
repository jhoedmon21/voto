#!/usr/bin/env python
"""PASO 3 — Carga idempotente en la base de datos del sistema.

Lee data/raw/{mesa}/{nivel}.json (respuestas crudas del portal), vuelve a
normalizar con parsers.mapear_acta (permite recalibrar el mapeo SIN
re-descargar), y hace UPSERT en las tablas del sistema:

  * onpe_actas  — cabecera por (numero_mesa, nivel); UNIQUE nativo.
  * onpe_votos  — votos por organización (se reemplazan por acta).
  * tables.electores_habiles — sólo con --actualizar-electores, usando la
    MISMA semántica del endpoint /api/digitador/mesas/padron (reset del acta
    + auditoría), nunca SQL directo. Reutiliza funciones del propio sistema.
  * imágenes    — se copian a backend/storage/actas/ y se referencia en
    onpe_actas.imagen_ref (/storage/actas/…), respetando la regla R5.

Idempotencia: hash_origen (SHA-1 del renglón normalizado, misma función que
usa app.importar_onpe_actas). Si el hash no cambió, el acta se SALTA; por eso
re-ejecutar nunca duplica.

Uso (desde la raíz del repo):
    backend\\venv\\Scripts\\python.exe onpe_etl\\load_database.py [--actualizar-electores]
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import DIR_BACKEND, DIR_ETL, DIR_IMAGENES, DIR_RAW, NIVELES, UBIGEO_DEPT, log

# Importar el modelo y las utilidades del PROPIO sistema (mismo contrato
# que usa app.importar_onpe_actas.py, así la carga es consistente).
from app.core.database import SessionLocal
from app.core.models import OnpeActa, OnpeVoto, Table, Venue
from app.onpe_keys import (es_ubigeo_arequipa, hash_origen,
                            normalizar_numero_mesa)
from parsers import MapeoPendiente, mapear_acta

STORAGE_ACTAS = DIR_BACKEND / "storage" / "actas"
STORAGE_ACTAS.mkdir(parents=True, exist_ok=True)
URL_STORAGE = "/storage/actas"


def actas_del_raw(niveles: tuple[str, ...]) -> list[dict]:
    """Re-normaliza todas las mesas descargadas; ignora niveles fuera de alcance."""
    salida: list[dict] = []
    for dir_mesa in sorted(DIR_RAW.iterdir()):
        if not dir_mesa.is_dir():
            continue
        for nivel in niveles:
            archivo = dir_mesa / f"{nivel}.json"
            if not archivo.exists():
                continue
            raw = json.loads(archivo.read_text(encoding="utf-8"))
            try:
                salida.append(mapear_acta(raw, numero_mesa=dir_mesa.name,
                                          ubigeo="", nivel=nivel))
            except MapeoPendiente:
                continue  # ya quedó volcada en muestras por el parser
    return salida


def main() -> int:
    parser = argparse.ArgumentParser(description="Carga ONPE -> BD (idempotente)")
    parser.add_argument("--actualizar-electores", action="store_true",
                        help="aplica electores reales vía la semántica del endpoint "
                             "de padrón (reset auditado), no SQL directo")
    args = parser.parse_args()
    niveles = NIVELES

    actas = actas_del_raw(niveles)
    if not actas:
        raise SystemExit("[error] No hay datos en data/raw/. Ejecuta extract_actas.py primero.")

    db = SessionLocal()
    resumen = {"upsert": 0, "sin_cambio": 0, "votos": 0, "electores_actualizados": 0,
               "mesas_sin_local": set(), "organizaciones_sin_resolver": set()}

    try:
        # Índice de mesas locales existentes (cruce obligatorio: no se inventan mesas)
        numeros = {a["numero_mesa"] for a in actas}
        mesas_locales: dict[str, Table] = {}
        for i in range(0, len(sorted(numeros)), 500):
            lote = sorted(numeros)[i:i + 500]
            for t in db.query(Table).filter(Table.numero_mesa.in_(lote)):
                mesas_locales[normalizar_numero_mesa(t.numero_mesa)] = t

        usuario = None
        resetear = None
        if args.actualizar_electores:
            from app.core.models import Usuario
            from app.importar_onpe_actas import resetear_acta_con_padron
            usuario = (db.query(Usuario).filter(Usuario.rol == "SUPER_ADMIN")
                       .order_by(Usuario.id).first())
            resetear = resetear_acta_con_padron

        for acta in actas:
            mesa = normalizar_numero_mesa(acta["numero_mesa"])
            nivel = acta["nivel"]
            tabla = mesas_locales.get(mesa)
            if tabla is None:
                resumen["mesas_sin_local"].add(mesa)
            ubigeo = (tabla.venue.ubigeo if tabla is not None and tabla.venue is not None
                      else (acta["ubigeo"] or ""))
            if ubigeo and not es_ubigeo_arequipa(ubigeo):
                continue

            votos_ordenados = sorted(
                (v["organizacion"], v["votos"]) for v in acta["votos"]
            )
            h = hash_origen(mesa, nivel, ubigeo, votos_ordenados,
                            acta["total_votantes"], acta["blancos"], acta["nulos"])

            fila = db.query(OnpeActa).filter_by(numero_mesa=mesa, nivel=nivel).first()
            if fila is not None and fila.hash_origen == h:
                resumen["sin_cambio"] += 1
                continue
            if fila is None:
                fila = OnpeActa(numero_mesa=mesa, nivel=nivel)
                db.add(fila)
            fila.ubigeo = ubigeo or None
            fila.estado_onpe = acta["estado_onpe"]
            fila.electores_habiles = acta["electores_habiles"]
            fila.total_votantes = acta["total_votantes"]
            fila.blancos = acta["blancos"]
            fila.nulos = acta["nulos"]
            fila.impugnados = acta["impugnados"]
            fila.fuente = "resultadoelectoral.onpe.gob.pe (ETL onpe_etl)"
            fila.hash_origen = h
            # imagen: copiar al storage público del sistema y referenciarla
            fila.imagen_ref = _copiar_imagen(mesa, ubigeo)
            db.flush()
            fila.votos = [OnpeVoto(organizacion=o, votos=n) for o, n in votos_ordenados]
            resumen["upsert"] += 1
            resumen["votos"] += len(votos_ordenados)

            if (args.actualizar_electores and tabla is not None
                    and acta["electores_habiles"]
                    and tabla.electores_habiles != acta["electores_habiles"]
                    and usuario is not None):
                resetear(
                    db, tabla, acta["electores_habiles"], usuario,
                    "electores hábiles reales de la ONPE (ETL portal)",
                )
                resumen["electores_actualizados"] += 1

        # Resolución de organizaciones contra las tablas de candidatos (igual que
        # el importador: (ubigeo de ámbito, party normalizado); los no resueltos
        # se LISTAN, nunca se adivinan).
        db.commit()
        _resolver_organizaciones(db, resumen)
        db.commit()
    finally:
        db.close()

    log("=" * 62)
    log(f"Carga: upsert {resumen['upsert']} | sin cambio (idempotente) {resumen['sin_cambio']} "
        f"| votos {resumen['votos']} | electores actualizados {resumen['electores_actualizados']}")
    log(f"Mesas ONPE sin mesa local: {len(resumen['mesas_sin_local'])} "
        f"{sorted(resumen['mesas_sin_local'])[:10]}")
    log(f"Organizaciones sin resolver: {len(resumen['organizaciones_sin_resolver'])} "
        f"(detalle en validate_results.py)")
    return 0


def _copiar_imagen(mesa: str, ubigeo: str) -> str | None:
    """Copia la imagen/PDF del acta al storage y devuelve su URL pública."""
    if not ubigeo:
        return None
    for ext in (".jpg", ".jpeg", ".png", ".pdf"):
        matches = sorted(DIR_IMAGENES.glob(f"{ubigeo}_{mesa}_*{ext}"))
        if matches:
            destino = STORAGE_ACTAS / matches[0].name
            if not destino.exists():
                shutil.copy2(matches[0], destino)
            return f"{URL_STORAGE}/{destino.name}"
    return None


def _resolver_organizaciones(db, resumen: dict) -> None:
    """Cruza onpe_votos con candidatos del JNE por (ubigeo ámbito, party)."""
    from app.core.models import (ConsejeroCandidate, DistrictCandidate,
                                 ProvincialCandidate, RegionalCandidate)
    from app.importar_onpe_actas import (_ubigeos_de_nivel, indice_candidatos,
                                         resolver_candidato, ubigeo_de_match)

    modelos = {"regional": RegionalCandidate, "provincial": ProvincialCandidate,
               "consejero": ConsejeroCandidate, "distrital": DistrictCandidate}
    for nivel, modelo in modelos.items():
        ubigeos = {u for (u,) in db.query(modelo.ubigeo).distinct() if u}
        if not ubigeos:
            continue
        idx = indice_candidatos(db, nivel, ubigeos)
        q = (db.query(OnpeVoto).join(OnpeActa)
             .filter(OnpeActa.nivel == nivel, OnpeVoto.candidato_id.is_(None)))
        for v in q:
            cid = resolver_candidato(idx, ubigeo_de_match(nivel, v.acta.ubigeo),
                                     v.organizacion, None)
            if cid:
                v.candidato_id = cid
            else:
                resumen["organizaciones_sin_resolver"].add(
                    f"{nivel}|{v.acta.ubigeo or '?'}|{v.organizacion}")


if __name__ == "__main__":
    raise SystemExit(main())
