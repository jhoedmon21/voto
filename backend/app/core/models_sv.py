"""Modelo de datos de la SEGUNDA VUELTA REGIONAL (Arequipa 2026).

Por qué una zona de tablas propia y no reutilizar `records`/`acta_metadata`:

* En la segunda vuelta la cédula tiene **una sola columna** (gobernador y
  vicegobernador regional) y **dos organizaciones**. El modelo de primera
  vuelta está construido sobre cuatro columnas simultáneas (distrital,
  provincial, consejero, regional) con su pie independiente; forzarlo a una
  sola columna obligaría a dejar tres columnas en cero y a mezclar
  `candidate_type` con votos que ya no compiten.
* El padrón (`venues` / `tables`) es el mismo y no se duplica: `sv_actas`
  cuelga de `tables.id`, así los electores hábiles y el local salen del padrón
  oficial ONPE ya cargado (491 locales, 4.194 mesas).
* La primera vuelta queda intacta: se puede seguir consultando y comparando.

Norma aplicada (ver docs/NORMAS_ONPE_SEGUNDA_VUELTA.md):

* Ley N° 27683 (Elecciones Regionales): segunda elección entre las dos listas
  más votadas cuando ninguna alcanza el 30 % de los votos válidos.
* El acta de sufragio consigna: total de electores hábiles, total de
  ciudadanos que votaron, votos por cada organización, votos en blanco, votos
  nulos, votos impugnados y el total de votantes (regla de cuadre S1).
"""
from sqlalchemy import (Boolean, Column, Date, DateTime, Float, ForeignKey,
                        Integer, String, Text, UniqueConstraint, func)
from sqlalchemy.orm import relationship

from app.core.database import Base

# Estados del acta de segunda vuelta. Espejo de los estados que publica la
# ONPE en el portal de resultados, más los dos estados internos del sistema.
ESTADOS_ACTA_SV = (
    "PENDIENTE",       # mesa del padrón sin acta registrada todavía
    "DIGITADA",        # registrada y cuadra, aún no contabilizada
    "CONTABILIZADA",   # suma al cómputo (equivale a "contabilizada" ONPE)
    "OBSERVADA",       # registrada con descuadre: no suma hasta resolverse
    "ENVIADA_JEE",     # observada/impugnada, en manos del Jurado Electoral
    "ANULADA",         # acta anulada: no suma, pero cuenta en el avance
)

# Estados que SÍ suman al cómputo. Sólo CONTABILIZADA: un acta observada o
# enviada al JEE no puede adelantar un resultado (principio ONPE).
ESTADOS_QUE_SUMAN = ("CONTABILIZADA",)

# Estados que ya tienen acta física registrada (para el % de avance).
ESTADOS_CON_ACTA = ("DIGITADA", "CONTABILIZADA", "OBSERVADA", "ENVIADA_JEE", "ANULADA")


class SvProceso(Base):
    """Proceso electoral de segunda vuelta (uno por ámbito y vuelta)."""

    __tablename__ = "sv_procesos"
    id = Column(Integer, primary_key=True, index=True)
    codigo = Column(String(40), unique=True, nullable=False, index=True)
    nombre = Column(String(160), nullable=False)
    tipo = Column(String(20), default="REGIONAL", nullable=False)
    vuelta = Column(Integer, default=2, nullable=False)
    ambito_ubigeo = Column(String(6), default="040000", nullable=False, index=True)
    ambito_nombre = Column(String(80), default="Arequipa")
    fecha_jornada = Column(Date)
    # PROGRAMADO | EN_CURSO | CONTABILIZADO | CERRADO
    estado = Column(String(20), default="PROGRAMADO", nullable=False)
    # REAL | DEMO. El frontend muestra un aviso visible cuando es DEMO: los
    # votos cargados son una simulación, nunca un resultado oficial.
    modo = Column(String(10), default="REAL", nullable=False)
    # Texto normativo que sustenta el proceso (se muestra en el panel ONPE).
    norma_ref = Column(Text)
    acta_total_padron = Column(Integer)  # mesas del padrón al momento del corte
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    candidatos = relationship("SvCandidato", back_populates="proceso",
                              cascade="all, delete-orphan")


