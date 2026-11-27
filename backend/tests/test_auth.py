"""Pruebas de autenticación, RBAC y alcance territorial.

Se ejecutan sin pytest:

    cd backend && python tests/test_auth.py

Usan una base SQLite temporal (no toca votopaucarpata.db ni el PostgreSQL de
prueba) y arrancan la app FastAPI con TestClient, sin red.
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
_DIR_TMP = tempfile.mkdtemp(prefix="auth_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{_DIR_TMP}/test_auth.db"

from fastapi.testclient import TestClient  # noqa: E402

from app.core.models import (ROLES_SISTEMA, AccesoLog, Sesion,  # noqa: E402
                             Usuario, UsuarioAlcance, Venue)
from app.core.security import hash_token, verificar_password  # noqa: E402
from app.main import app  # noqa: E402
from app.core.database import SessionLocal, engine  # noqa: E402

CLAVES = {
    "admin@computoarequipa.gob.pe": "Admin.Arequipa2026",
    "coord.arequipa@computoarequipa.gob.pe": "Coord.Arequipa2026",
    "coord.caylloma@computoarequipa.gob.pe": "Coord.Caylloma2026",
    "resp.paucarpata@computoarequipa.gob.pe": "Distrital.Paucarpata2026",
    "personero.paucarpata@computoarequipa.gob.pe": "Personero.Paucarpata2026",
}


def _cliente() -> TestClient:
    return TestClient(app)


class TestCrypto(unittest.TestCase):
    """El núcleo criptográfico cumple las reglas del sistema."""

    def test_hash_bcrypt_y_verificacion(self):
        h = hash_password_ok()
        self.assertTrue(h.startswith(("$2a$", "$2b$")))
        self.assertTrue(verificar_password("Clave.Segura2026", h))
        self.assertFalse(verificar_password("otra", h))
        # Contraseña corta se rechaza en el hash, nunca se guarda débil
        from app.core.security import hash_password
        with self.assertRaises(ValueError):
            hash_password("corta")

    def test_token_y_hash(self):
        from app.core.security import generar_token, hash_token
        t = generar_token()
        self.assertGreaterEqual(len(t), 40)
        self.assertEqual(hash_token(t), hash_token(t))
        self.assertNotEqual(hash_token(t), hash_token(t + "x"))

    def test_roles_del_sistema(self):
        self.assertEqual(
            set(ROLES_SISTEMA),
            {
                "SUPER_ADMIN",
                "DIGITADOR_GLOBAL",
                "COORD_PROVINCIAL",
                "RESPONSABLE_DISTRITAL",
                "COORD_LOCAL",
                "DELEGADO_MESA",
                "PERSONERO",
            },
        )


def hash_password_ok() -> str:
    from app.core.security import hash_password
    return hash_password("Clave.Segura2026")


class TestLoginYRoles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # La app ya corrió su seed al importar: los venues deben tener ubigeo
        db = SessionLocal()
        cls.venue_id = db.query(Venue).first().id
        db.close()

    def test_login_correcto_devuelve_token_y_usuario(self):
        with _cliente() as c:
            r = c.post("/api/auth/login", json={
                "email": "admin@computoarequipa.gob.pe",
                "contrasena": CLAVES["admin@computoarequipa.gob.pe"],
            })
            self.assertEqual(r.status_code, 200, r.text)
            data = r.json()
            self.assertGreaterEqual(len(data["token"]), 40)
            self.assertEqual(data["usuario"]["rol"], "SUPER_ADMIN")
            self.assertEqual(data["usuario"]["alcance_ubigeos"], [])

    def test_login_clave_mala_401(self):
        with _cliente() as c:
            r = c.post("/api/auth/login", json={
                "email": "admin@computoarequipa.gob.pe", "contrasena": "equivocada",
            })
            self.assertEqual(r.status_code, 401)

    def test_login_email_desconocido_401(self):
        with _cliente() as c:
            r = c.post("/api/auth/login", json={
                "email": "nadie@computoarequipa.gob.pe", "contrasena": "loquesea.123",
            })
            self.assertEqual(r.status_code, 401)

    def test_endpoints_protegidos_sin_token_401(self):
        with _cliente() as c:
            for ruta in ("/api/actas/review", "/api/analytics/summary", "/api/auth/me"):
                self.assertEqual(c.get(ruta).status_code, 401, ruta)

    def test_token_invalido_401(self):
        with _cliente() as c:
            r = c.get("/api/actas/review", headers={"Authorization": "Bearer NOEXISTE"})
            self.assertEqual(r.status_code, 401)

    def test_me_devuelve_alcance_del_personero(self):
        with _cliente() as c:
            tok = self._login(c, "personero.paucarpata@computoarequipa.gob.pe")
            r = c.get("/api/auth/me", headers=self._auth(tok))
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["rol"], "PERSONERO")
            self.assertEqual(r.json()["alcance_ubigeos"], ["040112"])

    def test_solo_super_admin_lee_usuarios(self):
        # Visibilidad por rol (router /api/auth/usuarios): SUPER_ADMIN y
        # DIGITADOR_GLOBAL ven todo; coordinadores ven a su equipo; el resto
        # sólo se ve a sí mismo (200 con 1 fila, sin hashes).
        with _cliente() as c:
            tok_pers = self._login(c, "personero.paucarpata@computoarequipa.gob.pe")
            tok_admin = self._login(c, "admin@computoarequipa.gob.pe")
            r_pers = c.get("/api/auth/usuarios", headers=self._auth(tok_pers))
            self.assertEqual(r_pers.status_code, 200)
            self.assertTrue(all(u["email"] == "personero.paucarpata@computoarequipa.gob.pe"
                                for u in r_pers.json()))
            r = c.get("/api/auth/usuarios", headers=self._auth(tok_admin))
            self.assertEqual(r.status_code, 200)
            # Los hashes nunca salen por la API
            self.assertTrue(all("password" not in u for u in r.json()))

    def test_logout_revoca(self):
        with _cliente() as c:
            tok = self._login(c, "resp.paucarpata@computoarequipa.gob.pe")
            h = self._auth(tok)
            self.assertEqual(c.post("/api/auth/logout", headers=h).status_code, 200)
            self.assertEqual(c.get("/api/auth/me", headers=h).status_code, 401)

    def test_refresh_rota_el_token(self):
        with _cliente() as c:
            tok = self._login(c, "resp.paucarpata@computoarequipa.gob.pe")
            h = self._auth(tok)
            r = c.post("/api/auth/refresh", headers=h)
            self.assertEqual(r.status_code, 200)
            nuevo = r.json()["token"]
            self.assertNotEqual(nuevo, tok)
            self.assertEqual(c.get("/api/auth/me", headers=h).status_code, 401)
            self.assertEqual(
                c.get("/api/auth/me", headers=self._auth(nuevo)).status_code, 200
            )

    def test_bloqueo_por_fuerza_bruta(self):
        with _cliente() as c:
            email = "resp.yanahuara@computoarequipa.gob.pe"
            for _ in range(5):
                r = c.post("/api/auth/login", json={"email": email, "contrasena": "malamala"})
                self.assertEqual(r.status_code, 401)
            # El 6to, incluso con la clave correcta, está bloqueado
            r = c.post("/api/auth/login", json={
                "email": email,
                "contrasena": "Distrital.Yanahuara2026",
            })
            self.assertEqual(r.status_code, 423)

    # -- utilidades ---------------------------------------------------------

    @staticmethod
    def _auth(token: str) -> dict:
        return {"Authorization": f"Bearer {token}"}

    @staticmethod
    def _login(c: TestClient, email: str) -> str:
        r = c.post("/api/auth/login", json={"email": email, "contrasena": CLAVES[email]})
        assert r.status_code == 200, r.text
        return r.json()["token"]


class TestAlcanceTerritorial(unittest.TestCase):
    """El alcance territorial filtra locales, actas y rankings."""

    @classmethod
    def setUpClass(cls):
        cls.venue_pauc = cls._crear_venue("040112", "LOCAL PAUC TEST")
        cls.venue_yura = cls._crear_venue("040130", "LOCAL YURA TEST")

    @staticmethod
    def _crear_venue(ubigeo: str, nombre: str) -> int:
        db = SessionLocal()
        v = Venue(name=nombre, sector="TEST", address="x",
                  latitude=-16.4, longitude=-71.5, total_tables=10, ubigeo=ubigeo)
        db.add(v)
        db.commit()
        db.refresh(v)
        venue_id = v.id
        db.close()
        return venue_id

    @staticmethod
    def _auth(token: str) -> dict:
        return {"Authorization": f"Bearer {token}"}

    def test_coordinador_caylloma_no_ve_paucarpata(self):
        with _cliente() as c:
            tok = self._login_cliente(c, "coord.caylloma@computoarequipa.gob.pe")
            r = c.get(f"/api/actas/{self.venue_pauc}", headers=self._auth(tok))
            # El acta del venue de Paucarpata no existe, pero el alcance debe
            # rechazar ANTES que el 404: usamos el detalle del error
            r2 = c.get("/api/analytics/map", headers=self._auth(tok))
            nombres = [v["name"] for v in r2.json()]
            self.assertNotIn("LOCAL PAUC TEST", nombres)
            self.assertNotIn("LOCAL YURA TEST", nombres)  # 040130 es Arequipa, no Caylloma

    def test_coordinador_arequipa_ve_ambos_venues_de_su_provincia(self):
        with _cliente() as c:
            tok = self._login_cliente(c, "coord.arequipa@computoarequipa.gob.pe")
            r = c.get("/api/analytics/map", headers=self._auth(tok))
            nombres = [v["name"] for v in r.json()]
            self.assertIn("LOCAL PAUC TEST", nombres)
            self.assertIn("LOCAL YURA TEST", nombres)

    def test_admin_ve_todos(self):
        with _cliente() as c:
            tok = self._login_cliente(c, "admin@computoarequipa.gob.pe")
            r = c.get("/api/analytics/map", headers=self._auth(tok))
            nombres = [v["name"] for v in r.json()]
            self.assertIn("LOCAL PAUC TEST", nombres)
            self.assertIn("LOCAL YURA TEST", nombres)

    def test_personero_lee_pero_no_corrije_actas(self):
        with _cliente() as c:
            tok = self._login_cliente(c, "personero.paucarpata@computoarequipa.gob.pe")
            r = c.put(f"/api/actas/{self.venue_pauc}", json={}, headers=self._auth(tok))
            self.assertEqual(r.status_code, 403)

    def test_responsable_paucarpata_ve_su_venue_y_no_yura(self):
        with _cliente() as c:
            tok = self._login_cliente(c, "resp.paucarpata@computoarequipa.gob.pe")
            r = c.get("/api/analytics/map", headers=self._auth(tok))
            nombres = [v["name"] for v in r.json()]
            self.assertIn("LOCAL PAUC TEST", nombres)
            self.assertNotIn("LOCAL YURA TEST", nombres)

    @staticmethod
    def _login_cliente(c: TestClient, email: str) -> str:
        r = c.post("/api/auth/login", json={"email": email, "contrasena": CLAVES[email]})
        assert r.status_code == 200, r.text
        return r.json()["token"]


class TestAuditoria(unittest.TestCase):
    def test_accesos_quedan_en_bitacora(self):
        with _cliente() as c:
            c.post("/api/auth/login", json={
                "email": "admin@computoarequipa.gob.pe",
                "contrasena": "Admin.Arequipa2026",
            })
            c.post("/api/auth/login", json={
                "email": "admin@computoarequipa.gob.pe", "contrasena": "mala",
            })
        db = SessionLocal()
        logs = (
            db.query(AccesoLog)
            .filter(AccesoLog.email == "admin@computoarequipa.gob.pe")
            .order_by(AccesoLog.id.desc())
            .limit(2)
            .all()
        )
        db.close()
        self.assertEqual(len(logs), 2)
        self.assertTrue(any(l.exitoso for l in logs))
        self.assertTrue(any(not l.exitoso for l in logs))

    def test_sesiones_se_guardan_solo_con_hash(self):
        with _cliente() as c:
            r = c.post("/api/auth/login", json={
                "email": "admin@computoarequipa.gob.pe",
                "contrasena": "Admin.Arequipa2026",
            })
            token = r.json()["token"]
        db = SessionLocal()
        sesion = (
            db.query(Sesion).filter(Sesion.token_hash == hash_token(token)).first()
        )
        db.close()
        self.assertIsNotNone(sesion)
        # El token en claro no está en ninguna columna
        self.assertNotEqual(sesion.token_hash, token)


class TestGestionUsuarios(unittest.TestCase):
    """Corregir y eliminar cuentas del sistema desde la pantalla de Usuarios.

    Lo que se fija: el nombre y el teléfono se pueden corregir, nadie puede
    borrarse a sí mismo, y una cuenta eliminada deja de servir (su token
    muere con ella porque la sesión cuelga del usuario).
    """

    @staticmethod
    def _auth(token: str) -> dict:
        return {"Authorization": f"Bearer {token}"}

    def _login(self, c: TestClient, email: str) -> str:
        r = c.post("/api/auth/login", json={"email": email, "contrasena": CLAVES[email]})
        assert r.status_code == 200, r.text
        return r.json()["token"]

    def _crear(self, c: TestClient, token: str, dni: str, email: str) -> dict:
        r = c.post("/api/auth/usuarios", headers=self._auth(token), json={
            "email": email, "dni": dni, "nombres": "Prueba", "apellidos": "Gestión",
            "telefono": "959000000", "rol": "COORD_LOCAL",
            "contrasena": "Clave.Prueba2026", "alcance_ubigeos": ["040112"],
        })
        self.assertIn(r.status_code, (200, 201), r.text)
        return r.json()

    def test_editar_corrige_nombre_y_telefono(self):
        with _cliente() as c:
            tok = self._login(c, "admin@computoarequipa.gob.pe")
            creado = self._crear(c, tok, "48000101", "prueba.edit@computoarequipa.gob.pe")
            r = c.patch(f"/api/auth/usuarios/{creado['id']}", headers=self._auth(tok),
                        json={"nombres": "  Rosa Elena ", "apellidos": "Delgado Vela",
                              "telefono": " 959111222 "})
            self.assertEqual(r.status_code, 200, r.text)
            cuerpo = r.json()
            self.assertEqual(cuerpo["nombres"], "Rosa Elena")
            self.assertEqual(cuerpo["apellidos"], "Delgado Vela")
            self.assertEqual(cuerpo["telefono"], "959111222")
            self.assertEqual(cuerpo["rol"], "COORD_LOCAL")   # el rol no se toca

    def test_no_puede_eliminarse_a_si_mismo(self):
        with _cliente() as c:
            tok = self._login(c, "admin@computoarequipa.gob.pe")
            yo = c.get("/api/auth/me", headers=self._auth(tok)).json()
            r = c.delete(f"/api/auth/usuarios/{yo['id']}", headers=self._auth(tok))
            self.assertEqual(r.status_code, 422, r.text)

    def test_eliminar_borra_cuenta_alcance_y_sesion(self):
        with _cliente() as c:
            tok = self._login(c, "admin@computoarequipa.gob.pe")
            creado = self._crear(c, tok, "48000102", "prueba.borrar@computoarequipa.gob.pe")

            # La cuenta recién creada puede entrar; tras borrarla, ya no.
            CLAVES["prueba.borrar@computoarequipa.gob.pe"] = "Clave.Prueba2026"
            suyo = self._login(c, "prueba.borrar@computoarequipa.gob.pe")
            self.assertEqual(
                c.get("/api/auth/me", headers=self._auth(suyo)).status_code, 200)

            r = c.delete(f"/api/auth/usuarios/{creado['id']}", headers=self._auth(tok))
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["email"], "prueba.borrar@computoarequipa.gob.pe")

            self.assertEqual(
                c.get("/api/auth/me", headers=self._auth(suyo)).status_code, 401)

            db = SessionLocal()
            try:
                self.assertIsNone(db.query(Usuario)
                                  .filter(Usuario.id == creado["id"]).first())
                self.assertEqual(
                    db.query(UsuarioAlcance)
                    .filter(UsuarioAlcance.usuario_id == creado["id"]).count(), 0)
            finally:
                db.close()

    def test_un_personero_no_puede_eliminar_usuarios(self):
        with _cliente() as c:
            tok_admin = self._login(c, "admin@computoarequipa.gob.pe")
            creado = self._crear(c, tok_admin, "48000103",
                                 "prueba.ajena@computoarequipa.gob.pe")
            tok_pers = self._login(c, "personero.paucarpata@computoarequipa.gob.pe")
            r = c.delete(f"/api/auth/usuarios/{creado['id']}", headers=self._auth(tok_pers))
            self.assertEqual(r.status_code, 403, r.text)


class TestSeedIdempotente(unittest.TestCase):
    """El seed de usuarios demo corre en cada arranque y no debe duplicar.

    El personero demo es un registro sin correo (ver
    `limpiar_credenciales_personeros`). Si el seed lo buscara sólo por correo,
    lo daría por ausente e intentaría insertarlo otra vez: el UNIQUE del DNI
    abortaba el arranque de la app.
    """

    def test_personero_sin_correo_no_se_duplica(self):
        from app.services.seed_auth import asegurar_usuario_demo

        db = SessionLocal()
        try:
            demo = db.query(Usuario).filter(Usuario.dni == "40000006").one()
            demo.email = None            # como lo deja la limpieza de credenciales
            db.commit()
            antes = db.query(Usuario).count()

            asegurar_usuario_demo(db)    # dos arranques seguidos
            asegurar_usuario_demo(db)

            self.assertEqual(db.query(Usuario).count(), antes)
            self.assertEqual(
                db.query(Usuario).filter(Usuario.dni == "40000006").count(), 1)
        finally:
            db.close()


class TestCredencialesRespaldo(unittest.TestCase):
    """Bóveda de claves: WhatsApp, Excel de contingencia y restauración.

    Cubre el ciclo completo: alta con clave respaldada → credencial para el
    WhatsApp → exportar Excel → romper y restaurar desde el mismo Excel
    (crea la cuenta que falta, actualiza la existente, reporta filas malas).
    """

    @classmethod
    def setUpClass(cls):
        cls._cliente = TestClient(app)
        db = SessionLocal()
        cls.admin = db.query(Usuario).filter(
            Usuario.rol == "SUPER_ADMIN").first().id
        db.close()

    @staticmethod
    def _auth(token: str) -> dict:
        return {"Authorization": f"Bearer {token}"}

    def _login(self, email: str, clave: str) -> str:
        r = self._cliente.post("/api/auth/login", json={"email": email, "contrasena": clave})
        assert r.status_code == 200, r.text
        return r.json()["token"]

    def test_ciclo_completo_respaldo_excel_restauracion(self):
        c = self._cliente
        tok = self._login("admin@computoarequipa.gob.pe", CLAVES["admin@computoarequipa.gob.pe"])
        h = self._auth(tok)

        # -- 1. Alta: la clave queda respaldada y la credencial sale ----------
        email1 = "coord.local.chivay@computoarequipa.gob.pe"
        clave1 = "Coord.Chivay2026"
        r = c.post("/api/auth/usuarios", headers=h, json={
            "email": email1, "dni": "40000401", "nombres": "Mariana",
            "apellidos": "Ochoa", "telefono": "959111001",
            "rol": "COORD_LOCAL", "contrasena": clave1,
            "alcance_ubigeos": ["040107"],
        })
        self.assertEqual(r.status_code, 200, r.text)
        uid1 = r.json()["id"]

        r = c.get(f"/api/auth/usuarios/{uid1}/credencial", headers=h)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["password_visible"], clave1)
        self.assertEqual(r.json()["email"], email1)

        # Restablecer actualiza el respaldo
        clave1b = "Coord.Chivay.2027"
        r = c.post(f"/api/auth/usuarios/{uid1}/clave", headers=h,
                   json={"nueva_clave": clave1b})
        self.assertEqual(r.status_code, 200)
        r = c.get(f"/api/auth/usuarios/{uid1}/credencial", headers=h)
        self.assertEqual(r.json()["password_visible"], clave1b)

        # Cuenta sembrada (sin respaldo): 404 con el camino a seguir
        db = SessionLocal()
        sembrado = db.query(Usuario).filter(
            Usuario.email == "coord.caylloma@computoarequipa.gob.pe").first().id
        db.close()
        r = c.get(f"/api/auth/usuarios/{sembrado}/credencial", headers=h)
        self.assertEqual(r.status_code, 404)
        self.assertIn("restablecé", r.json()["detail"])

        # -- 2. Excel de contingencia ----------------------------------------
        r = c.get("/api/auth/usuarios/credenciales.xlsx", headers=h)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(
            r.headers["content-type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        from io import BytesIO
        from openpyxl import load_workbook
        wb = load_workbook(BytesIO(r.content))
        ws = wb["usuarios"]
        encabezado = [celda.value for celda in ws[1]]
        self.assertEqual(encabezado[:3], ["Email", "Contrasena", "Nombres"])
        fila_chivay = next(fila for fila in ws.iter_rows(min_row=2, values_only=True)
                           if fila[0] == email1)
        self.assertEqual(fila_chivay[1], clave1b)   # la clave respaldada
        self.assertEqual(fila_chivay[6], "COORD_LOCAL")
        self.assertEqual(fila_chivay[7], "040107")  # alcance

        # -- 3. Restaurar desde el Excel --------------------------------------
        # Escenario "sistema cae": se borra la cuenta y se reconstruye.
        db = SessionLocal()
        db.query(Usuario).filter(Usuario.id == uid1).delete()
        db.commit()
        db.close()
        r = c.post("/api/auth/login", json={"email": email1, "contrasena": clave1b})
        self.assertEqual(r.status_code, 401)  # confirmado: la cuenta no existe

        # Se modifica el respaldo: nueva clave, nuevo teléfono y una cuenta
        # nueva; además una fila con rol inválido que debe salir en errores.
        from openpyxl import Workbook
        wb2 = Workbook()
        ws2 = wb2.active
        ws2.title = "usuarios"
        ws2.append(["Email", "Contrasena", "Nombres", "Apellidos", "DNI",
                    "Telefono", "Rol", "Alcance", "Estado"])
        ws2.append([email1, "Coord.Restaurada2026", "Mariana", "Ochoa",
                    "40000401", "959111999", "COORD_LOCAL", "040107", "activo"])
        ws2.append(["coord.nuevo.taute@computoarequipa.gob.pe", "Coord.Taute2026",
                    "Pablo", "Quispe", "40000402", "959111002",
                    "RESPONSABLE_DISTRITAL", "040107 040113", "activo"])
        ws2.append(["mala@computoarequipa.gob.pe", "Clave.Fuerte2026",
                    "Mala", "Fila", "40000403", "", "ROL_INEXISTENTE", "", "activo"])
        buffer = BytesIO()
        wb2.save(buffer)
        buffer.seek(0)

        r = c.post("/api/auth/usuarios/importar-credenciales", headers=h,
                   files={"archivo": ("credenciales.xlsx", buffer,
                                      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data["creados"], 2, data)
        self.assertEqual(data["actualizados"], 0)
        self.assertEqual(len(data["errores"]), 1)
        self.assertEqual(data["errores"][0]["fila"], 4)

        # La cuenta restaurada entra con la clave del Excel y el respaldo
        # quedó actualizado (nuevo teléfono visible en /credencial no, pero sí
        # la clave nueva en la bóveda).
        tok_restaurada = self._login(email1, "Coord.Restaurada2026")
        self.assertTrue(tok_restaurada)
        db = SessionLocal()
        u1 = db.query(Usuario).filter(Usuario.email == email1).one()
        self.assertEqual(u1.telefono, "959111999")
        self.assertEqual(u1.rol, "COORD_LOCAL")
        self.assertEqual(sorted(a.ubigeo for a in u1.alcance), ["040107"])
        u2 = db.query(Usuario).filter(
            Usuario.email == "coord.nuevo.taute@computoarequipa.gob.pe").one()
        self.assertEqual(u2.rol, "RESPONSABLE_DISTRITAL")
        self.assertEqual(sorted(a.ubigeo for a in u2.alcance), ["040107", "040113"])
        db.close()
        r = c.get(f"/api/auth/usuarios/{u1.id}/credencial", headers=h)
        self.assertEqual(r.json()["password_visible"], "Coord.Restaurada2026")

        # Casar por DNI cuando el email cambió (restaurar con correo nuevo)
        from openpyxl import Workbook as WB
        wb3 = WB()
        ws3 = wb3.active
        ws3.append(["Email", "Contrasena", "Nombres", "Apellidos", "DNI",
                    "Telefono", "Rol", "Alcance", "Estado"])
        ws3.append(["coord.chivay.nuevo@computoarequipa.gob.pe", "",
                    "Mariana", "Ochoa", "40000401", "", "", "", ""])
        buffer3 = BytesIO()
        wb3.save(buffer3)
        buffer3.seek(0)
        r = c.post("/api/auth/usuarios/importar-credenciales", headers=h,
                   files={"archivo": ("credenciales.xlsx", buffer3,
                                      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["actualizados"], 1)
        db = SessionLocal()
        u1 = db.query(Usuario).filter(Usuario.dni == "40000401").one()
        self.assertEqual(u1.email, "coord.chivay.nuevo@computoarequipa.gob.pe")
        db.close()
        # Sin Contrasena, la clave NO se toca: la anterior sigue sirviendo
        tok_misma = self._login("coord.chivay.nuevo@computoarequipa.gob.pe",
                                "Coord.Restaurada2026")
        self.assertTrue(tok_misma)

    def test_importar_rechaza_no_admin_y_no_xlsx(self):
        c = self._cliente
        tok_coord = self._login("coord.arequipa@computoarequipa.gob.pe",
                                CLAVES["coord.arequipa@computoarequipa.gob.pe"])
        h = self._auth(tok_coord)
        self.assertEqual(
            c.get("/api/auth/usuarios/credenciales.xlsx", headers=h).status_code, 403)
        self.assertEqual(
            c.get("/api/auth/usuarios/999999/credencial", headers=h).status_code, 403)

        tok_admin = self._login("admin@computoarequipa.gob.pe",
                                CLAVES["admin@computoarequipa.gob.pe"])
        r = c.post("/api/auth/usuarios/importar-credenciales",
                   headers=self._auth(tok_admin),
                   files={"archivo": ("noes.xlsx", b"no es un excel", "text/plain")})
        self.assertEqual(r.status_code, 422)


def main() -> int:
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    suite.addTests(loader.loadTestsFromModule(sys.modules[__name__]))
    resultado = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if resultado.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
