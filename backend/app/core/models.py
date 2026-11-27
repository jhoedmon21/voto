"""VotoPaucarpata Engine — SQLAlchemy ORM models."""
from datetime import datetime

from sqlalchemy import (Boolean, Column, DateTime, Float, ForeignKey, Integer,
                        String, Text, UniqueConstraint, func)
from sqlalchemy.orm import relationship

from app.core.database import Base

# Roles del sistema (RBAC descentralizado del esquema PostgreSQL)
# Jerarquía operativa completa (migracion_jerarquia_completa.sql):
#   SUPER_ADMIN → COORD_PROVINCIAL → RESPONSABLE_DISTRITAL(=COORD_DISTRITAL)
#   → COORD_LOCAL → DELEGADO_MESA(=PERSONERO)
# Rol transversal (migracion_digitador_global.sql):
#   DIGITADOR_GLOBAL → alcance nacional, ignora filtros ubigeo; crea/rectifica
#   cualquier acta con auditoría obligatoria.
ROLES_SISTEMA = (
    "SUPER_ADMIN",
    "DIGITADOR_GLOBAL",
    "COORD_PROVINCIAL",
    "RESPONSABLE_DISTRITAL",
    "COORD_LOCAL",
    "DELEGADO_MESA",
    "PERSONERO",
)

# Roles con alcance nacional: [] significa "todo el país", sin filas en
# usuario_alcance. Todo chequeo territorial debe usar es_rol_global() para
# omitir el scope geográfico (ver app/core/auth.py).
ROLES_GLOBALES = ("SUPER_ADMIN", "DIGITADOR_GLOBAL")


class Usuario(Base):
    """Usuario del sistema. Espejo de `usuarios` del esquema PostgreSQL."""
    __tablename__ = "usuarios"
    id = Column(Integer, primary_key=True, index=True)
    # Un personero es un registro del equipo, no una cuenta del sistema: nace
    # sin correo y sin clave, y por eso las dos columnas admiten NULL. Los
    # demás roles sí los exigen (los valida el router de auth).
    email = Column(String(160), unique=True, nullable=True, index=True)
    dni = Column(String(8), unique=True, nullable=False)
    nombres = Column(String(80), nullable=False)
    apellidos = Column(String(80), nullable=False)
    telefono = Column(String(20))
    password_hash = Column(String(100), nullable=True)
    rol = Column(String(30), nullable=False, default="PERSONERO")
    activo = Column(Boolean, default=True, nullable=False)
    intentos_fallidos = Column(Integer, default=0, nullable=False)
    bloqueado_hasta = Column(DateTime(timezone=True))
    ultimo_acceso = Column(DateTime(timezone=True))
    debe_cambiar_clave = Column(Boolean, default=True, nullable=False)
    # Ficha del personero: las dos caras del DNI quedan archivadas como
    # evidencia del alta (la foto se sube desde el registro de personeros).
    foto_dni_url = Column(String(300))
    foto_dni_reverso_url = Column(String(300))
    dni_foto_registrada_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    alcance = relationship("UsuarioAlcance", back_populates="usuario", cascade="all, delete-orphan")
    sesiones = relationship("Sesion", back_populates="usuario", cascade="all, delete-orphan")

    @property
    def nombre_completo(self) -> str:
        return f"{self.nombres} {self.apellidos}".strip()


