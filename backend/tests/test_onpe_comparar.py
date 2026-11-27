"""Pruebas de la comparación contra la ONPE: /api/onpe/actas/{mesa}/comparar,
/api/onpe/actas/{mesa}/validar y /api/onpe/estado.

Se ejecutan sin pytest:

    cd backend && python tests/test_onpe_comparar.py

Base SQLite temporal + TestClient. Despeja: los 5 resultados (COINCIDE,
DIFIERE, ONPE_NO_DISPONIBLE, ONPE_OBSERVADA, LOCAL_INCOMPLETA), pie por
columna y electores_habiles solo informativo, append-only de onpe_validaciones,
permisos (401 sin token, alcance territorial 403) y que NUNCA se modifica el
acta local (records quedan intactos tras validar).
Mesas del rango 98xxxx EXCLUSIVO de este archivo (evita colisión en discover).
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
_DIR_TMP = tempfile.mkdtemp(prefix="onpe_cmp_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{_DIR_TMP}/test_comparar.db"

from fastapi.testclient import TestClient  # noqa: E402

from app.core.database import SessionLocal  # noqa: E402
from app.core.models import (ActaMetadata, DistrictCandidate, OnpeActa,  # noqa: E402
                             OnpeValidacion, OnpeVoto, Record,
                             RegionalCandidate, Table, Venue)
from app.importar_onpe_actas import importar  # noqa: E402
from app.main import app  # noqa: E402

FA = "FUERZA AREQUIPEÑA - FARENA"
AT = "AREQUIPA, TODOS POR TI"

CSV = (
    "mesa,ubigeo,nivel,estado,electores,total votantes,blancos,nulos,impugnados,"
    "FUERZA AREQUIPEÑA - FARENA,AREQUIPA TODOS POR TI\n"
    # 981001: regional IDÉNTICO al local (debe COINCIDE)
    "981001,040112,regional,CONTABILIZADA,300,280,4,6,2,150,120\n"
    # 981002: regional DIFIERE (ONPE 150/120; el local sumó 250/20)
    "981002,040112,regional,CONTABILIZADA,300,280,4,6,2,150,120\n"
    # 981003: distrital OBSERVADA en ONPE
    "981003,040112,distrital,OBSERVADA,300,270,5,5,0,120,95\n"
    # 981004: provincial CONTABILIZADA pero local sin acta (LOCAL_INCOMPLETA)
    "981004,040112,provincial,CONTABILIZADA,300,270,5,5,0,120,95\n"
)

CLIENTE = TestClient(app)

def _login(email: str, clave: str) -> dict:
    r = CLIENTE.post("/api/auth/login", json={"email": email, "contrasena":clave})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


class TestOnpeComparar(unittest.TestCase):
    h_dig: dict = {}
    h_resp: dict = {}

    @classmethod
    def setUpClass(cls):
        db = SessionLocal()
        v1 = Venue(name="IE CMP A", sector="S", address="Av", latitude=-16.4,
                   longitude=-71.5, ubigeo="040112")
        v2 = Venue(name="IE CMP B", sector="S", address="Av", latitude=-16.45,
                   longitude=-71.55, ubigeo="040201")
        db.add_all([v1, v2])
        db.commit()
        db.add_all([
            Table(venue_id=v1.id, numero_mesa="981001"),
            Table(venue_id=v1.id, numero_mesa="981002"),
            Table(venue_id=v1.id, numero_mesa="981003"),
            Table(venue_id=v1.id, numero_mesa="981004"),
            Table(venue_id=v2.id, numero_mesa="982001"),
        ])
        db.commit()
        g1 = RegionalCandidate(name="G1", party=FA, ubigeo="040000", sort_order=1)
        g2 = RegionalCandidate(name="G2", party=AT.replace(",", ""), ubigeo="040000", sort_order=2)
        d1 = DistrictCandidate(name="D1", party=FA, ubigeo="040112", sort_order=1)
        db.add_all([g1, g2, d1])
        db.commit()
        # Actas locales:
        # 981001 regional = ONPE (150/120, votantes 280, pie 4/6/2) → COINCIDE
        # 981002 regional FA=250/AT=20 → DIFIERE
        # 981003 distrital igual que ONPE pero acta OBSERVADA → ONPE_OBSERVADA
        # 981004 provincial SIN acta local → LOCAL_INCOMPLETA
        db.add_all([
            Record(table_id=db.query(Table).filter_by(numero_mesa="981001").first().id,
                   candidate_type="regional", candidate_id=g1.id, votes=150),
            Record(table_id=db.query(Table).filter_by(numero_mesa="981001").first().id,
                   candidate_type="regional", candidate_id=g2.id, votes=120),
            Record(table_id=db.query(Table).filter_by(numero_mesa="981002").first().id,
                   candidate_type="regional", candidate_id=g1.id, votes=250),
            Record(table_id=db.query(Table).filter_by(numero_mesa="981002").first().id,
                   candidate_type="regional", candidate_id=g2.id, votes=20),
            # 981003 distrital digitado (solo FA): así el OBSERVADA de ONPE no
            # choca con LOCAL_INCOMPLETA.
            Record(table_id=db.query(Table).filter_by(numero_mesa="981003").first().id,
                   candidate_type="district", candidate_id=d1.id, votes=120),
        ])
        db.commit()
        # Cabecera local (pie) de las actas comparables. Sin ella la acta está
        # LOCAL_INCOMPLETA y no se puede afirmar COINCIDE ni DIFIERE: es el
        # caso que antes se colaba como COINCIDE con el pie a NULL.
        t1 = db.query(Table).filter_by(numero_mesa="981001").first()
        t2 = db.query(Table).filter_by(numero_mesa="981002").first()
        db.add_all([
            ActaMetadata(table_id=t1.id, total_votantes=280,
                         blancos_regional=4, nulos_regional=6,
                         impugnados_regional=2),
            ActaMetadata(table_id=t2.id, total_votantes=280,
                         blancos_regional=4, nulos_regional=6,
                         impugnados_regional=2),
        ])
        db.commit()
        db.close()

        cls.destino = Path(_DIR_TMP)
        (cls.destino / "onpe_erm2026.csv").write_text(CSV, encoding="utf-8")
        db = SessionLocal()
        cls.rep_import = importar(cls.destino / "onpe_erm2026.csv", db,
                                  niveles=set(), ubigeo=None, dry_run=False,
                                  actualizar_electores=False, descargar_imagenes=False)
        db.close()

        cls.h_dig = _login("digitador.global@computoarequipa.gob.pe",
                           "Digitador.Global2026")
        cls.h_resp = _login("resp.paucarpata@computoarequipa.gob.pe",
                            "Distrital.Paucarpata2026")

    def _get(self, mesa: str, nivel: str, h: dict | None = None):
        return CLIENTE.get(f"/api/onpe/actas/{mesa}/comparar",
                           params={"nivel": nivel},
                           headers=h if h is not None else self.h_dig)

    # ------------------------------------------------------------------
    def test01_401_sin_token(self):
        # Sin token: {} no autentica (el cliente no guarda sesión).
        respuesta = CLIENTE.get("/api/onpe/actas/981001/comparar", params={"nivel": "regional"})
        self.assertEqual(respuesta.status_code, 401)

    def test02_403_fuera_de_alcance(self):  # minutos después: 982001 es 040201, fuera del alcance resp.paucarpata (040112)
        r = self._get("982001", "regional", h=self.h_resp)
        self.assertEqual(r.status_code, 403)

    def test03_coincide(self):
        resp = self._get("981001", "regional").json()
        self.assertEqual(resp["resultado"], "COINCIDE")
        pares = {(f["local"], f["onpe"], f["diferencia"]) for f in resp["votos"]}
        self.assertEqual(pares, {(150, 150, 0), (120, 120, 0)})

    def test04_difiere(self):
        resp = self._get("981002", "regional").json()
        self.assertEqual(resp["resultado"], "DIFIERE")
        fa = next(f for f in resp["votos"] if "FUERZA" in f["organizacion"])
        self.assertEqual((fa["local"], fa["onpe"], fa["diferencia"]), (250, 150, 100))
        at = next(f for f in resp["votos"] if "TODOS" in f["organizacion"])
        self.assertEqual((at["local"], at["onpe"], at["diferencia"]), (20, 120, -100))

    def test05_onpe_observada(self):
        resp = self._get("981003", "distrital").json()
        self.assertEqual(resp["resultado"], "ONPE_OBSERVADA")
        self.assertEqual(resp["votos"], [])  # no se compara en duro

    def test06_local_incompleta(self):
        resp = self._get("981004", "provincial").json()
        self.assertEqual(resp["resultado"], "LOCAL_INCOMPLETA")

    def test07_onpe_no_disponible(self):
        r = self._get("982001", "regional")
        self.assertEqual(r.json()["resultado"], "ONPE_NO_DISPONIBLE")

    def test08_nivel_invalido_422(self):
        r = self._get("981001", "presidencial")
        self.assertEqual(r.status_code, 422)

    def test09_validar_registra_append_only_y_no_toca_acta(self):
        antes = SessionLocal()
        n0 = antes.query(OnpeValidacion).count()
        r_local = self._get("981002", "regional").json()
        antes.close()
        r = CLIENTE.post("/api/onpe/actas/981002/validar",
                         params={"nivel": "regional"}, headers=self.h_dig)
        self.assertEqual(r.status_code, 200)
        self.assertIn("onpe_validacion_id", r.json())
        db = SessionLocal()
        try:
            self.assertEqual(db.query(OnpeValidacion).count(), n0 + 1)
            reg = db.query(OnpeValidacion).order_by(OnpeValidacion.id.desc()).first()
            self.assertEqual(reg.resultado, "DIFIERE")
            self.assertEqual(reg.usuario_email, "digitador.global@computoarequipa.gob.pe")
            self.assertIsNotNone(reg.diff_json)
            # NUNCA modifica nuestra acta: los records quedan intactos.
            votos = {(r.candidate_id, r.votes) for r in
                     db.query(Record).filter(Record.table_id == 2).all()}
            self.assertEqual(votos, {(1, 250), (2, 20)})
        finally:
            db.close()

    def test10_estado_resumen(self):
        r = CLIENTE.get("/api/onpe/estado", headers=self.h_dig)
        self.assertEqual(r.status_code, 200)
        data = r.json()
        niveles = {n["nivel"]: n for n in data["por_nivel"]}
        self.assertEqual(niveles["regional"]["actas_onpe"], 2)
        self.assertEqual(niveles["provincial"]["actas_onpe"], 1)
        self.assertGreater(data["mesas_con_diferencias"], 0)

    def test11_pie_comparado(self):
        resp = self._get("981001", "regional").json()
        pie = {p["concepto"]: p for p in resp["pie"]}
        self.assertEqual((pie["blancos"]["local"], pie["blancos"]["onpe"]), (4, 4))
        self.assertEqual((pie["total_votantes"]["local"], pie["total_votantes"]["onpe"]), (280, 280))
        self.assertEqual(pie["electores_habiles"]["onpe"], 300)  # solo se reporta


if __name__ == "__main__":
    unittest.main(verbosity=2)
