"""Pruebas de la API de segunda vuelta (`/api/sv`).

Se ejecutan sin pytest (no está instalado en el venv):

    cd backend && venv/Scripts/python.exe -m unittest tests.test_sv_api -v

Fijan las decisiones que sostienen el sistema de dos candidatos:

* la cédula tiene exactamente dos fórmulas, en el orden de la primera vuelta;
* una mesa sin acta devuelve su ficha de padrón (no un 404), porque la app
  móvil necesita el local y los electores hábiles antes de digitar;
* votar por un `candidato_id` que no compite se rechaza con 422, incluso en la
  validación previa;
* sin foto el acta se guarda y se contabiliza igual: S5 es opcional.
"""
from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Base temporal ANTES de importar app: el engine se crea al importar.
_DIR_TMP = tempfile.mkdtemp(prefix="sv_api_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{_DIR_TMP}/test_sv_api.db"

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.core.models import AsignacionPersonero, Table, Usuario, Venue  # noqa: E402
from app.core.models_sv import SvCandidato, SvProceso  # noqa: E402
from app.main import app  # noqa: E402

CLIENTE = TestClient(app)

MESA = "997001"          # rango propio de este archivo (no colisiona en discover)
MESA_SIN_ACTA = "997002"
MESA_HABILES = "997003"  # padrón 250 · el acta manda con su propio número
MESA_FUERA = "8877"      # no existe: se da de alta en el test (→ 008877)


def _jpg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (240, 320), "white").save(buf, format="JPEG")
    return buf.getvalue()


def _login() -> dict:
    r = CLIENTE.post("/api/auth/login", json={
        "email": "admin@computoarequipa.gob.pe",
        "contrasena": "Admin.Arequipa2026",
    })
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


