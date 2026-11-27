"""Validador del acta de SEGUNDA VUELTA con las reglas de la ONPE.

Qué cambia respecto del acta de primera vuelta (``acta_validator.py``):

* Hay **una sola columna** (gobernador y vicegobernador regional). No existe
  la comparación entre columna A y B (R3) porque no hay segunda columna.
* Sólo compiten **dos organizaciones**, así que el cuadre se hace contra el
  total de votantes con una suma de dos casillas + blancos + nulos +
  impugnados.
* Se agregan dos reglas propias del balotaje: **empate exacto** (que impide
  proclamar) y **concentración atípica**, que en una elección de dos opciones
  es más probable que en la primera vuelta y exige doble confirmación.

Principio rector (idéntico al resto del sistema): el acta se **guarda** tal
como está escrita en el papel aunque no cuadre, pero **no se contabiliza**
hasta que las reglas se cumplen. Un acta observada no adelanta un resultado.

Catálogo
--------
S0_ACTA_VACIA          Todo en ceros: nadie digitó el acta.        BLOQUEANTE
S1_CUADRE              Σ votos + blancos + nulos + impugnados
                       == total de votantes del acta.              ADVERTENCIA
S2_TOPE_PADRON         total de votantes <= electores hábiles.     BLOQUEANTE
S3_VOTOS_NEGATIVOS     Ninguna casilla puede ser negativa.         BLOQUEANTE
S4_ACTA_DUPLICADA      La mesa ya tiene acta contabilizada.        BLOQUEANTE
S5_FOTO_AUSENTE        Falta la evidencia fotográfica del acta,
                       que es OPCIONAL: se avisa para completarla,
                       pero no impide contabilizar.              ADVERTENCIA
S6_CONCENTRACION       Un candidato con > 90 % de los votos
                       válidos exige doble confirmación.           ADVERTENCIA
S7_EMPATE              Empate exacto: no hay ganador proclamable.  ADVERTENCIA
S8_PARTICIPACION       Participación < 25 % del padrón de la mesa
                       (posible acta incompleta o mal leída).      ADVERTENCIA
                       (bloquea la contabilización)                BLOQUEANTE
S9_SIN_VALIDOS         Todos los votos fueron blancos/nulos: el
                       acta es válida, pero no aporta a nadie.     INFO
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Severidad = Literal["BLOQUEANTE", "ADVERTENCIA", "INFO"]

# Umbrales normativos / operativos (configurables por parámetro).
UMBRAL_CONCENTRACION = 90.0   # % de votos válidos en una sola organización
UMBRAL_PARTICIPACION_MIN = 25.0  # % de electores hábiles que votaron


@dataclass
class HallazgoSv:
    regla: str
    severidad: Severidad
    mensaje: str
    diferencia: int | None = None

    def to_dict(self) -> dict:
        return {
            "regla": self.regla,
            "severidad": self.severidad,
            "mensaje": self.mensaje,
            "diferencia": self.diferencia,
        }


@dataclass
class ResultadoActaSv:
    consistente: bool
    estado_sugerido: str
    puede_contabilizar: bool
    electores_habiles: int
    total_votantes: int
    votos_validos: int
    blancos: int
    nulos: int
    impugnados: int
    suma_total: int
    diferencia: int
    participacion_pct: float
    pct_blancos: float
    pct_nulos: float
    pct_impugnados: float
    ganador_candidato_id: int | None
    empate: bool
    hallazgos: list[HallazgoSv] = field(default_factory=list)

    @property
    def bloqueantes(self) -> list[HallazgoSv]:
        return [h for h in self.hallazgos if h.severidad == "BLOQUEANTE"]

    def to_dict(self) -> dict:
        return {
            "consistente": self.consistente,
            "estado_sugerido": self.estado_sugerido,
            "puede_contabilizar": self.puede_contabilizar,
            "electores_habiles": self.electores_habiles,
            "total_votantes": self.total_votantes,
            "votos_validos": self.votos_validos,
            "blancos": self.blancos,
            "nulos": self.nulos,
            "impugnados": self.impugnados,
            "suma_total": self.suma_total,
            "diferencia": self.diferencia,
            "participacion_pct": self.participacion_pct,
            "pct_blancos": self.pct_blancos,
            "pct_nulos": self.pct_nulos,
            "pct_impugnados": self.pct_impugnados,
            "ganador_candidato_id": self.ganador_candidato_id,
            "empate": self.empate,
            "hallazgos": [h.to_dict() for h in self.hallazgos],
        }


def _pct(parte: int, total: int) -> float:
    return round(100.0 * parte / total, 3) if total else 0.0


def validar_acta_sv(
    *,
    electores_habiles: int,
    total_votantes: int,
    votos: dict[int, int],
    blancos: int = 0,
    nulos: int = 0,
    impugnados: int = 0,
    foto_presente: bool = True,
    acta_ya_contabilizada: bool = False,
    confirmada_doble: bool = False,
    para_contabilizar: bool = False,
    umbral_concentracion: float = UMBRAL_CONCENTRACION,
    umbral_participacion: float = UMBRAL_PARTICIPACION_MIN,
) -> ResultadoActaSv:
    """Evalúa el acta y devuelve el veredicto con todos los hallazgos.

    ``para_contabilizar=True`` endurece una regla: la doble confirmación de
    concentración (S6) pasa a bloquear la contabilización. Es el chequeo que
    corre al cerrar el acta, no al guardarla. La foto (S5) NO bloquea: la
    fotografía es opcional y sólo se recuerda como evidencia recomendada.
    """
    hallazgos: list[HallazgoSv] = []

    votos = {int(k): int(v or 0) for k, v in (votos or {}).items()}
    electores_habiles = int(electores_habiles or 0)
    total_votantes = int(total_votantes or 0)
    blancos = int(blancos or 0)
    nulos = int(nulos or 0)
    impugnados = int(impugnados or 0)

    suma_votos = sum(votos.values())
    suma_total = suma_votos + blancos + nulos + impugnados
    diferencia = total_votantes - suma_total
    votos_validos = suma_votos

    # ---- S3: negativos (error de digitación, nunca un dato real)
    negativos = {cid: v for cid, v in votos.items() if v < 0}
    if negativos or min(blancos, nulos, impugnados) < 0:
        hallazgos.append(HallazgoSv(
            "S3_VOTOS_NEGATIVOS", "BLOQUEANTE",
            f"Hay casillas negativas ({negativos or 'blancos/nulos/impugnados'}). "
            "Corrija la digitación antes de guardar.",
        ))

    # ---- S0: acta vacía. Sin esta regla un acta en ceros "cuadra" (0 = 0)
    if suma_total == 0 and total_votantes == 0:
        hallazgos.append(HallazgoSv(
            "S0_ACTA_VACIA", "BLOQUEANTE",
            "El acta está en CEROS: no se registró ningún voto. Digite los "
            "totales reales del papel (incluidos blancos y nulos).",
        ))

    # ---- S4: duplicidad
    if acta_ya_contabilizada:
        hallazgos.append(HallazgoSv(
            "S4_ACTA_DUPLICADA", "BLOQUEANTE",
            "Esta mesa ya tiene un acta CONTABILIZADA. Sólo una rectificación "
            "autorizada (SUPER_ADMIN / DIGITADOR_GLOBAL) puede reemplazarla, y "
            "queda registrada en la auditoría.",
        ))

    # ---- S1: cuadre contra el total de votantes del acta
    if diferencia != 0 and suma_total > 0:
        hallazgos.append(HallazgoSv(
            "S1_CUADRE", "ADVERTENCIA",
            (
                f"No cuadra: el acta declara {total_votantes} votantes y la suma "
                f"de sus casillas es {suma_total} (2 organizaciones {suma_votos} + "
                f"blancos {blancos} + nulos {nulos} + impugnados {impugnados}). "
                f"Diferencia {diferencia:+d}. El acta queda OBSERVADA y no suma "
                "al cómputo hasta resolverse."
            ),
            diferencia=diferencia,
        ))

    # ---- S2: tope del padrón
    if electores_habiles and total_votantes > electores_habiles:
        hallazgos.append(HallazgoSv(
            "S2_TOPE_PADRON", "BLOQUEANTE",
            (
                f"El acta registra {total_votantes} votantes sobre {electores_habiles} "
                f"electores hábiles de la mesa (exceso de "
                f"{total_votantes - electores_habiles}). Es imposible: revise el padrón "
                "o la lectura del acta."
            ),
            diferencia=total_votantes - electores_habiles,
        ))

    # ---- S5: evidencia fotográfica (opcional)
    #
    # La foto es la mejor prueba del registro, pero hay mesas donde no se
    # puede tomar (sin batería, sin señal, acta rota) y el dato del papel
    # sigue siendo válido. Por eso se avisa y no se bloquea: el coordinador
    # puede completarla después sin detener el cómputo.
    if not foto_presente:
        hallazgos.append(HallazgoSv(
            "S5_FOTO_AUSENTE", "ADVERTENCIA",
            "El acta no tiene fotografía adjunta. Es opcional: se puede "
            "contabilizar igual y sumar la foto después como evidencia.",
        ))

    # ---- S6: concentración atípica (en un balotaje, > 90 % es señal de alarma)
    ganador_id: int | None = None
    empate = False
    if votos and votos_validos > 0:
        ordenados = sorted(votos.items(), key=lambda kv: kv[1], reverse=True)
        ganador_id, max_votos = ordenados[0]
        segundo = ordenados[1][1] if len(ordenados) > 1 else 0
        empate = len(ordenados) > 1 and max_votos == segundo and max_votos > 0
        if empate:
            # Un empate no proclama a nadie: no se puede devolver "ganador" sólo
            # porque quedó primero en el orden de iteración del diccionario.
            ganador_id = None
        pct_max = 100.0 * max_votos / votos_validos
        if pct_max > umbral_concentracion:
            severidad_conc: Severidad = (
                "BLOQUEANTE" if (para_contabilizar and not confirmada_doble)
                else "ADVERTENCIA"
            )
            hallazgos.append(HallazgoSv(
                "S6_CONCENTRACION", severidad_conc,
                (
                    f"Una organización concentra {pct_max:.1f} % de los votos válidos "
                    f"(umbral {umbral_concentracion:.0f} %). Verifique contra el papel y "
                    "confirme dos veces antes de contabilizar."
                ),
            ))
        if empate:
            hallazgos.append(HallazgoSv(
                "S7_EMPATE", "ADVERTENCIA",
                (
                    f"Empate exacto a {max_votos} votos en esta mesa. El acta se "
                    "registra, pero el empate se resuelve en el cómputo distrital / JEE, "
                    "no en la mesa."
                ),
            ))

    # ---- S8: participación anómala
    participacion = _pct(total_votantes, electores_habiles)
    if electores_habiles and total_votantes and participacion < umbral_participacion:
        # Al guardar es sólo una advertencia; al contabilizar bloquea, porque un
        # acta con menos de 25 % de participación casi siempre está incompleta y
        # contarla distorsionaría la participación y el avance del proceso.
        severidad_part: Severidad = "BLOQUEANTE" if para_contabilizar else "ADVERTENCIA"
        hallazgos.append(HallazgoSv(
            "S8_PARTICIPACION", severidad_part,
            (
                f"Participación de {participacion:.1f} % sobre {electores_habiles} "
                f"electores hábiles: por debajo del {umbral_participacion:.0f} %. "
                "Puede ser un acta incompleta o un error de lectura."
            ),
        ))

    # ---- S9: acta válida sin votos válidos (todo blanco/nulo)
    if total_votantes > 0 and votos_validos == 0:
        hallazgos.append(HallazgoSv(
            "S9_SIN_VALIDOS", "INFO",
            "El acta no tiene votos válidos (todo fue blanco, nulo o impugnado). "
            "Es válida y cuenta para el avance, pero no suma a ninguna organización.",
        ))

    bloqueantes = [h for h in hallazgos if h.severidad == "BLOQUEANTE"]
    consistente = diferencia == 0 and not any(
        h.regla in ("S0_ACTA_VACIA", "S3_VOTOS_NEGATIVOS", "S4_ACTA_DUPLICADA", "S2_TOPE_PADRON")
        for h in hallazgos
    )
    estado = "OBSERVADA" if (bloqueantes or not consistente) else "DIGITADA"
    puede_contabilizar = consistente and not bloqueantes

    return ResultadoActaSv(
        consistente=consistente,
        estado_sugerido=estado,
        puede_contabilizar=puede_contabilizar,
        electores_habiles=electores_habiles,
        total_votantes=total_votantes,
        votos_validos=votos_validos,
        blancos=blancos,
        nulos=nulos,
        impugnados=impugnados,
        suma_total=suma_total,
        diferencia=diferencia,
        participacion_pct=participacion,
        pct_blancos=_pct(blancos, total_votantes),
        pct_nulos=_pct(nulos, total_votantes),
        pct_impugnados=_pct(impugnados, total_votantes),
        ganador_candidato_id=ganador_id,
        empate=empate,
        hallazgos=hallazgos,
    )
