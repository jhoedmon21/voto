"""Pruebas del registro de personeros (`/api/sv/personeros`).

    cd backend && venv/Scripts/python.exe -m unittest tests.test_sv_personeros -v

Fijan lo que el alta promete al coordinador que la hace en la puerta del local:

* el alta no crea correo ni clave: el personero es sólo un registro;
* la cuenta nace como PERSONERO con el distrito elegido como alcance;
* el DNI es único y una segunda alta con el mismo documento se rechaza;
* el anverso del DNI se archiva y aparece en la ficha del registro;
* un personero no puede dar de alta a otros personeros.
"""
from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Base y almacenamiento temporales ANTES de importar app: se leen al importar.
_DIR_TMP = tempfile.mkdtemp(prefix="sv_personeros_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{_DIR_TMP}/test_sv_personeros.db"
os.environ["STORAGE_LOCAL_DIR"] = f"{_DIR_TMP}/storage"

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.core.models import (AsignacionPersonero, CheckinPersonero, Table,  # noqa: E402
                             Usuario, UsuarioAlcance, Venue)
from app.core.models_sv import SvProceso  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.main import app  # noqa: E402
from app.services import consulta_dni as svc_dni  # noqa: E402

CLIENTE = TestClient(app)

DNI = "47001122"       # rango propio de este archivo
DNI_DUP = "47001123"


def _jpg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (320, 200), "white").save(buf, format="JPEG")
    return buf.getvalue()


def _login(email: str = "admin@computoarequipa.gob.pe",
           clave: str = "Admin.Arequipa2026") -> dict:
    r = CLIENTE.post("/api/auth/login", json={"email": email, "contrasena": clave})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _alta(cabeceras: dict, dni: str = DNI, ubigeo: str = "040112") -> dict:
    return {
        "nombres": "María",
        "apellidos": "Quispe Prueba",
        "dni": dni,
        "telefono": "959111222",
        "ubigeo": ubigeo,
    }


