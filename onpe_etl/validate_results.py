#!/usr/bin/env python
"""PASO 4 — Validación de integridad y reporte final.

Comprueba, sobre la BD cargada:
 1. CUADRE por acta: suma(votos por organización) + blancos + nulos +
    impugnados == total_votantes. Las actas OBSERVADAS/ANULADAS pueden no
    cuadrar por naturaleza: se reportan aparte, no como error.
 2. COBERTURA: mesas esperadas (padrón local, 4.193) vs. actas cargadas,
    por distrito y por nivel; lista de faltantes.
 3. ESTADO: % contabilizadas / observadas / anuladas.
 4. ORGANIZACIONES sin cruzar contra candidatos JNE.

Salida: data/reporte_final.md (+ resumen en consola).

Uso:
    backend\\venv\\Scripts\\python.exe onpe_etl\\validate_results.py
"""
from __future__ import annotations

import csv
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import (CHECKPOINT, DIR_IMAGENES, INFORME, NIVELES, PADRON_CSV,
                    UBIGEO_DEPT, log)

from app.core.database import SessionLocal
from app.core.models import OnpeActa, OnpeVoto, Table, Venue


def mesas_esperadas() -> dict[str, set[str]]:
    """ubigeo -> {mesas} del padrón oficial local (referencia de cobertura)."""
    por_ubigeo: dict[str, set[str]] = defaultdict(set)
    with open(PADRON_CSV, encoding="utf-8") as fh:
        for fila in csv.DictReader(fh):
            mesa, ub = (fila.get("mesa") or "").strip(), (fila.get("ubigeo") or "").strip()
            if mesa and ub.startswith(UBIGEO_DEPT):
                por_ubigeo[ub].add(mesa)
    return por_ubigeo


