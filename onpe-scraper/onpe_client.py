"""Cliente del backend de presentacion de resultados de la ONPE (ERM 2026).

Contrato descubierto leyendo el bundle de la SPA (`main-*.js`) y verificado
contra respuestas reales; NO es adivinado:

    GET /presentacion-backend/proceso/proceso-electoral-activo
    GET /presentacion-backend/proceso/{id}/elecciones
    GET /presentacion-backend/ubigeos/locales?idUbigeo=
    GET /presentacion-backend/ubigeos/distritos?idEleccion=&idAmbitoGeografico=&idUbigeoProvincia=
    GET /presentacion-backend/actas?pagina=&tamanio=
        &codigoLocalVotacion=&idAmbitoGeografico=&idUbigeo=
    GET /presentacion-backend/actas/buscar/mesa?codigoMesa=
    GET /presentacion-backend/actas/{idActa}

Tres detalles que condicionan todo el modulo y que costaron experimentally:

1. La SPA llama ``post()`` pero en realidad hace **GET** con los parametros del
   cuerpo (``this.httpClient.get(t,{params:ql(e)})``). Todo lo de arriba es GET.

2. El WAF de la ONPE no se conforma con la cookie ``aws-waf-token``: ademas
   mide la huella TLS, asi que ``requests`` recibe 403. La peticion tiene que
   salir desde el navegador, y por eso va con ``fetch`` DENTRO de la pagina.

3. El perfil persistente de Chrome se degradaba a los pocos segundos (la
   pestana moria en medio de la carga). Se usa por eso un navegador EFIMERO y
   se le inyecta la cookie de la sesion validada.

Alcance: solo Arequipa (ubigeo INEI 04xxxx), que es el padron del sistema.
"""
from __future__ import annotations

import asyncio
import json
import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parent
DATA = RAIZ / "data"
PERFIL = DATA / "perfil_onpe"          # solo lo usa `sesion_onpe.py`
COOKIES = DATA / "onpe_cookies.json"

BASE = "https://resultadoelectoral.onpe.gob.pe"
API = f"{BASE}/presentacion-backend"

PROCESO_ID = 4
PROCESO_ACRONIMO = "ERM2026"

# Identificadores de eleccion del ERM 2026 (constantes Ki/Gl del bundle).
ELECCION_GOBERNADOR = 1     # Gobernador y Vicegobernador  -> regional
ELECCION_CONSEJERO = 2      # Consejero Regional
ELECCION_PROVINCIAL = 3     # Municipal Provincial
ELECCION_DISTRITAL = 4      # Municipal Distrital

# idEleccion -> nivel canonico del sistema (onpe_keys.NIVEL_A_CANDIDATE_TYPE).
ELECCION_A_NIVEL = {
    ELECCION_GOBERNADOR: "regional",
    ELECCION_CONSEJERO: "consejero",
    ELECCION_PROVINCIAL: "provincial",
    ELECCION_DISTRITAL: "distrital",
}

# `idAmbitoGeografico` que usa el listado de actas (verificado: 1 trae filas).
AMBITO_ACTAS = 1

# Posiciones 80/81/82 del detalle: no son organizaciones, son el pie del acta.
POS_BLANCO = 80
POS_NULOS = 81
POS_IMPUGNADOS = 82

# Aterrizaje same-origin ESTATICO, y deliberado: entrar por /main/actas carga el
# router de la SPA, que redirige a /main/alcance-electoral. Un JSON estatico del
# mismo origen conserva cookies y huella TLS y no ejecuta nada de la SPA.
LANDING = f"{BASE}/assets/ubig/v1.json"