class UsuarioAlcance(Base):
    """Alcance territorial: filas por ubigeo. SUPER_ADMIN no necesita (ve todo)."""
    __tablename__ = "usuario_alcance"
    usuario_id = Column(Integer, ForeignKey("usuarios.id", ondelete="CASCADE"), primary_key=True)
    ubigeo = Column(String(6), primary_key=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    usuario = relationship("Usuario", back_populates="alcance")


class UsuarioCredencial(Base):
    """Respaldo de la clave de una cuenta, en claro.

    El hash bcrypt es irreversible: sin esta fila no hay forma de volver a
    enviarle a un coordinador su acceso por WhatsApp ni de armar el Excel de
    contingencia. La clave se guarda justo cuando el admin la fija (alta o
    restablecimiento) — es la misma que se le entrega al usuario en ese
    momento, así que aquí no se revela nada que el admin no acabe de ver.

    Borrar el usuario limpia su fila a mano (en SQLite la FK no cascada).
    """
    __tablename__ = "usuario_credenciales"
    usuario_id = Column(Integer, ForeignKey("usuarios.id", ondelete="CASCADE"), primary_key=True)
    password_visible = Column(Text, nullable=False)
    actualizada_at = Column(DateTime(timezone=True), server_default=func.now(),
                            onupdate=func.now())


class Sesion(Base):
    """Sesión (token opaco). El token va al cliente; aquí sólo su SHA-256."""
    __tablename__ = "sesiones"
    id = Column(Integer, primary_key=True, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String(64), unique=True, nullable=False, index=True)
    dispositivo = Column(String(120))
    ip = Column(String(45))
    expira_at = Column(DateTime(timezone=True), nullable=False)
    revocada = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    usuario = relationship("Usuario", back_populates="sesiones")


class AccesoLog(Base):
    """Bitácora de intentos de acceso (detección de fuerza bruta)."""
    __tablename__ = "accesos_log"
    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(160), index=True)
    exitoso = Column(Boolean, nullable=False)
    ip = Column(String(45))
    user_agent = Column(String(220))
    detalle = Column(String(220))
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class Venue(Base):
    __tablename__ = "venues"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    sector = Column(String, nullable=False)
    address = Column(String)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    # Ubigeo INEI del distrito del local: llave del alcance territorial y de la
    # RLS. Los locales del prototipo son de Paucarpata (040112).
    ubigeo = Column(String(6), default="040112", index=True)
    total_tables = Column(Integer, default=0)
    # Coordinador del local: la persona que responde por ese colegio el día de
    # la jornada. Es del local, no del personero —todos los personeros de la IE
    # lo heredan—, y por eso vive aquí y no en `usuarios` ni en la asignación.
    coordinador_id = Column(
        Integer, ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True,
        index=True)
    coordinador = relationship("Usuario", foreign_keys=[coordinador_id])
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    tables = relationship("Table", back_populates="venue")


class Table(Base):
    __tablename__ = "tables"
    id = Column(Integer, primary_key=True, index=True)
    venue_id = Column(Integer, ForeignKey("venues.id"), nullable=False)
    numero_mesa = Column(String, unique=True, nullable=False, index=True)
    # Padrón ONPE por mesa: tope de la regla R2. Espejo de `mesas.electores_habiles`
    # del esquema PostgreSQL. Lo llena la ingesta (distribución) o el seed regional.
    electores_habiles = Column(Integer)
    processed = Column(Boolean, default=False)
    requires_review = Column(Boolean, default=False)
    status = Column(String, default="pending")
    ocr_confidence = Column(Float)
    image_url = Column(String)
    # Nota de cierre del acta (regla R1): p. ej. el descuadre entre la suma
    # digitada y el total del papel. La escribe la validación de cierre
    # (``services.processor.validar_cierre_acta``); la limpia cuando cuadra.
    observacion = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    venue = relationship("Venue", back_populates="tables")


class DistrictCandidate(Base):
    __tablename__ = "district_candidates"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    party = Column(String)
    # Ubigeo del ámbito que compite (040112 = Paucarpata). Sin esta columna las
    # tres tablas son listas planas: el mismo partido compite en decenas de
    # ámbitos (AHORA NACION - AN en 68) y los votos caerían en el ámbito ajeno.
    ubigeo = Column(String(6), index=True, default="")
    color = Column(String, default="#3b82f6")
    symbol = Column(String)
    photo_url = Column(String)
    sort_order = Column(Integer, default=0)


class RegionalCandidate(Base):
    __tablename__ = "regional_candidates"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    party = Column(String)
    ubigeo = Column(String(6), index=True, default="")  # 040000 = Arequipa
    color = Column(String, default="#8b5cf6")
    symbol = Column(String)
    photo_url = Column(String)
    sort_order = Column(Integer, default=0)


