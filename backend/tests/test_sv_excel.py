"""Pruebas del Excel de actas: plantilla, importación en lote y reglas.

Se ejecutan sin pytest:

    cd backend && venv/Scripts/python.exe tests/test_sv_excel.py

Cubren el plan B de la jornada: descargar la plantilla del padrón, llenarla
como la llenaría un personero y cargarla. El importador debe:

* registrar cada fila por el MISMO núcleo que la digitación manual
  (validación ONPE + auditoría) — la foto es opcional (S5 avisa, no bloquea);
* saltar en silencio las filas sin contar (omitidas);
* reportar fila por fila lo que no pudo registrar (mesa ajena al padrón,
  casillas que no cuadran, mesa ya CONTABILIZADA) sin abortar las demás;
* emparejar las columnas de votos por POSICIÓN (orden de cédula), no por texto.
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
_DIR_TMP = tempfile.mkdtemp(prefix="sv_excel_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{_DIR_TMP}/test_sv_excel.db"

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import Workbook, load_workbook  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.core.models import Table, Venue  # noqa: E402
from app.core.models_sv import SvCandidato, SvProceso  # noqa: E402
from app.main import app  # noqa: E402

CLIENTE = TestClient(app)

# Rango propio de este archivo (no colisiona en discover)
MESA_OK = "997201"        # la importación la registra bien
MESA_SIN_FOTO = "997202"  # sin foto: se contabiliza igual (S5 opcional)
MESA_MALA = "997203"      # casillas que no cuadran → queda OBSERVADA
MESA_VACIA = "997204"     # queda sin contar en el Excel → omitida
MESA_AJENA = "997299"     # no existe en el padrón → error de fila
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _login() -> dict:
    r = CLIENTE.post("/api/auth/login", json={
        "email": "admin@computoarequipa.gob.pe",
        "contrasena": "Admin.Arequipa2026",
    })
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


class TestSvExcel(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        try:
            if db.query(SvProceso).filter(
                    SvProceso.codigo == "ERM2026-SV-EXCEL").count() == 0:
                proceso = SvProceso(
                    codigo="ERM2026-SV-EXCEL",
                    nombre="Segunda Elección Regional 2026 — prueba Excel",
                    tipo="REGIONAL", vuelta=2, ambito_ubigeo="040000",
                    ambito_nombre="Arequipa", estado="EN_CURSO", modo="DEMO",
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
            if db.query(Venue).filter(Venue.name == "LOCAL SV EXCEL").first() is None:
                venue = Venue(name="LOCAL SV EXCEL", sector="SECTOR TEST",
                              latitude=-16.4, longitude=-71.5, ubigeo="040101")
                db.add(venue)
                db.flush()
                db.add_all([
                    Table(venue_id=venue.id, numero_mesa=MESA_OK,
                          electores_habiles=250),
                    Table(venue_id=venue.id, numero_mesa=MESA_SIN_FOTO,
                          electores_habiles=250),
                    Table(venue_id=venue.id, numero_mesa=MESA_MALA,
                          electores_habiles=250),
                    Table(venue_id=venue.id, numero_mesa=MESA_VACIA,
                          electores_habiles=250),
                ])
            db.commit()
        finally:
            db.close()
        cls.h = _login()

    # -- utilidades ---------------------------------------------------------

    def _plantilla(self) -> "Workbook":
        r = CLIENTE.get("/api/sv/actas/plantilla.xlsx", headers=self.h)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.headers["content-type"], XLSX)
        return load_workbook(io.BytesIO(r.content))

    def _importar(self, wb: "Workbook") -> dict:
        buffer = io.BytesIO()
        wb.save(buffer)
        buffer.seek(0)
        r = CLIENTE.post("/api/sv/actas/importar", headers=self.h,
                         files={"archivo": ("actas.xlsx", buffer, XLSX)})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    @staticmethod
    def _fila_mesa(ws, numero: str) -> int:
        for fila in range(2, ws.max_row + 1):
            if str(ws.cell(fila, 1).value) == numero:
                return fila
        raise AssertionError(f"la mesa {numero} no está en la plantilla")

    @staticmethod
    def _col(ws, nombre: str) -> int:
        """Columna por nombre de cabecera (el orden puede cambiar)."""
        for col in range(1, ws.max_column + 1):
            valor = ws.cell(1, col).value
            if str(valor or "").upper() == nombre:
                return col
        raise AssertionError(f"falta la columna {nombre}")

    # -- pruebas ------------------------------------------------------------

    def test_plantilla_trae_padron_y_cedula(self):
        wb = self._plantilla()
        self.assertIn("actas", wb.sheetnames)
        self.assertIn("LEEME", wb.sheetnames)
        ws = wb["actas"]
        cabeceras = [c.value for c in ws[1]]
        self.assertEqual(cabeceras[0], "NUMERO_MESA")
        # Dos columnas de votos (la cédula del balotaje), luego el pie
        votos = [c for c in cabeceras if str(c).startswith("VOTOS")]
        self.assertEqual(len(votos), 2)
        self.assertIn("CANDIDATO UNO", votos[0])
        self.assertIn("CANDIDATO DOS", votos[1])
        for col in ("BLANCOS", "NULOS", "IMPUGNADOS", "VOTANTES", "IMAGEN_URL"):
            self.assertIn(col, cabeceras)
        # La ubicación completa, para poder filtrar por local o distrito
        for col in ("LOCAL", "DISTRITO", "PROVINCIA", "ESTADO"):
            self.assertIn(col, cabeceras)
        self.assertIsNotNone(ws.auto_filter.ref)
        # Los electores hábiles van en blanco: el padrón no publica el dato
        # por mesa y se completa sólo si el acta física lo imprime.
        fila = self._fila_mesa(ws, MESA_OK)
        self.assertIsNone(ws.cell(fila, self._col(ws, "ELECTORES_HABILES")).value)
        # El estado viene del proceso (la prueba siguiente contabiliza la
        # mesa, así que aquí sólo se exige un estado válido, no «PENDIENTE»).
        self.assertIn(ws.cell(fila, self._col(ws, "ESTADO")).value,
                      ("PENDIENTE", "DIGITADA", "CONTABILIZADA", "OBSERVADA",
                       "ENVIADA_JEE", "ANULADA"))
        # Las casillas de votos nacen vacías
        self.assertIsNone(ws.cell(fila, self._col(ws, "VOTOS CANDIDATO UNO (FUERZA AREQUIPEÑA)")).value)

    def test_importar_registra_por_el_nucleo_comun(self):
        wb = self._plantilla()
        ws = wb["actas"]

        c1 = self._col(ws, "VOTOS CANDIDATO UNO (FUERZA AREQUIPEÑA)")
        c2 = self._col(ws, "VOTOS CANDIDATO DOS (AHORA NACIÓN - AN)")
        col_blancos = self._col(ws, "BLANCOS")
        col_nulos = self._col(ws, "NULOS")
        col_imp = self._col(ws, "IMPUGNADOS")
        col_votantes = self._col(ws, "VOTANTES")
        col_imagen = self._col(ws, "IMAGEN_URL")

        # Mesa bien contada, con foto: debe CONTABILIZARSE
        f = self._fila_mesa(ws, MESA_OK)
        ws.cell(f, c1, 150)   # votos candidato 1
        ws.cell(f, c2, 30)    # votos candidato 2
        ws.cell(f, col_blancos, 5)
        ws.cell(f, col_nulos, 5)
        ws.cell(f, col_imp, 0)
        ws.cell(f, col_votantes, 190)  # votantes (150+30+5+5=190 ✔)
        ws.cell(f, col_imagen, "/storage/actas_sv/prueba.jpg")

        # Mesa bien contada PERO sin foto: la foto es opcional, contabiliza
        f = self._fila_mesa(ws, MESA_SIN_FOTO)
        ws.cell(f, c1, 80)
        ws.cell(f, c2, 20)
        ws.cell(f, col_votantes, 100)  # votantes declarados (80+20 ✔)

        # Mesa con casillas que no cuadran: NO es error HTTP — por la regla de
        # oro se guarda igual (OBSERVADA) para revisión, como en la digitación
        f = self._fila_mesa(ws, MESA_MALA)
        ws.cell(f, c1, 300)   # 300 votos con 250 electores → R2
        ws.cell(f, c2, 0)

        # MESA_VACIA queda sin llenar: fila del padrón sin contar → omitida
        resumen = self._importar(wb)

        self.assertEqual(resumen["registradas"], 3, resumen)
        self.assertEqual(resumen["contabilizadas"], 2, resumen)
        self.assertEqual(resumen["errores"], [], resumen)
        self.assertEqual(resumen["omitidas"], 1, resumen)

        # El consolidado por distrito acompaña al total del archivo.
        self.assertEqual(len(resumen["por_distrito"]), 1, resumen)
        distrito = resumen["por_distrito"][0]
        self.assertEqual(distrito["ubigeo"], "040101")
        self.assertEqual(distrito["distrito"], "AREQUIPA")
        self.assertEqual(distrito["registradas"], 3)
        self.assertEqual(distrito["contabilizadas"], 2)
        self.assertEqual(distrito["omitidas"], 1)
        self.assertEqual(distrito["errores"], 0)

        # El acta buena quedó contabilizada con sus votos por posición
        r = CLIENTE.get(f"/api/sv/actas/{MESA_OK}", headers=self.h)
        self.assertEqual(r.status_code, 200)
        acta = r.json()
        self.assertEqual(acta["estado"], "CONTABILIZADA")
        votos = {v["candidato_id"]: v["votos"] for v in acta["votos"]}
        self.assertEqual(sorted(votos.values()), [30, 150])

        # La sin foto quedó contabilizada: la foto es opcional (S5)
        r = CLIENTE.get(f"/api/sv/actas/{MESA_SIN_FOTO}", headers=self.h)
        self.assertEqual(r.status_code, 200)
        acta = r.json()
        self.assertEqual(acta["estado"], "CONTABILIZADA")
        self.assertIsNotNone(acta.get("observacion"))   # S5 queda anotada
        self.assertEqual(acta["total_votantes"], 100)
        votos = {v["candidato_id"]: v["votos"] for v in acta["votos"]}
        self.assertEqual(sorted(votos.values()), [20, 80])

        # La que no cuadra quedó OBSERVADA con su hallazgo, nunca contabilizada
        r = CLIENTE.get(f"/api/sv/actas/{MESA_MALA}", headers=self.h)
        self.assertEqual(r.status_code, 200)
        acta = r.json()
        self.assertNotEqual(acta["estado"], "CONTABILIZADA")
        self.assertTrue(acta.get("observacion"), acta)

        # Audité: la creación quedó en sv_auditoria
        db = SessionLocal()
        try:
            n = db.execute(text(
                "SELECT COUNT(*) FROM sv_auditoria WHERE numero_mesa IN "
                f"('{MESA_OK}', '{MESA_SIN_FOTO}')")).scalar()
            self.assertGreaterEqual(n, 2)
        finally:
            db.close()

    def test_importar_reporta_mesa_ajena_y_ya_contabilizada(self):
        wb = Workbook()
        ws = wb.active
        ws.title = "actas"
        ws.append(["NUMERO_MESA", "LOCAL", "DISTRITO", "ELECTORES_HABILES",
                   "VOTOS UNO", "VOTOS DOS",
                   "BLANCOS", "NULOS", "IMPUGNADOS", "VOTANTES", "IMAGEN_URL"])
        # Mesa que no existe en el padrón
        ws.append([MESA_AJENA, "", "", 250, 10, 5, 0, 0, 0, 15, ""])
        # Mesa ya CONTABILIZADA (del test anterior): no se toca desde el Excel
        ws.append([MESA_OK, "", "", 250, 1, 1, 0, 0, 0, 2, ""])
        # Fila con votos de texto basura
        ws.append([MESA_SIN_FOTO, "", "", 250, "mucho", 5, 0, 0, 0, "", ""])
        resumen = self._importar(wb)

        self.assertEqual(resumen["registradas"], 0, resumen)
        mesas_err = {e["mesa"] for e in resumen["errores"]}
        self.assertIn(MESA_AJENA, mesas_err)
        self.assertIn(MESA_OK, mesas_err)          # ya contabilizada
        self.assertIn(MESA_SIN_FOTO, mesas_err)    # votos no numéricos

        # Cada error dice de qué distrito es la mesa, y el consolidado cuenta
        # los errores de ese distrito (la mesa inexistente va a «Sin distrito»).
        por_mesa = {e["mesa"]: e for e in resumen["errores"]}
        self.assertEqual(por_mesa[MESA_OK]["distrito"], "AREQUIPA")
        self.assertEqual(por_mesa[MESA_AJENA]["distrito"], "Sin distrito")
        consolidado = {d["distrito"]: d for d in resumen["por_distrito"]}
        self.assertEqual(consolidado["AREQUIPA"]["errores"], 2)
        self.assertEqual(consolidado["Sin distrito"]["errores"], 1)
        # La contabilizada no cambió
        r = CLIENTE.get(f"/api/sv/actas/{MESA_OK}", headers=self.h)
        self.assertEqual(r.json()["estado"], "CONTABILIZADA")

    def test_importar_rechaza_lo_que_no_es_plantilla(self):
        r = CLIENTE.post("/api/sv/actas/importar", headers=self.h,
                         files={"archivo": ("noes.xlsx", b"no es un excel",
                                            "text/plain")})
        self.assertEqual(r.status_code, 422)

        # Un Excel sin NUMERO_MESA tampoco pasa
        wb = Workbook()
        wb.active.append(["MESAX", "VOTOS"])
        buffer = io.BytesIO()
        wb.save(buffer)
        buffer.seek(0)
        r = CLIENTE.post("/api/sv/actas/importar", headers=self.h,
                         files={"archivo": ("raro.xlsx", buffer, XLSX)})
        self.assertEqual(r.status_code, 422)
        self.assertIn("NUMERO_MESA", r.json()["detail"])


def main() -> int:
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    suite.addTests(loader.loadTestsFromModule(sys.modules[__name__]))
    resultado = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if resultado.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