class SvCandidato(Base):
    """Fórmula (gobernador + vicegobernador) que compite en la segunda vuelta.

    ``orden_cedula`` es la posición impresa en la cédula de sufragio. En la
    segunda vuelta el orden NO es el sorteo de la primera: se ordena por los
    votos obtenidos en la primera elección (de mayor a menor), criterio que
    aplica la ONPE al elaborar la cédula del balotaje.
    """

    __tablename__ = "sv_candidatos"
    id = Column(Integer, primary_key=True, index=True)
    proceso_id = Column(Integer, ForeignKey("sv_procesos.id", ondelete="CASCADE"),
                        nullable=False, index=True)
    organizacion = Column(String(160), nullable=False)
    nombre = Column(String(160), nullable=False)
    dni = Column(String(8))
    cargo = Column(String(40), default="GOBERNADOR_REGIONAL", nullable=False)
    vice_nombre = Column(String(160))
    vice_dni = Column(String(8))
    color = Column(String(9), default="#1D4ED8")
    symbol = Column(String)
    foto_url = Column(String)
    orden_cedula = Column(Integer, default=1, nullable=False)
    # Contexto de la primera vuelta: sustenta que esta fórmula pasó al balotaje.
    votos_primera_vuelta = Column(Integer)
    pct_primera_vuelta = Column(Float)
    sort_order = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    proceso = relationship("SvProceso", back_populates="candidatos")


class SvActa(Base):
    """Acta de sufragio de la segunda vuelta para UNA mesa del padrón.

    Cabecera del acta: electores hábiles, total de ciudadanos que votaron,
    blancos, nulos e impugnados. Los votos por organización viven en
    ``sv_votos`` (una fila por candidato), no en columnas fijas: si mañana el
    JEE repone una tercera lista, el modelo no cambia.
    """

    __tablename__ = "sv_actas"
    id = Column(Integer, primary_key=True, index=True)
    proceso_id = Column(Integer, ForeignKey("sv_procesos.id", ondelete="CASCADE"),
                        nullable=False, index=True)
    mesa_id = Column(Integer, ForeignKey("tables.id", ondelete="CASCADE"),
                     nullable=False, index=True)
    numero_mesa = Column(String(10), nullable=False, index=True)
    ubigeo = Column(String(6), index=True)
    local_nombre = Column(String(200))
    electores_habiles = Column(Integer, default=0)
    total_votantes = Column(Integer, default=0)
    blancos = Column(Integer, default=0)
    nulos = Column(Integer, default=0)
    impugnados = Column(Integer, default=0)
    estado = Column(String(20), default="CONTABILIZADA", nullable=False, index=True)
    # total_votantes - (Σ votos + blancos + nulos + impugnados). 0 = cuadra.
    diferencia = Column(Integer, default=0)
    observacion = Column(Text)
    imagen_url = Column(String)
    # Doble confirmación de la regla S6 (concentración atípica) y S7 (empate).
    confirmada_doble = Column(Boolean, default=False, nullable=False)
    digitador_email = Column(String(160))
    digitada_at = Column(DateTime(timezone=True), server_default=func.now())
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        UniqueConstraint("proceso_id", "mesa_id", name="uq_sv_acta_mesa"),
    )
    votos = relationship("SvVoto", back_populates="acta",
                         cascade="all, delete-orphan")


class SvVoto(Base):
    """Votos de una organización en un acta de segunda vuelta."""

    __tablename__ = "sv_votos"
    id = Column(Integer, primary_key=True, index=True)
    acta_id = Column(Integer, ForeignKey("sv_actas.id", ondelete="CASCADE"),
                     nullable=False, index=True)
    candidato_id = Column(Integer, ForeignKey("sv_candidatos.id", ondelete="CASCADE"),
                          nullable=False, index=True)
    votos = Column(Integer, default=0, nullable=False)

    __table_args__ = (
        UniqueConstraint("acta_id", "candidato_id", name="uq_sv_voto_acta_cand"),
    )
    acta = relationship("SvActa", back_populates="votos")
    candidato = relationship("SvCandidato")


class SvAuditoria(Base):
    """Bitácora append-only de rectificaciones sobre actas de segunda vuelta.

    La segunda vuelta se define por pocos votos: toda modificación de un acta
    ya contabilizada debe quedar trazada con su motivo y el diff completo.
    """

    __tablename__ = "sv_auditoria"
    id = Column(Integer, primary_key=True, index=True)
    acta_id = Column(Integer, ForeignKey("sv_actas.id", ondelete="CASCADE"),
                     nullable=False, index=True)
    numero_mesa = Column(String(10), nullable=False, index=True)
    accion = Column(String(12), nullable=False)  # CREAR | MODIFICAR | ANULAR
    usuario_email = Column(String(160), nullable=False)
    usuario_rol = Column(String(30))
    ip = Column(String(45))
    valores_anteriores = Column(Text, nullable=False, default="{}")
    valores_nuevos = Column(Text, nullable=False, default="{}")
    motivo = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