class TestRegistroPersoneros(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        try:
            if db.query(SvProceso).count() == 0:
                db.add(SvProceso(
                    codigo="ERM2026-SV-TEST-PRS",
                    nombre="Segunda Elección Regional 2026 — prueba de personeros",
                    tipo="REGIONAL", vuelta=2,
                    ambito_ubigeo="040000", ambito_nombre="Arequipa",
                    estado="EN_CURSO", modo="DEMO",
                ))
                db.commit()
            # Local con dos mesas para probar el alta con asignación.
            if (db.query(Venue)
                    .filter(Venue.ubigeo == "040112",
                            Venue.name == "I.E. Prueba Personeros")
                    .count() == 0):
                local = Venue(name="I.E. Prueba Personeros", sector="A",
                              latitude=-16.4, longitude=-71.5, ubigeo="040112")
                db.add(local)
                db.flush()
                db.add_all([
                    Table(venue_id=local.id, numero_mesa="990001",
                          electores_habiles=250, status="pending"),
                    Table(venue_id=local.id, numero_mesa="990002",
                          electores_habiles=250, status="pending"),
                ])
                db.commit()
        finally:
            db.close()
        cls.admin = _login()
        db = SessionLocal()
        try:
            # Por nombre, no por «el primero del distrito»: al correr dos
            # archivos juntos comparten engine y otro test siembra su propio
            # local en 040112 (ver PROYECTO.md §10).
            cls.venue_id = (db.query(Venue.id)
                            .filter(Venue.ubigeo == "040112",
                                    Venue.name == "I.E. Prueba Personeros")
                            .first().id)
        finally:
            db.close()

    def test_alta_no_crea_correo_ni_clave(self):
        """El personero es un registro del equipo, no una cuenta de acceso."""
        r = CLIENTE.post("/api/sv/personeros", json=_alta(self.admin),
                         headers=self.admin)
        self.assertEqual(r.status_code, 201, r.text)
        creado = r.json()

        self.assertIsNone(creado["email"])
        self.assertTrue(creado["sin_acceso"])
        self.assertNotIn("contrasena_inicial", creado)
        self.assertNotIn("clave_generada", creado)
        self.assertEqual(creado["rol"], "PERSONERO")
        self.assertEqual(creado["distrito"], "PAUCARPATA")

        db = SessionLocal()
        try:
            usuario = db.query(Usuario).filter(Usuario.dni == DNI).one()
            self.assertEqual(usuario.rol, "PERSONERO")
            self.assertIsNone(usuario.email)
            self.assertIsNone(usuario.password_hash)
            self.assertFalse(usuario.debe_cambiar_clave)
            alcance = [a.ubigeo for a in db.query(UsuarioAlcance)
                       .filter(UsuarioAlcance.usuario_id == usuario.id).all()]
            self.assertEqual(alcance, ["040112"])
        finally:
            db.close()

    def test_dos_personeros_sin_correo_conviven(self):
        """Sin email, el único se quiebra: dos altas seguidas no chocan."""
        uno = CLIENTE.post("/api/sv/personeros", json=_alta(self.admin, dni="47001131"),
                           headers=self.admin)
        dos = CLIENTE.post("/api/sv/personeros", json=_alta(self.admin, dni="47001132"),
                           headers=self.admin)
        self.assertEqual(uno.status_code, 201, uno.text)
        self.assertEqual(dos.status_code, 201, dos.text)
        self.assertIsNone(uno.json()["email"])
        self.assertIsNone(dos.json()["email"])

    def test_alta_con_local_y_mesas_deja_la_asignacion(self):
        alta = CLIENTE.post(
            "/api/sv/personeros",
            json={**_alta(self.admin, dni="47001125"),
                  "venue_id": self.venue_id,
                  "numeros_mesa": ["990001", "990002"]},
            headers=self.admin,
        )
        self.assertEqual(alta.status_code, 201, alta.text)
        creado = alta.json()
        self.assertEqual(creado["mesas_asignadas"], 2)
        self.assertEqual(creado["local"], "I.E. Prueba Personeros")

        db = SessionLocal()
        try:
            usuario = db.query(Usuario).filter(Usuario.dni == "47001125").one()
            numeros = {
                fila[0] for fila in
                db.query(Table.numero_mesa)
                .join(AsignacionPersonero,
                      AsignacionPersonero.mesa_id == Table.id)
                .filter(AsignacionPersonero.usuario_id == usuario.id).all()
            }
            self.assertEqual(numeros, {"990001", "990002"})
        finally:
            db.close()

        # La ficha del registro muestra el local y las mesas concretas.
        registro = CLIENTE.get("/api/sv/personeros/registro", headers=self.admin)
        self.assertEqual(registro.status_code, 200, registro.text)
        ficha = next(p for p in registro.json()["personeros"]
                     if p["usuario_id"] == creado["usuario_id"])
        self.assertEqual(ficha["mesas"], 2)
        self.assertEqual(sorted(ficha["mesas_numeros"]), ["990001", "990002"])
        self.assertEqual(ficha["local"], "I.E. Prueba Personeros")

    def test_dni_duplicado_se_rechaza(self):
        r = CLIENTE.post("/api/sv/personeros",
                         json=_alta(self.admin, dni=DNI), headers=self.admin)
        self.assertEqual(r.status_code, 409, r.text)
        self.assertIn("DNI", r.json()["detail"])

    def test_foto_dni_anverso_aparece_en_el_registro(self):
        alta = CLIENTE.post("/api/sv/personeros",
                            json=_alta(self.admin, dni=DNI_DUP),
                            headers=self.admin)
        self.assertEqual(alta.status_code, 201, alta.text)
        usuario_id = alta.json()["usuario_id"]

        subida = CLIENTE.post(
            f"/api/sv/personeros/{usuario_id}/dni?cara=anverso",
            files={"file": ("dni.jpg", _jpg(), "image/jpeg")},
            headers=self.admin,
        )
        self.assertEqual(subida.status_code, 200, subida.text)
        self.assertTrue(subida.json()["foto_url"].startswith("/storage/personeros_dni/"))

        # El archivo existe en el almacenamiento configurado.
        relativa = subida.json()["foto_url"].replace("/storage/", "", 1)
        self.assertTrue((Path(settings.storage_local_dir) / relativa).is_file())

        registro = CLIENTE.get("/api/sv/personeros/registro", headers=self.admin)
        self.assertEqual(registro.status_code, 200, registro.text)
        ficha = next(p for p in registro.json()["personeros"]
                     if p["usuario_id"] == usuario_id)
        self.assertTrue(ficha["foto_dni_url"])
        self.assertIsNone(ficha["foto_dni_reverso_url"])
        self.assertGreaterEqual(registro.json()["resumen"]["con_foto"], 1)

    def test_archivo_que_no_es_imagen_se_rechaza(self):
        # Alta propia: este test corre antes que el de la foto en orden alfabético.
        alta = CLIENTE.post("/api/sv/personeros",
                            json=_alta(self.admin, dni="47001124"),
                            headers=self.admin)
        self.assertEqual(alta.status_code, 201, alta.text)
        usuario_id = alta.json()["usuario_id"]
        r = CLIENTE.post(
            f"/api/sv/personeros/{usuario_id}/dni?cara=anverso",
            files={"file": ("nota.txt", b"no soy una foto", "text/plain")},
            headers=self.admin,
        )
        self.assertEqual(r.status_code, 400, r.text)

    def test_personero_no_puede_registrar_a_otros(self):
        # Cuenta demo de personero sembrada por seed_auth.
        suyo = _login("personero.paucarpata@computoarequipa.gob.pe",
                      "Personero.Paucarpata2026")
        r = CLIENTE.post("/api/sv/personeros",
                         json=_alta(suyo, dni="47001199"), headers=suyo)
        self.assertEqual(r.status_code, 403, r.text)


class TestGestionPersonero(unittest.TestCase):
    """Editar y eliminar una cuenta ya creada.

    La regla que se fija aquí es la del borrado: si la cuenta tiene check-ins,
    el servidor se niega, porque esos registros son la prueba de que la persona
    estuvo en la mesa el día de la elección y no se recuperan después. En ese
    caso el camino es desactivar.
    """

    @classmethod
    def setUpClass(cls):
        # Este módulo puede correr solo o después de otro: la base y el local
        # se crean aquí, con mesas propias (992xxx) para no chocar con el
        # resto de clases del archivo.
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        try:
            if db.query(SvProceso).count() == 0:
                db.add(SvProceso(
                    codigo="ERM2026-SV-TEST-PRS",
                    nombre="Segunda Elección Regional 2026 — prueba de personeros",
                    tipo="REGIONAL", vuelta=2,
                    ambito_ubigeo="040000", ambito_nombre="Arequipa",
                    estado="EN_CURSO", modo="DEMO",
                ))
                db.commit()
            if (db.query(Venue)
                    .filter(Venue.name == "I.E. Gestión Personeros").count() == 0):
                local = Venue(name="I.E. Gestión Personeros", sector="B",
                              latitude=-16.41, longitude=-71.51, ubigeo="040112")
                db.add(local)
                db.flush()
                db.add_all([
                    Table(venue_id=local.id, numero_mesa="992001",
                          electores_habiles=250, status="pending"),
                    Table(venue_id=local.id, numero_mesa="992002",
                          electores_habiles=250, status="pending"),
                ])
                db.commit()
        finally:
            db.close()

    def setUp(self):
        self.admin = _login()

    def _crear(self, dni: str) -> dict:
        r = CLIENTE.post("/api/sv/personeros", json=_alta(self.admin, dni=dni),
                         headers=self.admin)
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def _asignar(self, usuario_id: int, numero_mesa: str,
                 con_checkin: bool = False) -> None:
        db = SessionLocal()
        try:
            mesa = db.query(Table).filter(Table.numero_mesa == numero_mesa).one()
            asignacion = AsignacionPersonero(
                usuario_id=usuario_id, mesa_id=mesa.id, tipo="TITULAR",
                estado="ASIGNADO")
            db.add(asignacion)
            db.flush()
            if con_checkin:
                db.add(CheckinPersonero(
                    asignacion_id=asignacion.id, latitud=-16.4, longitud=-71.5,
                    dentro_de_radio=True, distancia_m=12.0))
            db.commit()
        finally:
            db.close()

    def test_editar_corrige_nombre_telefono_y_estado(self):
        creado = self._crear("47110001")
        r = CLIENTE.patch(
            f"/api/sv/personeros/{creado['usuario_id']}",
            json={"nombres": "  Rosa Elena ", "apellidos": "Delgado Vela",
                  "telefono": " 959888777 ", "activo": False},
            headers=self.admin,
        )
        self.assertEqual(r.status_code, 200, r.text)
        cuerpo = r.json()
        self.assertEqual(cuerpo["nombre"], "Rosa Elena Delgado Vela")
        self.assertEqual(cuerpo["telefono"], "959888777")
        self.assertFalse(cuerpo["activo"])

        # La ficha del registro es lo que se ve en pantalla: tiene que coincidir.
        registro = CLIENTE.get("/api/sv/personeros/registro",
                               headers=self.admin).json()
        ficha = next(p for p in registro["personeros"]
                     if p["usuario_id"] == creado["usuario_id"])
        self.assertEqual(ficha["nombres"], "Rosa Elena")
        self.assertEqual(ficha["apellidos"], "Delgado Vela")
        self.assertFalse(ficha["activo"])

    def test_editar_solo_un_campo_no_borra_los_demas(self):
        creado = self._crear("47110002")
        r = CLIENTE.patch(f"/api/sv/personeros/{creado['usuario_id']}",
                          json={"telefono": "959000111"}, headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["nombre"], "María Quispe Prueba")
        self.assertTrue(r.json()["activo"])

    def test_eliminar_sin_checkins_libera_las_mesas(self):
        creado = self._crear("47110003")
        self._asignar(creado["usuario_id"], "992001")

        r = CLIENTE.delete(f"/api/sv/personeros/{creado['usuario_id']}",
                           headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["mesas_liberadas"], 1)

        db = SessionLocal()
        try:
            self.assertIsNone(db.get(Usuario, creado["usuario_id"]))
            self.assertEqual(
                db.query(AsignacionPersonero)
                .filter(AsignacionPersonero.usuario_id == creado["usuario_id"])
                .count(), 0)
            self.assertEqual(
                db.query(UsuarioAlcance)
                .filter(UsuarioAlcance.usuario_id == creado["usuario_id"])
                .count(), 0)
        finally:
            db.close()

    def test_eliminar_con_checkins_se_niega_y_la_cuenta_sigue(self):
        creado = self._crear("47110004")
        self._asignar(creado["usuario_id"], "992002", con_checkin=True)

        r = CLIENTE.delete(f"/api/sv/personeros/{creado['usuario_id']}",
                           headers=self.admin)
        self.assertEqual(r.status_code, 409, r.text)
        self.assertIn("check-in", r.json()["detail"])

        db = SessionLocal()
        try:
            self.assertIsNotNone(db.get(Usuario, creado["usuario_id"]))
        finally:
            db.close()

        # Y desactivar sí se permite: es la salida que el mensaje propone.
        r = CLIENTE.patch(f"/api/sv/personeros/{creado['usuario_id']}",
                          json={"activo": False}, headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertFalse(r.json()["activo"])

    def test_personero_no_puede_editar_ni_eliminar(self):
        creado = self._crear("47110005")
        suyo = _login("personero.paucarpata@computoarequipa.gob.pe",
                      "Personero.Paucarpata2026")
        editar = CLIENTE.patch(f"/api/sv/personeros/{creado['usuario_id']}",
                               json={"telefono": "959000000"}, headers=suyo)
        self.assertEqual(editar.status_code, 403, editar.text)
        borrar = CLIENTE.delete(f"/api/sv/personeros/{creado['usuario_id']}",
                                headers=suyo)
        self.assertEqual(borrar.status_code, 403, borrar.text)

    def test_editar_un_usuario_que_no_es_personero_da_404(self):
        r = CLIENTE.patch("/api/sv/personeros/1", json={"telefono": "959000000"},
                          headers=self.admin)
        self.assertEqual(r.status_code, 404, r.text)

    # ------------------------------------------------------------------
    # El destino también se corrige: el alta se hace en la puerta y el
    # colegio o los números de mesa salen mal.
    # ------------------------------------------------------------------
    def _venue(self) -> int:
        db = SessionLocal()
        try:
            return (db.query(Venue)
                    .filter(Venue.name == "I.E. Gestión Personeros").one().id)
        finally:
            db.close()

    def _mesas_de(self, usuario_id: int) -> list[str]:
        db = SessionLocal()
        try:
            return sorted(
                fila.numero_mesa
                for fila in db.query(Table.numero_mesa)
                .join(AsignacionPersonero,
                      AsignacionPersonero.mesa_id == Table.id)
                .filter(AsignacionPersonero.usuario_id == usuario_id)
                .all())
        finally:
            db.close()

    def test_editar_reemplaza_las_mesas(self):
        creado = self._crear("47110006")
        self._asignar(creado["usuario_id"], "992001")
        self.assertEqual(self._mesas_de(creado["usuario_id"]), ["992001"])

        r = CLIENTE.patch(
            f"/api/sv/personeros/{creado['usuario_id']}",
            json={"venue_id": self._venue(), "mesas": ["992002"]},
            headers=self.admin,
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["mesas_asignadas"], 1)
        self.assertEqual(self._mesas_de(creado["usuario_id"]), ["992002"])

    def test_editar_deja_al_personero_sin_mesas(self):
        creado = self._crear("47110007")
        self._asignar(creado["usuario_id"], "992001")

        r = CLIENTE.patch(
            f"/api/sv/personeros/{creado['usuario_id']}",
            json={"venue_id": self._venue(), "mesas": []},
            headers=self.admin,
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["mesas_asignadas"], 0)
        self.assertEqual(self._mesas_de(creado["usuario_id"]), [])

    def test_editar_sin_mesas_no_toca_el_destino(self):
        creado = self._crear("47110008")
        self._asignar(creado["usuario_id"], "992002")

        r = CLIENTE.patch(f"/api/sv/personeros/{creado['usuario_id']}",
                          json={"telefono": "959333444"}, headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIsNone(r.json()["mesas_asignadas"])
        self.assertEqual(self._mesas_de(creado["usuario_id"]), ["992002"])

    def test_editar_rechaza_una_mesa_que_no_es_del_local(self):
        creado = self._crear("47110009")

        r = CLIENTE.patch(
            f"/api/sv/personeros/{creado['usuario_id']}",
            json={"venue_id": self._venue(), "mesas": ["999999"]},
            headers=self.admin,
        )
        self.assertEqual(r.status_code, 422, r.text)
        self.assertIn("999999", r.json()["detail"])
        self.assertEqual(self._mesas_de(creado["usuario_id"]), [])

    def test_editar_mesas_con_checkin_se_niega(self):
        creado = self._crear("47110010")
        self._asignar(creado["usuario_id"], "992001", con_checkin=True)

        r = CLIENTE.patch(
            f"/api/sv/personeros/{creado['usuario_id']}",
            json={"venue_id": self._venue(), "mesas": ["992002"]},
            headers=self.admin,
        )
        self.assertEqual(r.status_code, 409, r.text)
        self.assertIn("check-in", r.json()["detail"])
        # La mesa con evidencia sigue donde estaba.
        self.assertEqual(self._mesas_de(creado["usuario_id"]), ["992001"])


class TestMoverPersoneroDeDistrito(unittest.TestCase):
    """Mover a un personero a un colegio de otro distrito.

    Es el caso de la jornada: una mesa se cae y hay que mandar a alguien al
    distrito de al lado. El colegio nuevo arrastra el alcance del personero;
    si el alcance se quedara en el distrito viejo, la ficha desaparecería del
    registro del coordinador que lo movió y no habría forma de moverlo otra vez.
    """

    # Distritos propios: 040112 y 040105 ya los usan las clases de arriba.
    ORIGEN = "040112"       # el personero nace acá (sin local)
    DESTINO = "040113"      # y se muda acá
    LOCAL = "I.E. Otro Distrito"
    MESAS = ["993001", "993002"]

    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(bind=engine)
        cls.admin = _login()
        db = SessionLocal()
        try:
            if db.query(SvProceso).count() == 0:
                db.add(SvProceso(
                    codigo="ERM2026-SV-TEST-MOV",
                    nombre="Segunda Elección Regional 2026 — prueba de traslado",
                    tipo="REGIONAL", vuelta=2,
                    ambito_ubigeo="040000", ambito_nombre="Arequipa",
                    estado="EN_CURSO", modo="DEMO",
                ))
                db.commit()

            if (db.query(Venue)
                    .filter(Venue.name == cls.LOCAL).count() == 0):
                local = Venue(name=cls.LOCAL, sector="A",
                              latitude=-16.42, longitude=-71.53,
                              ubigeo=cls.DESTINO)
                db.add(local)
                db.flush()
                db.add_all([
                    Table(venue_id=local.id, numero_mesa=n,
                          electores_habiles=250, status="pending")
                    for n in cls.MESAS
                ])
                db.commit()
        finally:
            db.close()

    def _crear(self, dni: str) -> dict:
        r = CLIENTE.post("/api/sv/personeros",
                         json=_alta(self.admin, dni=dni, ubigeo=self.ORIGEN),
                         headers=self.admin)
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def _venue(self) -> int:
        db = SessionLocal()
        try:
            return db.query(Venue).filter(Venue.name == self.LOCAL).one().id
        finally:
            db.close()

    def _alcance(self, usuario_id: int) -> list[str]:
        db = SessionLocal()
        try:
            return sorted(a.ubigeo for a in
                          db.query(UsuarioAlcance)
                          .filter(UsuarioAlcance.usuario_id == usuario_id).all())
        finally:
            db.close()

    def _mesas_de(self, usuario_id: int) -> list[str]:
        db = SessionLocal()
        try:
            return sorted(
                fila.numero_mesa
                for fila in db.query(Table.numero_mesa)
                .join(AsignacionPersonero,
                      AsignacionPersonero.mesa_id == Table.id)
                .filter(AsignacionPersonero.usuario_id == usuario_id).all()
            )
        finally:
            db.close()

    def test_mover_a_otro_distrito_arrastra_alcance_y_mesas(self):
        creado = self._crear("47220001")
        self.assertEqual(self._alcance(creado["usuario_id"]), [self.ORIGEN])

        r = CLIENTE.patch(
            f"/api/sv/personeros/{creado['usuario_id']}",
            json={"ubigeo": self.DESTINO, "venue_id": self._venue(),
                  "mesas": [self.MESAS[0]]},
            headers=self.admin,
        )
        self.assertEqual(r.status_code, 200, r.text)
        cuerpo = r.json()
        self.assertEqual(cuerpo["mesas_asignadas"], 1)
        self.assertEqual(cuerpo["ubigeo"], self.DESTINO)

        # Una sola fila de alcance: se muda, no se acumula.
        self.assertEqual(self._alcance(creado["usuario_id"]), [self.DESTINO])
        self.assertEqual(self._mesas_de(creado["usuario_id"]), [self.MESAS[0]])

        registro = CLIENTE.get("/api/sv/personeros/registro",
                               headers=self.admin).json()
        ficha = next(p for p in registro["personeros"]
                     if p["usuario_id"] == creado["usuario_id"])
        self.assertEqual(ficha["ubigeo"], self.DESTINO)
        self.assertEqual(ficha["venue_id"], self._venue())
        self.assertEqual(ficha["mesas_numeros"], [self.MESAS[0]])

    def test_un_local_de_otro_distrito_no_se_acepta(self):
        creado = self._crear("47220002")

        # El local es del distrito de destino, pero el editor dice otro.
        r = CLIENTE.patch(
            f"/api/sv/personeros/{creado['usuario_id']}",
            json={"ubigeo": self.ORIGEN, "venue_id": self._venue(),
                  "mesas": [self.MESAS[0]]},
            headers=self.admin,
        )
        self.assertEqual(r.status_code, 422, r.text)
        self.assertIn("distrito", r.json()["detail"].lower())
        # Nadie se movió a medias.
        self.assertEqual(self._alcance(creado["usuario_id"]), [self.ORIGEN])
        self.assertEqual(self._mesas_de(creado["usuario_id"]), [])

    def test_sin_ubigeo_el_local_sigue_atado_al_distrito_del_personero(self):
        creado = self._crear("47220003")

        r = CLIENTE.patch(
            f"/api/sv/personeros/{creado['usuario_id']}",
            json={"venue_id": self._venue(), "mesas": [self.MESAS[0]]},
            headers=self.admin,
        )
        self.assertEqual(r.status_code, 422, r.text)
        self.assertEqual(self._alcance(creado["usuario_id"]), [self.ORIGEN])

    def test_un_responsable_no_se_lleva_personeros_de_su_distrito(self):
        creado = self._crear("47220004")
        distrital = _login("resp.paucarpata@computoarequipa.gob.pe",
                           "Distrital.Paucarpata2026")

        r = CLIENTE.patch(
            f"/api/sv/personeros/{creado['usuario_id']}",
            json={"ubigeo": self.DESTINO, "venue_id": self._venue(),
                  "mesas": [self.MESAS[0]]},
            headers=distrital,
        )
        self.assertEqual(r.status_code, 403, r.text)
        self.assertEqual(self._alcance(creado["usuario_id"]), [self.ORIGEN])
        self.assertEqual(self._mesas_de(creado["usuario_id"]), [])


class TestCoordinadorDeLocal(unittest.TestCase):
    """El colegio tiene su propio coordinador, y el personero lo hereda.

    El coordinador del distrito no siempre es el que abre el local: en la
    jornada responde alguien por esa IE. Por eso el coordinador cuelga del
    local y no del personero —se asigna una vez y lo comparten todos los de la
    misma IE— y la ficha lo muestra aunque nadie lo haya elegido. Además de las
    cuentas de coordinación, cualquier personero activo del distrito puede
    quedar a cargo, tenga o no mesas en ese local.
    """

    UBIGEO = "040114"       # propio de esta clase
    OTRO = "040112"         # distrito ajeno, para el rechazo por alcance
    LOCAL = "I.E. Coordinador Propio"
    MESAS = ["994001", "994002"]

    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(bind=engine)
        cls.admin = _login()
        db = SessionLocal()
        try:
            if (db.query(Venue).filter(Venue.name == cls.LOCAL).count() == 0):
                local = Venue(name=cls.LOCAL, sector="C",
                              latitude=-16.43, longitude=-71.54,
                              ubigeo=cls.UBIGEO)
                db.add(local)
                db.flush()
                db.add_all([
                    Table(venue_id=local.id, numero_mesa=n,
                          electores_habiles=250, status="pending")
                    for n in cls.MESAS
                ])
                db.commit()

            # Un personero del local: también puede quedar a cargo del colegio.
            if not db.query(Usuario).filter(Usuario.dni == "47330003").count():
                local = db.query(Venue).filter(Venue.name == cls.LOCAL).one()
                personero = Usuario(
                    email=None, dni="47330003", nombres="Elmer",
                    apellidos="Personero Coordinador", telefono="959333444",
                    rol="PERSONERO", password_hash=None,
                    debe_cambiar_clave=False, activo=True,
                )
                db.add(personero)
                db.flush()
                db.add(UsuarioAlcance(usuario_id=personero.id,
                                      ubigeo=cls.UBIGEO))
                mesa = (db.query(Table)
                        .filter(Table.venue_id == local.id,
                                Table.numero_mesa == cls.MESAS[0]).one())
                db.add(AsignacionPersonero(
                    usuario_id=personero.id, mesa_id=mesa.id, tipo="TITULAR",
                    estado="ASIGNADO", notas="Prueba de coordinador de local"))
                db.commit()

            # Un personero del distrito sin local ni mesas: también debe salir
            # en el desplegable, porque puede coordinar un colegio igual.
            if not db.query(Usuario).filter(Usuario.dni == "47330005").count():
                sin_local = Usuario(
                    email=None, dni="47330005", nombres="Rosa",
                    apellidos="Personero Sin Local", telefono="959555666",
                    rol="PERSONERO", password_hash=None,
                    debe_cambiar_clave=False, activo=True,
                )
                db.add(sin_local)
                db.flush()
                db.add(UsuarioAlcance(usuario_id=sin_local.id,
                                      ubigeo=cls.UBIGEO))
                db.commit()

            # Dos coordinadores: el del distrito del local y uno de otro
            # distrito, para comprobar que no se puede poner al ajeno.
            for correo, dni, nombres, ubigeo in (
                ("coord.local@computoarequipa.gob.pe", "47330001",
                 "Nélida", cls.UBIGEO),
                ("coord.ajeno@computoarequipa.gob.pe", "47330002",
                 "Próspero", cls.OTRO),
            ):
                if db.query(Usuario).filter(Usuario.dni == dni).count():
                    continue
                cuenta = Usuario(email=correo, dni=dni, nombres=nombres,
                                 apellidos="Coordinación Prueba",
                                 password_hash=hash_password("Prueba.2026"),
                                 rol="COORD_LOCAL", activo=True)
                db.add(cuenta)
                db.flush()
                db.add(UsuarioAlcance(usuario_id=cuenta.id, ubigeo=ubigeo))
                db.commit()
        finally:
            db.close()

    def _cuenta(self, dni: str) -> Usuario:
        db = SessionLocal()
        try:
            return db.query(Usuario).filter(Usuario.dni == dni).one()
        finally:
            db.close()

    def _venue(self) -> int:
        db = SessionLocal()
        try:
            return db.query(Venue).filter(Venue.name == self.LOCAL).one().id
        finally:
            db.close()

    def _local_en_cobertura(self) -> dict:
        r = CLIENTE.get("/api/sv/personeros/mesas",
                        params={"ubigeo": self.UBIGEO, "solo_faltan": "false",
                                "page_size": 200},
                        headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        return next(l for l in r.json()["locales"] if l["local"] == self.LOCAL)

    def _ficha(self, usuario_id: int) -> dict:
        registro = CLIENTE.get("/api/sv/personeros/registro",
                               headers=self.admin).json()
        return next(p for p in registro["personeros"]
                    if p["usuario_id"] == usuario_id)

    def test_asignar_coordinador_al_colegio(self):
        coord = self._cuenta("47330001")
        r = CLIENTE.patch(f"/api/sv/locales/{self._venue()}/coordinador",
                          json={"usuario_id": coord.id}, headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["coordinador"]["usuario_id"], coord.id)

        # La lista de mesas del distrito lo trae con el local: es el teléfono
        # al que se llama si el personero no aparece.
        local = self._local_en_cobertura()
        self.assertEqual(local["coordinador"]["nombre"],
                         "Nélida Coordinación Prueba")
        self.assertEqual(local["coordinador"]["rol"], "COORD_LOCAL")

    def test_la_ficha_del_personero_hereda_el_coordinador(self):
        coord = self._cuenta("47330001")
        CLIENTE.patch(f"/api/sv/locales/{self._venue()}/coordinador",
                      json={"usuario_id": coord.id}, headers=self.admin)
        alta = CLIENTE.post(
            "/api/sv/personeros",
            json={**_alta(self.admin, dni="47330011", ubigeo=self.UBIGEO),
                  "venue_id": self._venue(), "numeros_mesa": [self.MESAS[0]]},
            headers=self.admin)
        self.assertEqual(alta.status_code, 201, alta.text)

        ficha = self._ficha(alta.json()["usuario_id"])
        self.assertEqual(ficha["coordinador_local"]["usuario_id"], coord.id)
        self.assertEqual(ficha["coordinador_local"]["nombre"],
                         "Nélida Coordinación Prueba")

    def test_padron_de_colegios_trae_coordinador_y_resumen(self):
        """La pestaña de coordinadores parte del local, no de la cuenta.

        Un colegio sin coordinador debe poder contarse y filtrarse; con
        coordinador, la fila trae su nombre, sus personeros activos y sus mesas
        del padrón.
        """
        coord = self._cuenta("47330001")
        CLIENTE.patch(f"/api/sv/locales/{self._venue()}/coordinador",
                      json={"usuario_id": coord.id}, headers=self.admin)

        r = CLIENTE.get("/api/sv/locales",
                        params={"ubigeo": self.UBIGEO, "page_size": 100},
                        headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        datos = r.json()
        local = next(l for l in datos["locales"]
                     if l["venue_id"] == self._venue())
        self.assertEqual(local["local"], self.LOCAL)
        self.assertEqual(local["coordinador"]["usuario_id"], coord.id)
        self.assertEqual(local["mesas"], len(self.MESAS))
        self.assertGreaterEqual(local["personeros"], 1)
        self.assertEqual(
            datos["resumen"]["con_coordinador"]
            + datos["resumen"]["sin_coordinador"],
            datos["resumen"]["locales"])

    def test_filtro_sin_coordinador_deja_solo_colegios_vacios(self):
        r = CLIENTE.get("/api/sv/locales",
                        params={"ubigeo": self.UBIGEO, "sin_coordinador": "true",
                                "page_size": 100},
                        headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        for local in r.json()["locales"]:
            self.assertIsNone(local["coordinador"])

    def test_quitar_el_coordinador_deja_el_colegio_sin_nadie(self):
        coord = self._cuenta("47330001")
        CLIENTE.patch(f"/api/sv/locales/{self._venue()}/coordinador",
                      json={"usuario_id": coord.id}, headers=self.admin)

        r = CLIENTE.patch(f"/api/sv/locales/{self._venue()}/coordinador",
                          json={"usuario_id": None}, headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIsNone(r.json()["coordinador"])
        self.assertIsNone(self._local_en_cobertura()["coordinador"])

    def test_una_cuenta_sin_rol_de_coordinacion_se_rechaza(self):
        digitador = self._cuenta("40000009")     # DIGITADOR_GLOBAL demo
        r = CLIENTE.patch(f"/api/sv/locales/{self._venue()}/coordinador",
                          json={"usuario_id": digitador.id}, headers=self.admin)
        self.assertEqual(r.status_code, 422, r.text)
        self.assertIn("no puede coordinar", r.json()["detail"])

    def test_un_personero_del_local_puede_ser_coordinador(self):
        """El que abre la puerta puede ser el que responde por el colegio."""
        personero = self._cuenta("47330003")
        r = CLIENTE.patch(f"/api/sv/locales/{self._venue()}/coordinador",
                          json={"usuario_id": personero.id}, headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["coordinador"]["usuario_id"], personero.id)
        self.assertEqual(r.json()["coordinador"]["rol"], "PERSONERO")

        local = self._local_en_cobertura()
        self.assertEqual(local["coordinador"]["nombre"],
                         "Elmer Personero Coordinador")
        self.assertEqual(local["coordinador"]["rol"], "PERSONERO")

    def test_eliminar_al_personero_libera_el_colegio(self):
        """Sin FK en SQLite, el borrado tiene que limpiar `coordinador_id`."""
        alta = CLIENTE.post(
            "/api/sv/personeros",
            json=_alta(self.admin, dni="47330004", ubigeo=self.UBIGEO),
            headers=self.admin)
        self.assertEqual(alta.status_code, 201, alta.text)
        personero_id = alta.json()["usuario_id"]

        r = CLIENTE.patch(f"/api/sv/locales/{self._venue()}/coordinador",
                          json={"usuario_id": personero_id}, headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)

        r = CLIENTE.delete(f"/api/sv/personeros/{personero_id}",
                           headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIsNone(self._local_en_cobertura()["coordinador"])

    def test_un_coordinador_de_otro_distrito_se_rechaza(self):
        ajeno = self._cuenta("47330002")
        r = CLIENTE.patch(f"/api/sv/locales/{self._venue()}/coordinador",
                          json={"usuario_id": ajeno.id}, headers=self.admin)
        self.assertEqual(r.status_code, 422, r.text)
        self.assertIn("alcance", r.json()["detail"])
        self.assertIsNone(self._local_en_cobertura()["coordinador"])

    def test_candidatos_son_solo_los_del_distrito(self):
        r = CLIENTE.get("/api/sv/locales/coordinadores",
                        params={"ubigeo": self.UBIGEO}, headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        dnis = {c["nombre"] for c in r.json()["coordinadores"]}
        self.assertIn("Nélida Coordinación Prueba", dnis)
        self.assertNotIn("Próspero Coordinación Prueba", dnis)

    def test_los_personeros_del_distrito_son_candidatos(self):
        r = CLIENTE.get(
            "/api/sv/locales/coordinadores",
            params={"ubigeo": self.UBIGEO, "venue_id": self._venue()},
            headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        candidatos = r.json()["coordinadores"]
        nombres = {c["nombre"] for c in candidatos}
        self.assertIn("Nélida Coordinación Prueba", nombres)
        self.assertIn("Elmer Personero Coordinador", nombres)
        # También el personero sin local ni mesas: puede coordinar igual.
        self.assertIn("Rosa Personero Sin Local", nombres)
        self.assertNotIn("Abel Cáceres Puma", nombres)   # otro distrito

        por_nombre = {c["nombre"]: c for c in candidatos}
        self.assertEqual(por_nombre["Elmer Personero Coordinador"]["local"],
                         self.LOCAL)
        self.assertIsNone(por_nombre["Rosa Personero Sin Local"]["local"])
        self.assertIn("PERSONERO", {c["rol"] for c in candidatos})

        # Sin `venue_id` no se listan todos los personeros del distrito: la
        # lista de candidatos sigue siendo la de coordinación.
        sin_local = CLIENTE.get("/api/sv/locales/coordinadores",
                                params={"ubigeo": self.UBIGEO},
                                headers=self.admin)
        self.assertEqual(sin_local.status_code, 200, sin_local.text)
        self.assertNotIn(
            "PERSONERO",
            {c["rol"] for c in sin_local.json()["coordinadores"]})

    def test_un_responsable_no_asigna_fuera_de_su_distrito(self):
        distrital = _login("resp.paucarpata@computoarequipa.gob.pe",
                           "Distrital.Paucarpata2026")
        coord = self._cuenta("47330001")
        r = CLIENTE.patch(f"/api/sv/locales/{self._venue()}/coordinador",
                          json={"usuario_id": coord.id}, headers=distrital)
        self.assertEqual(r.status_code, 403, r.text)


class TestMesasSinPersonero(unittest.TestCase):
    """`/api/sv/personeros/mesas`: el último escalón del embudo.

    El mapa dice en qué distrito falta gente; este endpoint dice en qué mesa.
    Se comprueba que respeta la cobertura (una mesa asignada deja de faltar),
    que ordena por local y número de mesa —así se camina un colegio— y que
    `solo_faltan=false` devuelve también las cubiertas con quién las cubre.
    """

    # Distrito propio: 040112 lo usa la clase de arriba para su local.
    UBIGEO = "040105"
    LOCAL = "I.E. Mesas Sin Personero"
    MESAS = ["991001", "991002", "991003"]

    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(bind=engine)
        cls.admin = _login()
        db = SessionLocal()
        try:
            if db.query(SvProceso).count() == 0:
                db.add(SvProceso(
                    codigo="ERM2026-SV-TEST-MES",
                    nombre="Segunda Elección Regional 2026 — prueba de mesas",
                    tipo="REGIONAL", vuelta=2,
                    ambito_ubigeo="040000", ambito_nombre="Arequipa",
                    estado="EN_CURSO", modo="DEMO",
                ))
                db.commit()

            local = Venue(name=cls.LOCAL, sector="B",
                          latitude=-16.41, longitude=-71.51, ubigeo=cls.UBIGEO)
            db.add(local)
            db.flush()
            mesas = [
                Table(venue_id=local.id, numero_mesa=n,
                      electores_habiles=250, status="pending")
                for n in cls.MESAS
            ]
            db.add_all(mesas)
            db.flush()

            # Un personero que cubre la tercera mesa: tiene que desaparecer del
            # listado de faltantes y aparecer —con nombre— al pedir todas.
            personero = Usuario(
                email="personero.mesas@computoarequipa.gob.pe",
                dni="47001500", nombres="Rosa", apellidos="Mamani Cobertura",
                password_hash="x", rol="PERSONERO", activo=True,
            )
            db.add(personero)
            db.flush()
            db.add(AsignacionPersonero(
                usuario_id=personero.id, mesa_id=mesas[2].id,
                tipo="TITULAR", estado="ASIGNADO",
            ))
            db.commit()
        finally:
            db.close()

    def _listar(self, **params) -> dict:
        r = CLIENTE.get("/api/sv/personeros/mesas", params=params,
                        headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def _numeros(self, datos: dict) -> set[str]:
        return {m["numero_mesa"] for l in datos["locales"] for m in l["items"]}

    def test_faltantes_del_distrito_excluye_las_cubiertas(self):
        datos = self._listar(ubigeo=self.UBIGEO, page_size=200)
        numeros = self._numeros(datos)

        self.assertIn("991001", numeros)
        self.assertIn("991002", numeros)
        self.assertNotIn("991003", numeros, "la mesa asignada no puede faltar")

    def test_totales_del_local_suman_el_distrito(self):
        """El bug reportado: la cabecera del local contaba sólo lo cargado en
        pantalla, así que los números no sumaban el distrito."""
        datos = self._listar(ubigeo=self.UBIGEO, solo_faltan="false", page_size=200)

        self.assertEqual(sum(l["mesas"] for l in datos["locales"]), datos["mesas"])
        self.assertEqual(sum(l["faltan"] for l in datos["locales"]), datos["faltan"])
        self.assertEqual(datos["mesas"] - datos["cubiertas"], datos["faltan"])

        local = next(l for l in datos["locales"] if l["local"] == self.LOCAL)
        self.assertEqual(local["mesas"], 3)
        self.assertEqual(local["cubiertas"], 1)
        self.assertEqual(local["faltan"], 2)

        # Con «sólo faltan» el local baja a dos filas pero conserva el total.
        solo = self._listar(ubigeo=self.UBIGEO)
        recortado = next(l for l in solo["locales"] if l["local"] == self.LOCAL)
        self.assertEqual(recortado["mesas"], 3)
        self.assertEqual(recortado["faltan"], 2)
        self.assertEqual(len(recortado["items"]), 2)

    def test_orden_por_faltante_y_luego_por_local(self):
        locales = self._listar(ubigeo=self.UBIGEO, solo_faltan="false",
                               page_size=200)["locales"]
        claves = [(-l["faltan"], l["local"].lower()) for l in locales]
        self.assertEqual(claves, sorted(claves))
        for l in locales:
            numeros = [m["numero_mesa"] for m in l["items"]]
            self.assertEqual(numeros, sorted(numeros))

    def test_todas_las_mesas_traen_quien_las_cubre(self):
        datos = self._listar(ubigeo=self.UBIGEO, solo_faltan="false", page_size=200)
        local = next(l for l in datos["locales"] if l["local"] == self.LOCAL)
        cubierta = next(m for m in local["items"] if m["numero_mesa"] == "991003")
        self.assertTrue(cubierta["cubierta"])
        self.assertEqual(cubierta["personero"], "Rosa Mamani Cobertura")
        self.assertEqual(local["distrito"], "CHARACATO")

        faltante = next(m for m in local["items"] if m["numero_mesa"] == "991001")
        self.assertFalse(faltante["cubierta"])
        self.assertIsNone(faltante["personero"])

    def test_busqueda_por_numero_de_mesa(self):
        datos = self._listar(ubigeo=self.UBIGEO, q="991002")
        self.assertEqual(self._numeros(datos), {"991002"})
        # Con búsqueda, el ámbito es lo buscado: los totales también se acotan,
        # y siguen sumando entre locales y ámbito.
        self.assertEqual(datos["mesas"], 1)
        self.assertEqual(sum(l["mesas"] for l in datos["locales"]), datos["mesas"])

    def test_paginacion_por_local_no_parte_el_colegio(self):
        # page_size=1: una página = un local completo, con sus tres mesas.
        primera = self._listar(ubigeo=self.UBIGEO, solo_faltan="false", page=1,
                               page_size=1)
        self.assertEqual(primera["page_size"], 1)
        self.assertEqual(len(primera["locales"]), 1)
        self.assertEqual(len(primera["locales"][0]["items"]),
                         primera["locales"][0]["mesas"])
        self.assertEqual(primera["paginas"], primera["total"])

    def test_personero_no_ve_la_cobertura(self):
        suyo = _login("personero.paucarpata@computoarequipa.gob.pe",
                      "Personero.Paucarpata2026")
        r = CLIENTE.get("/api/sv/personeros/mesas", params={"ubigeo": self.UBIGEO},
                        headers=suyo)
        self.assertEqual(r.status_code, 403, r.text)


class _Respuesta:
    """Respuesta mínima de httpx para no salir a la red en los tests."""

    def __init__(self, status_code: int = 200, payload=None):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        if self._payload is None:
            raise ValueError("sin JSON")
        return self._payload


def _ajustes(**cambios) -> SimpleNamespace:
    base = {
        "dni_api_fuentes": "",          # por defecto sólo el de pago
        "dni_api_url": "https://proveedor.test/dni/{dni}",
        "dni_api_token": "token-de-prueba",
        "dni_api_timeout": 1.0,
        "dni_api_token_header": "Authorization",
        "dni_api_token_prefix": "Bearer",
    }
    base.update(cambios)
    return SimpleNamespace(**base)


class TestConsultaDni(unittest.TestCase):
    """La consulta del nombre nunca inventa identidades ni rompe el alta.

    El sistema no tiene padrón de ciudadanos: el nombre sale de un proveedor
    externo que puede no estar configurado, no existir el DNI o estar caído.
    Los tres casos tienen que dejar el alta utilizable (escribir a mano).
    """

    DNI_PRUEBA = "47998877"

    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(bind=engine)
        cls.admin = _login()
        db = SessionLocal()
        try:
            if (db.query(Usuario)
                    .filter(Usuario.email == "personero.consulta@computoarequipa.gob.pe")
                    .count() == 0):
                db.add(Usuario(
                    email="personero.consulta@computoarequipa.gob.pe",
                    dni="47998800", nombres="Sin", apellidos="Permiso",
                    password_hash=hash_password("Prs.Prueba.2026"),
                    rol="PERSONERO", activo=True, debe_cambiar_clave=False))
                db.commit()
        finally:
            db.close()
        cls.personero = _login("personero.consulta@computoarequipa.gob.pe",
                               "Prs.Prueba.2026")

    def setUp(self):
        svc_dni.limpiar_cache()

    def _consultar(self, dni: str, cabeceras: dict | None = None):
        return CLIENTE.get(f"/api/sv/personeros/consulta-dni?dni={dni}",
                           headers=cabeceras or self.admin)

    def test_sin_proveedor_configurado_no_inventa(self):
        with patch.object(svc_dni, "settings",
                          _ajustes(dni_api_token="", dni_api_fuentes="")):
            r = self._consultar(self.DNI_PRUEBA)
        self.assertEqual(r.status_code, 200, r.text)
        cuerpo = r.json()
        self.assertFalse(cuerpo["disponible"])
        self.assertEqual(cuerpo["motivo"], "sin_proveedor")
        self.assertIsNone(cuerpo["nombres"])
        self.assertIsNone(cuerpo["apellidos"])

    def test_normaliza_la_forma_de_apiperu(self):
        payload = {"success": True, "data": {
            "nombres": "Rosa  María",
            "apellido_paterno": "Delgado",
            "apellido_materno": "Vela",
        }}
        with patch.object(svc_dni, "settings", _ajustes()), \
                patch.object(svc_dni.httpx, "get",
                             return_value=_Respuesta(200, payload)) as pedido:
            r = self._consultar(self.DNI_PRUEBA)
        self.assertEqual(r.status_code, 200, r.text)
        cuerpo = r.json()
        self.assertTrue(cuerpo["disponible"])
        self.assertEqual(cuerpo["nombres"], "Rosa María")
        self.assertEqual(cuerpo["apellidos"], "Delgado Vela")
        self.assertEqual(
            pedido.call_args.kwargs["headers"]["Authorization"],
            "Bearer token-de-prueba")

    def test_normaliza_el_nombre_completo(self):
        payload = {"data": {"nombre_completo": "QUISPE MAMANI JULIA"}}
        with patch.object(svc_dni, "settings", _ajustes()), \
                patch.object(svc_dni.httpx, "get",
                             return_value=_Respuesta(200, payload)):
            cuerpo = self._consultar(self.DNI_PRUEBA).json()
        self.assertTrue(cuerpo["disponible"])
        self.assertEqual(cuerpo["nombres"], "JULIA")
        self.assertEqual(cuerpo["apellidos"], "QUISPE MAMANI")

    def test_dni_inexistente_es_no_encontrado(self):
        with patch.object(svc_dni, "settings", _ajustes()), \
                patch.object(svc_dni.httpx, "get",
                             return_value=_Respuesta(200, {"success": False})):
            cuerpo = self._consultar(self.DNI_PRUEBA).json()
        self.assertFalse(cuerpo["disponible"])
        self.assertEqual(cuerpo["motivo"], "no_encontrado")

    def test_proveedor_caido_no_rompe_el_alta(self):
        import httpx
        with patch.object(svc_dni, "settings", _ajustes()), \
                patch.object(svc_dni.httpx, "get",
                             side_effect=httpx.ConnectError("sin red")):
            r = self._consultar(self.DNI_PRUEBA)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertFalse(r.json()["disponible"])
        self.assertEqual(r.json()["motivo"], "proveedor_caido")

    def test_segunda_consulta_sale_de_la_cache(self):
        payload = {"data": {"nombres": "Ana", "apellido_paterno": "Puma",
                            "apellido_materno": "Rojas"}}
        with patch.object(svc_dni, "settings", _ajustes()), \
                patch.object(svc_dni.httpx, "get",
                             return_value=_Respuesta(200, payload)) as pedido:
            self._consultar(self.DNI_PRUEBA)
            self._consultar(self.DNI_PRUEBA)
        self.assertEqual(pedido.call_count, 1)

    def test_un_personero_no_consulta_dnis(self):
        r = self._consultar(self.DNI_PRUEBA, cabeceras=self.personero)
        self.assertEqual(r.status_code, 403, r.text)

    def test_la_fuente_gratis_no_manda_token(self):
        # apis.net.pe responde sin credenciales y con otra forma de claves.
        payload = {"nombres": "Rosa María", "apellidoPaterno": "Delgado",
                   "apellidoMaterno": "Vela", "direccion": "",
                   "distrito": "", "provincia": "", "ubigeo": ""}
        with patch.object(svc_dni, "settings",
                          _ajustes(dni_api_fuentes="https://gratis.test/{dni}",
                                   dni_api_token="")), \
                patch.object(svc_dni.httpx, "get",
                             return_value=_Respuesta(200, payload)) as pedido:
            cuerpo = self._consultar(self.DNI_PRUEBA).json()
        self.assertTrue(cuerpo["disponible"])
        self.assertEqual(cuerpo["apellidos"], "Delgado Vela")
        self.assertNotIn("Authorization", pedido.call_args.kwargs["headers"])
        # El domicilio no se expone: ningún proveedor de DNI lo entrega.
        self.assertNotIn("direccion", cuerpo)

    def test_si_el_gratis_se_agota_sigue_el_de_pago(self):
        pagado = {"data": {"nombres": "Rosa", "apellido_paterno": "Delgado",
                           "apellido_materno": "Vela"}}
        respuestas = [_Respuesta(429), _Respuesta(200, pagado)]
        with patch.object(svc_dni, "settings",
                          _ajustes(dni_api_fuentes="https://gratis.test/{dni}")), \
                patch.object(svc_dni.httpx, "get",
                             side_effect=respuestas) as pedido:
            cuerpo = self._consultar(self.DNI_PRUEBA).json()
        self.assertTrue(cuerpo["disponible"])
        self.assertEqual(pedido.call_count, 2)

    def test_sin_cuota_en_ninguna_fuente_es_limite(self):
        with patch.object(svc_dni, "settings",
                          _ajustes(dni_api_fuentes="https://gratis.test/{dni}",
                                   dni_api_token="")), \
                patch.object(svc_dni.httpx, "get", return_value=_Respuesta(429)):
            cuerpo = self._consultar(self.DNI_PRUEBA).json()
        self.assertFalse(cuerpo["disponible"])
        self.assertEqual(cuerpo["motivo"], "limite")

    def test_dni_con_formato_invalido(self):
        self.assertEqual(self._consultar("123").status_code, 422)
        self.assertEqual(self._consultar("123456789").status_code, 422)


class TestAltaComoCoordinadorDeLocal(unittest.TestCase):
    """El alta también sirve para acreditar al coordinador de un colegio.

    En la puerta se acredita a la misma persona para las dos cosas, así que el
    formulario deja elegir el cargo. Un coordinador de local:

    * nace con `rol = COORD_LOCAL` y queda a cargo del colegio elegido;
    * exige local (sin colegio no coordina nada);
    * puede no cubrir ninguna mesa — el cargo y las mesas son decisiones
      distintas;
    * no desplaza al coordinador que ya estaba sin permiso explícito.
    """

    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        try:
            if db.query(SvProceso).count() == 0:
                db.add(SvProceso(
                    codigo="ERM2026-SV-TEST-PRS",
                    nombre="Segunda Elección Regional 2026 — prueba de personeros",
                    tipo="REGIONAL", vuelta=2,
                    ambito_ubigeo="040000", ambito_nombre="Arequipa",
                    estado="EN_CURSO", modo="DEMO",
                ))
                db.commit()
            # Un colegio por prueba: el coordinador se guarda en el local, así
            # que compartir colegio haría que las pruebas dependieran del orden.
            cls.locales = {}
            for i, nombre in enumerate(("I.E. Coordinador Uno",
                                        "I.E. Coordinador Dos",
                                        "I.E. Coordinador Tres",
                                        "I.E. Coordinador Cuatro"), start=1):
                venue = (db.query(Venue)
                         .filter(Venue.ubigeo == "040112",
                                 Venue.name == nombre).first())
                if venue is None:
                    venue = Venue(name=nombre, sector="B",
                                  latitude=-16.41, longitude=-71.51,
                                  ubigeo="040112")
                    db.add(venue)
                    db.flush()
                    db.add(Table(venue_id=venue.id,
                                 numero_mesa=f"98000{i}",
                                 electores_habiles=250, status="pending"))
                    db.commit()
                cls.locales[nombre] = venue.id
        finally:
            db.close()
        cls.admin = _login()

    def _alta_coordinador(self, dni: str, venue_id: int, **extra) -> dict:
        return {
            "nombres": "Elena",
            "apellidos": "Ccahuana Prueba",
            "dni": dni,
            "ubigeo": "040112",
            "cargo": "COORDINADOR_LOCAL",
            "venue_id": venue_id,
            **extra,
        }

    def test_el_coordinador_nace_a_cargo_del_colegio_y_sin_mesas(self):
        venue_id = self.locales["I.E. Coordinador Uno"]
        r = CLIENTE.post("/api/sv/personeros",
                         json=self._alta_coordinador("47001610", venue_id),
                         headers=self.admin)
        self.assertEqual(r.status_code, 201, r.text)
        creado = r.json()
        self.assertEqual(creado["rol"], "COORD_LOCAL")
        self.assertEqual(creado["cargo"], "COORDINADOR_LOCAL")
        self.assertEqual(creado["coordina_local"], "I.E. Coordinador Uno")
        # Sin mesas: el cargo no obliga a cubrir mesa.
        self.assertEqual(creado["mesas_asignadas"], 0)

        db = SessionLocal()
        try:
            usuario = db.query(Usuario).filter(Usuario.dni == "47001610").one()
            self.assertEqual(usuario.rol, "COORD_LOCAL")
            self.assertIsNone(usuario.email)
            local = db.get(Venue, venue_id)
            self.assertEqual(local.coordinador_id, usuario.id)
            self.assertEqual(
                db.query(AsignacionPersonero)
                .filter(AsignacionPersonero.usuario_id == usuario.id).count(), 0)
        finally:
            db.close()

        # Y aparece en el registro del equipo, marcado con su cargo.
        registro = CLIENTE.get("/api/sv/personeros/registro",
                               headers=self.admin).json()
        ficha = next(p for p in registro["personeros"]
                     if p["dni"] == "47001610")
        self.assertEqual(ficha["cargo"], "COORDINADOR_LOCAL")
        self.assertEqual(ficha["coordina_locales"], ["I.E. Coordinador Uno"])
        self.assertEqual(ficha["mesas"], 0)

    def test_el_coordinador_puede_cubrir_mesas(self):
        """Coordinador y personero de mesa a la vez: el alta admite las dos."""
        venue_id = self.locales["I.E. Coordinador Dos"]
        r = CLIENTE.post(
            "/api/sv/personeros",
            json=self._alta_coordinador("47001611", venue_id,
                                        numeros_mesa=["980002"]),
            headers=self.admin)
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(r.json()["mesas_asignadas"], 1)

    def test_coordinador_sin_local_se_rechaza(self):
        r = CLIENTE.post(
            "/api/sv/personeros",
            json={"nombres": "Elena", "apellidos": "Sin Local",
                  "dni": "47001612", "ubigeo": "040112",
                  "cargo": "COORDINADOR_LOCAL"},
            headers=self.admin)
        self.assertEqual(r.status_code, 422, r.text)
        self.assertIn("local", r.json()["detail"].lower())

    def test_no_desplaza_al_coordinador_que_ya_estaba(self):
        venue_id = self.locales["I.E. Coordinador Tres"]
        # Un colegio que ya tiene coordinador (alta previa de otra persona).
        primero = CLIENTE.post(
            "/api/sv/personeros",
            json=self._alta_coordinador("47001614", venue_id),
            headers=self.admin)
        self.assertEqual(primero.status_code, 201, primero.text)

        sin_permiso = CLIENTE.post(
            "/api/sv/personeros",
            json=self._alta_coordinador("47001613", venue_id),
            headers=self.admin)
        self.assertEqual(sin_permiso.status_code, 409, sin_permiso.text)
        self.assertIn("ya tiene coordinador", sin_permiso.json()["detail"])

        # El aviso nombra a quien está a cargo, para no reemplazarlo a ciegas.
        candidatos = CLIENTE.get(
            f"/api/sv/locales/coordinadores?ubigeo=040112&venue_id={venue_id}",
            headers=self.admin).json()
        self.assertIsNotNone(candidatos["actual"])
        self.assertEqual(candidatos["actual"]["nombre"],
                         "Elena Ccahuana Prueba")

        con_permiso = CLIENTE.post(
            "/api/sv/personeros",
            json=self._alta_coordinador("47001613", venue_id,
                                        reemplazar_coordinador=True),
            headers=self.admin)
        self.assertEqual(con_permiso.status_code, 201, con_permiso.text)

        db = SessionLocal()
        try:
            nuevo = db.query(Usuario).filter(Usuario.dni == "47001613").one()
            self.assertEqual(db.get(Venue, venue_id).coordinador_id, nuevo.id)
        finally:
            db.close()

    def test_desactivar_al_coordinador_libera_el_colegio(self):
        venue_id = self.locales["I.E. Coordinador Cuatro"]
        alta = CLIENTE.post(
            "/api/sv/personeros",
            json=self._alta_coordinador("47001615", venue_id),
            headers=self.admin)
        self.assertEqual(alta.status_code, 201, alta.text)
        uid = alta.json()["usuario_id"]

        r = CLIENTE.patch(f"/api/sv/personeros/{uid}",
                          json={"activo": False}, headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)

        db = SessionLocal()
        try:
            self.assertIsNone(db.get(Venue, venue_id).coordinador_id)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
