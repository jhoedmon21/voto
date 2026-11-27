"""Pruebas del padrón tolerante a mesas y colegios nuevos de la ONPE.

Se ejecutan sin pytest:

    cd backend && python tests/test_padron_onpe.py

Base SQLite temporal + TestClient, sin red. Cubre la resolución de una mesa que
la ONPE publica y el padrón no tiene, la negativa a inventar mesas, la
desambiguación por nombre de local y el alta de un colegio nuevo.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Base temporal ANTES de importar app (el engine se crea al importar).
_DIR_TMP = tempfile.mkdtemp(prefix="padron_onpe_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{_DIR_TMP}/test_padron_onpe.db"

from app.core.database import SessionLocal  # noqa: E402
from app.core.models import OnpeActa, Table, Venue  # noqa: E402
from app.main import app  # noqa: E402,F401  (crea tablas y corre migraciones)
from app.services.padron_onpe import (crear_colegio_desde_onpe,  # noqa: E402
                                      detectar_nuevos, obtener_o_crear_mesa)


def _venue(nombre: str, ubigeo: str) -> Venue:
    return Venue(name=nombre, sector="S", address="A", latitude=-16.4,
                 longitude=-71.5, ubigeo=ubigeo, total_tables=1)


def _acta(mesa: str, ubigeo: str, habiles: int = 300,
          local: str | None = None) -> OnpeActa:
    return OnpeActa(numero_mesa=mesa, ubigeo=ubigeo, nivel="regional",
                    estado_onpe="CONTABILIZADA", electores_habiles=habiles,
                    local_nombre=local)


class TestPadronOnpe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = SessionLocal()
        # 040999: un solo colegio -> la mesa no puede ser ambigua.
        cls.unico = _venue("IE Único", "040999")
        # 040998: dos colegios y sin nombre de local -> ambiguo.
        cls.norte = _venue("IE Norte", "040998")
        cls.sur = _venue("IE Sur", "040998")
        # 040997: dos colegios, el acta trae el nombre -> se desambigua.
        cls.este = _venue("IE Este", "040997")
        cls.oeste = _venue("IE Oeste", "040997")
        db.add_all([cls.unico, cls.norte, cls.sur, cls.este, cls.oeste])
        db.commit()
        for v in (cls.unico, cls.norte, cls.sur, cls.este, cls.oeste):
            db.refresh(v)
        cls.ids = {v.name: v.id for v in (cls.unico, cls.norte, cls.sur,
                                          cls.este, cls.oeste)}

        db.add_all([
            _acta("900001", "040999", 300),
            _acta("900002", "040998", 250),
            _acta("900003", "040997", 275, local="IE Oeste"),
            _acta("900004", "040996", 210, local="IE Nueva"),
        ])
        db.commit()
        db.close()

    def setUp(self):
        self.db = SessionLocal()

    def tearDown(self):
        self.db.close()

    def test_mesa_nueva_en_colegio_unico(self):
        table, estado = obtener_o_crear_mesa(self.db, "900001")
        self.assertEqual(estado, "creada")
        self.assertEqual(table.venue_id, self.ids["IE Único"])
        # El tope R2 viene del padrón de la ONPE, no del formulario.
        self.assertEqual(table.electores_habiles, 300)
        self.assertFalse(table.processed)

    def test_no_inventa_mesa_que_la_onpe_no_publica(self):
        antes = self.db.query(Table).count()
        table, estado = obtener_o_crear_mesa(self.db, "999999")
        self.assertIsNone(table)
        self.assertEqual(estado, "sin_onpe")
        self.assertEqual(self.db.query(Table).count(), antes)

    def test_ambiguo_sin_nombre_de_local(self):
        table, estado = obtener_o_crear_mesa(self.db, "900002")
        self.assertIsNone(table)
        self.assertEqual(estado, "ambiguo")

    def test_desambigua_por_nombre_de_local(self):
        table, estado = obtener_o_crear_mesa(self.db, "900003")
        self.assertEqual(estado, "creada")
        self.assertEqual(table.venue_id, self.ids["IE Oeste"])

    def test_crea_colegio_nuevo_desde_onpe(self):
        acta = (self.db.query(OnpeActa)
                .filter(OnpeActa.numero_mesa == "900004").one())
        venue = crear_colegio_desde_onpe(self.db, acta)
        self.assertIsNotNone(venue)
        self.assertEqual(venue.name, "IE Nueva")
        self.assertEqual(venue.ubigeo, "040996")
        self.assertEqual(venue.sector, "ONPE")
        # Idempotente: la segunda vez devuelve el mismo colegio.
        self.assertEqual(crear_colegio_desde_onpe(self.db, acta).id, venue.id)

    def test_detectar_nuevos_reporta_sin_escribir(self):
        rep = detectar_nuevos(self.db)
        mesas = {m["numero_mesa"] for m in rep["mesas_nuevas"]}
        self.assertTrue({"900001", "900002", "900003", "900004"} <= mesas)
        self.assertTrue(any(c["nombre"] == "IE Nueva"
                            for c in rep["colegios_nuevos"]))
        # No debe haber creado nada.
        self.assertIsNone(self.db.query(Table)
                          .filter(Table.numero_mesa == "900001").first())


if __name__ == "__main__":
    unittest.main(verbosity=2)
