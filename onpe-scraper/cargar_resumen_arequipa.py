#!/usr/bin/env python
"""Cargador POR LOTES de los agregados oficiales ONPE para Arequipa.

Por que agregado y no por mesa: el portal exige un CAPTCHA humano y ademas
vuelve a emitir el challenge cada pocas llamadas (medido: 1-10). Recorrer las
5.496 mesas x 4 elecciones serian ~22.000 CAPTCHAs. Los endpoints
``resumen-general/*`` traen en cambio el ranking, los totales y los datos del
mapa de toda una region/provincia/distrito en UNA llamada.

Como funciona:
  * Monta una cola de peticiones (por prioridad) y la guarda en disco.
  * Cada respuesta OK se anota al instante en ``data/resumen_erl.jsonl``.
  * Cuando el WAF responde 202, se pausa, abre la ventana y espera a que
    resuelvas el CAPTCHA; luego sigue donde lo dejo.
  * Al releer el JSONL no repite trabajo: se puede cortar y reanudar.

Solo Arequipa (ubigeo INEI 04xxxx): los distritos salen de NUESTRO padron, asi
que la agregacion por distrito cubre exactamente las 109 mesas territoriales
del sistema.

Uso:
    python onpe-scraper/cargar_resumen_arequipa.py                     # todo
    python onpe-scraper/cargar_resumen_arequipa.py --solo prioridad 1   # lo basico
    python onpe-scraper/cargar_resumen_arequipa.py -- reanudar
    python onpe-scraper/cargar_resumen_arequipa.py --listar
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # pragma: no cover - solo Windows
    pass
sys.path.insert(0, str(Path(__file__).resolve().parent))

from onpe_client import (ELECCION_A_NIVEL, OnpeClient, OnpeError,  # noqa: E402
                         PERFIL, SesionVacia)

# Traduccion ONPE(RENIEC) -> INEI: una sola fuente de verdad, el catalogo del backend.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.core.ubigeo_catalogo import ubigeo_inei_por_distrito  # noqa: E402

RAIZ = Path(__file__).resolve().parent
DATA = RAIZ / "data"
JSONL = DATA / "resumen_erl.jsonl"
COLA = DATA / "cola_resumen.json"
DB = RAIZ.parent / "backend" / "votopaucarpata.db"

DEPARTAMENTO = "04"
PROVINCIAS = ["0401", "0402", "0403", "0404", "0405", "0406", "0407", "0408"]
elecciones_por_nivel = {v: k for k, v in ELECCION_A_NIVEL.items()}


@dataclass
class Job:
    clave: str
    endpoint: str
    params: dict
    etiqueta: str
    prioridad: int
    nivel: str = ""

    def llamada(self):
        """Devuelve la corrutina de onpe_client segun el endpoint."""
        raise NotImplementedError  # se resuelve en el bucle


def distritos_nuestros() -> list[str]:
    """Los 109 distritos de nuestro padron (el alcance real del sistema)."""
    if not DB.exists():
        return []
    c = sqlite3.connect(DB)
    try:
        filas = [r[0] for r in c.execute(
            "SELECT DISTINCT v.ubigeo FROM tables t JOIN venues v ON v.id=t.venue_id "
            "WHERE v.ubigeo LIKE '04%' ORDER BY v.ubigeo")]
        return [f for f in filas if f and len(f) == 6]
    finally:
        c.close()


def mapa_ubigeos() -> dict[str, str]:
    """INEI -> RENIEC(ONPE), construido con lo ya descargado.

    Sin este mapa no se puede consultar por distrito: la ONPE usa RENIEC.
    Se lee de los `ubigeos/distritos` ya bajados; si aun no hay ninguno, se
    devuelve vacio y el cargador avisa en vez de preguntar por un codigo que la
    ONPE no va a entender.
    """
    if not JSONL.exists():
        return {}
    mapa: dict[str, str] = {}
    for linea in JSONL.read_text(encoding="utf-8").splitlines():
        if not linea.strip():
            continue
        try:
            reg = json.loads(linea)
        except json.JSONDecodeError:
            continue
        if reg.get("endpoint") != "distritos":
            continue
        for item in (reg.get("datos") or []):
            if not isinstance(item, dict):
                continue
            cod_onpe = str(item.get("idUbigeo") or item.get("codigo") or "").strip()
            nombre = str(item.get("nombre") or item.get("descripcion")
                         or item.get("cNombre") or "").strip()
            if not (cod_onpe and nombre):
                continue
            inei = ubigeo_inei_por_distrito(nombre)
            if inei:
                mapa[inei] = str(int(cod_onpe)).zfill(6) if cod_onpe.isdigit() else cod_onpe
    return mapa


def montar_cola(prioridad_max: int) -> list[Job]:
    """Cola de peticiones, ordenada por prioridad (0 = mapeo de ubigeos)."""
    jobs: list[Job] = []

    # --- prioridad 0: mapa de ubigeos RENIEC de la ONPE -> INEI ----------
    # La ONPE codifica los distritos con el esquema RENIEC y nosotros con INEI
    # (Quequena: 40112 vs 040115). Sin este mapa, las consultas por distrito y
    # provincia preguntarian por distritos que la ONPE no conoce. Son 8
    # llamadas y desbloquean todo lo demas.
    for prov in PROVINCIAS:
        jobs.append(Job(
            clave=f"ubigeos_distritos|{prov}", endpoint="distritos",
            params={"provincia": prov}, etiqueta=f"mapa de distritos {prov}",
            prioridad=0, nivel=""))

    # --- prioridad 1: el totals regional de cada eleccion (4 llamadas) -----
    for nivel, id_elec in elecciones_por_nivel.items():
        jobs.append(Job(
            clave=f"totales|nacional|{nivel}", endpoint="totales",
            params={"id_eleccion": id_elec}, etiqueta=f"totales nacional {nivel}",
            prioridad=1, nivel=nivel))

    # --- prioridad 2: totales de Arequipa (4 llamadas) --------------------
    for nivel, id_elec in elecciones_por_nivel.items():
        jobs.append(Job(
            clave=f"totales|04|{nivel}", endpoint="totales",
            params={"id_eleccion": id_elec, "departamento": DEPARTAMENTO},
            etiqueta=f"totales Arequipa {nivel}", prioridad=2, nivel=nivel))

    # --- prioridad 3: ranking de Arequipa por eleccion (4 llamadas) -------
    for nivel, id_elec in elecciones_por_nivel.items():
        jobs.append(Job(
            clave=f"participantes|04|{nivel}", endpoint="participantes",
            params={"id_eleccion": id_elec, "departamento": DEPARTAMENTO},
            etiqueta=f"ranking Arequipa {nivel}", prioridad=3, nivel=nivel))

    # --- prioridad 4: datos del mapa por distrito (4 llamadas) ------------
    # Es lo que alimenta el coropletico de la Sala de Computo.
    for nivel, id_elec in elecciones_por_nivel.items():
        jobs.append(Job(
            clave=f"mapa_calor|04|{nivel}", endpoint="mapa_calor",
            params={"id_eleccion": id_elec, "n1": DEPARTAMENTO},
            etiqueta=f"mapa por distrito {nivel}", prioridad=4, nivel=nivel))

    # --- prioridad 5: ranking por provincia (8 x 4) -----------------------
    for nivel, id_elec in elecciones_por_nivel.items():
        for prov in PROVINCIAS:
            jobs.append(Job(
                clave=f"participantes|{prov}|{nivel}", endpoint="participantes",
                params={"id_eleccion": id_elec, "provincia": prov},
                etiqueta=f"ranking {prov} {nivel}", prioridad=5, nivel=nivel))

    # --- prioridad 6: ranking por distrito (109 x 4) ----------------------
    # Aqui si hace falta el mapa RENIEC: la ONPE no reconoce el codigo INEI.
    reniec = mapa_ubigeos()
    if reniec:
        for nivel, id_elec in elecciones_por_nivel.items():
            for dist in distritos_nuestros():
                cod_onpe = reniec.get(dist, dist)
                jobs.append(Job(
                    clave=f"participantes|{dist}|{nivel}", endpoint="participantes",
                    params={"id_eleccion": id_elec, "distrito": cod_onpe},
                    etiqueta=f"ranking {dist} {nivel}", prioridad=6, nivel=nivel))
    else:
        print("AVISO: aun no hay mapa RENIEC->INEI. Descarga primero la prioridad 0 "
              "(--prioridad 0); si no, la prioridad 6 consultaria por codigos que la "
              "ONPE no entiende y devolveria cero filas en silencio.", flush=True)

    jobs.sort(key=lambda j: (j.prioridad, j.clave))
    return [j for j in jobs if j.prioridad <= prioridad_max]


async def ejecutar(o: OnpeClient, job: Job) -> object:
    if job.endpoint == "totales":
        return await o.totales(**job.params)
    if job.endpoint == "participantes":
        return await o.participantes(**job.params)
    if job.endpoint == "mapa_calor":
        return await o.mapa_calor(**job.params)
    if job.endpoint == "distritos":
        return await o.distritos_de_provincia(**job.params)
    raise ValueError(f"endpoint desconocido: {job.endpoint}")


def ya_hechos() -> set[str]:
    if not JSONL.exists():
        return set()
    hechos = set()
    for linea in JSONL.read_text(encoding="utf-8").splitlines():
        if not linea.strip():
            continue
        try:
            hechos.add(json.loads(linea)["clave"])
        except (json.JSONDecodeError, KeyError):
            continue
    return hechos


MAPA_RENIEC = DATA / "mapa_ubigeos_reniec.json"


def escribir_mapa_ubigeos() -> int:
    """Vuelca el mapa INEI -> RENIEC a disco para que lo usen otros scripts.

    Sin este fichero, `buscar_mesas_locales.py` no puede saber de que
    departamento es la coincidencia que devuelve `buscar/mesa` (esa respuesta
    no trae `ubigeoNivel0x`) y acabaria descartando mesas que si existen.
    """
    mapa = mapa_ubigeos()
    if not mapa:
        return 0
    DATA.mkdir(exist_ok=True)
    MAPA_RENIEC.write_text(json.dumps({
        "generado_at": datetime.now(timezone.utc).isoformat(),
        "nota": ("La ONPE publica los distritos con codigo RENIEC; el padron local "
                 "usa INEI. Este mapa traduce uno en otro. La provincia (4 "
                 "primeros digitos) si coincide; el distrito no."),
        "inei_a_reniec": mapa,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return len(mapa)


def anotar(job: Job, datos: object) -> None:
    """Anota un resultado al instante, para poder cortar y reanudar."""
    DATA.mkdir(exist_ok=True)
    registro = {
        "clave": job.clave,
        "endpoint": job.endpoint,
        "params": job.params,
        "etiqueta": job.etiqueta,
        "nivel": job.nivel,
        "obtenido_at": datetime.now(timezone.utc).isoformat(),
        "datos": datos,
    }
    with JSONL.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(registro, ensure_ascii=False) + "\n")


BANNER = (
    "\n" + "=" * 74 +
    "\n  EL WAF PIDIO CAPTCHA\n"
    "  Se ha reabierto la ventana del navegador. Pulsa 'Begin', resuelve el puzzle\n"
    "  y espera a que cargue la pagina. El script seguira solo cuando lo detects.\n"
    + "=" * 74 + "\n"
)


async def esperar_captcha(cliente: OnpeClient, job: Job, segundos: int) -> bool:
    """Espera a que la persona resuelva el CAPTCHA, sondeando la misma ruta.

    No pide entrada por consola (el script corre desatendido). Abre la SPA en
    una ventana visible --que es lo unico que hace aparecer la pantalla "Let's
    confirm you are human"--) y va probando la peticion que fallaba cada 15 s.
    En cuanto el WAF deja pasar, continua. Devuelve False si se agota la espera.
    """
    print(BANNER, flush=True)
    limite = time.time() + segundos
    intentos = 0
    mostrado = False
    while time.time() < limite:
        intentos += 1
        faltan = int(limite - time.time())
        if not mostrado:
            await cliente.mostrar_captcha()
            mostrado = True
        print(f"    esperando resolucion del CAPTCHA... ({intentos}) faltan ~{faltan}s",
              flush=True)
        await asyncio.sleep(15)
        try:
            await cliente.volver_a_landing()
            datos = await ejecutar(cliente, job)
        except SesionVacia:
            continue
        except OnpeError as exc:
            print(f"    (otro error: {str(exc)[:90]})")
            continue
        print("    resuelto. Sigo con la cola.", flush=True)
        await cliente.cerrar_pestana_captcha()
        anotar(job, datos)
        return True
    print(f"    se agotaron los {segundos}s sin resolver; el job queda pendiente.", flush=True)
    return False


async def main() -> int:
    ap = argparse.ArgumentParser(description="Carga por lotes de los agregados ONPE (Arequipa)")
    ap.add_argument("--prioridad", type=int, default=6,
                    help="1 = solo lo esencial (16 llamadas); 6 = tambien por distrito (472)")
    ap.add_argument("--reanudar", action="store_true", help="ignora lo ya descargado")
    ap.add_argument("--listar", action="store_true", help="muestra el estado y sale")
    ap.add_argument("--max-llamadas", type=int, default=0, help="0 = sin limite")
    ap.add_argument("--pausa", type=float, default=2.5, help="segundos entre llamadas")
    ap.add_argument("--sin-captcha", action="store_true",
                    help="ante un 202, saltarlo y seguir (no interactivo)")
    ap.add_argument("--espera-captcha", type=int, default=420,
                    help="segundos de espera maxima por CAPTCHA")
    args = ap.parse_args()

    cola = montar_cola(args.prioridad)
    hechos = set() if args.reanudar else ya_hechos()
    pendientes = [j for j in cola if j.clave not in hechos]

    print(f"Arequipa · {len(cola)} peticiones en la cola · {len(hechos)} ya descargadas · "
          f"{len(pendientes)} pendientes")
    if args.listar:
        for p in (1, 2, 3, 4, 5, 6):
            n = len([j for j in cola if j.prioridad == p])
            print(f"  prioridad {p}: {n} peticiones")
        return 0
    if not pendientes:
        print("No queda nada pendiente.")
        return 0

    COLA.write_text(json.dumps([asdict(j) for j in pendientes], ensure_ascii=False, indent=2),
                    encoding="utf-8")

    cliente = OnpeClient(headless=False, pausa=args.pausa, pausa_max=args.pausa + 1.5,
                         perfil_persistente=PERFIL, reintentos=2)
    await cliente.__aenter__()

    t0 = time.time()
    descargados = fallidos = bloqueos = 0
    try:
        for i, job in enumerate(pendientes, start=1):
            if args.max_llamadas and descargados >= args.max_llamadas:
                print(f"\nTope de {args.max_llamadas} llamadas alcanzado; reanuda con --reanudar.")
                break
            try:
                datos = await ejecutar(cliente, job)
                anotar(job, datos)
                descargados += 1
                resumen = (f"{len(datos)} filas" if isinstance(datos, list)
                            else "objeto" if isinstance(datos, dict) else type(datos).__name__)
                print(f"  [{i}/{len(pendientes)}] OK   {job.etiqueta}: {resumen}")
            except SesionVacia:
                bloqueos += 1
                print(f"  [{i}/{len(pendientes)}] 202  {job.etiqueta}: WAF pide CAPTCHA")
                if args.sin_captcha:
                    continue
                if not await esperar_captcha(cliente, job, args.espera_captcha):
                    break
                descargados += 1
                hechos.add(job.clave)
            except OnpeError as exc:
                fallidos += 1
                print(f"  [{i}/{len(pendientes)}] ERR  {job.etiqueta}: {str(exc)[:130]}")

        n_mapa = escribir_mapa_ubigeos()
        if n_mapa:
            print(f"Mapa INEI->RENIEC: {n_mapa} distritos -> {MAPA_RENIEC.name}")

        print(f"\n{descargados} descargadas · {fallidos} con error · {bloqueos} bloqueos WAF "
              f"· {cliente.llamadas} llamadas · {time.time() - t0:.0f}s")
        print(f"Total acumulado en {JSONL.name}: {len(ya_hechos())} peticiones")
        if (hechos | {j.clave for j in pendientes[:descargados]}) and descargados < len(pendientes):
            print("Reanuda con:  python onpe-scraper/cargar_resumen_arequipa.py")
    finally:
        await cliente.__aexit__(None, None, None)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))