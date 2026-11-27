"""Pruebas del acta de SEGUNDA VUELTA (reglas S0–S9).

Se ejecutan sin pytest (no está instalado en el venv del proyecto):

    cd backend && venv/Scripts/python.exe -m unittest tests.test_sv_validator -v

Cada prueba fija una decisión normativa que el tablero da por sentada:
un acta que no cuadra se guarda pero no suma, el empate no proclama y una
participación imposible bloquea la contabilización.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

# Permite ejecutarlo también como `python tests/test_sv_validator.py`.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.sv_validator import validar_acta_sv


class BaseActa(unittest.TestCase):
    """Acta de referencia: 300 electores, 220 votantes, cuadra exacto."""

    def acta(self, **cambios):
        datos = dict(
            electores_habiles=300,
            total_votantes=220,
            votos={1: 110, 2: 90},
            blancos=14,
            nulos=5,
            impugnados=1,
            foto_presente=True,
            acta_ya_contabilizada=False,
            confirmada_doble=False,
            para_contabilizar=True,
        )
        datos.update(cambios)
        return validar_acta_sv(**datos)

    @staticmethod
    def reglas(resultado) -> set[str]:
        return {h.regla for h in resultado.hallazgos}


class TestCuadre(BaseActa):
    def test_acta_que_cuadra_contabiliza(self):
        r = self.acta()
        self.assertTrue(r.consistente)
        self.assertTrue(r.puede_contabilizar)
        # El validador sugiere DIGITADA: es el router el que, con
        # contabilizar=True y puede_contabilizar=True, la pasa a CONTABILIZADA.
        self.assertEqual(r.estado_sugerido, "DIGITADA")
        self.assertEqual(r.diferencia, 0)
        self.assertEqual(r.votos_validos, 200)
        self.assertEqual(self.reglas(r), set())

    def test_descuadre_guarda_pero_no_suma(self):
        # 218 declarados frente a 220 sumados: 2 votos de diferencia.
        r = self.acta(total_votantes=218)
        self.assertFalse(r.consistente)
        self.assertFalse(r.puede_contabilizar)
        self.assertEqual(r.estado_sugerido, "OBSERVADA")
        self.assertEqual(r.diferencia, -2)
        self.assertIn("S1_CUADRE", self.reglas(r))
        # Sigue siendo advertencia: se guarda tal como está en el papel.
        self.assertEqual(r.bloqueantes, [])

    def test_blancos_nulos_e_impugnados_no_son_validos(self):
        r = self.acta()
        self.assertEqual(r.votos_validos, 200)
        self.assertEqual(r.total_votantes, 220)
        self.assertAlmostEqual(r.pct_blancos, 100 * 14 / 220, places=2)


class TestBloqueantes(BaseActa):
    def test_acta_en_ceros_no_es_un_acta_valida(self):
        r = self.acta(total_votantes=0, votos={1: 0, 2: 0}, blancos=0, nulos=0,
                      impugnados=0)
        self.assertIn("S0_ACTA_VACIA", self.reglas(r))
        self.assertFalse(r.puede_contabilizar)

    def test_no_se_puede_votar_mas_que_el_padron(self):
        r = self.acta(total_votantes=320, votos={1: 200, 2: 100})
        self.assertIn("S2_TOPE_PADRON", self.reglas(r))
        self.assertFalse(r.puede_contabilizar)

    def test_votos_negativos_son_error_de_digitacion(self):
        r = self.acta(votos={1: -5, 2: 205})
        self.assertIn("S3_VOTOS_NEGATIVOS", self.reglas(r))
        self.assertFalse(r.puede_contabilizar)

    def test_acta_ya_contabilizada_no_se_duplica(self):
        r = self.acta(acta_ya_contabilizada=True)
        self.assertIn("S4_ACTA_DUPLICADA", self.reglas(r))
        self.assertFalse(r.puede_contabilizar)

    def test_la_foto_es_opcional(self):
        """S5 sólo avisa: el acta sin foto se contabiliza igual."""
        r = self.acta(foto_presente=False, para_contabilizar=True)
        self.assertIn("S5_FOTO_AUSENTE", self.reglas(r))
        self.assertTrue(r.puede_contabilizar)
        severidad = next(h.severidad for h in r.hallazgos
                         if h.regla == "S5_FOTO_AUSENTE")
        self.assertEqual(severidad, "ADVERTENCIA")
        # Guardar sin contabilizar tampoco cambia de estado por la foto.
        guardado = self.acta(foto_presente=False, para_contabilizar=False)
        self.assertTrue(guardado.puede_contabilizar)


class TestBalotaje(BaseActa):
    def test_concentracion_exige_doble_confirmacion(self):
        r = self.acta(votos={1: 200, 2: 6}, blancos=9, nulos=4, impugnados=1)
        self.assertIn("S6_CONCENTRACION", self.reglas(r))
        self.assertFalse(r.puede_contabilizar)
        confirmada = self.acta(votos={1: 200, 2: 6}, blancos=9, nulos=4,
                               impugnados=1, confirmada_doble=True)
        self.assertTrue(confirmada.puede_contabilizar)

    def test_empate_exacto_no_proclama(self):
        r = self.acta(votos={1: 100, 2: 100})
        self.assertTrue(r.empate)
        self.assertIn("S7_EMPATE", self.reglas(r))
        # No hay ganador en la mesa...
        self.assertIsNone(r.ganador_candidato_id)
        # ...pero los votos son reales y sí suman: el empate se resuelve en el
        # cómputo distrital / JEE, no se descarta el acta.
        self.assertTrue(r.puede_contabilizar)

    def test_ganador_por_mayoria_simple(self):
        r = self.acta()
        self.assertFalse(r.empate)
        self.assertEqual(r.ganador_candidato_id, 1)

    def test_participacion_imposible_se_observa(self):
        # 40 votantes sobre 300 electores hábiles: 13,3 %.
        r = self.acta(total_votantes=40, votos={1: 20, 2: 12}, blancos=6,
                      nulos=2, impugnados=0)
        self.assertIn("S8_PARTICIPACION", self.reglas(r))
        self.assertFalse(r.puede_contabilizar)
        # Guardarla sin contabilizar sí se permite: no se pierde el papel.
        guardado = self.acta(total_votantes=40, votos={1: 20, 2: 12}, blancos=6,
                             nulos=2, impugnados=0, para_contabilizar=False)
        self.assertTrue(guardado.puede_contabilizar)

    def test_acta_solo_blancos_y_nulos_es_valida_sin_ganador(self):
        r = self.acta(total_votantes=220, votos={1: 0, 2: 0}, blancos=200,
                      nulos=20, impugnados=0)
        self.assertIn("S9_SIN_VALIDOS", self.reglas(r))
        self.assertIsNone(r.ganador_candidato_id)


if __name__ == "__main__":
    unittest.main()
