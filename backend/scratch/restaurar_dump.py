#!/usr/bin/env python
"""Restaura un dump PostgreSQL (Adminer) del sistema sobre la BD activa.

Uso:  venv\\Scripts\\python.exe restaurar_dump.py <ruta\\computo_arequipa.sql>

Qué hace:
  1. Respalda la BD activa (DATABASE_URL) a backend/backups/ con timestamp.
  2. Parsea los INSERT del dump (formato Adminer: strings con '' , booleanos
     como 't'/'f', NULL literal) y la lista de columnas de cada INSERT.
  3. Por cada tabla del dump que EXISTA en la BD activa: DELETE de todo y
     carga las filas del dump (ids explícitos). Las tablas que solo existen
     en el esquema PG productivo (locales_votacion, mesas, actas, ...) se
     ignoran — el backend ORM no las usa.
  4. Las tablas no tocadas por el dump (p. ej. la zona onpe_*) quedan intactas.

Idempotente: re-ejecutar vuelve a dejar los datos del dump (mismo resultado).
"""
from __future__ import annotations

import re
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND))
from app.core.config import settings  # noqa: E402  (ruta de la BD activa)


def ruta_sqlite() -> Path:
    url = settings.database_url
    if not url.startswith("sqlite"):
        raise SystemExit(f"[error] DATABASE_URL no es SQLite: {url}")
    return Path(url.split("///")[-1]).resolve()


# ---------------------------------------------------------------------------
# Parser del dump
# ---------------------------------------------------------------------------
def parsear_dump(texto: str) -> dict[str, tuple[list[str], list[tuple]]]:
    """{tabla: ([columnas], [filas])} — filas como tuplas de valores Python."""
    salida: dict[str, tuple[list[str], list[tuple]]] = {}
    for m in re.finditer(r'INSERT INTO "([^"]+)" \(([^)]*)\) VALUES\n?', texto):
        tabla = m.group(1)
        columnas = [c.strip().strip('"') for c in m.group(2).split(",")]
        ini = m.end()
        fin = texto.find(";\n", ini)
        if fin < 0:
            fin = texto.find(";", ini)
        bloque = texto[ini:fin]
        filas = []
        fila, campo, prof, comilla, en_campo = [], [], 0, False, False
        i, n = 0, len(bloque)
        while i < n:
            ch = bloque[i]
            if comilla:
                if ch == "'":
                    if i + 1 < n and bloque[i + 1] == "'":  # escape ''
                        campo.append("'")
                        i += 1
                    else:
                        comilla = False
                else:
                    campo.append(ch)
            elif ch == "'" and en_campo:
                comilla = True
            elif ch == "(" and prof == 0:
                fila, campo, en_campo = [], [], True
                prof = 1
            elif en_campo:
                if ch == "," and prof == 1:
                    fila.append(valor("".join(campo)))
                    campo = []
                elif ch == "(":
                    prof += 1
                    campo.append(ch)
                elif ch == ")":
                    prof -= 1
                    if prof == 0:
                        fila.append(valor("".join(campo)))
                        if len(fila) != len(columnas):
                            raise ValueError(f"{tabla}: fila con {len(fila)} campos, "
                                             f"se esperaban {len(columnas)}")
                        filas.append(tuple(fila))
                        en_campo = False
                    else:
                        campo.append(ch)
                else:
                    campo.append(ch)
            i += 1
        salida[tabla] = (columnas, filas)
    return salida


def valor(crudo: str):
    s = crudo.strip()
    if s.upper() == "NULL":
        return None
    if len(s) >= 2 and s[0] == "'" and s[-1] == "'":
        interno = s[1:-1]
        return interno.replace("''", "'")
    if s in ("'t'", "'true'"):
        return 1
    if s in ("'f'", "'false'"):
        return 0
    try:
        return int(s)
    except ValueError:
        return s


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    dump = Path(sys.argv[1])
    if not dump.exists():
        raise SystemExit(f"[error] no existe {dump}")

    db_path = ruta_sqlite()
    destino = BACKEND / "backups"
    destino.mkdir(exist_ok=True)
    respaldo = destino / f"{db_path.stem}_{datetime.now():%Y%m%d_%H%M%S}.db"
    shutil.copy2(db_path, respaldo)
    print(f"[respaldo] {respaldo}")

    datos = parsear_dump(dump.read_text(encoding="utf-8", errors="replace"))
    print(f"[dump] {sum(len(v) for v in datos.values())} filas en {len(datos)} tablas")

    con = sqlite3.connect(db_path)
    con.execute("PRAGMA foreign_keys = OFF")
    try:
        existentes = {r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        for tabla, (columnas, filas) in datos.items():
            if tabla not in existentes:
                print(f"  [skip] {tabla}: no existe en la BD activa (esquema PG productivo)")
                continue
            locales = [c[1] for c in con.execute(f'PRAGMA table_info("{tabla}")')]
            con.execute(f'DELETE FROM "{tabla}"')
            if not filas:
                print(f"  [ok] {tabla}: vaciada (0 filas en dump)")
                continue
            comunes = [c for c in columnas if c in locales]
            omitidas = [c for c in columnas if c not in locales]
            if omitidas:
                print(f"  [i] {tabla}: columnas del dump sin equivalente local: {omitidas}")
            idx = [columnas.index(c) for c in comunes]
            filas_rec = [tuple(fila[i] for i in idx) for fila in filas]
            lista_cols = ",".join(f'"{c}"' for c in comunes)
            marca = ",".join("?" * len(comunes))
            con.executemany(f'INSERT INTO "{tabla}" ({lista_cols}) VALUES ({marca})',
                            filas_rec)
            print(f"  [ok] {tabla}: {len(filas_rec)} filas")
        con.commit()
    finally:
        con.close()
    print("[listo] BD restaurada desde el dump")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
