"""VotoPaucarpata Engine — application configuration."""
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Carpeta del backend (este fichero vive en backend/app/core/). Todo lo que se
# configure como ruta RELATIVA se ancla aqui.
#
# Motivo: `DATABASE_URL=sqlite:///./votopaucarpata.db` solo funciona si el
# proceso arranca con CWD=backend. Lanzado desde la raiz del repo, el mismo
# valor resuelve a OTRA base de datos (vacia) y el fallo es silencioso: no hay
# error de conexion, simplemente no aparecen las tablas. Ya ha pasado con los
# scripts de onpe-scraper, que corren desde la raiz.
BACKEND_DIR = Path(__file__).resolve().parents[2]


def _anclar(valor: str) -> str:
    """Convierte una ruta relativa en absoluta, respecto de BACKEND_DIR."""
    if not valor or not valor.startswith(("sqlite:///", "sqlite+pysqlite:///")):
        return valor                                   # PostgreSQL y demas: no tocar
    ruta = valor.split("///", 1)[-1]
    if not ruta or ruta == ":memory:" or ruta.startswith(":memory:"):
        return valor
    p = Path(ruta)
    if p.is_absolute():
        return valor
    return "sqlite:///" + str((BACKEND_DIR / p).resolve()).replace("\\", "/")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"), env_file_encoding="utf-8", extra="ignore")

    database_url: str = "sqlite:///./votopaucarpata.db"

    openai_api_key: str = ""
    openai_vision_model: str = "gpt-4o-mini"

    gemini_api_key: str = ""
    gemini_vision_model: str = "gemini-2.0-flash"

    # Local OCR (Tesseract + OpenCV pre-processing / fallback)
    local_ocr_enabled: bool = True
    tesseract_cmd: str = ""  # optional: path to tesseract binary (e.g. "C:\\Program Files\\Tesseract-OCR\\tesseract.exe")

    storage_backend: str = "local"  # local | supabase | s3 | cloudinary
    storage_local_dir: str = "./storage"
    supabase_url: str = ""
    supabase_key: str = ""
    s3_bucket: str = ""
    s3_region: str = "us-east-1"
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""

    ocr_confidence_threshold: float = 0.90
    watch_dir: str = "./whatsapp_actas_input"
    processed_dir: str = "./processed"
    review_dir: str = "./requires_review"

    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Credenciales de personeros (Fuerza Arequipeña): secreto HMAC que firma
    # el QR (FA-AREQUIPA|DNI|MESA|firma). Cambiar en producción (.env).
    credencial_qr_secret: str = "dev-fuerza-arequipena-cambiar"
    credencial_partido: str = "FUERZA AREQUIPEÑA"

    # Consulta de identidad por DNI (RENIEC a través de proveedores). La base
    # no tiene padrón de ciudadanos: sólo usuarios. Las fuentes GRATIS van
    # primero y sin token; el proveedor de pago se agrega al final sólo si hay
    # `DNI_API_TOKEN`, para cubrir el límite diario del gratis.
    #   DNI_API_FUENTES=https://api.apis.net.pe/v1/dni?numero={dni}
    #   DNI_API_URL=https://apiperu.dev/api/dni/{dni}
    #   DNI_API_TOKEN=...
    dni_api_fuentes: str = "https://api.apis.net.pe/v1/dni?numero={dni}"
    dni_api_url: str = "https://apiperu.dev/api/dni/{dni}"
    dni_api_token: str = ""
    dni_api_timeout: float = 8.0
    dni_api_token_header: str = "Authorization"
    dni_api_token_prefix: str = "Bearer"

    @field_validator("database_url", mode="after")
    @classmethod
    def _anclar_db(cls, v: str) -> str:
        return _anclar(v)

    @field_validator("storage_local_dir", "watch_dir", "processed_dir", "review_dir",
                     mode="after")
    @classmethod
    def _anclar_dir(cls, v: str) -> str:
        if not v:
            return v
        p = Path(v)
        return str((BACKEND_DIR / p).resolve()) if not p.is_absolute() else v

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()