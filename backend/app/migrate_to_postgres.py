"""Migración SQLite -> PostgreSQL del sistema de cómputo electoral.

Copia **todas** las tablas del ORM (27: núcleo, ONPE y segunda vuelta)
preservando los IDs. El orden lo da ``Base.metadata.sorted_tables``, que
respeta las FKs (``venues <- tables <- records``, ``usuarios <-
asignacion_personeros``, etc.), de modo que no hay que mantener una lista a
mano: una tabla nueva entra sola.

Detalles que importan:

* **Streaming**: ``onpe_votos`` tiene ~81k filas. Se lee con cursor de servidor
  y se inserta en lotes de 500 para no agotar memoria ni el límite de
  parámetros por sentencia de PostgreSQL.
* **Zona horaria**: SQLite guarda los ``DateTime`` sin offset (hora UTC de
  pared). La sesión de destino se fija en ``UTC`` para que PostgreSQL
  interprete esos valores como UTC y no como hora de Lima (UTC-5), que
  alargaría las sesiones y desplazaría las fechas.
* **Secuencias**: tras copiar, cada secuencia se reposiciona al máximo id + 1
  (``setval``); sin eso el primer INSERT posterior chocaría con la PK copiada.
* **Integridad**: SQLite no aplica FKs por defecto y el prototipo acumuló
  alguna fila huérfana. Antes de insertar se validan contra los ids del origen:
  la columna se anula si admite NULL, o la fila se descarta si es obligatoria
  (siempre contado y registrado en el log). Así PostgreSQL acepta la carga sin
  perder registros en silencio.
* **Atómico**: todo ocurre en una transacción; si algo falla no queda una
  migración a medias.

Uso:
    python -m app.migrate_to_postgres             # migra con defaults
    python -m app.migrate_to_postgres --dry-run   # cuenta filas sin copiar
    python -m app.migrate_to_postgres --truncate  # vacía el destino primero
    python -m app.migrate_to_postgres --destino postgresql+psycopg2://...

El origen es la URL SQLite vieja (o --origen) y el destino la DATABASE_URL
actual del .env (PostgreSQL). El script no toca SQLite: sólo lee.
"""
from __future__ import annotations

import argparse
import logging
from typing import Iterator

from sqlalchemy import MetaData, Table, create_engine, text
from sqlalchemy.engine import Engine

from app.core.config import settings

logger = logging.getLogger(__name__)

# Origen por defecto: la SQLite del prototipo (archivo junto a main.py).
SQLITE_URL_DEFECTO = "sqlite:///./votopaucarpata.db"

# Filas por INSERT. 500 x ~20 columnas queda muy por debajo del límite de
# 65535 parámetros por sentencia de PostgreSQL.
TAMANO_LOTE = 500


def tablas_orm(engine_destino: Engine) -> list[Table]:
    """Metadata completa del ORM, ordenada por dependencias de FK.

    Importa también ``models_sv``: sus tablas (``sv_*``) no están en
    ``app.core.models`` y sin este import ``create_all`` no las crearía ni la
    migración las vería.
    """
    import app.core.models  # noqa: F401  registra las tablas en Base.metadata
    import app.core.models_sv  # noqa: F401  tablas de la segunda vuelta
    from app.core.database import Base

    Base.metadata.create_all(bind=engine_destino)
    return list(Base.metadata.sorted_tables)


def contar(origen: Engine, tablas: list[Table]) -> dict[str, int]:
    """Filas por tabla en el origen (sólo las que existen allí)."""
    meta = MetaData()
    meta.reflect(bind=origen)
    with origen.connect() as con:
        return {
            t.name: con.execute(
                text(f'SELECT COUNT(*) FROM "{t.name}"')).scalar() or 0
            for t in tablas if t.name in meta.tables
        }


def _leer_lotes(con, tabla: Table, columnas: set[str]) -> Iterator[list[dict]]:
    """Lee la tabla origen en lotes, quedándose sólo con columnas del ORM.

    Si la SQLite tiene columnas viejas que el modelo ya no declara, se ignoran;
    si al modelo le falta una columna en el origen, se omite y PostgreSQL
    aplica su default.
    """
    resultado = con.execution_options(stream_results=True).execute(
        text(f'SELECT * FROM "{tabla.name}"'))
    while True:
        lote = resultado.fetchmany(TAMANO_LOTE)
        if not lote:
            return
        yield [
            {k: v for k, v in fila._mapping.items() if k in columnas}
            for fila in lote
        ]


def _integridad_fk(con, tablas: list[Table]) -> dict[tuple[str, str], set]:
    """Ids válidos de cada padre, leídos del origen.

    SQLite no aplica las FKs por defecto, así que el prototipo acumuló filas
    huérfanas (p. ej. ``onpe_validaciones.acta_id`` apuntando a un acta que ya
    no existe). PostgreSQL sí las exige: sin este mapa la migración abortaría.
    Los conjuntos son pequeños (máximo ~10k ids), caben en memoria.
    """
    validos: dict[tuple[str, str], set] = {}
    for tabla in tablas:
        for fk in tabla.foreign_keys:
            columnas = list(fk.constraint.columns)
            if len(columnas) != 1:
                continue                      # PKs compuestas: no aplica
            padre = fk.column.table
            clave = (tabla.name, columnas[0].name)
            if clave in validos:
                continue
            validos[clave] = {
                fila[0] for fila in con.execute(text(
                    f'SELECT "{fk.column.name}" FROM "{padre.name}" '
                    f'WHERE "{fk.column.name}" IS NOT NULL'))
            }
    return validos


