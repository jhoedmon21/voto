"""Pruebas del reporte de cobertura de personeros por distrito.

    cd backend && venv/Scripts/python.exe -m unittest tests.test_sv_cobertura_pdf -v

Fijan lo que el papel promete al coordinador que lo imprime:

* un colegio está copado sólo si **todas** sus mesas tienen personero activo;
* «faltan» es por mesa, no por colegio: un personero por mesa sin cubrir;
* una asignación retirada no cubre la mesa;
* el PDF sale del servidor en A4 y con cabecera %PDF;
* pide sesión y rechaza los ubigeos que no son de Arequipa.

El consolidado provincial (`/personeros/cobertura-provincia.pdf`) se prueba
sobre los mismos datos: una fila por distrito, los faltantes arriba y el
consolidado sólo para quien coordina la provincia entera.
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Base temporal ANTES de importar app: el engine se crea al importar.
# Ojo: al correr varios módulos juntos el engine es el del primero que se
# importa, así que los datos se comparten. Por eso este módulo usa un distrito
# que ningún otro test toca (040105 y 040112 son de test_sv_personeros): si no,
# los colegios ajenos entran en los totales del distrito y las cuentas fallan.
_DIR_TMP = tempfile.mkdtemp(prefix="sv_cobertura_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{_DIR_TMP}/test_sv_cobertura.db"

from fastapi.testclient import TestClient  # noqa: E402

from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.core.models import (AsignacionPersonero, Table, Usuario,  # noqa: E402
                            UsuarioAlcance, Venue)
from app.core.models_sv import SvProceso  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.main import app  # noqa: E402
from app.services import reporte_personeros as rep  # noqa: E402

CLIENTE = TestClient(app)

UBIGEO = "040106"          # Chiguata — distrito propio de este módulo
DOS_MESAS = ("996101", "996102")
TRES_MESAS = ("996201", "996202", "996203")


def _login() -> dict:
    r = CLIENTE.post("/api/auth/login", json={
        "email": "admin@computoarequipa.gob.pe",
        "contrasena": "Admin.Arequipa2026",
    })
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _venue(db, nombre: str, mesas: tuple[str, ...]) -> Venue:
    local = Venue(name=nombre, sector="CENTRO", address="Calle Prueba 100",
                  latitude=-16.4, longitude=-71.5, ubigeo=UBIGEO,
                  total_tables=len(mesas))
    db.add(local)
    db.flush()
    for numero in mesas:
        db.add(Table(venue_id=local.id, numero_mesa=numero,
                     electores_habiles=250))
    db.flush()
    return local


def _coordinador(db, rol: str, ubigeo: str, dni: str) -> Usuario:
    usuario = Usuario(
        email=f"coord.{dni}@computoarequipa.gob.pe",
        dni=dni, nombres="Coordinación", apellidos=f"{rol.title()}",
        telefono="959000222", password_hash=hash_password("Coord.Prueba.2026"),
        rol=rol, activo=True, debe_cambiar_clave=False,
    )
    db.add(usuario)
    db.flush()
    db.add(UsuarioAlcance(usuario_id=usuario.id, ubigeo=ubigeo))
    db.flush()
    return usuario


def _login_como(email: str, clave: str) -> dict:
    r = CLIENTE.post("/api/auth/login",
                     json={"email": email, "contrasena": clave})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _personero(db, dni: str = "44001122") -> Usuario:
    usuario = Usuario(
        email=f"personero.{dni}@computoarequipa.gob.pe",
        dni=dni, nombres="Equipo", apellidos="De Prueba",
        telefono="959000111", password_hash=hash_password("Prs.Prueba.2026"),
        rol="PERSONERO", activo=True, debe_cambiar_clave=False,
    )
    db.add(usuario)
    db.flush()
    return usuario


class TestCoberturaDistrito(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        try:
            if db.query(SvProceso).count() == 0:
                db.add(SvProceso(
                    codigo="ERM2026-SV-TEST-COB",
                    nombre="Segunda Elección Regional 2026 — prueba de cobertura",
                    tipo="REGIONAL", vuelta=2,
                    ambito_ubigeo="040000", ambito_nombre="Arequipa",
                    estado="EN_CURSO", modo="DEMO",
                ))
            # Dos colegios: uno con una de sus dos mesas cubiertas y otro con
            # las tres mesas cubiertas. El segundo es el único «copado».
            _venue(db, "IE DOS MESAS", DOS_MESAS)
            _venue(db, "IE TRES MESAS", TRES_MESAS)
            personero = _personero(db)
            mesas = {t.numero_mesa: t for t in db.query(Table).all()}
            for numero, estado in (("996101", "CONFIRMADO"),
                                   ("996201", "PRESENTE"),
                                   ("996202", "ASIGNADO"),
                                   ("996203", "PRESENTE")):
                db.add(AsignacionPersonero(
                    usuario_id=personero.id, mesa_id=mesas[numero].id,
                    tipo="TITULAR", estado=estado))
            # Retirada: no debe contar.
            db.add(AsignacionPersonero(
                usuario_id=personero.id, mesa_id=mesas["996102"].id,
                tipo="TITULAR", estado="RETIRADO"))
            db.commit()
        finally:
            db.close()
        cls.admin = _login()

    def _datos(self) -> dict:
        db = SessionLocal()
        try:
            return rep.cobertura_distrito(db, UBIGEO)
        finally:
            db.close()

    def test_totales_por_colegio_y_por_mesa(self):
        datos = self._datos()
        t = datos["totales"]
        self.assertEqual(t["locales"], 2)
        self.assertEqual(t["mesas"], 5)
        self.assertEqual(t["cubiertas"], 4)
        self.assertEqual(t["faltan"], 1)
        # Sólo el colegio con las tres mesas cubiertas está copado.
        self.assertEqual(t["copados"], 1)
        self.assertEqual(t["sin_gente"], 1)
        self.assertEqual(t["personeros"], 1)

    def test_colegio_con_una_mesa_sin_gente_no_esta_copado(self):
        dos = next(l for l in self._datos()["locales"] if "DOS MESAS" in l["nombre"])
        self.assertEqual(dos["mesas"], 2)
        self.assertEqual(dos["cubiertas"], 1)   # la RETIRADO no cuenta
        self.assertEqual(dos["faltan"], 1)
        self.assertFalse(dos["copado"])

    def test_faltantes_ordenados_primero(self):
        locales = self._datos()["locales"]
        self.assertGreater(locales[0]["faltan"], 0)
        self.assertEqual(locales[-1]["faltan"], 0)

    def test_pdf_a4_con_cabecera(self):
        pdf = rep.pdf_cobertura_distrito(self._datos())
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertGreater(len(pdf), 3000)

    def test_pdf_solo_faltantes_es_mas_corto(self):
        completo = rep.pdf_cobertura_distrito(self._datos())
        recortado = rep.pdf_cobertura_distrito(self._datos(), solo_faltantes=True)
        self.assertTrue(recortado.startswith(b"%PDF"))
        self.assertLess(len(recortado), len(completo))

    def test_endpoint_devuelve_pdf(self):
        r = CLIENTE.get("/api/sv/personeros/cobertura.pdf", params={"ubigeo": UBIGEO},
                        headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.headers["content-type"], "application/pdf")
        self.assertIn(f"cobertura-personeros-{UBIGEO}.pdf",
                      r.headers["content-disposition"])
        self.assertTrue(r.content.startswith(b"%PDF"))

    def test_endpoint_pide_sesion(self):
        r = CLIENTE.get("/api/sv/personeros/cobertura.pdf", params={"ubigeo": UBIGEO})
        self.assertEqual(r.status_code, 401)

    def test_endpoint_rechaza_ubigeo_ajeno(self):
        r = CLIENTE.get("/api/sv/personeros/cobertura.pdf",
                        params={"ubigeo": "150101"}, headers=self.admin)
        self.assertEqual(r.status_code, 404)


class TestCoberturaProvincia(unittest.TestCase):
    """Consolidado provincial: una fila por distrito del padrón."""

    PREFIJO = "0401"        # provincia de Arequipa

    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(bind=engine)
        # Los datos de los colegios los deja TestCoberturaDistrito en la misma
        # base; si este módulo se corre solo, se crean aquí.
        db = SessionLocal()
        try:
            if db.query(Venue).count() == 0:
                db.close()
                TestCoberturaDistrito.setUpClass()
                db = SessionLocal()
            _coordinador(db, "RESPONSABLE_DISTRITAL", UBIGEO, "44556611")
            _coordinador(db, "COORD_PROVINCIAL", "040100", "44556622")
            db.commit()
        finally:
            db.close()
        cls.admin = _login()
        cls.distrital = _login_como("coord.44556611@computoarequipa.gob.pe",
                                    "Coord.Prueba.2026")
        cls.provincial = _login_como("coord.44556622@computoarequipa.gob.pe",
                                     "Coord.Prueba.2026")

    def _datos(self) -> dict:
        db = SessionLocal()
        try:
            return rep.cobertura_provincia(db, self.PREFIJO)
        finally:
            db.close()

    def test_una_fila_por_distrito_del_catalogo(self):
        datos = self._datos()
        self.assertEqual(datos["provincia"], "Arequipa")
        self.assertEqual(datos["totales"]["distritos"], 29)
        self.assertEqual(len(datos["distritos"]), 29)
        # Todos los ubigeos empiezan con el prefijo de la provincia.
        self.assertTrue(all(d["ubigeo"].startswith(self.PREFIJO)
                            for d in datos["distritos"]))

    def test_fila_del_distrito_coincide_con_su_reporte(self):
        db = SessionLocal()
        try:
            distrito = rep.cobertura_distrito(db, UBIGEO)
        finally:
            db.close()
        fila = next(d for d in self._datos()["distritos"] if d["ubigeo"] == UBIGEO)
        self.assertEqual(fila["mesas"], distrito["totales"]["mesas"])
        self.assertEqual(fila["faltan"], distrito["totales"]["faltan"])
        self.assertEqual(fila["copados"], distrito["totales"]["copados"])
        self.assertEqual(fila["sin_gente"], distrito["totales"]["sin_gente"])

    def test_totales_suman_las_filas(self):
        datos = self._datos()
        t = datos["totales"]
        for campo in ("locales", "copados", "sin_gente", "mesas",
                      "cubiertas", "faltan"):
            self.assertEqual(t[campo], sum(d[campo] for d in datos["distritos"]),
                             campo)

    def test_faltantes_primero(self):
        faltantes = [d["faltan"] for d in self._datos()["distritos"]]
        self.assertEqual(faltantes, sorted(faltantes, reverse=True))
        self.assertGreater(faltantes[0], 0)

    def test_pdf_provincial_sale_del_servidor(self):
        pdf = rep.pdf_cobertura_provincia(self._datos())
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertGreater(len(pdf), 3000)

    def test_endpoint_devuelve_pdf_horizontal(self):
        r = CLIENTE.get("/api/sv/personeros/cobertura-provincia.pdf",
                        params={"provincia": self.PREFIJO}, headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.headers["content-type"], "application/pdf")
        self.assertIn(f"cobertura-personeros-{self.PREFIJO}.pdf",
                      r.headers["content-disposition"])
        self.assertTrue(r.content.startswith(b"%PDF"))
        # A4 horizontal: el MediaBox declara más ancho que alto (842 x 595).
        caja = re.search(rb"/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)",
                         r.content)
        self.assertIsNotNone(caja)
        ancho, alto = float(caja.group(1)), float(caja.group(2))
        self.assertGreater(ancho, alto)

    def test_coordinador_provincial_puede_imprimirlo(self):
        r = CLIENTE.get("/api/sv/personeros/cobertura-provincia.pdf",
                        params={"provincia": self.PREFIJO},
                        headers=self.provincial)
        self.assertEqual(r.status_code, 200, r.text)

    def test_responsable_distrital_no_imprime_la_provincia(self):
        r = CLIENTE.get("/api/sv/personeros/cobertura-provincia.pdf",
                        params={"provincia": self.PREFIJO},
                        headers=self.distrital)
        self.assertEqual(r.status_code, 403, r.text)
        # Su propia hoja sí: el bloqueo es del consolidado, no del reporte.
        r = CLIENTE.get("/api/sv/personeros/cobertura.pdf",
                        params={"ubigeo": UBIGEO}, headers=self.distrital)
        self.assertEqual(r.status_code, 200, r.text)

    def test_endpoint_pide_sesion(self):
        r = CLIENTE.get("/api/sv/personeros/cobertura-provincia.pdf",
                        params={"provincia": self.PREFIJO})
        self.assertEqual(r.status_code, 401)

    def test_provincia_que_no_existe(self):
        r = CLIENTE.get("/api/sv/personeros/cobertura-provincia.pdf",
                        params={"provincia": "1599"}, headers=self.admin)
        self.assertEqual(r.status_code, 404)


if __name__ == "__main__":
    unittest.main()
