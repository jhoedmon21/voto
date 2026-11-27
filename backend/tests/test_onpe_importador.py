"""Pruebas del importador de resultados ONPE (app.importar_onpe_actas).

Se ejecutan sin pytest:

    cd backend && python tests/test_onpe_importador.py

Base SQLite temporal. Las mesas de prueba usan el rango 97xxxx EXCLUSIVO de
este archivo para evitar la colisión de numero_mesa entre archivos cuando la
suite corre con `unittest discover` (riesgo conocido, ver PROYECTO.md §10).
Cubre: onpe_keys, importación ancho/largo, idempotencia, cruce de mesas (sin
inventar), cruce de organizaciones (ubigeo de ámbito + party normalizado +
sort_order) y reporte de no resueltos.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Base temporal ANTES de importar app (el engine se crea al importar)
_DIR_TMP = tempfile.mkdtemp(prefix="onpe_imp_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{_DIR_TMP}/test_importador.db"

from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.core.models import (DistrictCandidate, OnpeActa, OnpeVoto,  # noqa: E402
                             ProvincialCandidate, Record, RegionalCandidate,
                             Table, Venue)
from app.importar_onpe_actas import (importar, mesas_locales_sin_onpe,  # noqa: E402
                                     resolver_candidato, ubigeo_de_match)
Base.metadata.create_all(bind=engine)  # este test no pasa por app.main (después de models)
from app.onpe_keys import (hash_origen, normalizar_estado_onpe,  # noqa: E402
                           normalizar_nivel, normalizar_organizacion,
                           normalizar_numero_mesa)

FA = "FUERZA AREQUIPEÑA - FARENA"
AT = "AREQUIPA, TODOS POR TI"

CSV_ANCHO = (
    "mesa,ubigeo,nivel,estado,electores,total votantes,blancos,nulos,impugnados,"
    "FUERZA AREQUIPEÑA - FARENA,AREQUIPA TODOS POR TI\n"
    "971001,040112,regional,CONTABILIZADA,300,280,4,6,2,150,120\n"
    "971002,040112,regional,OBSERVADA,300,285,3,4,2,140,131\n"
    "971003,040112,distrital,CONTABILIZADA,300,270,5,5,0,120,95\n"
)

CSV_LARGO = (
    "mesa,ubigeo,nivel,organizacion,votos,columna\n"
    f"971001,040112,provincial,{FA},160,1\n"
    "971001,040112,provincial,AREQUIPA TODOS POR TI,110,2\n"
    f"971005,040113,regional,{FA},180,1\n"
)


class TestOnpeKeys(unittest.TestCase):
    def test_mapeo_y_normalizacion(self):
        self.assertEqual(normalizar_nivel("Gobernador"), "regional")
        self.assertEqual(normalizar_nivel("ALCALDE PROVINCIAL"), "provincial")
        self.assertEqual(normalizar_nivel("Distrital"), "distrital")
        self.assertEqual(normalizar_nivel("Consejero Regional"), "consejero")
        self.assertEqual(normalizar_nivel("presidencial"), "")
        self.assertEqual(normalizar_numero_mesa("023001"), "023001")
        self.assertEqual(normalizar_numero_mesa("A-023001"), "A023001")
        self.assertEqual(normalizar_estado_onpe("Observada"), "OBSERVADA")
        self.assertEqual(normalizar_estado_onpe("contabilizada"), "CONTABILIZADA")
        self.assertEqual(normalizar_estado_onpe("raro"), "")
        self.assertEqual(normalizar_organizacion(FA), "FUERZA AREQUIPENA FARENA")
        self.assertEqual(normalizar_organizacion("Arequipa, Todos    por Ti"),
                         "AREQUIPA TODOS POR TI")
        self.assertEqual(hash_origen("a", "b"), hash_origen("a", "b"))
        self.assertNotEqual(hash_origen("a", "b"), hash_origen("a", "c"))

    def test_ubigeo_de_match_por_nivel(self):
        self.assertEqual(ubigeo_de_match("distrital", "040112"), "040112")
        self.assertEqual(ubigeo_de_match("provincial", "040112"), "040100")
        self.assertEqual(ubigeo_de_match("consejero", "040112"), "040100")
        self.assertEqual(ubigeo_de_match("regional", "040112"), "040000")
        self.assertEqual(ubigeo_de_match("regional", ""), "")


class TestOnpeImportador(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = SessionLocal()
        v1 = Venue(name="IE ONPE A", sector="S", address="Av", latitude=-16.4,
                   longitude=-71.5, ubigeo="040112")
        v2 = Venue(name="IE ONPE B", sector="S", address="Av", latitude=-16.45,
                   longitude=-71.55, ubigeo="040113")
        db.add_all([v1, v2])
        db.commit()
        # 971001/971002/971003 existen localmente; 971005 solo está en ONPE;
        # 971105 es mesa local sin datos ONPE (reporte de cobertura).
        db.add_all([
            Table(venue_id=v1.id, numero_mesa="971001"),
            Table(venue_id=v1.id, numero_mesa="971002"),
            Table(venue_id=v1.id, numero_mesa="971003"),
            Table(venue_id=v2.id, numero_mesa="971105"),
        ])
        db.commit()
        db.add_all([
            RegionalCandidate(name="G1", party=FA, ubigeo="040000", sort_order=1),
            RegionalCandidate(name="G2", party=AT.replace(",", ""), ubigeo="040000", sort_order=2),
            ProvincialCandidate(name="P1", party=FA, ubigeo="040100", sort_order=1),
            ProvincialCandidate(name="P2", party=AT.replace(",", ""), ubigeo="040100", sort_order=2),
            # Distrital en 040112: FA único (resuelve), AT repetido (ambiguo).
            DistrictCandidate(name="D1", party=FA, ubigeo="040112", sort_order=1),
            DistrictCandidate(name="D2a", party=AT.replace(",", ""), ubigeo="040112", sort_order=2),
            DistrictCandidate(name="D2b", party=AT.replace(",", ""), ubigeo="040112", sort_order=5),
        ])
        db.commit()
        # 971105 tiene acta LOCAL digitada (sin dato ONPE aún): entra en el
        # reporte de cobertura "mesas locales sin ONPE".
        mesa105 = db.query(Table).filter(Table.numero_mesa == "971105").first()
        d1 = db.query(DistrictCandidate).filter(DistrictCandidate.name == "D1").first()
        db.add(Record(table_id=mesa105.id, candidate_type="district",
                      candidate_id=d1.id, votes=42))
        db.commit()
        cls.destino = Path(_DIR_TMP)
        (cls.destino / "onpe_resultados_regional_2026.csv").write_text(CSV_ANCHO, encoding="utf-8")
        (cls.destino / "onpe_resultados_provincial_largo.csv").write_text(CSV_LARGO, encoding="utf-8")
        db.close()

    def _importar(self, ruta: str, dry_run: bool = False) -> dict:
        db = SessionLocal()
        try:
            return importar(self.destino / ruta, db, niveles=set(), ubigeo=None,
                            dry_run=dry_run, actualizar_electores=False,
                            descargar_imagenes=False)
        finally:
            db.close()

    def _onpe(self, mesa: str, nivel: str) -> OnpeActa | None:
        db = SessionLocal()
        try:
            return db.query(OnpeActa).filter_by(numero_mesa=mesa, nivel=nivel).first()
        finally:
            db.close()

    def test_01_dry_run_no_escribe(self):
        rep = self._importar("onpe_resultados_regional_2026.csv", dry_run=True)
        self.assertEqual(rep["actas_upsert"], 0)
        db = SessionLocal()
        try:
            self.assertEqual(db.query(OnpeActa).count(), 0)
        finally:
            db.close()

    def test_02_importa_ancho_largo_y_cruza(self):
        rep = self._importar("onpe_resultados_regional_2026.csv")
        self.assertEqual(rep["actas_upsert"], 3)
        acta = self._onpe("971001", "regional")
        self.assertIsNotNone(acta)
        self.assertEqual(acta.estado_onpe, "CONTABILIZADA")
        self.assertEqual(acta.electores_habiles, 300)
        self.assertEqual(acta.total_votantes, 280)
        # Todo en una sesión: los lazy loads requieren un Session activo.
        db = SessionLocal()
        try:
            acta = db.get(OnpeActa, acta.id)
            self.assertEqual(len(acta.votos), 2)
            obs = db.query(OnpeActa).filter_by(numero_mesa="971002", nivel="regional").first()
            self.assertEqual(obs.estado_onpe, "OBSERVADA")
            # Cruce regional: ambos partidos resuelven contra el ámbito 040000
            self.assertTrue(all(v.candidato_id is not None for v in acta.votos))
        finally:
            db.close()
        rep2 = self._importar("onpe_resultados_provincial_largo.csv")
        self.assertIn("971005", rep2["mesas_onpe_sin_local"])  # no se inventan mesas
        db = SessionLocal()
        try:
            acta_p = db.query(OnpeActa).filter_by(numero_mesa="971001", nivel="provincial").first()
            self.assertIsNotNone(acta_p)
            # Cruce provincial: FA es único en 040100 → resuelve
            fa = next(v for v in acta_p.votos if "FUERZA" in v.organizacion)
            self.assertIsNotNone(fa.candidato_id, fa.organizacion)
        finally:
            db.close()

    def test_03_idempotencia_no_duplica(self):
        rep = self._importar("onpe_resultados_regional_2026.csv")
        self.assertGreater(rep["actas_upsert"], 0)
        db = SessionLocal()
        try:
            n_actas = db.query(OnpeActa).count()
            n_votos = db.query(OnpeVoto).count()
        finally:
            db.close()
        self._importar("onpe_resultados_regional_2026.csv")
        db = SessionLocal()
        try:
            self.assertEqual(db.query(OnpeActa).count(), n_actas)
            self.assertEqual(db.query(OnpeVoto).count(), n_votos)
        finally:
            db.close()

    def test_04_ambiguo_sin_columna_no_se_adivina(self):
        self._importar("onpe_resultados_regional_2026.csv")  # trae el distrital ANCHO
        db = SessionLocal()
        try:
            acta = db.query(OnpeActa).filter_by(numero_mesa="971003", nivel="distrital").first()
            self.assertIsNotNone(acta)
            por_org = {normalizar_organizacion(v.organizacion): v.candidato_id
                       for v in acta.votos}
            self.assertIsNotNone(por_org.get(normalizar_organizacion(FA)))  # único → resuelve
            self.assertIsNone(por_org.get(normalizar_organizacion(AT)))     # ambiguo → NULL
        finally:
            db.close()

    def test_05_mesas_locales_sin_onpe(self):
        db = SessionLocal()
        try:
            faltantes = mesas_locales_sin_onpe(db, set(), None)
            self.assertIn("971105", faltantes)
            self.assertNotIn("971001", faltantes)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
