"""Migraciones ligeras de columnas (sin Alembic).

`Base.metadata.create_all()` crea las tablas que faltan, pero **no** añade
columnas nuevas a tablas que ya existen. Como el prototipo vive en una base
SQLite ya poblada (`backend/votopaucarpata.db`) y el esquema PostgreSQL de
producción se mantiene a mano (ver PROYECTO.md §10), cada columna nueva
necesita un `ALTER TABLE` idempotente que corra al arrancar la app.

El helper es deliberadamente mínimo: sólo añade columnas que faltan, nunca
borra ni modifica datos, y funciona igual en SQLite y en PostgreSQL.
"""
from __future__ import annotations

import logging
import sqlite3
from datetime import datetime
from pathlib import Path

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)

# Columna -> DDL del tipo. El tipo es válido en SQLite y en PostgreSQL.
COLUMNAS_FOTO_DNI: dict[str, str] = {
    "foto_dni_url": "VARCHAR(300)",
    "foto_dni_reverso_url": "VARCHAR(300)",
    "dni_foto_registrada_at": "TIMESTAMP",
}


# Booleanos que el volcado restaurado dejó guardados como texto.
#
# SQLAlchemy lee una columna Boolean con `bool(valor)`: en SQLite cualquier
# texto no vacío es verdadero, así que 'f' se interpretaba como True y una
# cuenta desactivada podía iniciar sesión. La corrección es de datos, no de
# código: llevar cada valor a 1/0 para que el ORM lo lea como booleano.
COLUMNAS_BOOLEANAS: dict[str, tuple[str, ...]] = {
    "usuarios": ("activo", "debe_cambiar_clave"),
    "sesiones": ("revocada",),
    "accesos_log": ("exitoso",),
    "records": ("verified",),
    "tables": ("processed", "requires_review"),
    "checkins_personero": ("dentro_de_radio",),
    "onpe_resumen_mapa": ("ganador",),
    "sv_actas": ("confirmada_doble",),
}

VERDADERO = ("t", "true", "1", "sí", "si", "y", "yes")
FALSO = ("f", "false", "0", "n", "no")


def _lista_sql(valores: tuple[str, ...]) -> str:
    """Literales para un IN (son constantes del módulo, no datos de usuario)."""
    return ", ".join(f"'{v}'" for v in valores)


def _respaldar_sqlite(ruta: str) -> Path:
    """Copia consistente de la base antes de escribirla.

    Usa la API de respaldo de sqlite3 en vez de copiar el archivo: así la copia
    no sale a medias si otro proceso está escribiendo en ese momento.
    """
    origen_ruta = Path(ruta)
    destino = (origen_ruta.parent / "backups" /
               f"{origen_ruta.stem}_pre_booleanos_{datetime.now():%Y%m%d_%H%M%S}.db")
    destino.parent.mkdir(parents=True, exist_ok=True)
    origen = sqlite3.connect(str(origen_ruta))
    copia = sqlite3.connect(str(destino))
    try:
        origen.backup(copia)
    finally:
        copia.close()
        origen.close()
    return destino


def normalizar_booleanos_texto(engine: Engine) -> dict:
    """Convierte a 1/0 los booleanos guardados como texto ('t'/'f').

    Es idempotente y sólo actúa sobre SQLite: PostgreSQL ya guarda booleanos
    reales porque el esquema se creó con el tipo correcto. Cuando no hay nada
    que corregir no se toca el archivo ni se genera respaldo.

    Devuelve un resumen con la ruta del respaldo, las filas corregidas por
    columna y los valores de texto que no se reconocieron (se dejan intactos).
    """
    resumen: dict = {"respaldo": None, "columnas": {}, "desconocidos": {}}
    if engine.dialect.name != "sqlite" or not engine.url.database:
        return resumen

    inspector = inspect(engine)
    tablas = set(inspector.get_table_names())
    conocidos = _lista_sql(VERDADERO + FALSO)
    pendientes: list[tuple[str, str, int]] = []

    with engine.connect() as conexion:
        for tabla, columnas in COLUMNAS_BOOLEANAS.items():
            if tabla not in tablas:
                continue
            existentes = {c["name"] for c in inspector.get_columns(tabla)}
            for columna in columnas:
                if columna not in existentes:
                    continue
                n = conexion.execute(text(
                    f"SELECT COUNT(*) FROM {tabla} "
                    f"WHERE typeof({columna}) = 'text' "
                    f"  AND lower(trim(CAST({columna} AS TEXT))) IN ({conocidos})"
                )).scalar_one()
                if n:
                    pendientes.append((tabla, columna, n))

    if not pendientes:
        return resumen

    respaldo = _respaldar_sqlite(engine.url.database)
    resumen["respaldo"] = str(respaldo)
    logger.info("booleanos: respaldo previo en %s", respaldo)

    with engine.begin() as conexion:
        for tabla, columna, esperadas in pendientes:
            resultado = conexion.execute(text(
                f"UPDATE {tabla} SET {columna} = CASE "
                f"  WHEN lower(trim(CAST({columna} AS TEXT))) IN ({_lista_sql(VERDADERO)}) THEN 1 "
                f"  ELSE 0 END "
                f"WHERE typeof({columna}) = 'text' "
                f"  AND lower(trim(CAST({columna} AS TEXT))) IN ({conocidos})"
            ))
            corregidas = resultado.rowcount or 0
            resumen["columnas"][f"{tabla}.{columna}"] = corregidas
            if corregidas != esperadas:
                logger.warning(
                    "booleanos: %s.%s corregidas %s de %s esperadas",
                    tabla, columna, corregidas, esperadas)

        # Lo que quedó como texto no estaba en la lista: se deja igual y se
        # reporta, para que un valor corrupto no pase inadvertido.
        for tabla, columna, _ in pendientes:
            restos = [fila[0] for fila in conexion.execute(text(
                f"SELECT DISTINCT {columna} FROM {tabla} "
                f"WHERE typeof({columna}) = 'text' LIMIT 5"
            ))]
            if restos:
                resumen["desconocidos"][f"{tabla}.{columna}"] = restos
                logger.warning(
                    "booleanos: valores no reconocidos en %s.%s: %s",
                    tabla, columna, restos)

    logger.info("booleanos normalizados: %s", resumen["columnas"])
    return resumen