def main() -> int:
    db = SessionLocal()
    try:
        esperadas = mesas_esperadas()
        total_esperadas = sum(len(v) for v in esperadas.values())

        actas = db.query(OnpeActa).all()
        # sumar votos por acta en una sola pasada
        suma_votos: dict[int, int] = defaultdict(int)
        for acta_id, votos in db.query(OnpeVoto.acta_id, OnpeVoto.votos):
            suma_votos[acta_id] += votos or 0

        por_mesa: dict[str, set[str]] = defaultdict(set)   # mesa -> niveles cargados
        por_estado: Counter = Counter()
        por_ubigeo_cargadas: dict[str, set[str]] = defaultdict(set)
        no_cuadran: list[dict] = []
        por_nivel: Counter = Counter()

        for a in actas:
            por_estado[a.estado_onpe] += 1
            por_nivel[a.nivel] += 1
            por_mesa[a.numero_mesa].add(a.nivel)
            if a.ubigeo:
                por_ubigeo_cargadas[a.ubigeo].add(a.numero_mesa)
            suma = suma_votos.get(a.id, 0)
            pie = (a.blancos or 0) + (a.nulos or 0) + (a.impugnados or 0)
            if a.total_votantes is not None and suma + pie != a.total_votantes:
                no_cuadran.append({
                    "mesa": a.numero_mesa, "nivel": a.nivel,
                    "estado": a.estado_onpe,
                    "suma_votos": suma, "pie": pie,
                    "votantes": a.total_votantes,
                    "diferencia": a.total_votantes - (suma + pie),
                })

        # cobertura por distrito
        faltantes_por_ubigeo: dict[str, list[str]] = {}
        for ub, mesas_ub in sorted(esperadas.items()):
            faltan = sorted(mesas_ub - por_ubigeo_cargadas.get(ub, set()))
            if faltan:
                faltantes_por_ubigeo[ub] = faltan
        mesas_cargadas = len(por_mesa)
        con_4_niveles = sum(1 for nivs in por_mesa.values() if len(nivs) >= len(NIVELES))

        orgs_sin_resolver = (
            db.query(OnpeVoto).filter(OnpeVoto.candidato_id.is_(None)).count()
        )
        errores_checkpoint = 0
        mesas_con_error: list[str] = []
        if CHECKPOINT.exists():
            import json
            cp = json.loads(CHECKPOINT.read_text(encoding="utf-8"))
            errores_checkpoint = len(cp.get("errores", {}))
            mesas_con_error = sorted(cp.get("errores", {}).keys())

        imagenes = len(list(DIR_IMAGENES.glob("*")))

        # ---------------- reporte ----------------
        lineas = [
            "# Reporte final — ETL ONPE Arequipa (ERM 2026)",
            f"Generado: {datetime.now():%Y-%m-%d %H:%M:%S}",
            "",
            "## Cobertura",
            f"- Mesas esperadas (padrón oficial): **{total_esperadas}**",
            f"- Mesas con al menos un acta cargada: **{mesas_cargadas}** "
            f"({100 * mesas_cargadas / total_esperadas:.1f}%)",
            f"- Mesas con los {len(NIVELES)} niveles: **{con_4_niveles}**",
            f"- Actas cargadas por nivel: " +
            ", ".join(f"{n}={por_nivel[n]}" for n in NIVELES if por_nivel[n]),
            f"- Imágenes/PDF de actas descargadas: **{imagenes}**",
            f"- Mesas con error en el checkpoint: **{errores_checkpoint}**",
            "",
            "## Estado de actas",
        ]
        total_actas = len(actas) or 1
        for estado, n in por_estado.most_common():
            lineas.append(f"- {estado}: {n} ({100 * n / total_actas:.1f}%)")
        lineas += [
            "",
            "## Cuadre por acta (suma de votos vs. votantes)",
            f"- Actas que no cuadran: **{len(no_cuadran)}** "
            "(las OBSERVADAS/ANULADAS pueden no cuadrar por naturaleza)",
        ]
        for fila in no_cuadran[:25]:
            lineas.append(
                f"  - mesa {fila['mesa']} [{fila['nivel']}] estado={fila['estado']}: "
                f"votos={fila['suma_votos']} + pie={fila['pie']} ≠ votantes={fila['votantes']} "
                f"(dif {fila['diferencia']:+d})"
            )
        if len(no_cuadran) > 25:
            lineas.append(f"  - … y {len(no_cuadran) - 25} más")
        lineas += [
            "",
            "## Mesas faltantes por distrito",
        ]
        for ub, faltan in faltantes_por_ubigeo.items():
            lineas.append(f"- {ub}: {len(faltan)} faltantes "
                          f"(ej. {', '.join(faltan[:8])}{'…' if len(faltan) > 8 else ''})")
        if not faltantes_por_ubigeo:
            lineas.append("- (ninguna: cobertura completa)")
        lineas += [
            "",
            "## Organizaciones",
            f"- Votos sin cruzar contra candidatos JNE (candidato_id NULL): "
            f"**{orgs_sin_resolver}**",
            "",
            "## Errores de extracción (checkpoint)",
        ]
        for m in mesas_con_error[:40]:
            lineas.append(f"- {m}")
        if not mesas_con_error:
            lineas.append("- (sin errores registrados)")
        lineas += [
            "",
            "## Cómo re-ejecutar",
            "1. Descubrimiento (una vez, requiere resolver el CAPTCHA a mano):",
            "   `backend\\venv\\Scripts\\python.exe onpe_etl\\discover_endpoints.py`",
            "2. Extracción (reanuda donde quedó el checkpoint):",
            "   `backend\\venv\\Scripts\\python.exe onpe_etl\\extract_actas.py`",
            "3. Carga (idempotente por hash):",
            "   `backend\\venv\\Scripts\\python.exe onpe_etl\\load_database.py`",
            "4. Validación (este reporte):",
            "   `backend\\venv\\Scripts\\python.exe onpe_etl\\validate_results.py`",
        ]

        INFORME.write_text("\n".join(lineas), encoding="utf-8")
        log("=" * 62)
        for l in lineas[2:14]:
            log(l)
        log("=" * 62)
        log(f"Reporte completo en: {INFORME}")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
