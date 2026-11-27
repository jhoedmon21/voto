"""Configuración del ETL ONPE — lee variables de entorno (.env).

Todas las rutas de salida viven bajo onpe_etl/data/ para no mezclar
con los datos del sistema. La URL de base de datos por defecto apunta
al SQLite del backend (votopaucarpata.db) y puede cambiarse a
PostgreSQL (postgresql+psycopg2://user:pass@host:5432/db) sin tocar código.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

# Cargar .env si existe python-dotenv; si no, seguimos con las variables del entorno.
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent / ".env")
except ImportError:
    pass

RAIZ_REPO = Path(__file__).resolve().parents[1]
DIR_BACKEND = RAIZ_REPO / "backend"

# ---------------------------------------------------------------------------
# Portal (sólo lectura; sin credenciales: contenido público)
# ---------------------------------------------------------------------------
ONPE_BASE = os.getenv("ONPE_BASE_URL", "https://resultadoelectoral.onpe.gob.pe")
RUTA_ACTAS = os.getenv("ONPE_RUTA_ACTAS", "/main/actas")
DEPARTAMENTO = os.getenv("ONPE_DEPARTAMENTO", "AREQUIPA")
UBIGEO_DEPT = os.getenv("ONPE_UBIGEO_DEPT", "04")          # prefijo INEI de Arequipa
NIVELES = tuple(
    n.strip()
    for n in os.getenv("ONPE_NIVELES", "regional,consejero,provincial,distrital").split(",")
    if n.strip()
)

# ---------------------------------------------------------------------------
# Base de datos destino (esquema existente del sistema)
# ---------------------------------------------------------------------------
DB_URL = os.getenv("ONPE_DB_URL", f"sqlite:///{(DIR_BACKEND / 'votopaucarpata.db').as_posix()}")

# Padrón local de referencia: jerarquía completa Arequipa (mesa → ubigeo/local).
# Generado en esta sesión desde el actas.xlsx oficial (4.193 mesas).
PADRON_CSV = Path(os.getenv(
    "ONPE_PADRON_CSV",
    str(RAIZ_REPO / "onpe-scraper" / "data" / "onpe" / "erm2026" / "padron_arequipa_oficial.csv"),
))

# ---------------------------------------------------------------------------
# Ritmo respetuoso y reintentos
# ---------------------------------------------------------------------------
PAUSA_SEG = float(os.getenv("ONPE_PAUSA_SEG", "1.5"))       # 1 req cada 1.5 s ≈ 0.7 req/s
REINTENTOS = int(os.getenv("ONPE_REINTENTOS", "4"))          # backoff exponencial 2^n
TIMEOUT_SEG = int(os.getenv("ONPE_TIMEOUT_SEG", "30"))
USER_AGENT = os.getenv(
    "ONPE_USER_AGENT",
    "VotoPaucarpataETL/1.0 (sistema de cómputo electoral Arequipa 2026; "
    "uso responsable de datos públicos ONPE)",
)
ESPERA_CAPTCHA_SEG = int(os.getenv("ONPE_ESPERA_CAPTCHA_SEG", "900"))  # 15 min p/ resolver a mano

# ---------------------------------------------------------------------------
# Rutas de trabajo del ETL
# ---------------------------------------------------------------------------
DIR_ETL = Path(__file__).resolve().parent
DIR_DATA = DIR_ETL / "data"
DIR_RAW = DIR_DATA / "raw"            # una carpeta por mesa: {mesa}/{nivel}.json
DIR_IMAGENES = DIR_DATA / "actas_img" # {ubigeo}_{mesa}_{nro_acta}.jpg|.pdf
DIR_MUESTRAS = DIR_DATA / "muestras"  # volcadas por el parser cuando el mapeo falla
CHECKPOINT = DIR_DATA / "checkpoint.json"
ENDPOINTS_DOC = DIR_DATA / "endpoints_descubiertos.json"     # salida del descubrimiento
ENDPOINTS_CFG = DIR_DATA / "endpoints.json"                 # config editada que usa el extractor
INFORME = DIR_DATA / "reporte_final.md"

for _d in (DIR_DATA, DIR_RAW, DIR_IMAGENES, DIR_MUESTRAS):
    _d.mkdir(parents=True, exist_ok=True)

# Permitir importar los modelos del backend (app.core.models) desde este paquete.
if str(DIR_BACKEND) not in sys.path:
    sys.path.insert(0, str(DIR_BACKEND))

# ⚠️ La app usa una ruta SQLite RELATIVA ("sqlite:///./votopaucarpata.db"),
# que se resuelve según el CWD. Para que el ETL siempre hable con la BD REAL
# del backend (esté donde esté el CWD), fijamos la variable de entorno que
# pydantic-settings lee (DATABASE_URL) ANTES de importar cualquier módulo app.*.
if not os.environ.get("DATABASE_URL") or os.environ.get("DATABASE_URL", "").startswith("sqlite:///./"):
    os.environ["DATABASE_URL"] = f"sqlite:///{(DIR_BACKEND / 'votopaucarpata.db').as_posix()}"


def log(msg: str) -> None:
    """Log simple con timestamp, tolerante a consolas CP-1252 (sin emojis)."""
    from datetime import datetime
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)