def _asegurar_columnas(engine: Engine, tabla: str,
                       columnas: dict[str, str]) -> list[str]:
    """Añade a `tabla` las columnas de `columnas` que todavía no existan."""
    inspector = inspect(engine)
    if tabla not in inspector.get_table_names():
        return []

    existentes = {c["name"] for c in inspector.get_columns(tabla)}
    faltantes = [c for c in columnas if c not in existentes]
    if not faltantes:
        return []

    with engine.begin() as conexion:
        for columna in faltantes:
            conexion.execute(
                text(f"ALTER TABLE {tabla} ADD COLUMN {columna} {columnas[columna]}")
            )

    logger.info("%s: columnas añadidas %s", tabla, ", ".join(faltantes))
    return faltantes


def asegurar_columnas_foto_dni(engine: Engine) -> list[str]:
    """Añade las columnas de la foto del DNI a `usuarios` si no existen.

    Devuelve la lista de columnas creadas (vacía si ya estaban todas), para
    poder dejarlo en el log del arranque.
    """
    return _asegurar_columnas(engine, "usuarios", COLUMNAS_FOTO_DNI)


# ---------------------------------------------------------------------------
# Coordinador del local de votación
# ---------------------------------------------------------------------------
# El colegio tiene un responsable propio —quien lo abre, recibe a los
# personeros y responde por ese local—, distinto del coordinador del distrito.
# Sin la columna, el ORM no puede leer `venues` en una base ya creada, así que
# el ALTER corre en el arranque. Sin FK: SQLite no permite añadir una
# restricción a una tabla existente y la integridad la cuida la aplicación
# (el id se valida al asignarlo). En el esquema PostgreSQL de producción la
# columna se crea con su REFERENCES.
COLUMNAS_COORDINADOR_LOCAL: dict[str, str] = {"coordinador_id": "INTEGER"}


def asegurar_coordinador_local(engine: Engine) -> list[str]:
    """Añade `venues.coordinador_id` si falta. Idempotente."""
    return _asegurar_columnas(engine, "venues", COLUMNAS_COORDINADOR_LOCAL)


# ---------------------------------------------------------------------------
# Nombre del local en el espejo ONPE
# ---------------------------------------------------------------------------
# La ONPE publica el nombre del local de votación en cada acta. Guardarlo
# permite reconocer colegios nuevos y desambiguar mesas dentro de un ubigeo
# con varios locales. Las bases ya migradas no tienen la columna.
COLUMNAS_ONPE_LOCAL: dict[str, str] = {"local_nombre": "VARCHAR(200)"}


def asegurar_onpe_local_nombre(engine: Engine) -> list[str]:
    """Añade `onpe_actas.local_nombre` si falta. Idempotente."""
    return _asegurar_columnas(engine, "onpe_actas", COLUMNAS_ONPE_LOCAL)


# ---------------------------------------------------------------------------
# Personeros sin cuenta de acceso
# ---------------------------------------------------------------------------
# Un personero es un registro del equipo —quién cubre qué mesa—, no un usuario
# que entra al sistema. Antes el alta le inventaba un correo
# (`personero.<dni>@…`) y una clave inicial, y eso obligaba a entregar unas
# credenciales que nadie usa. Ahora nace con `email` y `password_hash` en NULL.
#
# SQLite no sabe quitar un NOT NULL con ALTER, así que la tabla se reconstruye.
# Son decenas de filas y ocurre una sola vez: se comprueba la nulabilidad antes
# de tocar nada y se hace con las claves foráneas desactivadas para que las
# tablas hijas (alcance, sesiones, asignaciones) no se lleven nada por delante.

