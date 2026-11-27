"""Pruebas de la limpieza de credenciales de los personeros.

El alta antigua le inventaba a cada personero un correo `personero.<dni>@…` y
una clave inicial. Que la columna admita NULL no borra lo ya escrito, así que
al arrancar se limpian esas fichas. Un personero es un registro del equipo, no
una cuenta: no debe quedar ni correo ni clave.

    cd backend && venv/Scripts/python.exe -m unittest tests.test_migraciones_personeros -v
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import Engine  # noqa: E402

from app.core.migraciones import limpiar_credenciales_personeros  # noqa: E402


def _base(dir_tmp: str) -> Engine:
    """Personeros con credenciales heredadas y usuarios del sistema normales."""
    engine = create_engine(f"sqlite:///{dir_tmp}/prueba.db")
    with engine.begin() as conexion:
        conexion.execute(text(
            "CREATE TABLE usuarios ("
            "id INTEGER PRIMARY KEY, email VARCHAR(160), dni VARCHAR(8) NOT NULL, "
            "nombres VARCHAR(80) NOT NULL, apellidos VARCHAR(80) NOT NULL, "
            "telefono VARCHAR(20), password_hash VARCHAR(100), rol VARCHAR(30) NOT NULL, "
            "activo BOOLEAN NOT NULL, debe_cambiar_clave BOOLEAN NOT NULL)"
        ))
        conexion.execute(text(
            "INSERT INTO usuarios (id, email, dni, nombres, apellidos, telefono, "
            "password_hash, rol, activo, debe_cambiar_clave) VALUES "
            "(1, 'admin@computoarequipa.gob.pe', '40000001', 'Rosa', 'Delgado', "
            " '999111222', 'hash-admin', 'SUPER_ADMIN', 1, 0),"
            "(70, 'personero.30940458@computoarequipa.gob.pe', '30940458', "
            " 'RODOLFO', 'SANABRIA', '988777666', 'hash-personero', 'PERSONERO', 1, 1),"
            "(78, 'personero.30941091@computoarequipa.gob.pe', '30941091', "
            " 'FRAXIDES WILE', 'ESPINAL MONTES', NULL, 'hash-personero', "
            " 'PERSONERO', 1, 1),"
            "(79, NULL, '40000006', 'Abel', 'Cáceres Puma', NULL, NULL, "
            " 'PERSONERO', 1, 0),"
            "(80, 'delegado@computoarequipa.gob.pe', '40000007', 'Elena', 'Quispe', "
            " NULL, 'hash-delegado', 'DELEGADO_MESA', 1, 0)"
        ))
    return engine


class TestLimpiarCredencialesPersoneros(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="personeros_limpios_")
        self.engine = _base(self.dir)

    def _filas(self, sql: str) -> list[tuple]:
        with self.engine.connect() as conexion:
            return [tuple(fila) for fila in conexion.execute(text(sql))]

    def test_limpia_correo_y_clave_de_los_personeros(self):
        limpiados = limpiar_credenciales_personeros(self.engine)

        self.assertEqual(limpiados, 2)
        self.assertEqual(self._filas(
            "SELECT id, email, password_hash, debe_cambiar_clave FROM usuarios "
            "WHERE rol = 'PERSONERO' ORDER BY id"), [
            (70, None, None, 0),
            (78, None, None, 0),
            (79, None, None, 0),
        ])

    def test_no_toca_al_resto_de_usuarios(self):
        limpiar_credenciales_personeros(self.engine)

        self.assertEqual(self._filas(
            "SELECT id, email, password_hash FROM usuarios "
            "WHERE rol <> 'PERSONERO' ORDER BY id"), [
            (1, "admin@computoarequipa.gob.pe", "hash-admin"),
            (80, "delegado@computoarequipa.gob.pe", "hash-delegado"),
        ])

    def test_conserva_los_datos_de_la_ficha(self):
        limpiar_credenciales_personeros(self.engine)

        self.assertEqual(self._filas(
            "SELECT dni, nombres, apellidos, telefono, activo FROM usuarios "
            "WHERE id = 78"), [("30941091", "FRAXIDES WILE", "ESPINAL MONTES",
                                None, 1)])

    def test_es_idempotente(self):
        limpiar_credenciales_personeros(self.engine)

        self.assertEqual(limpiar_credenciales_personeros(self.engine), 0)

    def test_no_falla_si_no_hay_personeros(self):
        with self.engine.begin() as conexion:
            conexion.execute(text("DELETE FROM usuarios WHERE rol = 'PERSONERO'"))

        self.assertEqual(limpiar_credenciales_personeros(self.engine), 0)


if __name__ == "__main__":
    unittest.main()
