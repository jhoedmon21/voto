-- ============================================================================
--  Zona de datos ONPE — resultados oficiales por acta (ERM 2026, Arequipa)
--  Complemento de schema_arequipa.sql + migracion_digitador_global.sql
--
--  Qué aporta:
--    1. onpe_actas      — cabecera de acta publicada por la ONPE, por
--                         (numero_mesa, nivel). NUNCA toca `actas` ni
--                         `mesas`: zona separada para comparar.
--    2. onpe_votos      — votos por organización (texto ONPE) con
--                         candidato_id resuelto (NULL si no hay cruce).
--    3. onpe_validaciones — log APPEND-ONLY de cada comparación API.
--
--  Orden de ejecución (psql):
--      psql -d computo_arequipa -v ON_ERROR_STOP=1 -f backend/sql/onpe_resultados_schema.sql
--
--  Idempotente: se puede re-ejecutar sin daño.
--  Prototipo SQLite: las tablas se crean vía SQLAlchemy (Base.metadata.create_all);
--  este archivo gobierna el PostgreSQL productivo (doble fuente de verdad conocida:
--  no existe Alembic — ver PROYECTO.md §10).
-- ============================================================================

-- ---------------------------------------------------------------------------
--  1. onpe_actas
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS onpe_actas (
    id                BIGSERIAL    PRIMARY KEY,
    numero_mesa       VARCHAR(20)  NOT NULL,             -- sin guion (llave zona, ver app/onpe_keys.py)
    ubigeo            CHAR(6),                           -- INEI 04xxxx (Arequipa)
    nivel             VARCHAR(12)  NOT NULL,             -- regional|provincial|distrital|consejero
    estado_onpe       VARCHAR(15)  NOT NULL DEFAULT 'CONTABILIZADA',
                       -- CONTABILIZADA|OBSERVADA|ANULADA|ENVIADA_A_JEE
    electores_habiles INTEGER,                           -- real ONPE: SOLO se reporta
    total_votantes    INTEGER,
    blancos           INTEGER      NOT NULL DEFAULT 0,
    nulos             INTEGER      NOT NULL DEFAULT 0,
    impugnados        INTEGER      NOT NULL DEFAULT 0,
    imagen_ref        TEXT,                              -- URL/ruta de referencia; NO satisface R5
    fuente            VARCHAR(120),                      -- archivo/URL de origen
    descargado_at     TIMESTAMPTZ  NOT NULL DEFAULT now(),
    hash_origen       CHAR(40),                          -- SHA-1 del renglón normalizado
    CONSTRAINT uq_onpe_acta_mesa_nivel UNIQUE (numero_mesa, nivel)
);
CREATE INDEX IF NOT EXISTS ix_onpe_actas_ubigeo ON onpe_actas (ubigeo);
CREATE INDEX IF NOT EXISTS ix_onpe_actas_nivel  ON onpe_actas (nivel);
CREATE INDEX IF NOT EXISTS ix_onpe_actas_descargado_at ON onpe_actas (descargado_at);

-- ---------------------------------------------------------------------------
--  2. onpe_votos
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS onpe_votos (
    id            BIGSERIAL     PRIMARY KEY,
    acta_id       BIGINT        NOT NULL REFERENCES onpe_actas (id) ON DELETE CASCADE,
    organizacion  VARCHAR(200)  NOT NULL,   -- texto ONPE tal cual (no es llave de comparación)
    candidato_id  BIGINT,                   -- nullable: cruce no resuelto no se adivina
    votos         INTEGER       NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_onpe_votos_acta ON onpe_votos (acta_id);
CREATE INDEX IF NOT EXISTS ix_onpe_votos_org  ON onpe_votos (organizacion);

-- ---------------------------------------------------------------------------
--  3. onpe_validaciones (append-only)
--     acta_id → actas(id) UUID del esquema productivo; en el prototipo ORM
--     apunta a tables.id (integer), ver app/core/models.py.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS onpe_validaciones (
    id             BIGSERIAL    PRIMARY KEY,
    acta_id        UUID         NOT NULL REFERENCES actas (id) ON DELETE CASCADE,
    nivel          VARCHAR(12)  NOT NULL,
    resultado      VARCHAR(20)  NOT NULL,
                    -- COINCIDE|DIFIERE|ONPE_NO_DISPONIBLE|ONPE_OBSERVADA|LOCAL_INCOMPLETA
    diff_json      JSONB,       -- diferencias por candidato y por pie
    usuario_id     UUID         REFERENCES usuarios (id) ON DELETE SET NULL,
    usuario_email  VARCHAR(160),
    created_at     TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_onpe_validaciones_acta ON onpe_validaciones (acta_id);
CREATE INDEX IF NOT EXISTS ix_onpe_validaciones_resultado ON onpe_validaciones (resultado);

-- Append-only estricto: prohibir UPDATE y DELETE (la API ya solo INSERTA).
-- Los dueños de las tablas deben ajustar los roles según su esquema de GRANTs.
-- Ejemplo:
--   REVOKE UPDATE, DELETE ON onpe_validaciones FROM app_lectura, app_escritura;
