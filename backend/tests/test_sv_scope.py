"""Pruebas del ámbito de visibilidad de la segunda vuelta (permisos).

Se ejecutan sin pytest:

    cd backend && venv/Scripts/python.exe tests/test_sv_scope.py

Reglas que se verifican, de arriba abajo:

* SUPER_ADMIN .......... toda la región (alcance TOTAL).
* COORD_DISTRITAL ...... sólo su distrito, en las lecturas y en el Excel.
                          (``RESPONSABLE_DISTRITAL`` en el esquema: es el rol
                          de distrito de la jerarquía, no se duplica.)
* COORD_LOCAL .......... sólo los colegios a su cargo (``venues.coordinador_id``);
                          sin colegio asignado no ve nada, no hereda el distrito.
* Escrituras ........... registrar el acta, subir su foto o validarla fuera del
                          ámbito devuelve 403, no basta con teclear el número.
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
_DIR_TMP = tempfile.mkdtemp(prefix="sv_scope_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{_DIR_TMP}/test_sv_scope.db"

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import Workbook, load_workbook  # noqa: E402

from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.core.models import Table, Usuario, UsuarioAlcance, Venue  # noqa: E402
from app.core.models_sv import SvCandidato, SvProceso  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.main import app  # noqa: E402

CLIENTE = TestClient(app)

# Distritos propios de este módulo (los otros tests usan 040105, 040106, 040112)
UBIGEO_A = "040108"
UBIGEO_B = "040109"
CLAVE = "Coord.Prueba.2026"

MESAS_A1 = ("995101", "995102")
MESAS_A2 = ("995103",)
MESAS_B1 = ("995201",)


def _login_admin() -> dict:
    r = CLIENTE.post("/api/auth/login", json={
        "email": "admin@computoarequipa.gob.pe",
        "contrasena": "Admin.Arequipa2026",
    })
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _login(email: str) -> dict:
    r = CLIENTE.post("/api/auth/login", json={"email": email, "contrasena": CLAVE})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _local(db, nombre: str, ubigeo: str, mesas: tuple[str, ...]) -> Venue:
    local = Venue(name=nombre, sector="CENTRO", address="Calle Prueba 100",
                  latitude=-16.4, longitude=-71.5, ubigeo=ubigeo,
                  total_tables=len(mesas))
    db.add(local)
    db.flush()
    for numero in mesas:
        db.add(Table(venue_id=local.id, numero_mesa=numero,
                     electores_habiles=250))
    db.flush()
    return local


def _usuario(db, email: str, dni: str, rol: str,
             ubigeo: str | None = None) -> Usuario:
    usuario = Usuario(
        email=email, dni=dni, nombres="Cuenta", apellidos=f"De {rol.title()}",
        telefono="959000000", password_hash=hash_password(CLAVE),
        rol=rol, activo=True, debe_cambiar_clave=False,
    )
    db.add(usuario)
    db.flush()
    if ubigeo:
        db.add(UsuarioAlcance(usuario_id=usuario.id, ubigeo=ubigeo))
        db.flush()
    return usuario


class TestAmbitoSv(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        try:
            proceso = SvProceso(
                codigo="ERM2026-SV-ALCANCE",
                nombre="Segunda Elección Regional 2026 — prueba de ámbito",
                tipo="REGIONAL", vuelta=2, ambito_ubigeo="040000",
                ambito_nombre="Arequipa", estado="EN_CURSO", modo="DEMO",
            )
            db.add(proceso)
            db.flush()
            db.add_all([
                SvCandidato(proceso_id=proceso.id, orden_cedula=1,
                            organizacion="FUERZA AREQUIPEÑA",
                            nombre="CANDIDATO UNO", color="#E02020"),
                SvCandidato(proceso_id=proceso.id, orden_cedula=2,
                            organizacion="AHORA NACIÓN - AN",
                            nombre="CANDIDATO DOS", color="#D97706"),
            ])
            db.flush()

            cls.a1 = _local(db, "COLEGIO A UNO", UBIGEO_A, MESAS_A1)
            cls.a2 = _local(db, "COLEGIO A DOS", UBIGEO_A, MESAS_A2)
            cls.b1 = _local(db, "COLEGIO B UNO", UBIGEO_B, MESAS_B1)

            cls.distrital = _usuario(db, "distrital@prueba.gob.pe", "45001001",
                                     "RESPONSABLE_DISTRITAL", UBIGEO_A)
            cls.local = _usuario(db, "local@prueba.gob.pe", "45001002",
                                 "COORD_LOCAL")
            cls.local_sin = _usuario(db, "sinlocal@prueba.gob.pe", "45001003",
                                     "COORD_LOCAL")
            cls.digitador = _usuario(db, "digitador@prueba.gob.pe", "45001004",
                                     "DIGITADOR_GLOBAL")
            cls.a1.coordinador_id = cls.local.id
            db.commit()
        finally:
            db.close()

        cls.admin = _login_admin()
        # Una acta contabilizada por colegio: los totales deben recortarse.
        for mesa in (MESAS_A1[0], MESAS_A2[0], MESAS_B1[0]):
            r = CLIENTE.post("/api/sv/actas", headers=cls.admin, json={
                "numero_mesa": mesa, "votos": {"1": 100, "2": 80},
                "blancos": 5, "nulos": 5, "impugnados": 0,
                "total_votantes": 190, "electores_habiles": 250,
                "imagen_url": "/storage/actas_sv/prueba.jpg",
                "contabilizar": True,
            })
            assert r.status_code == 200, r.text
            assert r.json()["contabilizada"], r.text

        cls.h_distrital = _login("distrital@prueba.gob.pe")
        cls.h_local = _login("local@prueba.gob.pe")
        cls.h_sin = _login("sinlocal@prueba.gob.pe")
        cls.h_digitador = _login("digitador@prueba.gob.pe")

    # -- utilidades ---------------------------------------------------------

    def _resumen(self, headers: dict) -> dict:
        r = CLIENTE.get("/api/sv/resumen", headers=headers)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def _plantilla(self, headers: dict):
        r = CLIENTE.get("/api/sv/actas/plantilla.xlsx", headers=headers)
        self.assertEqual(r.status_code, 200, r.text)
        return load_workbook(io.BytesIO(r.content))

    @staticmethod
    def _mesas(wb) -> list[str]:
        ws = wb["actas"]
        return [str(ws.cell(f, 1).value) for f in range(2, ws.max_row + 1)]

    def _acta(self, headers: dict, mesa: str) -> dict:
        """Acta que cuadra y supera el 25 % de participación (S1 y S8)."""
        return {
            "numero_mesa": mesa, "votos": {"1": 100, "2": 80},
            "blancos": 5, "nulos": 5, "impugnados": 0, "total_votantes": 190,
            "imagen_url": "/storage/actas_sv/prueba.jpg", "contabilizar": True,
        }

    # -- SUPER_ADMIN --------------------------------------------------------

    def test_admin_ve_toda_la_region(self):
        datos = self._resumen(self.admin)
        self.assertEqual(datos["alcance"]["alcance"], "TOTAL")
        self.assertEqual(datos["totales"]["padron"], 4)
        self.assertEqual(datos["totales"]["contabilizadas"], 3)
        distritos = CLIENTE.get("/api/sv/distritos", headers=self.admin).json()
        self.assertEqual({d["ubigeo"] for d in distritos}, {UBIGEO_A, UBIGEO_B})

    # -- COORDINADOR DISTRITAL ---------------------------------------------

    def test_distrital_solo_ve_su_distrito(self):
        datos = self._resumen(self.h_distrital)
        self.assertEqual(datos["alcance"]["alcance"], "DISTRITO")
        self.assertEqual(datos["alcance"]["ubigeos"], [UBIGEO_A])
        self.assertEqual(datos["totales"]["padron"], 3)
        self.assertEqual(datos["totales"]["contabilizadas"], 2)

        distritos = CLIENTE.get("/api/sv/distritos", headers=self.h_distrital).json()
        self.assertEqual({d["ubigeo"] for d in distritos}, {UBIGEO_A})

        actas = CLIENTE.get("/api/sv/actas", headers=self.h_distrital).json()
        self.assertEqual({a["numero_mesa"] for a in actas["items"]},
                         {MESAS_A1[0], MESAS_A2[0]})

    def test_distrital_no_abre_ni_escribe_fuera_del_distrito(self):
        r = CLIENTE.get(f"/api/sv/actas/{MESAS_B1[0]}", headers=self.h_distrital)
        self.assertEqual(r.status_code, 403, r.text)

        r = CLIENTE.post("/api/sv/actas", headers=self.h_distrital,
                         json=self._acta(self.h_distrital, MESAS_B1[0]))
        self.assertEqual(r.status_code, 403, r.text)

        r = CLIENTE.post("/api/sv/actas/validar", headers=self.h_distrital,
                         json=self._acta(self.h_distrital, MESAS_B1[0]))
        self.assertEqual(r.status_code, 403, r.text)

    def test_plantilla_del_distrital_trae_solo_su_distrito(self):
        wb = self._plantilla(self.h_distrital)
        self.assertEqual(sorted(self._mesas(wb)),
                         sorted(MESAS_A1 + MESAS_A2))

    # -- COORDINADOR DE LOCAL ----------------------------------------------

    def test_local_solo_ve_sus_colegios(self):
        datos = self._resumen(self.h_local)
        self.assertEqual(datos["alcance"]["alcance"], "LOCALES")
        self.assertEqual(datos["alcance"]["locales"], 1)
        self.assertEqual(datos["alcance"]["locales_nombres"], ["COLEGIO A UNO"])
        self.assertEqual(datos["totales"]["padron"], 2)
        self.assertEqual(datos["totales"]["contabilizadas"], 1)

        cobertura = CLIENTE.get("/api/sv/cobertura", headers=self.h_local).json()
        self.assertEqual([c["nombre"] for c in cobertura], ["COLEGIO A UNO"])

    def test_local_no_abre_el_colegio_vecino(self):
        # Misma distrito, otro colegio: fuera de su ámbito.
        r = CLIENTE.get(f"/api/sv/actas/{MESAS_A2[0]}", headers=self.h_local)
        self.assertEqual(r.status_code, 403, r.text)

        r = CLIENTE.post(f"/api/sv/actas/{MESAS_A2[0]}/foto", headers=self.h_local,
                         files={"file": ("acta.jpg", b"\xff\xd8\xff\xe0" + b"0" * 64,
                                         "image/jpeg")})
        self.assertEqual(r.status_code, 403, r.text)

        actas = CLIENTE.get("/api/sv/actas", headers=self.h_local).json()
        self.assertEqual({a["numero_mesa"] for a in actas["items"]}, {MESAS_A1[0]})

    def test_plantilla_del_local_trae_solo_sus_mesas(self):
        wb = self._plantilla(self.h_local)
        self.assertEqual(sorted(self._mesas(wb)), sorted(MESAS_A1))

    # -- CUENTA TERRITORIAL SIN ASIGNACIÓN ---------------------------------

    def test_local_sin_colegio_no_ve_nada(self):
        datos = self._resumen(self.h_sin)
        self.assertEqual(datos["alcance"]["alcance"], "SIN_LOCAL")
        self.assertEqual(datos["totales"]["padron"], 0)
        self.assertEqual(datos["totales"]["contabilizadas"], 0)

        actas = CLIENTE.get("/api/sv/actas", headers=self.h_sin).json()
        self.assertEqual(actas["items"], [])

        wb = self._plantilla(self.h_sin)
        self.assertEqual(self._mesas(wb), [])

    # -- DIGITADOR (todas las actas) ---------------------------------------

    def test_digitador_global_ve_y_digita_cualquier_mesa(self):
        """El digitador es el rol de tecleo: alcance total y sin foto de padrón."""
        datos = self._resumen(self.h_digitador)
        self.assertEqual(datos["alcance"]["alcance"], "TOTAL")
        self.assertEqual(datos["totales"]["padron"], 4)

        # Abre y valida una mesa de cualquier distrito y colegio.
        r = CLIENTE.get(f"/api/sv/actas/{MESAS_B1[0]}", headers=self.h_digitador)
        self.assertEqual(r.status_code, 200, r.text)
        r = CLIENTE.post("/api/sv/actas/validar", headers=self.h_digitador,
                         json=self._acta(self.h_digitador, MESAS_B1[0]))
        self.assertEqual(r.status_code, 200, r.text)

        # Y rectifica una acta ya CONTABILIZADA, que es lo que sólo hacen los
        # roles globales: la rectificación queda auditada.
        r = CLIENTE.post("/api/sv/actas", headers=self.h_digitador, json={
            **self._acta(self.h_digitador, MESAS_B1[0]),
            "motivo": "Corrección de transcripción (prueba)",
        })
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["contabilizada"], r.text)

    def test_digitador_global_no_administra_cuentas(self):
        r = CLIENTE.post("/api/auth/usuarios", headers=self.h_digitador, json={
            "email": "otra@prueba.gob.pe", "dni": "45999001",
            "nombres": "Otra", "apellidos": "Cuenta", "rol": "COORD_LOCAL",
            "contrasena": "Otra.Clave.2026", "alcance_ubigeos": [UBIGEO_A],
        })
        self.assertEqual(r.status_code, 403, r.text)

    # -- ALTA DE USUARIOS (jerarquía) --------------------------------------

    def test_distrital_crea_cuentas_solo_en_su_distrito(self):
        base = {
            "email": "nuevo.local@prueba.gob.pe", "dni": "45999002",
            "nombres": "Nuevo", "apellidos": "Local", "rol": "COORD_LOCAL",
            "contrasena": "Nuevo.Clave.2026",
        }
        r = CLIENTE.post("/api/auth/usuarios", headers=self.h_distrital,
                         json={**base, "alcance_ubigeos": [UBIGEO_A]})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["rol"], "COORD_LOCAL")

        # Otro distrito y un rol superior: fuera de su jurisdicción.
        r = CLIENTE.post("/api/auth/usuarios", headers=self.h_distrital,
                         json={**base, "email": "ajeno@prueba.gob.pe",
                               "dni": "45999003", "alcance_ubigeos": [UBIGEO_B]})
        self.assertEqual(r.status_code, 403, r.text)

        r = CLIENTE.post("/api/auth/usuarios", headers=self.h_distrital,
                         json={**base, "email": "jefe@prueba.gob.pe",
                               "dni": "45999004", "rol": "SUPER_ADMIN",
                               "alcance_ubigeos": []})
        self.assertEqual(r.status_code, 403, r.text)

    # -- USO DEL EXCEL ------------------------------------------------------

    def test_plantilla_permite_ubicar_la_mesa(self):
        ws = self._plantilla(self.admin)["actas"]
        cabeceras = [str(c.value) for c in ws[1]]
        self.assertEqual(cabeceras[:6],
                         ["NUMERO_MESA", "LOCAL", "DISTRITO", "PROVINCIA",
                          "ELECTORES_HABILES", "ESTADO"])
        # Filtro y columnas fijas: la mesa no se busca recorriendo la hoja.
        self.assertIsNotNone(ws.auto_filter.ref)
        self.assertEqual(ws.freeze_panes, "C2")
        # Ordenada por distrito → local → mesa, y con el estado del proceso:
        # cada colegio queda en un bloque contiguo (la banda alternada lo
        # pinta) y sus mesas suben.
        filas = [
            (str(ws.cell(f, 1).value), ws.cell(f, 2).value, ws.cell(f, 3).value,
             ws.cell(f, 6).value)
            for f in range(2, ws.max_row + 1)
        ]
        bloques: list[tuple[str, str]] = []
        for mesa, local, distrito, _ in filas:
            if not bloques or bloques[-1] != (distrito, local):
                if (distrito, local) in bloques:
                    self.fail(f"el colegio {local} aparece en dos bloques")
                bloques.append((distrito, local))
        self.assertEqual(bloques, sorted(bloques))
        for distrito, local in bloques:
            mesas = [m for m, l, d, _ in filas if (d, l) == (distrito, local)]
            self.assertEqual(mesas, sorted(mesas))
        estados = {f[0]: f[3] for f in filas}
        self.assertEqual(estados[MESAS_A1[0]], "CONTABILIZADA")
        self.assertEqual(estados[MESAS_A1[1]], "PENDIENTE")


    def test_plantilla_por_distrito_y_carga_libre(self):
        """El Excel se genera por distrito; al cargar, el archivo puede traer
        mesas de cualquier distrito: no depende del filtro de la pantalla."""
        # Generar sólo el distrito B
        r = CLIENTE.get("/api/sv/actas/plantilla.xlsx?ubigeo=" + UBIGEO_B,
                        headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(all(m in MESAS_B1
                            for m in self._mesas(load_workbook(io.BytesIO(r.content)))))

        # Dos mesas nuevas, una por distrito, para no tocar las de los otros
        # casos.
        nuevas = []
        for ubigeo, local, numero in ((UBIGEO_A, "COLEGIO A UNO", "994101"),
                                      (UBIGEO_B, "COLEGIO B UNO", "994201")):
            r = CLIENTE.post("/api/sv/mesas", headers=self.admin, json={
                "numero_mesa": numero, "ubigeo": ubigeo, "local": local,
                "electores_habiles": 250,
            })
            self.assertEqual(r.status_code, 201, r.text)
            nuevas.append((numero, local))

        # Un solo archivo con mesas de dos distritos se carga entero.
        wb = Workbook()
        ws = wb.active
        ws.title = "actas"
        ws.append(["NUMERO_MESA", "LOCAL", "DISTRITO", "PROVINCIA",
                   "ELECTORES_HABILES", "ESTADO", "VOTOS UNO", "VOTOS DOS",
                   "BLANCOS", "NULOS", "IMPUGNADOS", "VOTANTES", "IMAGEN_URL"])
        for numero, local in nuevas:
            ws.append([numero, local, "", "", None, "PENDIENTE",
                       100, 80, 5, 5, 0, 190, None])
        buffer = io.BytesIO()
        wb.save(buffer)
        buffer.seek(0)
        r = CLIENTE.post(
            "/api/sv/actas/importar", headers=self.admin,
            files={"archivo": ("actas.xlsx", buffer,
                                "application/vnd.openxmlformats-officedocument"
                                ".spreadsheetml.sheet")})
        self.assertEqual(r.status_code, 200, r.text)
        resumen = r.json()
        self.assertEqual(resumen["errores"], [], resumen)
        self.assertEqual(resumen["registradas"], 2, resumen)
        # Sin foto también contabiliza: la foto es opcional.
        self.assertEqual(resumen["contabilizadas"], 2, resumen)
        # El consolidado abre el archivo por distrito, uno por cada mesa.
        self.assertEqual({d["ubigeo"] for d in resumen["por_distrito"]},
                         {UBIGEO_A, UBIGEO_B})
        self.assertTrue(all(d["registradas"] == 1
                            for d in resumen["por_distrito"]), resumen)


def main() -> int:
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    suite.addTests(loader.loadTestsFromModule(sys.modules[__name__]))
    resultado = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if resultado.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
