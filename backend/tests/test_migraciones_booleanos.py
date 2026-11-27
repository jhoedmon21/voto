"""Pruebas de la normalización de booleanos guardados como texto.

El volcado restaurado guardó los booleanos como `'t'`/`'f'`. SQLAlchemy lee una
columna Boolean con `bool(valor)`, y en SQLite cualquier texto no vacío es
verdadero: `'f'` se interpretaba como activo y una cuenta desactivada podía
iniciar sesión. Estas pruebas fijan la corrección:

    cd backend && venv/Scripts/python.exe -m unittest tests.test_migraciones_booleanos -v
"""
from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import Engine  # noqa: E402

from app.core.migraciones import normalizar_booleanos_texto  # noqa: E402


def _base(dir_tmp: str) -> Engine:
    """Dos tablas con las mezclas reales: texto, enteros y texto desconocido."""
    engine = create_engine(f"sqlite:///{dir_tmp}/prueba.db")
    with engine.begin() as conexion:
        conexion.execute(text(
            "CREATE TABLE usuarios (id INTEGER PRIMARY KEY, "
            "activo BOOLEAN NOT NULL, debe_cambiar_clave BOOLEAN NOT NULL)"
        ))
        conexion.execute(text(
            "INSERT INTO usuarios (id, activo, debe_cambiar_clave) VALUES "
            "(1, 't', 'f'), (2, 'f', 't'), (3, 1, 0)"
        ))
        conexion.execute(text(
            "CREATE TABLE accesos_log (id INTEGER PRIMARY KEY, exitoso BOOLEAN NOT NULL)"
        ))
        conexion.execute(text(
            "INSERT INTO accesos_log (id, exitoso) VALUES (1, 't'), (2, 'f'), (3, 1)"
        ))
    return engine


class TestBooleanosTexto(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="booleanos_test_")
        self.engine = _base(self.dir)

    def _filas(self, sql: str) -> list[tuple]:
        with self.engine.connect() as conexion:
            return [tuple(fila) for fila in conexion.execute(text(sql))]

    def test_convierte_texto_a_entero(self):
        resumen = normalizar_booleanos_texto(self.engine)

        self.assertEqual(resumen["columnas"], {
            "usuarios.activo": 2,
            "usuarios.debe_cambiar_clave": 2,
            "accesos_log.exitoso": 2,
        })
        self.assertEqual(resumen["desconocidos"], {})
        self.assertEqual(self._filas(
            "SELECT id, activo, typeof(activo), debe_cambiar_clave, "
            "typeof(debe_cambiar_clave) FROM usuarios ORDER BY id"), [
            (1, 1, "integer", 0, "integer"),
            (2, 0, "integer", 1, "integer"),
            (3, 1, "integer", 0, "integer"),
        ])
        self.assertEqual(self._filas(
            "SELECT id, exitoso FROM accesos_log ORDER BY id"),
            [(1, 1), (2, 0), (3, 1)])

    def test_respaldo_guarda_los_valores_anteriores(self):
        resumen = normalizar_booleanos_texto(self.engine)

        respaldo = Path(resumen["respaldo"])
        self.assertTrue(respaldo.is_file())
        self.assertIn("pre_booleanos", respaldo.name)
        copia = sqlite3.connect(str(respaldo))
        try:
            fila = copia.execute(
                "SELECT activo, typeof(activo) FROM usuarios WHERE id = 2").fetchone()
        finally:
            copia.close()
        self.assertEqual(fila, ("f", "text"))

    def test_es_idempotente_y_no_respalda_de_nuevo(self):
        normalizar_booleanos_texto(self.engine)
        respaldos = sorted((Path(self.dir) / "backups").glob("*.db"))

        segundo = normalizar_booleanos_texto(self.engine)

        self.assertEqual(segundo["columnas"], {})
        self.assertIsNone(segundo["respaldo"])
        self.assertEqual(sorted((Path(self.dir) / "backups").glob("*.db")), respaldos)

    def test_no_toca_valores_que_no_reconoce(self):
        with self.engine.begin() as conexion:
            conexion.execute(text(
                "INSERT INTO usuarios (id, activo, debe_cambiar_clave) "
                "VALUES (4, 'x', 'f')"))

        resumen = normalizar_booleanos_texto(self.engine)

        self.assertEqual(resumen["desconocidos"], {"usuarios.activo": ["x"]})
        self.assertEqual(self._filas(
            "SELECT activo, typeof(activo) FROM usuarios WHERE id = 4"), [("x", "text")])
        # La fila desconocida no se cuenta como corregida.
        self.assertEqual(resumen["columnas"]["usuarios.activo"], 2)


if __name__ == "__main__":
    unittest.main()
