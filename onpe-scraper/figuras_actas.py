"""Descarga y registro de las FIGURAS de acta (PDF / imagen escaneada).

Modulo compartido por `bajar_figuras_actas.py` (descarga en solitario) y
`buscar_mesas_locales.py` (que las baja en la misma sesion del navegador, para
no gastar una segunda ventana del WAF).

Por que en la misma sesion: el recurso escaso no es el ancho de banda, es el
**presupuesto de peticiones del WAF**, que se repone con cada CAPTCHA. Abrir un
segundo navegador pelea por el perfil y divide ese presupuesto.

Destino: ``backend/storage/actas_onpe/<nivel>/<mesa>.pdf``. El backend ya
sirve ``/storage``, asi que quedan accesibles desde la interfaz.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
DATA = RAIZ / "data"
LOG = DATA / "figuras.jsonl"
DESTINO = RAIZ.parent / "backend" / "storage" / "actas_onpe"

# Niveles que interesan por defecto: el acta de gobernador y la distrital.
NIVELES_POR_DEFECTO = ("regional", "distrital")


def ruta_destino(nivel: str, mesa: str, como: str) -> Path:
    carpeta = DESTINO / nivel
    carpeta.mkdir(parents=True, exist_ok=True)
    return carpeta / f"{mesa}.{'pdf' if como == 'pdf' else 'jpg'}"


def ya_tenida(nivel: str, mesa: str) -> Path | None:
    """Ruta ya descargada de ese acta, sea en PDF o en imagen."""
    for ext in ("pdf", "jpg"):
        p = DESTINO / nivel / f"{mesa}.{ext}"
        if p.exists() and p.stat().st_size > 0:
            return p
    return None


def registrar(*, mesa: str, ubigeo: str, nivel: str, id_acta, formato: str,
              bytes_: int, content_type: str, archivo: Path) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({
            "mesa": mesa, "ubigeo": ubigeo, "nivel": nivel, "id_acta": id_acta,
            "formato": formato, "bytes": bytes_, "content_type": content_type,
            "archivo": str(archivo),
            "descargado_at": datetime.now(timezone.utc).isoformat(),
        }, ensure_ascii=False) + "\n")


def resumen() -> dict[str, int]:
    """Cuantas figuras hay por nivel (para informe rapido)."""
    conteo: dict[str, int] = {}
    if DESTINO.exists():
        for sub in DESTINO.iterdir():
            if sub.is_dir():
                conteo[sub.name] = sum(1 for p in sub.iterdir() if p.is_file())
    return conteo