def _saneear(lote: list[dict], tabla: Table, validos: dict[tuple[str, str], set],
             stats: dict[str, int]) -> list[dict]:
    """Corrige FKs huérfanas antes de insertar en PostgreSQL.

    Si la columna admite NULL se anula (se conserva el resto de la fila); si es
    obligatoria se descarta la fila. Ambos casos se cuentan y se registran.
    """
    limpias: list[dict] = []
    for fila in lote:
        descartar = False
        for columna in tabla.columns:
            clave = (tabla.name, columna.name)
            if clave not in validos:
                continue
            valor = fila.get(columna.name)
            if valor is None or valor in validos[clave]:
                continue
            if columna.nullable:
                fila[columna.name] = None
                stats[f"{tabla.name}.{columna.name}: anuladas"] = (
                    stats.get(f"{tabla.name}.{columna.name}: anuladas", 0) + 1)
            else:
                stats[f"{tabla.name}.{columna.name}: descartadas"] = (
                    stats.get(f"{tabla.name}.{columna.name}: descartadas", 0) + 1)
                descartar = True
                break
        if not descartar:
            limpias.append(fila)
    return limpias


def migrar(origen_url: str, destino: Engine,
           truncate: bool) -> tuple[dict[str, int], dict[str, int]]:
    """Copia todas las tablas del ORM.

    Devuelve (filas copiadas por tabla, ajustes de integridad aplicados).
    """
    origen = create_engine(origen_url)
    tablas = tablas_orm(destino)
    meta_origen = MetaData()
    meta_origen.reflect(bind=origen)

    resumen: dict[str, int] = {}
    stats: dict[str, int] = {}
    with origen.connect() as con_o, destino.begin() as tx:
        # Los DateTime de SQLite son UTC sin offset: fijar la sesión en UTC
        # evita que PostgreSQL los reinterprete en la zona del servidor.
        tx.execute(text("SET TIME ZONE 'UTC'"))

        if truncate:
            nombres = ", ".join(f'"{t.name}"' for t in tablas
                                if t.name in meta_origen.tables)
            if nombres:
                tx.execute(text(f"TRUNCATE TABLE {nombres} CASCADE"))
                logger.info("destino vaciado (TRUNCATE ... CASCADE)")

        validos = _integridad_fk(con_o, [t for t in tablas
                                         if t.name in meta_origen.tables])

        for tabla in tablas:
            if tabla.name not in meta_origen.tables:
                logger.warning("tabla %s no está en el origen; se omite",
                               tabla.name)
                continue

            columnas = {c.name for c in tabla.columns}
            copiadas = 0
            for lote in _leer_lotes(con_o, tabla, columnas):
                lote = _saneear(lote, tabla, validos, stats)
                if not lote:
                    continue
                tx.execute(tabla.insert(), lote)
                copiadas += len(lote)

            # Reposicionar la secuencia de la PK simple (las PKs compuestas,
            # como usuario_alcance, no tienen secuencia).
            if copiadas:
                pk = list(tabla.primary_key.columns)
                if len(pk) == 1:
                    seq = tx.execute(
                        text("SELECT pg_get_serial_sequence(:tabla, :col)"),
                        {"tabla": tabla.name, "col": pk[0].name},
                    ).scalar()
                    if seq:
                        maximo = tx.execute(text(
                            f'SELECT COALESCE(MAX("{pk[0].name}"), 0) '
                            f'FROM "{tabla.name}"')).scalar() or 0
                        if maximo:
                            tx.execute(text(
                                f"SELECT setval('{seq}', {maximo}, true)"))

            resumen[tabla.name] = copiadas
            logger.info("%-30s %8s filas", tabla.name, copiadas)

    return resumen, stats


def verificar(destino: Engine, resumen: dict[str, int]) -> list[str]:
    """Compara lo copiado con lo que hay realmente en el destino."""
    problemas: list[str] = []
    with destino.connect() as con:
        for tabla, esperadas in resumen.items():
            reales = con.execute(
                text(f'SELECT COUNT(*) FROM "{tabla}"')).scalar() or 0
            if reales != esperadas:
                problemas.append(f"{tabla}: copiadas {esperadas}, en destino {reales}")
    return problemas


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origen", default=SQLITE_URL_DEFECTO,
                        help="URL SQLAlchemy de la SQLite fuente")
    parser.add_argument("--destino", default=None,
                        help="URL SQLAlchemy del PostgreSQL destino "
                             "(por defecto, DATABASE_URL del .env)")
    parser.add_argument("--truncate", action="store_true",
                        help="vacía las tablas del destino antes de copiar")
    parser.add_argument("--dry-run", action="store_true",
                        help="sólo informa cuántas filas copiaría")
    args = parser.parse_args()

    destino = create_engine(args.destino or settings.database_url)
    if destino.dialect.name != "postgresql":
        parser.error(f"el destino debe ser PostgreSQL, no {destino.dialect.name}")

    if args.dry_run:
        tablas = tablas_orm(destino)
        conteos = contar(create_engine(args.origen), tablas)
        for nombre, n in conteos.items():
            logger.info("%-30s %8s", nombre, n)
        logger.info("total a migrar: %s filas en %s tablas",
                    sum(conteos.values()), len(conteos))
        return

    resumen, stats = migrar(args.origen, destino, args.truncate)
    if stats:
        logger.warning("integridad: %s ajuste(s) por FKs huérfanas", len(stats))
        for detalle, n in stats.items():
            logger.warning("  %s: %s", detalle, n)

    problemas = verificar(destino, resumen)
    if problemas:
        for p in problemas:
            logger.error("discrepancia: %s", p)
        raise SystemExit(1)

    logger.info("[OK] %s filas copiadas a %s", sum(resumen.values()),
                destino.url.render_as_string(hide_password=True))


if __name__ == "__main__":
    main()