_COLUMNAS_USUARIOS = (
    "id, email, dni, nombres, apellidos, telefono, password_hash, rol, activo, "
    "intentos_fallidos, bloqueado_hasta, ultimo_acceso, debe_cambiar_clave, "
    "created_at, updated_at, foto_dni_url, foto_dni_reverso_url, "
    "dni_foto_registrada_at"
)

_DDL_USUARIOS_SIN_CLAVE = """
CREATE TABLE usuarios_nuevo (
    id INTEGER NOT NULL,
    email VARCHAR(160),
    dni VARCHAR(8) NOT NULL,
    nombres VARCHAR(80) NOT NULL,
    apellidos VARCHAR(80) NOT NULL,
    telefono VARCHAR(20),
    password_hash VARCHAR(100),
    rol VARCHAR(30) NOT NULL,
    activo BOOLEAN NOT NULL,
    intentos_fallidos INTEGER NOT NULL,
    bloqueado_hasta DATETIME,
    ultimo_acceso DATETIME,
    debe_cambiar_clave BOOLEAN NOT NULL,
    created_at DATETIME DEFAULT (CURRENT_TIMESTAMP),
    updated_at DATETIME DEFAULT (CURRENT_TIMESTAMP),
    foto_dni_url VARCHAR(300),
    foto_dni_reverso_url VARCHAR(300),
    dni_foto_registrada_at TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE (dni)
)
"""


def asegurar_personeros_sin_clave(engine: Engine) -> bool:
    """Deja `usuarios.email` y `usuarios.password_hash` sin NOT NULL.

    Devuelve True si hubo que reconstruir la tabla (para dejarlo en el log).
    Es idempotente: si las columnas ya admiten NULL, no hace nada.
    """
    inspector = inspect(engine)
    if "usuarios" not in inspector.get_table_names():
        return False

    columnas = {c["name"]: c for c in inspector.get_columns("usuarios")}
    pendientes = [c for c in ("email", "password_hash")
                  if not columnas.get(c, {}).get("nullable", True)]
    if not pendientes:
        return False

    if engine.dialect.name != "sqlite":
        with engine.begin() as conexion:
            for columna in pendientes:
                conexion.execute(text(
                    f"ALTER TABLE usuarios ALTER COLUMN {columna} DROP NOT NULL"))
        logger.info("usuarios: %s ahora admiten NULL", ", ".join(pendientes))
        return True

    # SQLite: reconstrucción de la tabla.
    conexion_cruda = engine.raw_connection()
    try:
        cursor = conexion_cruda.cursor()
        cursor.execute("PRAGMA foreign_keys=OFF")
        cursor.execute("DROP TABLE IF EXISTS usuarios_nuevo")
        cursor.execute(_DDL_USUARIOS_SIN_CLAVE)
        cursor.execute(
            f"INSERT INTO usuarios_nuevo ({_COLUMNAS_USUARIOS}) "
            f"SELECT {_COLUMNAS_USUARIOS} FROM usuarios")
        cursor.execute("DROP TABLE usuarios")
        cursor.execute("ALTER TABLE usuarios_nuevo RENAME TO usuarios")
        # Los índices se pierden con la tabla: se recrean como estaban.
        cursor.execute(
            "CREATE UNIQUE INDEX ix_usuarios_email ON usuarios (email)")
        cursor.execute("CREATE INDEX ix_usuarios_id ON usuarios (id)")
        conexion_cruda.commit()
        cursor.execute("PRAGMA foreign_keys=ON")
    finally:
        conexion_cruda.close()

    logger.info("usuarios: tabla reconstruida; email y password_hash admiten NULL")
    return True


def limpiar_credenciales_personeros(engine: Engine) -> int:
    """Borra el correo y la clave que el alta antigua inventó a los personeros.

    Que la columna admita NULL no alcanza: las fichas creadas antes de ese
    cambio siguen con `personero.<dni>@…` y una clave inicial que nadie usa,
    y el panel las muestra. Aquí se limpian una sola vez al arrancar.

    Devuelve cuántas fichas se limpiaron (0 en los arranques siguientes), para
    dejarlo en el log. No toca nombres, DNI, teléfono, mesas ni fotos.
    """
    with engine.begin() as conexion:
        resultado = conexion.execute(text(
            "UPDATE usuarios "
            "SET email = NULL, password_hash = NULL, debe_cambiar_clave = :no "
            "WHERE rol = 'PERSONERO' "
            "AND (email IS NOT NULL OR password_hash IS NOT NULL "
            "     OR debe_cambiar_clave = :si)"
        ), {"no": False, "si": True})
        limpiados = resultado.rowcount or 0

    if limpiados:
        logger.info("personeros: %s ficha(s) sin correo ni clave", limpiados)
    return limpiados