class TestSvApi(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        try:
            if db.query(SvProceso).count() == 0:
                proceso = SvProceso(
                    codigo="ERM2026-SV-TEST",
                    nombre="Segunda Elección Regional 2026 — prueba",
                    tipo="REGIONAL",
                    vuelta=2,
                    ambito_ubigeo="040000",
                    ambito_nombre="Arequipa",
                    estado="EN_CURSO",
                    modo="DEMO",
                )
                db.add(proceso)
                db.flush()
                db.add_all([
                    SvCandidato(proceso_id=proceso.id, orden_cedula=1,
                                organizacion="FUERZA AREQUIPEÑA",
                                nombre="CANDIDATO UNO", color="#E02020",
                                pct_primera_vuelta=24.6),
                    SvCandidato(proceso_id=proceso.id, orden_cedula=2,
                                organizacion="AHORA NACIÓN - AN",
                                nombre="CANDIDATO DOS", color="#D97706",
                                pct_primera_vuelta=13.7),
                ])
            if db.query(Venue).filter(Venue.name == "LOCAL SV TEST").first() is None:
                venue = Venue(name="LOCAL SV TEST", sector="SECTOR TEST",
                              latitude=-16.4, longitude=-71.5, ubigeo="040101")
                db.add(venue)
                db.flush()
                db.add_all([
                    Table(venue_id=venue.id, numero_mesa=MESA, electores_habiles=250),
                    Table(venue_id=venue.id, numero_mesa=MESA_SIN_ACTA,
                          electores_habiles=200),
                    Table(venue_id=venue.id, numero_mesa=MESA_HABILES,
                          electores_habiles=250),
                ])
            db.flush()
            # Personero de prueba con una mesa asignada (cobertura = 1 mesa).
            if db.query(Usuario).filter(Usuario.email == "personero.sv@test.pe").first() is None:
                personero = Usuario(
                    email="personero.sv@test.pe", dni="99990001",
                    nombres="PERSONERO", apellidos="DE PRUEBA",
                    password_hash="x", rol="PERSONERO", activo=True,
                )
                db.add(personero)
                db.flush()
                mesa = db.query(Table).filter(Table.numero_mesa == MESA).first()
                db.add(AsignacionPersonero(
                    usuario_id=personero.id, mesa_id=mesa.id,
                    tipo="TITULAR", estado="ASIGNADO",
                ))
            db.commit()
        finally:
            db.close()

    # ------------------------------------------------------------------ #
    # Cédula
    # ------------------------------------------------------------------ #
    def test_cedula_tiene_dos_formulas_en_orden(self):
        r = CLIENTE.get("/api/sv/proceso")
        self.assertEqual(r.status_code, 200, r.text)
        candidatos = r.json()["candidatos"]
        self.assertEqual(len(candidatos), 2)
        self.assertEqual([c["orden_cedula"] for c in candidatos], [1, 2])

    def test_mesa_sin_acta_devuelve_ficha_del_padron(self):
        # Lectura con sesión: el servidor recorta al ámbito del usuario.
        r = CLIENTE.get(f"/api/sv/actas/{MESA_SIN_ACTA}", headers=_login())
        self.assertEqual(r.status_code, 200, r.text)
        datos = r.json()
        self.assertEqual(datos["estado"], "PENDIENTE")
        # Sin acta no hay electores hábiles: el 200 del padrón es relleno y no
        # se publica como si fuera el dato de la mesa.
        self.assertIsNone(datos["electores_habiles"])
        self.assertEqual(datos["distrito"], "AREQUIPA")
        self.assertEqual(datos["votos"], [])

    def test_pendientes_lista_mesas_sin_acta(self):
        r = CLIENTE.get("/api/sv/pendientes", headers=_login(), params={
            "q": MESA_SIN_ACTA, "page_size": 10,
        })
        self.assertEqual(r.status_code, 200, r.text)
        datos = r.json()
        self.assertGreaterEqual(datos["total"], 1)
        fila = next(i for i in datos["items"] if i["numero_mesa"] == MESA_SIN_ACTA)
        self.assertEqual(fila["estado"], "PENDIENTE")
        self.assertIsNone(fila["electores_habiles"])
        self.assertEqual(fila["local"], "LOCAL SV TEST")

    # ------------------------------------------------------------------ #
    # Cobertura de personeros
    # ------------------------------------------------------------------ #
    def test_cobertura_de_personeros(self):
        self.assertEqual(CLIENTE.get("/api/sv/personeros").status_code, 401)

        r = CLIENTE.get("/api/sv/personeros", headers=_login())
        self.assertEqual(r.status_code, 200, r.text)
        datos = r.json()
        res = datos["resumen"]
        self.assertEqual(res["personeros_asignados"], 1)
        self.assertEqual(res["mesas_cubiertas"], 1)
        self.assertGreaterEqual(res["mesas_total"], 3)
        self.assertEqual(
            res["mesas_cubiertas"] + res["mesas_sin_personero"], res["mesas_total"])
        self.assertAlmostEqual(
            res["cobertura"], round(100.0 / res["mesas_total"], 2), places=2)

        self.assertEqual(len(datos["personeros"]), 1)
        self.assertEqual(datos["personeros"][0]["mesas"], 1)
        self.assertEqual(
            sum(p["mesas"] for p in datos["por_provincia"]), res["mesas_total"])
        self.assertGreaterEqual(res["cuentas_personero"], 1)

        # El padrón restaurado guarda los booleanos como texto ('t'/'f'). El
        # resumen debe leer el valor crudo: con `activo IS TRUE` el conteo daba 0.
        with engine.begin() as conn:
            conn.execute(text("UPDATE usuarios SET activo='f' WHERE rol='PERSONERO'"))
        apagado = CLIENTE.get("/api/sv/personeros", headers=_login()).json()
        self.assertEqual(apagado["resumen"]["cuentas_personero"], 0)
        self.assertFalse(apagado["personeros"][0]["activo"])

        with engine.begin() as conn:
            conn.execute(text("UPDATE usuarios SET activo='t' WHERE rol='PERSONERO'"))
        encendido = CLIENTE.get("/api/sv/personeros", headers=_login()).json()
        self.assertGreaterEqual(encendido["resumen"]["cuentas_personero"], 1)
        self.assertTrue(encendido["personeros"][0]["activo"])

    # ------------------------------------------------------------------ #
    # Alta de mesas que el padrón no trae
    # ------------------------------------------------------------------ #
    def test_alta_de_mesa_fuera_del_padron(self):
        # Sin electores hábiles: no se conocen y el alta no debe exigirlos.
        alta = {
            "numero_mesa": MESA_FUERA, "ubigeo": "040112",
            "local": "LOCAL NUEVO SV", "sector": "SECTOR NUEVO",
        }
        sin_sesion = CLIENTE.post("/api/sv/mesas", json=alta)
        self.assertEqual(sin_sesion.status_code, 401)

        r = CLIENTE.post("/api/sv/mesas", headers=_login(), json=alta)
        self.assertEqual(r.status_code, 201, r.text)
        creada = r.json()
        self.assertEqual(creada["numero_mesa"], "008877")
        self.assertIsNone(creada["electores_habiles"])
        self.assertEqual(creada["estado"], "PENDIENTE")
        self.assertEqual(creada["distrito"], "PAUCARPATA")

        # Ya se puede abrir como cualquier mesa del padrón.
        ficha = CLIENTE.get("/api/sv/actas/008877", headers=_login())
        self.assertEqual(ficha.status_code, 200, ficha.text)
        self.assertIsNone(ficha.json()["electores_habiles"])

        # Entra a la bandeja de trabajo como cualquier mesa del padrón.
        bandeja = CLIENTE.get("/api/sv/pendientes", headers=_login(),
                              params={"q": "008877"})
        self.assertEqual(bandeja.status_code, 200, bandeja.text)
        self.assertIn("008877", [i["numero_mesa"] for i in bandeja.json()["items"]])

        repetida = CLIENTE.post("/api/sv/mesas", headers=_login(), json=alta)
        self.assertEqual(repetida.status_code, 409, repetida.text)

        distrito_ajeno = CLIENTE.post(
            "/api/sv/mesas", headers=_login(),
            json={**alta, "numero_mesa": "8878", "ubigeo": "999999"},
        )
        self.assertEqual(distrito_ajeno.status_code, 422, distrito_ajeno.text)

    # ------------------------------------------------------------------ #
    # Electores hábiles por mesa (el padrón no publica el dato)
    # ------------------------------------------------------------------ #
    def test_electores_habiles_del_acta_manda_sobre_el_padron(self):
        """El padrón trae 250 genéricos; el acta imprime 213 y S2 debe usar 213.

        Con 200 la regla S2 bloquea (205 votantes > 200); con los 213 del acta
        el acta contabiliza. El número queda guardado en el acta, no en el padrón.
        """
        base = {
            "numero_mesa": MESA_HABILES, "votos": {"1": 120, "2": 70},
            "blancos": 10, "nulos": 5, "impugnados": 0, "total_votantes": 205,
        }
        bloqueada = CLIENTE.post("/api/sv/actas/validar", headers=_login(),
                                 json={**base, "electores_habiles": 200})
        self.assertEqual(bloqueada.status_code, 200, bloqueada.text)
        datos = bloqueada.json()
        self.assertEqual(datos["electores_habiles"], 200)
        self.assertEqual(datos["electores_habiles_padron"], 250)
        self.assertIn("S2_TOPE_PADRON", [h["regla"] for h in datos["hallazgos"]])

        foto = CLIENTE.post(
            f"/api/sv/actas/{MESA_HABILES}/foto", headers=_login(),
            files={"file": ("acta.jpg", _jpg(), "image/jpeg")},
        ).json()["imagen_url"]
        r = CLIENTE.post("/api/sv/actas", headers=_login(), json={
            **base, "electores_habiles": 213, "imagen_url": foto,
            "contabilizar": True,
        })
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["contabilizada"], r.text)
        self.assertEqual(r.json()["acta"]["electores_habiles"], 213)
        self.assertAlmostEqual(r.json()["acta"]["participacion_pct"], 96.24, places=1)

    def test_mesa_inexistente_es_404(self):
        r = CLIENTE.get("/api/sv/actas/999999", headers=_login())
        self.assertEqual(r.status_code, 404)

    # ------------------------------------------------------------------ #
    # Guardas de escritura
    # ------------------------------------------------------------------ #
    def test_registrar_exige_sesion(self):
        r = CLIENTE.post("/api/sv/actas", json={
            "numero_mesa": MESA, "votos": {"1": 100, "2": 90},
            "blancos": 10, "nulos": 5, "impugnados": 0, "total_votantes": 205,
        })
        self.assertEqual(r.status_code, 401)

    def test_candidato_ajeno_se_rechaza_en_validacion(self):
        r = CLIENTE.post("/api/sv/actas/validar", headers=_login(), json={
            "numero_mesa": MESA, "votos": {"1": 100, "99": 40},
            "blancos": 10, "nulos": 5, "impugnados": 0, "total_votantes": 155,
        })
        self.assertEqual(r.status_code, 422, r.text)
        self.assertIn("no compiten", r.json()["detail"])

    def test_candidato_ajeno_se_rechaza_al_registrar(self):
        r = CLIENTE.post("/api/sv/actas", headers=_login(), json={
            "numero_mesa": MESA, "votos": {"1": 100, "99": 40},
            "blancos": 10, "nulos": 5, "impugnados": 0, "total_votantes": 155,
        })
        self.assertEqual(r.status_code, 422, r.text)

    # ------------------------------------------------------------------ #
    # Foto y contabilización
    # ------------------------------------------------------------------ #
    def test_foto_rechaza_lo_que_no_es_imagen(self):
        r = CLIENTE.post(
            f"/api/sv/actas/{MESA}/foto", headers=_login(),
            files={"file": ("acta.txt", b"no soy una imagen", "text/plain")},
        )
        self.assertEqual(r.status_code, 400)

    def test_foto_devuelve_url_estandarizada(self):
        r = CLIENTE.post(
            f"/api/sv/actas/{MESA}/foto", headers=_login(),
            files={"file": ("acta.jpg", _jpg(), "image/jpeg")},
        )
        self.assertEqual(r.status_code, 200, r.text)
        datos = r.json()
        self.assertTrue(datos["imagen_url"].startswith("/storage/actas_sv/"))
        self.assertLess(datos["bytes"], 500 * 1024)

    def test_sin_foto_contabiliza_con_aviso(self):
        """La foto es opcional: sin ella el acta suma, con S5 como advertencia."""
        # Mesa propia: la de los otros casos ya queda CONTABILIZADA y entonces
        # el registro se interpreta como rectificación (exigiría motivo).
        r = CLIENTE.post("/api/sv/actas", headers=_login(), json={
            "numero_mesa": MESA_SIN_ACTA, "votos": {"1": 80, "2": 60},
            "blancos": 7, "nulos": 3, "impugnados": 0, "total_votantes": 150,
            "contabilizar": True,
        })
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["acta"]["estado"], "CONTABILIZADA")
        self.assertTrue(r.json()["contabilizada"])
        hallazgos = {h["regla"]: h["severidad"] for h in r.json()["validacion"]["hallazgos"]}
        self.assertEqual(hallazgos.get("S5_FOTO_AUSENTE"), "ADVERTENCIA")

    def test_con_foto_y_cuadre_contabiliza(self):
        foto = CLIENTE.post(
            f"/api/sv/actas/{MESA}/foto", headers=_login(),
            files={"file": ("acta.jpg", _jpg(), "image/jpeg")},
        ).json()["imagen_url"]
        r = CLIENTE.post("/api/sv/actas", headers=_login(), json={
            "numero_mesa": MESA, "votos": {"1": 110, "2": 80},
            "blancos": 12, "nulos": 3, "impugnados": 0, "total_votantes": 205,
            "imagen_url": foto, "contabilizar": True,
        })
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["acta"]["estado"], "CONTABILIZADA")
        self.assertTrue(r.json()["contabilizada"])

    def test_rectificar_contabilizada_exige_motivo(self):
        foto = CLIENTE.post(
            f"/api/sv/actas/{MESA}/foto", headers=_login(),
            files={"file": ("acta.jpg", _jpg(), "image/jpeg")},
        ).json()["imagen_url"]
        base = {
            "numero_mesa": MESA, "votos": {"1": 100, "2": 90},
            "blancos": 12, "nulos": 3, "impugnados": 0, "total_votantes": 205,
            "imagen_url": foto, "contabilizar": True,
        }
        sin_motivo = CLIENTE.post("/api/sv/actas", headers=_login(), json=base)
        self.assertEqual(sin_motivo.status_code, 422)
        con_motivo = CLIENTE.post("/api/sv/actas", headers=_login(),
                                  json={**base, "motivo": "Cotejo con el acta física"})
        self.assertEqual(con_motivo.status_code, 200, con_motivo.text)


if __name__ == "__main__":
    unittest.main()
