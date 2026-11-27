"""Consulta de identidad por DNI (RENIEC a través de proveedores).

El sistema **no tiene padrón nacional de ciudadanos**: conoce a los usuarios que
dio de alta y el padrón de mesas (electores hábiles, sin nombres). Para no
escribir a mano un nombre que ya existe en RENIEC, el alta le pide el registro
al primer proveedor que responda.

**Fuentes gratis primero.** Por defecto se usa `api.apis.net.pe/v1/dni`, que
responde sin token ni registro y devuelve nombres y apellidos. `DNI_API_FUENTES`
acepta una lista separada por comas y se prueban en orden. Un proveedor de pago
(`DNI_API_URL` + `DNI_API_TOKEN`) se agrega **al final** de la cadena, sólo si
hay token: así el gratis se agota primero y el de pago cubre el límite diario.

El domicilio no se pide: ningún proveedor de DNI lo entrega (es dato protegido,
no público), así que la dirección se escribe a mano en el alta.

Reglas de la casa:

* **Nunca se inventa un nombre** ni se deduce del DNI.
* **Un DNI que no existe es `no_encontrado`**, no un nombre vacío.
* **Si el gratis devuelve 429** (límite por IP), se sigue con el siguiente; si
  no hay siguiente, se responde `limite` y el operador escribe a mano. La
  jornada no se detiene porque un tercero esté caído o saturado.
* **Caché en memoria** (6 h): el mismo DNI se consulta al escribir y otra vez al
  reintentar, y cada consulta gratis consume cuota.
"""
from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

_TTL_SEGUNDOS = 6 * 3600
_cache: dict[str, tuple[float, dict[str, str]]] = {}


class DniSinProveedor(Exception):
    """No hay ninguna fuente configurada."""


class DniNoEncontrado(Exception):
    """Todas las fuentes dicen que ese DNI no existe."""


class DniLimite(Exception):
    """Las fuentes gratis agotaron su cuota y no hay proveedor de pago."""


class DniProveedorCaido(Exception):
    """Timeout, 5xx o respuesta ilegible en todas las fuentes."""


def _fuentes() -> list[tuple[str, bool]]:
    """(url, usa_token) en orden: gratis primero, de pago al final."""
    gratis = [u.strip() for u in settings.dni_api_fuentes.split(",") if u.strip()]
    fuentes: list[tuple[str, bool]] = [(u, False) for u in gratis]
    if settings.dni_api_token.strip() and settings.dni_api_url.strip():
        fuentes.append((settings.dni_api_url.strip(), True))
    return fuentes


def disponible() -> bool:
    return bool(_fuentes())


def _texto(valor: Any) -> str:
    return " ".join(str(valor or "").split())


def _normalizar(payload: Any) -> dict[str, str] | None:
    """Acepta las formas de los proveedores peruanos.

    apis.net.pe:   {"nombres", "apellidoPaterno", "apellidoMaterno", "direccion"}
    apiperu.dev:   {"data": {"nombres", "apellido_paterno", "apellido_materno"}}
    apisperu.com:  {"data": {"nombres", "apellidoPaterno", "apellidoMaterno"}}
    otros:         {"data": {"nombre_completo": "PATERNO MATERNO NOMBRES"}}
    """
    if not isinstance(payload, dict):
        return None
    datos = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    if not isinstance(datos, dict):
        return None

    nombres = _texto(datos.get("nombres") or datos.get("nombre"))
    paterno = _texto(
        datos.get("apellido_paterno")
        or datos.get("apellidoPaterno")
        or datos.get("apellidos")
    )
    materno = _texto(datos.get("apellido_materno") or datos.get("apellidoMaterno"))
    completo = _texto(datos.get("nombre_completo") or datos.get("nombreCompleto"))

    # El DNI imprime «PATERNO MATERNO NOMBRES»: si sólo llega el nombre completo,
    # se parte por ahí. Con menos de tres palabras no se adivina.
    if (not nombres or not paterno) and completo:
        partes = completo.split()
        if len(partes) >= 3:
            paterno = paterno or partes[0]
            materno = materno or partes[1]
            nombres = nombres or " ".join(partes[2:])

    if not nombres:
        return None

    # El registro completo sirve para confirmar que es la persona correcta en la
    # puerta del local; si el proveedor no lo manda, se deja vacío.
    direccion = _texto(
        datos.get("direccion")
        or " ".join(
            filter(None, [
                _texto(datos.get("viaTipo")),
                _texto(datos.get("viaNombre")),
                _texto(datos.get("numero")),
            ])
        )
    )
    return {
        "nombres": nombres,
        "apellido_paterno": paterno,
        "apellido_materno": materno,
        "apellidos": _texto(f"{paterno} {materno}"),
        "direccion": direccion,
        "distrito": _texto(datos.get("distrito")),
        "provincia": _texto(datos.get("provincia")),
        "ubigeo": _texto(datos.get("ubigeo")),
    }


def _cabeceras(con_token: bool) -> dict[str, str]:
    cabeceras = {"Accept": "application/json"}
    if con_token:
        token = settings.dni_api_token.strip()
        prefijo = settings.dni_api_token_prefix.strip()
        cabeceras[settings.dni_api_token_header] = f"{prefijo} {token}" if prefijo else token
    return cabeceras


def consultar(dni: str) -> dict[str, str]:
    """Registro del DNI, probando las fuentes en orden.

    Lanza una excepción distinta por cada modo de fallo para que la pantalla
    pueda decir qué pasó sin adivinar.
    """
    ahora = time.time()
    guardado = _cache.get(dni)
    if guardado and ahora - guardado[0] < _TTL_SEGUNDOS:
        return guardado[1]

    fuentes = _fuentes()
    if not fuentes:
        raise DniSinProveedor("sin fuentes de consulta configuradas")

    hubo_limite = False
    ultimo_error = ""
    for url, con_token in fuentes:
        try:
            respuesta = httpx.get(
                url.format(dni=dni),
                headers=_cabeceras(con_token),
                timeout=settings.dni_api_timeout,
            )
        except httpx.HTTPError as exc:
            ultimo_error = str(exc)
            continue

        if respuesta.status_code == 429:
            hubo_limite = True
            logger.info("DNI %s: fuente %s sin cuota", dni, url)
            continue
        if respuesta.status_code == 404:
            continue          # esa fuente no lo tiene; puede que otra sí
        if respuesta.status_code >= 400:
            ultimo_error = f"HTTP {respuesta.status_code}"
            continue

        try:
            payload = respuesta.json()
        except ValueError:
            ultimo_error = "respuesta no JSON"
            continue

        if isinstance(payload, dict) and payload.get("success") is False:
            continue

        datos = _normalizar(payload)
        if not datos:
            continue

        if len(_cache) > 2000:      # el proceso vive días; no crece sin techo
            _cache.clear()
        _cache[dni] = (ahora, datos)
        logger.info("DNI %s consultado en %s", dni, url)
        return datos

    if hubo_limite:
        raise DniLimite("cuota agotada en las fuentes gratuitas")
    if ultimo_error:
        raise DniProveedorCaido(ultimo_error)
    raise DniNoEncontrado(dni)


def limpiar_cache() -> None:
    """Sólo para tests: deja la caché como recién arrancada."""
    _cache.clear()