class ProvincialCandidate(Base):
    __tablename__ = "provincial_candidates"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    party = Column(String)
    ubigeo = Column(String(6), index=True, default="")  # 040100 = Arequipa
    color = Column(String, default="#10b981")
    symbol = Column(String)
    photo_url = Column(String)
    sort_order = Column(Integer, default=0)


class ConsejeroCandidate(Base):
    """Candidato a CONSEJERO REGIONAL.

    En la cédula real de la ONPE el Consejo Regional se elige **por provincia**
    (cada provincia renueva sus escaños con su propia columna en el acta), así
    que su ``ubigeo`` es provincial (``040X00``) y compite una candidatura por
    organización en cada provincia — el mismo patrón territorial de
    ``ProvincialCandidate``, con la oferta saliendo del expediente regional del
    JNE filtrando ``cargo == CONSEJERO_REGIONAL`` por provincia de postulación.
    """
    __tablename__ = "consejero_candidates"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    party = Column(String)
    ubigeo = Column(String(6), index=True, default="")  # 040100, 040200, ...
    color = Column(String, default="#f59e0b")
    symbol = Column(String)
    photo_url = Column(String)
    sort_order = Column(Integer, default=0)


class Record(Base):
    __tablename__ = "records"
    id = Column(Integer, primary_key=True, index=True)
    table_id = Column(Integer, ForeignKey("tables.id"), nullable=False)
    candidate_type = Column(String, nullable=False)  # district | provincial | regional
    candidate_id = Column(Integer, nullable=False)
    votes = Column(Integer, default=0)
    verified = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ActaMetadata(Base):
    __tablename__ = "acta_metadata"
    id = Column(Integer, primary_key=True, index=True)
    table_id = Column(Integer, ForeignKey("tables.id"), nullable=False)
    # Consolidado histórico DERIVADO, no un segundo origen de verdad: lo
    # reconstruye ``services.processor.sincronizar_consolidado_pie`` a partir
    # del pie por columna, así no puede divergir ni sumarse dos veces. La
    # regla ONPE real es POR COLUMNA (cada nivel tiene su pie con blancos/
    # nulos/impugnados); las columnas *_distrital/_provincial/_consejero/
    # _regional son la fuente de la validación por columna. Los endpoints
    # NO deben asignar estos campos directamente.
    votos_blancos = Column(Integer, default=0)
    votos_nulos = Column(Integer, default=0)
    votos_impugnados = Column(Integer, default=0)
    total_electores = Column(Integer)
    # Votantes que sufragaron según la cabecera del acta física: es la cifra
    # contra la que debe cuadrar CADA columna (NO los electores hábiles, que
    # casi siempre son más porque nadie está obligado a votar).
    total_votantes = Column(Integer)
    # Pie POR COLUMNA (norma ONPE): cada nivel del acta lleva sus propios
    # blancos, nulos e impugnados, y cuadra independientemente con los
    # votantes de la cabecera.
    blancos_distrital = Column(Integer, default=0)
    nulos_distrital = Column(Integer, default=0)
    impugnados_distrital = Column(Integer, default=0)
    blancos_provincial = Column(Integer, default=0)
    nulos_provincial = Column(Integer, default=0)
    impugnados_provincial = Column(Integer, default=0)
    blancos_consejero = Column(Integer, default=0)
    nulos_consejero = Column(Integer, default=0)
    impugnados_consejero = Column(Integer, default=0)
    blancos_regional = Column(Integer, default=0)
    nulos_regional = Column(Integer, default=0)
    impugnados_regional = Column(Integer, default=0)
    # Métricas del procesamiento de la imagen del acta (WebP en servidor):
    # permiten medir el espacio ahorrado frente a la foto original del celular.
    image_peso_original_kb = Column(Float, default=0.0)
    image_peso_final_kb = Column(Float, default=0.0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


# ===========================================================================
# Zona de datos del REGIONAL/MUNICIPAL (ONPE) — separada de `records` y
# `acta_metadata`. Nunca se sobrescriben las tablas del sistema: este espejo
# guarda lo publicado por la ONPE para comparar nuestras actas con las oficiales.
# Esquema DDL espejo: sql/onpe_resultados_schema.sql.
# ===========================================================================

class OnpeActa(Base):
    """Cabecera de acta ONPE por (numero_mesa, nivel). Upsert idempotente."""

    __tablename__ = "onpe_actas"
    id = Column(Integer, primary_key=True, index=True)
    numero_mesa = Column(String(20), nullable=False, index=True)
    ubigeo = Column(String(6), index=True)  # INEI 04xxxx (Arequipa)
    # Nombre del local de votación tal como lo publica la ONPE
    # (``nombreLocalVotacion``). Permite reconocer un COLEGIO NUEVO que aún no
    # está en ``venues`` y emparejar la mesa con su local cuando el ubigeo
    # tiene varios colegios. Nullable: el espejo antiguo no lo traía.
    local_nombre = Column(String(200))
    nivel = Column(String(12), nullable=False, index=True)  # regional|provincial|distrital|consejero
    estado_onpe = Column(String(15), default="CONTABILIZADA")  # CONTABILIZADA|OBSERVADA|ANULADA|ENVIADA_A_JEE
    electores_habiles = Column(Integer)  # real de la ONPE: solo se REPORTA (¿--actualizar-electores?)
    total_votantes = Column(Integer)
    blancos = Column(Integer, default=0)
    nulos = Column(Integer, default=0)
    impugnados = Column(Integer, default=0)
    imagen_ref = Column(String)  # URL o ruta de referencia; NO satisface la regla R5
    fuente = Column(String(120))
    descargado_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    hash_origen = Column(String(40))  # SHA-1 onpe_keys.hash_origen del renglón normalizado
    __table_args__ = (
        UniqueConstraint("numero_mesa", "nivel", name="uq_onpe_acta_mesa_nivel"),
    )
    votos = relationship("OnpeVoto", back_populates="acta", cascade="all, delete-orphan")


class OnpeVoto(Base):
    """Votos por organización en una acta ONPE.

    ``organizacion`` guarda el texto ONPE tal cual; ``candidato_id`` (nullable)
    es la mejor resolución del cruce contra nuestras tablas de candidatos
    (ubigeo + ``party`` normalizado, verificado con ``sort_order``): los no
    resueltos quedan NULL y se listan en el reporte, nunca se adivinan.
    """

    __tablename__ = "onpe_votos"
    id = Column(Integer, primary_key=True, index=True)
    acta_id = Column(Integer, ForeignKey("onpe_actas.id", ondelete="CASCADE"), nullable=False, index=True)
    organizacion = Column(String(200), nullable=False, index=True)
    candidato_id = Column(Integer, index=True)  # nullable: sin cruce resuelto
    votos = Column(Integer, default=0)
    acta = relationship("OnpeActa", back_populates="votos")


class OnpeValidacion(Base):
    """Log append-only de cada validación contra la ONPE (solo INSERT).

    ``acta_id`` = tables.id local (FK), ``resultado`` en
    COINCIDE|DIFIERE|ONPE_NO_DISPONIBLE|ONPE_OBSERVADA|LOCAL_INCOMPLETA y
    ``diff_json`` lleva el detalle de la comparación por candidato y por pie.
    """

    __tablename__ = "onpe_validaciones"
    id = Column(Integer, primary_key=True, index=True)
    acta_id = Column(Integer, ForeignKey("tables.id", ondelete="CASCADE"), nullable=False, index=True)
    nivel = Column(String(12), nullable=False, index=True)
    resultado = Column(String(20), nullable=False, index=True)
    diff_json = Column(Text)          # detalle de diferencias por candidato y por pie
    usuario_id = Column(Integer, ForeignKey("usuarios.id", ondelete="SET NULL"))
    usuario_email = Column(String(160))
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
# El semáforo VERDE/AMARILLO/ROJO de # ===========================================================================
# Zona ONPE - AGREGADOS por ambito electoral (resumen-general/*)
#
# Es una zona DISTINTA de onpe_actas/onpe_votos (que son por mesa). Aqui no hay
# mesa: hay ambito (NACIONAL / 04 / 0401 / 040112) y eleccion. Existe porque el
# portal publica el ranking, los totales y los datos del mapa de toda una
# region en UNA llamada, mientras que recorrer las 5.496 mesas exige una por
# acta (y el WAF del portal lo impide). Nunca escribe en `records`,
# `acta_metadata`, `onpe_actas` ni `onpe_validaciones`.
#
# En las tres tablas se guarda SIEMPRE el `payload` crudo que devolvio la ONPE:
# las columnas son una proyeccion comoda, no la fuente de verdad. Si mañana la
# ONPE anade un campo, esta en el JSON y no se pierde.
# ===========================================================================


class OnpeResumenTotales(Base):
    """Totales oficiales por ambito y eleccion (resumen-general/totales)."""

    __tablename__ = "onpe_resumen_totales"
    id = Column(Integer, primary_key=True, index=True)
    nivel = Column(String(12), nullable=False, index=True)   # regional|consejero|provincial|distrital
    ambito_ubigeo = Column(String(6), nullable=False, index=True)  # NACIONAL|04|0401|040112
    id_eleccion = Column(Integer, nullable=False, index=True)      # 1=gobernador 2=consejero 3=provincial 4=distrital
    fecha_actualizacion = Column(DateTime(timezone=True), index=True)
    total_actas = Column(Integer)                   # totalActas
    actas_contabilizadas = Column(Integer)          # contabilizadas (conteo)
    actas_enviadas_jee = Column(Integer)            # enviadasJee (conteo)
    actas_pendientes_jee = Column(Integer)           # pendientesJee (conteo)
    # La ONPE manda el AVANCE dos veces: como conteo y como porcentaje.
    pct_actas_contabilizadas = Column(Float)        # actasContabilizadas (%)
    pct_actas_enviadas_jee = Column(Float)          # actasEnviadasJee (%)
    pct_actas_pendientes_jee = Column(Float)        # actasPendientesJee (%)
    total_votos_emitidos = Column(Integer)
    total_votos_validos = Column(Integer)
    porcentaje_votos_emitidos = Column(Float)
    porcentaje_votos_validos = Column(Float)
    participacion_ciudadana = Column(Float)         # % (la ONPE lo manda con 3 decimales)
    # Derivado: la ONPE no lo manda, sale de emitidos / participacion.
    electorado = Column(Integer)
    payload = Column(Text)                          # JSON crudo, nunca se descarta
    descargado_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    __table_args__ = (
        UniqueConstraint("nivel", "ambito_ubigeo", "id_eleccion",
                         name="uq_onpe_resumen_totales"),
    )


class OnpeResumenOrganizacion(Base):
    """Ranking agregado oficial por organizacion (resumen-general/participantes)."""

    __tablename__ = "onpe_resumen_organizacion"
    id = Column(Integer, primary_key=True, index=True)
    nivel = Column(String(12), nullable=False, index=True)
    ambito_ubigeo = Column(String(6), nullable=False, index=True)
    id_eleccion = Column(Integer, nullable=False, index=True)
    codigo_agrupacion = Column(String(20), index=True)   # cCodigo de la ONPE
    organizacion = Column(String(200), index=True)       # texto ONPE tal cual
    posicion = Column(Integer)                           # posicion en la cedula
    votos = Column(Integer)
    porcentaje_votos_validos = Column(Float)
    porcentaje_votos_emitidos = Column(Float)
    payload = Column(Text)
    descargado_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    __table_args__ = (
        UniqueConstraint("nivel", "ambito_ubigeo", "id_eleccion", "codigo_agrupacion",
                         name="uq_onpe_resumen_org"),
    )


class OnpeResumenMapa(Base):
    """Dato por distrito para el mapa coropletico (resumen-general/mapa-calor)."""

    __tablename__ = "onpe_resumen_mapa"
    id = Column(Integer, primary_key=True, index=True)
    nivel = Column(String(12), nullable=False, index=True)
    id_eleccion = Column(Integer, nullable=False, index=True)
    ubigeo = Column(String(6), nullable=False, index=True)   # INEI del distrito
    codigo_agrupacion = Column(String(20), index=True)
    organizacion = Column(String(200), index=True)
    votos = Column(Integer)
    porcentaje = Column(Float)
    ganador = Column(Boolean, default=False)               # True si fue el ganador del distrito
    payload = Column(Text)
    descargado_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    __table_args__ = (
        UniqueConstraint("nivel", "id_eleccion", "ubigeo", "codigo_agrupacion",
                         name="uq_onpe_resumen_mapa"),
    )


# Cobertura de personeros — espejo del módulo PostgreSQL (modulo_campo_arequipa.sql)
# El semáforo VERDE/AMARILLO/ROJO de v_cobertura_locales se computa igual sobre
# estas tablas cuando el prototipo corre sobre SQLite.
# ===========================================================================

# Estados del personero (enum estado_personero del DDL)
ESTADOS_PERSONERO = ("ASIGNADO", "CONFIRMADO", "PRESENTE", "RETIRADO", "INHABILITADO")


class AsignacionPersonero(Base):
    """Personero asignado a una mesa (titular o suplente)."""
    __tablename__ = "asignacion_personeros"
    id = Column(Integer, primary_key=True, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False, index=True)
    mesa_id = Column(Integer, ForeignKey("tables.id"), nullable=False, index=True)
    tipo = Column(String(10), default="TITULAR", nullable=False)  # TITULAR | SUPLENTE
    estado = Column(String(20), default="ASIGNADO", nullable=False, index=True)
    asignado_por = Column(Integer, ForeignKey("usuarios.id"))
    notas = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class CheckinPersonero(Base):
    """Check-in GPS del personero al llegar al local (validación Haversine en API)."""
    __tablename__ = "checkins_personero"
    id = Column(Integer, primary_key=True, index=True)
    asignacion_id = Column(Integer, ForeignKey("asignacion_personeros.id"), nullable=False, index=True)
    latitud = Column(Float, nullable=False)
    longitud = Column(Float, nullable=False)
    presicion_m = Column(Float)
    dentro_de_radio = Column(Boolean, default=False, nullable=False)
    distancia_m = Column(Float)
    dispositivo = Column(String(120))
    created_at = Column(DateTime(timezone=True), server_default=func.now())


# ===========================================================================
# Auditoría del Digitador Global — espejo ORM de `acta_auditoria_global`
# (migracion_digitador_global.sql). Cada CREAR/MODIFICAR guarda quién, desde
# qué IP, cuándo, y el diff completo en JSON (antes/después). Append-only:
# la API sólo INSERTA, nunca UPDATE/DELETE.
# ===========================================================================

ACCIONES_AUDITORIA_ACTA = ("CREAR", "MODIFICAR")


class ActaRechazo(Base):
    """Log de intentos de registro rechazados por las reglas R0-R2.

    Alimenta el contador de actas vacías y otros rechazos del panel: cada
    409 del flujo de actas queda registrado con su regla, mesa y usuario.
    """

    __tablename__ = "acta_rechazos"
    id = Column(Integer, primary_key=True, index=True)
    numero_mesa = Column(String(6), nullable=False, index=True)
    tipo_eleccion = Column(String(20), nullable=False)
    regla = Column(String(40), nullable=False, index=True)
    mensaje = Column(String(400))
    usuario_email = Column(String(160))
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class ActaAuditoriaGlobal(Base):
    """Log estricto de cada intervención del Digitador Global sobre un acta."""

    __tablename__ = "acta_auditoria_global"
    id = Column(Integer, primary_key=True, index=True)
    # Acta intervenida (= tables.id del prototipo; mesa_id+tipo en el DDL UUID).
    acta_id = Column(Integer, ForeignKey("tables.id", ondelete="CASCADE"),
                     nullable=False, index=True)
    numero_mesa = Column(String(6), nullable=False, index=True)
    accion = Column(String(10), nullable=False, index=True)  # CREAR | MODIFICAR
    usuario_id = Column(Integer, ForeignKey("usuarios.id", ondelete="SET NULL"),
                        index=True)
    usuario_email = Column(String(160), nullable=False)
    usuario_rol = Column(String(30), nullable=False)
    ip = Column(String(45))
    valores_anteriores = Column(Text, nullable=False, default="{}")  # JSON
    valores_nuevos = Column(Text, nullable=False, default="{}")  # JSON
    motivo = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)