# `fetch` dentro de la pagina: hereda cookies, huella TLS y cabeceras del
# navegador real, que es lo unico que acepta el WAF.
JS_GET = """async ([url, params]) => {
    const qs = new URLSearchParams(params).toString();
    const resp = await fetch(qs ? url + '?' + qs : url,
        {credentials: 'include', headers: {'Accept': 'application/json'}});
    const texto = await resp.text();
    let cuerpo = texto;
    try { cuerpo = JSON.parse(texto); } catch (e) { /* no es JSON */ }
    return {status: resp.status, cuerpo: cuerpo, headers: Object.fromEntries(resp.headers)};
}"""


class OnpeError(RuntimeError):
    """Fallo al hablar con el portal (WAF, sesion caducada o error de negocio)."""


class SesionVacia(OnpeError):
    """El servidor devolvio cuerpo vacio: throttling, no dato."""


@dataclass
class Respuesta:
    status: int
    datos: Any


class OnpeClient:
    """Cliente del portal. Context manager, con reintentos y ritmo respetuoso.

        async with OnpeClient() as onpe:
            await onpe.proceso_activo()
    """

    def __init__(self, *, headless: bool = True, pausa: float = 1.5,
                 pausa_max: float = 3.0, reintentos: int = 4,
                 reintentos_apertura: int = 3, max_por_segundo: float = 2.0,
                 cookies: Path = COOKIES, perfil_persistente: Path | None = None,
                 reciclar_cada: int = 250) -> None:
        self.headless = headless
        self.pausa = pausa
        self.pausa_max = pausa_max
        self.reintentos = reintentos
        self.reintentos_apertura = reintentos_apertura
        self.cookies = cookies
        # Techo de peticiones por segundo, EXPLICITO. Es un portal publico del
        # Estado en plena publicacion de resultados: `max_por_segundo` es el
        # limite que nos ponemos nosotros, no el que el portal aguanta.
        self.max_por_segundo = max(0.05, max_por_segundo)
        self._proximo_turno = 0.0
        # Con perfil persistente se conserva el token del WAF entre corridas y
        # rinden mas llamadas que con un contexto efimero; ademas deja ver la
        # ventana para resolver el CAPTCHA cuando hace falta.
        self.perfil_persistente = perfil_persistente
        self._pw = None
        self._browser = None
        self._ctx = None
        self._page = None
        self._captcha_page = None
        self.llamadas = 0
        self.reinicios = 0
        self.pestanas_nuevas = 0
        self.vacios = 0
        # Reciclaje PROACTIVO de pestana. La pestaña que hace miles de `evaluate`
        # se degrada hasta que el navegador muere, y la muerte del navegador
        # obliga a reiniciar el contexto, que es lo que destruye el token del WAF
        # (y con el token, vienen los CAPTCHA). Reciclar la pestana ANTES de que
        # muera conserva el contexto y, con el, el presupuesto de llamadas.
        self.reciclar_cada = reciclar_cada
        self._llamadas_pestana = 0

    # -- ciclo de vida --------------------------------------------------
    async def __aenter__(self) -> "OnpeClient":
        from playwright.async_api import async_playwright

        self._pw = await async_playwright().start()
        # La PRIMERA apertura puede fallar igual que una re-apertura: un Chrome
        # anterior que aun no solto el candado del perfil, o el perfil quedo
        # marcado como cerrado sin limpiar (pasa si se mata el proceso). Mismo
        # trato que `_cerrar_y_reabrir`: reintentos con espera creciente, y solo
        # se propaga el error cuando ya no hay forma.
        ultimo: OnpeError | None = None
        for intento in range(1, self.reintentos_apertura + 1):
            try:
                await self._abrir()
                return self
            except OnpeError as exc:
                ultimo = exc
                print(f"  (abriendo navegador: intento {intento}/"
                      f"{self.reintentos_apertura} fallo -> {str(exc)[:80]})", flush=True)
                await self._cerrar_navegador()
                await asyncio.sleep(min(2 ** intento, 15))
        try:
            await self._pw.stop()
        except Exception:
            pass
        assert ultimo is not None
        raise ultimo

    async def __aexit__(self, *_exc) -> None:
        try:
            await self.cerrar_pestana_captcha()
        except Exception:
            pass
        await self._cerrar_navegador()
        try:
            await self._pw.stop()
        except Exception:
            pass

    async def _abrir(self) -> None:
        """Abre navegador efimero, inyecta la cookie de sesion y verifica acceso."""
        from playwright.async_api import Error as PWError

        try:
            if self.perfil_persistente:
                self._ctx = await self._pw.chromium.launch_persistent_context(
                    str(self.perfil_persistente), channel="chrome", headless=self.headless,
                    args=["--disable-features=Translate,TranslateUI",
                          "--disable-session-crashed-bubble", "--hide-crash-restore-bubble",
                          "--no-first-run", "--no-default-browser-check"],
                    locale="es-PE", viewport={"width": 1440, "height": 900})
            else:
                self._browser = await self._pw.chromium.launch(
                    channel="chrome", headless=self.headless,
                    args=["--disable-features=Translate,TranslateUI",
                          "--disable-blink-features=AutomationControlled",
                          "--no-first-run", "--no-default-browser-check"])
                self._ctx = await self._browser.new_context(
                    locale="es-PE", viewport={"width": 1440, "height": 900},
                    user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                                "(KHTML, like Gecko) Chrome/154.0.0.0 Safari/537.36"))
                cookies = self._leer_cookies()
                if cookies:
                    await self._ctx.add_cookies(cookies)
            self._page = self._ctx.pages[0] if self._ctx.pages else await self._ctx.new_page()
            await self._page.goto(LANDING, wait_until="domcontentloaded", timeout=90000)
            await asyncio.sleep(1.5)
            r = await self._page.evaluate(JS_GET, [f"{API}/proceso/proceso-electoral-activo", {}])
            if r["status"] == 200 and isinstance(r["cuerpo"], dict) and r["cuerpo"].get("success"):
                return
            raise OnpeError(
                f"El WAF no acepto la sesion (HTTP {r['status']}). Resuelve el challenge con "
                "`python onpe-scraper/sesion_onpe.py` y reintenta.")
        except PWError as exc:
            raise OnpeError(f"No se pudo abrir el navegador: {exc}") from exc

    def _leer_cookies(self) -> list[dict]:
        if not self.cookies.exists():
            raise OnpeError(
                f"No hay sesion guardada en {self.cookies}. Ejecuta primero "
                "`python onpe-scraper/sesion_onpe.py` (resuelve el CAPTCHA una vez).")
        crudas = json.loads(self.cookies.read_text(encoding="utf-8"))
        # Playwright exige `sameSite` explicito y con la forma exacta.
        validas = []
        for c in crudas:
            if not c.get("name") or c.get("value") is None:
                continue
            item = {"name": c["name"], "value": c["value"],
                    "domain": c.get("domain", ".resultadoelectoral.onpe.gob.pe"),
                    "path": c.get("path", "/")}
            if c.get("expires"):
                item["expires"] = c["expires"]
            ss = (c.get("sameSite") or "Lax").capitalize()
            item["sameSite"] = ss if ss in ("Strict", "Lax", "None") else "Lax"
            validas.append(item)
        return validas

    # -- transporte -----------------------------------------------------
    async def get(self, ruta: str, **params: Any) -> Respuesta:
        """GET al backend. Reintenta si el navegador muere; ritmo respetuoso."""
        from playwright.async_api import Error as PWError

        limpio = {k: v for k, v in params.items() if v not in (None, "")}
        url = f"{API}/{ruta.lstrip('/')}"

        r = None
        for intento in range(1, self.reintentos + 1):
            try:
                r = await self._page.evaluate(JS_GET, [url, limpio])
                break
            except PWError as exc:
                if intento == self.reintentos:
                    raise OnpeError(
                        f"El navegador murio {self.reintentos} veces en {ruta}: {exc}") from exc
                print(f"  (navegador caido en {ruta}; reintento {intento}/{self.reintentos})")
                await self._recuperar()

        self.llamadas += 1
        status, cuerpo = r["status"], r["cuerpo"]
        # 405/429: el WAF rechaza la llamada aunque la sesion parezca viva. Se
        # vio justo despues de un reinicio completo del contexto: la verificacion
        # de `_abrir` pasaba y la siguiente llamada ya volvia 405. No es un error
        # de negocio ni "no existe" (eso es 404): es un bloqueo pasajero, y hay
        # que tratarlo como el resto de bloqueos, para que el cargador espere al
        # humano en vez de descartar mesa tras mesa.
        if status in (405, 429):
            self.vacios += 1
            raise SesionVacia(f"[{status}] {url} {limpio} (bloqueo WAF)")
        if status >= 400:
            raise OnpeError(f"[{status}] {url} {limpio}: {str(cuerpo)[:300]}")
        if cuerpo == "" or cuerpo is None:
            # Cuerpo vacio = el WAF/limite nos corta; no es "cero actas".
            self.vacios += 1
            raise SesionVacia(f"[{status}] {url} {limpio}: respuesta vacia "
                              f"(#{self.vacios})")

        await self._esperar_turno()

        # Reciclaje preventivo. Si la pestana nueva falla NO se aborta la
        # llamada que ya salio bien: el fallo se ve en la siguiente, y ahi entra
        # `_recuperar` con el orden normal.
        self._llamadas_pestana += 1
        if self.reciclar_cada and self._llamadas_pestana >= self.reciclar_cada:
            try:
                await self._reciclar_pestana()
                print(f"  (pestana reciclada tras {self.reciclar_cada} llamadas; "
                      f"cookies refrescadas)", flush=True)
                await self.guardar_cookies()
            except Exception as exc:  # noqa: BLE001
                print(f"  (reciclaje de pestana no pudo: {str(exc)[:70]})", flush=True)

        return Respuesta(status, cuerpo)

    async def _reciclar_pestana(self) -> None:
        """Pestana nueva SIN tocar el contexto: conserva el token del WAF.

        Es la misma operacion que hace `_recuperar` cuando la pestana ya murio,
        pero hecha ANTES de que muera. La pestana que acumula miles de `evaluate`
        con respuestas grandes acaba arrastrando al navegador entero, y ese
        desenlace es el que cuesta un reinicio de contexto y un CAPTCHA.
        """
        vieja = self._page
        nueva = await self._ctx.new_page()
        await nueva.goto(LANDING, wait_until="domcontentloaded", timeout=90000)
        await asyncio.sleep(0.5)
        self._page = nueva
        self._llamadas_pestana = 0
        self.pestanas_nuevas += 1
        if vieja is not None and not vieja.is_closed():
            try:
                await vieja.close()
            except Exception:
                pass

    async def guardar_cookies(self) -> bool:
        """Vuelca las cookies ACTUALES del contexto vivo a `onpe_cookies.json`.

        Ese fichero era del 9-oct: cuando el contexto muere y hay que reabrir,
        la cookie guardada ya no sirve y el WAF bloquea con 405. Con esta copia
        fresca, el fallback tiene un token vigente sin pedirle nada a nadie.
        """
        try:
            crudas = await self._ctx.cookies()
            self.cookies.write_text(json.dumps(crudas, ensure_ascii=False, indent=2),
                                    encoding="utf-8")
            return True
        except Exception:
            return False

    async def _esperar_turno(self) -> None:
        """Espera su turno segun `max_por_segundo` (cuenco de fichas simple).

        Ademas de ser educado con un servidor publico, esto permite DIAGNOSTICAR
        de donde sale el limite: si el WAF corta siempre tras ~N llamadas,
        el tope es del portal; si corta siempre tras ~T segundos, el tope
        eramos nosotros. Sin esa medicion, cualquier "optimizacion" es adivinar.
        """
        ahora = time.monotonic()
        self._proximo_turno = max(self._proximo_turno, ahora) + (1.0 / self.max_por_segundo)
        espera = self._proximo_turno - time.monotonic()
        if espera > 0:
            await asyncio.sleep(espera)
        await asyncio.sleep(random.random() * 0.08)   # dispersion anti-rafaga

    async def asegurar_vivo(self) -> None:
        """Relanza la sesion si la pestana murio. Publico: lo usa el cargador."""
        if self._page is not None and not self._page.is_closed():
            return
        print("  (pestana cerrada; recuperando)", flush=True)
        await self._recuperar()

    async def mostrar_captcha(self) -> None:
        """Abre una pestana CON la pantalla del challenge, para la persona.

        Importa aterrizar en LANDING: es estatico y pasa el WAF, asi que nunca
        muestra la pantalla de verificacion. Para el humano hay que abrir la
        ruta real, que es la que dispara el challenge.

        Va en una pestana APARTE a proposito: el sondeo no puede navegar la
        pestana del humano, porque se llevaria por delante el challenge a los
        15 segundos y nunca habria tiempo de resolverlo.
        """
        try:
            if self._captcha_page is not None and not self._captcha_page.is_closed():
                return
            self._captcha_page = await self._ctx.new_page()
            await self._captcha_page.goto(f"{BASE}/main/actas",
                                          wait_until="domcontentloaded", timeout=90000)
            await asyncio.sleep(1.0)
        except Exception as exc:  # noqa: BLE001
            print(f"  (no se pudo abrir la pestana del CAPTCHA: {str(exc)[:110]})")

    async def esperar_waf(self, prueba, *, segundos: int = 900, intervalo: int = 15,
                         etiqueta: str = ""):
        """Espera a que una persona resuelva el CAPTCHA y devuelve el resultado.

        Abre la pantalla del challenge en su propia pestana y va sondeando
        ``prueba()`` (una corrutina) cada ``intervalo`` segundos. En cuanto el
        WAF deja pasar, devuelve lo que dio la prueba y cierra esa pestana. Si se
        agota la espera, devuelve ``None``.

        Centraliza el ritual del CAPTCHA para que todos los cargadores lo
        compartan y no se reimprima en cada script.
        """
        limite = time.time() + segundos
        intentos = 0
        while time.time() < limite:
            intentos += 1
            faltan = int(limite - time.time())
            await self.mostrar_captcha()
            print(f"    esperando el CAPTCHA{f' ({etiqueta})' if etiqueta else ''}"
                  f"... intento {intentos}, faltan ~{faltan}s", flush=True)
            await asyncio.sleep(intervalo)
            try:
                resultado = await prueba()
            except SesionVacia:
                continue
            except OnpeError as exc:
                print(f"    (otro error: {str(exc)[:100]})", flush=True)
                continue
            print("    resuelto el WAF. Sigo.", flush=True)
            await self.cerrar_pestana_captcha()
            return resultado
        print(f"    se agotaron los {segundos}s sin resolver el CAPTCHA.", flush=True)
        return None

    async def cerrar_pestana_captcha(self) -> None:
        """Cierra la pestana del challenge cuando ya no hace falta."""
        try:
            if self._captcha_page is not None and not self._captcha_page.is_closed():
                await self._captcha_page.close()
        except Exception:
            pass
        self._captcha_page = None

    async def volver_a_landing(self) -> None:
        """Asegura la pestana de trabajo en LANDING. No toca la del humano."""
        await self.asegurar_vivo()
        if self._page.url != LANDING:
            await self._page.goto(LANDING, wait_until="domcontentloaded", timeout=90000)
            await asyncio.sleep(1.0)

    async def _recuperar(self) -> None:
        """Devuelve el cliente a un estado que pueda pedir, con el menor dano.

        Ante una pestana muerta hay dos salidas y el orden importa MUCHO:

        1. **Pestana nueva en el MISMO contexto.** Barato (sin reiniciar Chrome)
           y, sobre todo, **conserva el token del WAF**, que vive en el contexto
           persistente. Medido: cuando el contexto se reiniciaba, el presupuesto
           de llamadas se ACORTABA y los CAPTCHA se multiplicaban (al principio
           del recorrido, uno cada 4 mesas).
        2. Reinicio completo del contexto, solo si (1) no deja al cliente
           operativo. Es el recurso caro, asi que es el ultimo recurso.

        Los cierres de pestana repetidos (crash -> reintentar la misma pestana
        -> cerrar) no dejan que el token se recupere nunca.
        """
        # La pestana del CAPTCHA es la que el humano esta mirando: no se toca
        # hasta que se este seguro de que hace falta un reinicio.
        try:
            if self._page is not None and not self._page.is_closed():
                await self._page.close()
        except Exception:
            pass
        self._page = None

        if self._ctx is not None:
            try:
                self._page = await self._ctx.new_page()
                await self._page.goto(LANDING, wait_until="domcontentloaded", timeout=90000)
                await asyncio.sleep(1.0)
                r = await self._page.evaluate(
                    JS_GET, [f"{API}/proceso/proceso-electoral-activo", {}])
                if r["status"] == 200 and isinstance(r["cuerpo"], dict) and r["cuerpo"].get("success"):
                    self.pestanas_nuevas += 1
                    return                      # el contexto vive: no se toca mas
                raise OnpeError(f"el contexto nuevo no responde (HTTP {r['status']})")
            except Exception as exc:  # noqa: BLE001
                print(f"  (pestana nueva no sirve ({str(exc)[:70]}); "
                      f"reiniciando el contexto)", flush=True)
                # (pestana nueva no sirve: el contexto murio de verdad)
                self._page = None

        await self._cerrar_y_reabrir()
        # Si el reinicio acabo en navegador EFIMERO (sin perfil), `self._page`
        # es una pestana de ese navegador. `_cerrar_y_reabrir` no la re-asigna
        # de forma visible, asi que se re-verifica aqui: si no hay pestana
        # utilizable, el reinicio fallo y hay que enterarlo.
        if self._page is None or self._page.is_closed():
            raise OnpeError("No hay pestana utilizable tras la recuperacion.")

    async def _cerrar_y_reabrir(self) -> None:
        """Cierra el navegador y lo vuelve a abrir. Publico: lo usa el cargador.

        Recargar NO es una excepcion: el perfil persistente de Chrome se degrada
        a los pocos segundos (la pestana muere en medio de la carga), asi que
        reabrir es una operacion de uso normal.

        Por eso no se hace una sola vez y ya. Cerrar un contexto persistente no
        libera al instante el candado del directorio del perfil, y relanzarlo
        enseguida falla; y como el fallo se repite, la corrida se quedaria
        descartando mesa tras mesa con "browser has been closed" sin advancing
        nada. Ahi hay tres salidas y se toman en orden:

          1. reabrir el perfil persistente, con espera creciente entre intentos
             (lo que tarda Chrome en soltar el candado);
          2. si insiste, reabrir SIN perfil, inyectando la cookie de la sesion
             validada: es la via que este mismo modulo declara estable;
          3. si tampoco, propagar el error, para que el cargador pare la corrida
             en vez de seguir gastando mesas.
        """
        await self._cerrar_navegador()
        for intento in range(1, self.reintentos_apertura + 1):
            try:
                await self._abrir()
                self.reinicios += 1
                print(f"  (navegador reabierto, intento {intento})", flush=True)
                return
            except OnpeError as exc:
                print(f"  (reabriendo: intento {intento}/{self.reintentos_apertura} "
                      f"fallo -> {str(exc)[:80]})", flush=True)
                await self._cerrar_navegador()
                await asyncio.sleep(min(2 ** intento, 15))

        if self.perfil_persistente:
            print("  (el perfil persistente no se recupera; se pasa a un "
                  "navegador efimero con la cookie de la sesion)", flush=True)
            self.perfil_persistente = None
            await self._cerrar_navegador()
            await self._abrir()
            self.reinicios += 1
            return
        raise OnpeError("No se pudo reabrir el navegador tras varios intentos.")

    async def _cerrar_navegador(self) -> None:
        """Cierra contexto y navegador. Idempotente: se llama aunque ya esten caidos."""
        for c in (self._ctx, self._browser):
            if c is None:
                continue
            try:
                await c.close()
            except Exception:
                pass
        self._ctx = None
        self._browser = None
        self._page = None
        self._captcha_page = None

    async def get_datos(self, ruta: str, **params: Any) -> Any:
        """Como `get` pero devuelve solo `data` (o la lista cuando no hay envoltura)."""
        crudo = (await self.get(ruta, **params)).datos
        if isinstance(crudo, dict) and "data" in crudo:
            return crudo["data"]
        return crudo

    # -- proceso --------------------------------------------------------
    async def proceso_activo(self) -> dict:
        return await self.get_datos("proceso/proceso-electoral-activo")

    # -- territorio -----------------------------------------------------
    async def locales(self, ubigeo: str) -> list[dict]:
        """Locales de votacion de un ubigeo **RENIEC** (no INEI)."""
        return await self.get_datos("ubigeos/locales", idUbigeo=ubigeo) or []

    async def distritos_de_provincia(self, provincia: str,
                                     id_eleccion: int = 4) -> list[dict]:
        """Distritos de una provincia con su codigo RENIEC de la ONPE.

        Sirve para construir el mapa RENIEC -> INEI: la PROVINCIA si es el
        mismo codigo en ambos esquemas (los 4 primeros digitos), pero el
        DISTRITO no (Quequena: 40112 en la ONPE, 040115 en el INEI). Sin este
        mapa, toda consulta por distrito pregunta por un codigo que la ONPE no
        reconoce y devuelve cero filas sin avisar.
        """
        return await self.get_datos("ubigeos/distritos", idEleccion=id_eleccion,
                                    idAmbitoGeografico=AMBITO_ACTAS,
                                    idUbigeoProvincia=provincia) or []

    # -- actas ----------------------------------------------------------
    async def actas_de_distrito(self, ubigeo: str, pagina: int = 1,
                                tamanio: int = 20, ambito: int = AMBITO_ACTAS) -> dict:
        """Pagina del listado de actas de un distrito (ubigeo con ceros)."""
        return await self.get_datos("actas", pagina=pagina, tamanio=tamanio,
                                    idAmbitoGeografico=ambito, idUbigeo=ubigeo) or {}

    async def buscar_mesa(self, codigo_mesa: str) -> list[dict]:
        """Actas de una mesa en TODO el pais: hay que filtrar por ``idUbigeo``."""
        return await self.get_datos("actas/buscar/mesa", codigoMesa=codigo_mesa) or []

    async def acta_por_id(self, id_acta: int | str) -> dict:
        """Detalle completo del acta, con los votos por organizacion."""
        return await self.get_datos(f"actas/{id_acta}") or {}

    # -- archivos de acta (imagen / PDF) ---------------------------------
    # La SPA usa `actas/file?id=<idActa>` con cabecera `Accept` para pedir la
    # foto escaneada o el PDF. La descarga SIEMPRE va por `fetch` dentro de la
    # pagina (el WAF rechaza el stack de `requests`), y se devuelve en base64
    # porque `page.evaluate` no puede devolver bytes.
    JS_BINARIO = """async ([url, accept]) => {
        const resp = await fetch(url, {credentials: 'include', headers: {'Accept': accept}});
        if (!resp.ok) {
            return {status: resp.status, b64: null, tipo: null,
                    bytes: 0, motivo: await resp.text()};
        }
        const buf = await resp.arrayBuffer();
        let bin = '';
        const bytes = new Uint8Array(buf);
        const salto = 0x8000;                       // bloques: evitar stack overflow
        for (let i = 0; i < bytes.length; i += salto) {
            bin += String.fromCharCode.apply(null, bytes.subarray(i, i + salto));
        }
        return {status: resp.status, b64: btoa(bin), tipo: resp.headers.get('content-type'),
                bytes: bytes.length, motivo: null};
    }"""

    async def descargar_acta(self, id_acta: int | str, *,
                            como: str = "pdf") -> tuple[bytes | None, str | None]:
        """Descarga el archivo del acta. ``como`` = 'pdf' | 'imagen'.

        Devuelve ``(bytes, content_type)`` o ``(None, motivo_del_error)``.
        NO lanza excepcion: una figura que no exista es un resultado, no un fallo.
        """
        import base64

        await self.asegurar_vivo()
        accept = "application/pdf" if como == "pdf" else "image/*,*/*"
        url = f"{API}/actas/file?id={id_acta}"
        r = await self._page.evaluate(self.JS_BINARIO, [url, accept])
        self.llamadas += 1
        if r["status"] >= 400 or not r.get("b64"):
            return None, f"HTTP {r['status']}: {str(r.get('motivo'))[:120]}"
        await asyncio.sleep(self.pausa + random.random() * (self.pausa_max - self.pausa))
        return base64.b64decode(r["b64"]), (r.get("tipo") or "")

    # -- agregados (una llamada en vez de miles de actas) ----------------
    # Esta es la via que usa la propia "Sala de Computo" de la ONPE y la que
    # de verdad es viable: un puñado de llamadas trae el ranking completo por
    # region/provincia/distrito y los datos del mapa, sin recorrer 5.496 mesas.
    async def totales(self, *, id_eleccion: int, tipo_filtro: str = "eleccion",
                      ambito: int | None = None, departamento: str | None = None,
                      provincia: str | None = None, distrito: str | None = None) -> dict:
        return await self.get_datos("resumen-general/totales", idEleccion=id_eleccion,
                                    tipoFiltro=tipo_filtro, idAmbitoGeografico=ambito,
                                    idUbigeoDepartamento=departamento,
                                    idUbigeoProvincia=provincia,
                                    idUbigeoDistrito=distrito) or {}

    async def participantes(self, *, id_eleccion: int, tipo_filtro: str = "eleccion",
                           ambito: int | None = None, departamento: str | None = None,
                           provincia: str | None = None, distrito: str | None = None) -> Any:
        """Ranking agregado por agrupacion politica."""
        return await self.get_datos("resumen-general/participantes", idEleccion=id_eleccion,
                                    tipoFiltro=tipo_filtro, idAmbitoGeografico=ambito,
                                    idUbigeoDepartamento=departamento,
                                    idUbigeoProvincia=provincia,
                                    idUbigeoDistrito=distrito) or []

    async def mapa_calor(self, *, id_eleccion: int, tipo_filtro: str = "eleccion",
                         ambito: int | None = None, n1: str | None = None,
                         n2: str | None = None, n3: str | None = None,
                         codigo_org: str | None = None) -> Any:
        """Datos por distrito para el mapa coropletico (ganador y porcentaje)."""
        return await self.get_datos("resumen-general/mapa-calor", idEleccion=id_eleccion,
                                    tipoFiltro=tipo_filtro, idAmbitoGeografico=ambito,
                                    ubigeoNivel01=n1, ubigeoNivel02=n2, ubigeoNivel03=n3,
                                    codigoAgrupacionPolitica=codigo_org) or []

    async def participacion_ubigeos(self, **params: Any) -> Any:
        return await self.get_datos("participacion-ciudadana/ubigeos", **params) or []