"""Pruebas de la sección "Actas ONPE": GET /api/onpe/actas (lista) y
GET /api/onpe/actas/{mesa}/detalle (ficha tipo acta).

Se ejecutan sin pytest:

    cd backend && python tests/test_onpe_actas_lista.py

Base SQLite temporal + TestClient. Despeja: permisos (401 sin token, 403 fuera
de alcance territorial), filtros de la lista (nivel, prefijo ubigeo, mesa,
validación), paginación, ficha con pie derivado (votos_validos y participación)
y orden de cédula (por id de OnpeVoto, que respeta el orden del detalle ONPE).
Mesas del rango 983xxx EXCLUSIVO de este archivo (evita colisión en discover).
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
_DIR_TMP = tempfile.mkdtemp(prefix="onpe_actas_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{_DIR_TMP}/test_actas_lista.db"

from fastapi.testclient import TestClient  # noqa: E402

from app.core.database import SessionLocal  # noqa: E402
from app.core.models import (OnpeActa, OnpeValidacion, OnpeVoto,  # noqa: E402
                             RegionalCandidate, Table, Venue)
from app.main import app  # noqa: E402

CLIENTE = TestClient(app)


def _login(email: str, clave: str) -> dict:
    r = CLIENTE.post("/api/auth/login", json={"email": email, "contrasena": clave})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


class TestOnpeActasLista(unittest.TestCase):
    h_dig: dict = {}
    h_resp: dict = {}

    @classmethod
    def setUpClass(cls):
        db = SessionLocal()
        v1 = Venue(name="IE LISTA A", sector="S", address="Av", latitude=-16.4,
                   longitude=-71.5, ubigeo="040112")
        v2 = Venue(name="IE LISTA B", sector="S", address="Av", latitude=-16.45,
                   longitude=-71.55, ubigeo="040702")
        db.add_all([v1, v2])
        db.commit()
        db.add_all([
            Table(venue_id=v1.id, numero_mesa="983001", electores_habiles=300),
            Table(venue_id=v2.id, numero_mesa="983002", electores_habiles=280),
        ])
        db.commit()
        g1 = RegionalCandidate(name="GOBER NADA", party="FA", ubigeo="040000",
                               sort_order=1)
        db.add(g1)
        db.commit()

        # dos actas ONPE de la misma mesa (regional + consejero) y una de otra
        db.add_all([
            OnpeActa(numero_mesa="983001", ubigeo="040112", nivel="regional",
                     estado_onpe="CONTABILIZADA", electores_habiles=300,
                     total_votantes=250, blancos=10, nulos=5, impugnados=2,
                     fuente="test"),
            OnpeActa(numero_mesa="983001", ubigeo="040112", nivel="consejero",
                     estado_onpe="OBSERVADA", electores_habiles=300,
                     total_votantes=240, blancos=8, nulos=4, impugnados=0,
                     fuente="test"),
            OnpeActa(numero_mesa="983002", ubigeo="040702", nivel="regional",
                     estado_onpe="CONTABILIZADA", electores_habiles=280,
                     total_votantes=200, blancos=6, nulos=3, impugnados=1,
                     fuente="test"),
        ])
        db.commit()

        a1 = db.query(OnpeActa).filter_by(numero_mesa="983001", nivel="regional").first()
        db.add_all([
            OnpeVoto(acta_id=a1.id, organizacion="FUERZA AREQUIPEÑA - FARENA",
                     candidato_id=g1.id, votos=150),
            OnpeVoto(acta_id=a1.id, organizacion="MOVIMIENTO X", votos=83),
        ])
        db.commit()

        t1 = db.query(Table).filter_by(numero_mesa="983001").first()
        db.add(OnpeValidacion(acta_id=t1.id, nivel="regional",
                              resultado="DIFIERE", diff_json="{}",
                              usuario_email="resp.paucarpata@computoarequipa.gob.pe"))
        db.commit()
        db.close()

        cls.h_dig = _login("digitador.global@computoarequipa.gob.pe",
                           "Digitador.Global2026")
        cls.h_resp = _login("resp.paucarpata@computoarequipa.gob.pe",
                            "Distrital.Paucarpata2026")

    # ------------------------------------------------------------------
    def test01_401_sin_token(self):
        r = CLIENTE.get("/api/onpe/actas")
        self.assertEqual(r.status_code, 401)
        r = CLIENTE.get("/api/onpe/actas/983001/detalle", params={"nivel": "regional"})
        self.assertEqual(r.status_code, 401)

    def test02_lista_basica_y_filtros(self):
        r = CLIENTE.get("/api/onpe/actas", headers=self.h_dig)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data["total"], 3)
        self.assertEqual(len(data["items"]), 3)

        # filtro por nivel
        r = CLIENTE.get("/api/onpe/actas", params={"nivel": "consejero"},
                        headers=self.h_dig).json()
        self.assertEqual(r["total"], 1)
        self.assertEqual(r["items"][0]["nivel"], "consejero")

        # filtro por prefijo de ubigeo (0407 aísla Islay)
        r = CLIENTE.get("/api/onpe/actas", params={"ubigeo": "0407"},
                        headers=self.h_dig).json()
        self.assertEqual(r["total"], 1)
        self.assertEqual(r["items"][0]["numero_mesa"], "983002")
        self.assertEqual(r["items"][0]["provincia"], "ISLAY")

        # filtro por mesa
        r = CLIENTE.get("/api/onpe/actas", params={"mesa": "983002"},
                        headers=self.h_dig).json()
        self.assertEqual(r["total"], 1)

        # filtro por validación: DIFIERE y SIN_VALIDAR
        r = CLIENTE.get("/api/onpe/actas", params={"validacion": "DIFIERE"},
                        headers=self.h_dig).json()
        self.assertEqual(r["total"], 1)
        self.assertEqual(r["items"][0]["validacion"], "DIFIERE")
        r = CLIENTE.get("/api/onpe/actas", params={"validacion": "SIN_VALIDAR"},
                        headers=self.h_dig).json()
        self.assertEqual(r["total"], 2)

        # catálogo: nombres de distrito/provincia resueltos
        item = [i for i in CLIENTE.get("/api/onpe/actas", headers=self.h_dig).json()["items"]
                if i["numero_mesa"] == "983001" and i["nivel"] == "regional"][0]
        self.assertEqual(item["distrito"], "PAUCARPATA")
        self.assertEqual(item["local"], "IE LISTA A")
        self.assertTrue(item["en_padron"])
        self.assertIsNotNone(item["validado_at"])

    def test03_paginacion(self):
        r = CLIENTE.get("/api/onpe/actas", params={"page_size": 2, "pagina": 1},
                        headers=self.h_dig).json()
        self.assertEqual(r["total"], 3)
        self.assertEqual(len(r["items"]), 2)
        r2 = CLIENTE.get("/api/onpe/actas", params={"page_size": 2, "pagina": 2},
                         headers=self.h_dig).json()
        self.assertEqual(len(r2["items"]), 1)

    def test04_detalle(self):
        r = CLIENTE.get("/api/onpe/actas/983001/detalle",
                        params={"nivel": "regional"}, headers=self.h_dig)
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertEqual(d["numero_mesa"], "983001")
        self.assertEqual(d["votos_validos"], 250 - 10 - 5 - 2)
        self.assertAlmostEqual(d["participacion"], round(100.0 * 250 / 300, 2))
        self.assertEqual(len(d["votos"]), 2)
        # orden de cédula: la posición que devolvió la ONPE (orden de inserción)
        self.assertEqual(d["votos"][0]["organizacion"], "FUERZA AREQUIPEÑA - FARENA")
        self.assertEqual(d["votos"][0]["candidato_nombre"], "GOBER NADA")
        self.assertIsNone(d["votos"][1]["candidato_id"])  # sin cruce, se reporta
        self.assertEqual(d["local"], "IE LISTA A")
        self.assertEqual(len(d["validaciones"]), 1)
        self.assertEqual(d["validaciones"][0]["resultado"], "DIFIERE")

    def test05_detalle_404_sin_acta_onpe(self):
        r = CLIENTE.get("/api/onpe/actas/983001/detalle",
                        params={"nivel": "distrital"}, headers=self.h_dig)
        self.assertEqual(r.status_code, 404)

    def test06_alcance_territorial(self):
        # resp.paucarpata solo ve el ubigeo 040112: la mesa 983002 (040702) es ajena
        r = CLIENTE.get("/api/onpe/actas", headers=self.h_resp)
        data = r.json()
        self.assertEqual({i["numero_mesa"] for i in data["items"]}, {"983001"})
        r = CLIENTE.get("/api/onpe/actas/983002/detalle",
                        params={"nivel": "regional"}, headers=self.h_resp)
        self.assertEqual(r.status_code, 403)


if __name__ == "__main__":
    unittest.main(verbosity=2)
