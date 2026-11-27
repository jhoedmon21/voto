#!/usr/bin/env python
"""Busca en la ONPE las mesas del padron LOCAL (Arequipa) y guarda el match.

Que hace: por cada mesa de NUESTRO sistema (las 5.496 de `tables`, con su
distrito en `venues.ubigeo`) consulta `actas/buscar/mesa` y guarda lo que
responda la ONPE, DESCARTANDO las coincidencias que son de otro distrito.

Dos trampas, y las dos hacen que un cruce ingenuo dé CERO:

1. **El numero de mesa de la ONPE no es global.** `buscar/mesa` devuelve la
   primera coincidencia del pais entero: `023001` existe en Lima aunque nuestro
   padron lo tenga en Paucarpata.

2. **La ONPE publica ubigeos RENIEC, no INEI.** Para Quequena devuelve
   ``idUbigeo=40112``; el INEI (y nuestro catalogo) la tiene en ``040115``.
   Comparar los codigos da cero coincidencias SIEMPRE, y hace creer que las
   mesas no existen cuando si existen. Por eso el cruce es por **NOMBRE**:
   cada acta trae ``ubigeoNivel01/02/03`` ("AREQUIPA"/"AREQUIPA"/"QUEQUENA"),
   que si se puede traducir a INEI con `ubigeo_catalogo.ubigeo_inei_por_ubigeo_onpe`.

Salida: onpe-scraper/data/mesas_onpe.jsonl (una linea por mesa consultada, con
un registro aunque no se encuentre: asi se sabe que se miró).

Uso:
    python onpe-scraper/buscar_mesas_locales.py --listar
    python onpe-scraper/buscar_mesas_locales.py --limite 40        # tanda corta
    python onpe-scraper/buscar_mesas_locales.py --distrito 040112  # uno distrital
    python onpe-scraper/buscar_mesas_locales.py --reanudar
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # pragma: no cover
    pass
sys.path.insert(0, str(Path(__file__).resolve().parent))

from onpe_client import (ELECCION_A_NIVEL, POS_BLANCO, POS_IMPUGNADOS,  # noqa: E402
                         POS_NULOS, OnpeClient, OnpeError, PERFIL, SesionVacia)

# El cruce de ubigeo usa el catalogo del backend (una sola fuente de verdad):
# la ONPE publica RENIEC y nosotros INEI, asi que hay que resolver POR NOMBRE.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.core.ubigeo_catalogo import ubigeo_inei_por_ubigeo_onpe  # noqa: E402

# Las figuras se bajan en la MISMA sesion del navegador: el recurso escaso no es
# el ancho de banda, es el presupuesto de peticiones del WAF, y una segunda
# instancia pelea por el perfil y por ese presupuesto.
import figuras_actas  # noqa: E402

RAIZ = Path(__file__).resolve().parent
DATA = RAIZ / "data"
JSONL = DATA / "mesas_onpe.jsonl"
DB = RAIZ.parent / "backend" / "votopaucarpata.db"

PREFIJO_AREQUIPA = "04"


MAPA_RENIEC = DATA / "mapa_ubigeos_reniec.json"


def _norm(t) -> str:
    """Mayusculas, sin tildes y SOLO alfanumericos, para comparar locales.

    Se quitan los signos porque la ONPE y el padron local no escriben igual los
    mismos centros: "I.E. Paucarpata N°1" (nuestro) puede llegar como "IE
    PAUCARPATA N1". Con este canonico ambos caen en la misma clave.
    """
    import unicodedata
    s = unicodedata.normalize("NFKD", str(t or ""))
    s = "".join(c for c in s if not unicodedata.combining(c)).upper()
    s = "".join(c if c.isalnum() else " " for c in s)
    return " ".join(s.split())


def cargar_mapa_reniec() -> dict[str, str]:
    """INEI -> RENIEC(ONPE). Lo escribe `cargar_resumen_arequipa.py --prioridad 0`."""
    if not MAPA_RENIEC.exists():
        return {}
    try:
        datos = json.loads(MAPA_RENIEC.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return dict(datos.get("inei_a_reniec") or {})


def indice_locales() -> dict[tuple[str, str], str]:
    """(nombre de local normalizado, mesa) -> ubigeo INEI de nuestro padron.

    Es la red de seguridad del cruce: `buscar/mesa` NO trae los
    `ubigeoNivel0x` (solo el detalle los trae), asi que sin este indice no hay
    forma de saber de que departamento es la coincidencia devuelta.
    """
    if not DB.exists():
        return {}
    c = sqlite3.connect(DB)
    try:
        return {(_norm(nombre), mesa): ub
                for nombre, mesa, ub in c.execute(
                    "SELECT v.name, t.numero_mesa, v.ubigeo FROM tables t "
                    "JOIN venues v ON v.id=t.venue_id")}
    finally:
        c.close()


# ---------------------------------------------------------------------------
# Padron local
# ---------------------------------------------------------------------------

def mesas_locales(distrito: str | None = None) -> list[dict]:
    """Las mesas de nuestro padron, con su ubigeo de distrito (solo Arequipa)."""
    if not DB.exists():
        raise SystemExit(f"No existe la base local: {DB}")
    c = sqlite3.connect(DB)
    try:
        q = ("SELECT t.numero_mesa, v.ubigeo FROM tables t "
             "JOIN venues v ON v.id=t.venue_id WHERE v.ubigeo LIKE ? "
             "ORDER BY v.ubigeo, t.numero_mesa")
        params = (PREFIJO_AREQUIPA + "%",)
        if distrito:
            q = ("SELECT t.numero_mesa, v.ubigeo FROM tables t "
                 "JOIN venues v ON v.id=t.venue_id WHERE v.ubigeo = ? "
                 "ORDER BY t.numero_mesa")
            params = (distrito,)
        return [{"mesa": m, "ubigeo": u} for m, u in c.execute(q, params)]
    finally:
        c.close()


def ya_consultadas() -> set[str]:
    if not JSONL.exists():
        return set()
    vistas = set()
    for linea in JSONL.read_text(encoding="utf-8").splitlines():
        if not linea.strip():
            continue
        try:
            reg = json.loads(linea)
        except json.JSONDecodeError:
            continue
        vistas.add(f"{reg['ubigeo']}|{reg['mesa']}")
    return vistas


def aprender_mapa(filas: list[dict], ubigeo_local: str,
                  locales: dict[tuple[str, str], str], mapa: dict[str, str]) -> int:
    """Cada coincidencia confirmada enseña un par RENIEC -> INEI.

    Es la via barata de construir el mapa: `buscar/mesa` devuelve el
    `idUbigeo` RENIEC y el nombre del local; si ese local esta en nuestro padron
    con mesa y distrito, ya sabemos a que distrito pertenece ese RENIEC. Con
    unas pocas mesas por distrito el mapa queda completo, sin gastar las
    llamadas al endpoint `ubigeos/distritos` (que devolvio 0 filas).
    """
    aprendidos = 0
    for f in filas:
        if not isinstance(f, dict):
            continue
        cod_onpe = str(f.get("idUbigeo") or "").strip()
        if not cod_onpe:
            continue
        clave = (_norm(f.get("nombreLocalVotacion")), str(f.get("codigoMesa") or ""))
        ub = locales.get(clave)
        if ub and mapa.get(ub) != cod_onpe:
            mapa[ub] = cod_onpe
            aprendidos += 1
    if aprendidos:
        DATA.mkdir(exist_ok=True)
        MAPA_RENIEC.write_text(json.dumps({
            "generado_at": datetime.now(timezone.utc).isoformat(),
            "nota": ("RENIEC(ONPE) -> INEI(local). Aprendido de las coincidencias "
                     "confirmadas en buscar/mesa; se completa con "
                     "cargar_resumen_arequipa.py --prioridad 0."),
            "inei_a_reniec": mapa,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
    return aprendidos


def anotar(reg: dict) -> None:
    DATA.mkdir(exist_ok=True)
    reg = dict(reg)
    reg.setdefault("consultado_at", datetime.now(timezone.utc).isoformat())
    with JSONL.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(reg, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------------------
# Normalizacion de la respuesta
# ---------------------------------------------------------------------------

def _int(v) -> int | None:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def normalizar(filas: list[dict], ubigeo_local: str, mapa: dict[str, str],
               locales: dict[tuple[str, str], str]) -> dict:
    """Deja solo las actas cuyo distrito (resuelto a INEI) es el nuestro.

    Se resuelve en este orden, y se registra cual se uso (`cruce`):

      1. `ubigeoNivel01/02/03` si vienen (los trae el detalle, no el listado).
      2. Mapa RENIEC -> INEI construido con `ubigeos/distritos`.
      3. Nombre del local + numero de mesa contra nuestro padron.

    Si nada de eso cuadra, la fila se DESCARTA: es preferible no tener el dato
    a atribuirle a un distrito que no es el suyo.
    """
    reniec_a_inei = {str(v): k for k, v in mapa.items()}
    mias, ajenas, resueltos = [], [], set()
    for f in filas:
        if not isinstance(f, dict):
            continue
        nombres = (f.get("ubigeoNivel01"), f.get("ubigeoNivel02"), f.get("ubigeoNivel03"))
        inei = ubigeo_inei_por_ubigeo_onpe(f.get("idUbigeo"), nombres)
        cruce = "nombre_distrito"
        if not inei:
            inei = reniec_a_inei.get(str(f.get("idUbigeo") or ""), "")
            cruce = "mapa_reniec"
        if not inei:
            clave = (_norm(f.get("nombreLocalVotacion")), str(f.get("codigoMesa") or ""))
            inei = locales.get(clave, "")
            cruce = "nombre_local"
        resueltos.add(f"{inei or '?'}[{cruce}]")
        if inei:
            f = dict(f)
            f["_cruce"] = cruce
        (mias if inei == ubigeo_local else ajenas).append(f)

    actas = []
    for f in mias:
        detalle = f.get("detalle") or []
        pie = {"blancos": 0, "nulos": 0, "impugnados": 0}
        votos = []
        for item in detalle:
            if not isinstance(item, dict):
                continue
            desc = str(item.get("adDescripcion") or "").upper()
            n = _int(item.get("adVotos"))
            if n is None:
                continue
            if item.get("adPosicion") == POS_BLANCO or "BLANCO" in desc:
                pie["blancos"] = n
                continue
            if item.get("adPosicion") == POS_NULOS or "NULO" in desc:
                pie["nulos"] = n
                continue
            if item.get("adPosicion") == POS_IMPUGNADOS or "IMPUGNAD" in desc:
                pie["impugnados"] = n
                continue
            votos.append({
                "codigo": str(item.get("adCodigo") or "")[:20],
                "organizacion": str(item.get("adDescripcion") or "")[:200],
                "posicion": _int(item.get("adPosicion")),
                "votos": n,
            })
        votos.sort(key=lambda c: (c["posicion"] is None, c["posicion"]))
        actas.append({
            "id_acta": f.get("id"),
            "id_eleccion": f.get("idEleccion"),
            "nivel": ELECCION_A_NIVEL.get(f.get("idEleccion"), ""),
            "estado": f.get("codigoEstadoActa"),
            "estado_desc": f.get("descripcionEstadoActa"),
            "electores_habiles": _int(f.get("totalElectoresHabiles")),
            "votos_emitidos": _int(f.get("totalVotosEmitidos")),
            "votos_validos": _int(f.get("totalVotosValidos")),
            "participacion": f.get("porcentajeParticipacionCiudadana"),
            # Nombre del colegio segun la ONPE: es lo que permite reconocer un
            # local nuevo o desambiguar la mesa dentro de un distrito.
            "local": str(f.get("nombreLocalVotacion") or "").strip() or None,
            "pie": pie,
            "votos": votos,
        })
    locales = sorted({a["local"] for a in actas if a.get("local")})
    return {
        "encontrada": bool(mias),
        "actas": actas,
        "local": locales[0] if locales else None,
        "descartadas_otro_distrito": len(ajenas),
        "ubigeos_inei_vistos": sorted(resueltos),
    }


async def consultar(cliente: OnpeClient, mesa: str, ubigeo: str,
                   mapa: dict[str, str], locales: dict[tuple[str, str], str]) -> dict:
    filas = await cliente.buscar_mesa(mesa)
    res = normalizar(filas or [], ubigeo, mapa, locales)
    res.update({"mesa": mesa, "ubigeo": ubigeo})
    if res["encontrada"]:
        res["reniec_aprendidos"] = aprender_mapa(filas or [], ubigeo, locales, mapa)
    return res


# ---------------------------------------------------------------------------

async def bajar_figuras(cliente, mesa: str, ubigeo: str, actas: list[dict],
                        niveles: set[str], comos: tuple[str, ...]) -> list:
    """Baja el PDF (y la imagen, si se pide) de las actas indicadas.

    Devuelve las rutas bajadas. Una figura que la ONPE no publica NO es un
    error: se salta, porque muchas mesas aun no tienen todos los niveles (en el
    ERM 2026, por ejemplo, el acta distrital de Arequipa todavia no esta
    publicada). Si el WAF corta a mitad, devuelve lo que llevo y no tumba la
    descarga de las mesas, que es lo importante.
    """
    rutas = []
    for acta in actas:
        nivel = (acta.get("nivel") or "").strip()
        id_acta = acta.get("id_acta")
        if nivel not in niveles or not id_acta:
            continue
        if figuras_actas.ya_tenida(nivel, mesa):
            continue
        for como in comos:
            destino = figuras_actas.ruta_destino(nivel, mesa, como)
            try:
                datos, tipo = await cliente.descargar_acta(id_acta, como=como)
            except Exception as exc:  # noqa: BLE001
                print(f"        figura {nivel} {mesa}: {str(exc)[:80]}", flush=True)
                return rutas
            if datos is None:
                break                     # no la publica: no se prueba otro formato
            destino.write_bytes(datos)
            figuras_actas.registrar(mesa=mesa, ubigeo=ubigeo, nivel=nivel, id_acta=id_acta,
                                    formato=como, bytes_=len(datos),
                                    content_type=str(tipo), archivo=destino)
            rutas.append(destino)
            break
    return rutas


def _cargador_importador():
    """Funcion que importa el JSONL a la BD, o None si no se puede.

    Se llama cada N mesas para que los datos caigan mientras se descarga: si la
    corrida se corta por un CAPTCHA que nadie resolvio, lo acumulado ya esta en
    el sistema y no se pierde.
    """
    try:
        from app.core.database import SessionLocal  # noqa: PLC0415
        from app.importar_onpe_mesas import importar  # noqa: PLC0415
    except Exception as exc:  # noqa: BLE001
        print(f"(importacion automatica no disponible: {str(exc)[:100]})")
        return None

    def correr():
        with SessionLocal() as db:
            rep = importar(db, dry_run=False, actualizar_electores=True)
        print(f"     actas={rep['actas_upsert']} votos={rep['votos']} "
              f"mesas={rep['mesas_con_actas_onpe']} "
              f"electores={rep['electores_actualizados']}", flush=True)
    return correr


async def main() -> int:
    ap = argparse.ArgumentParser(description="Busca en la ONPE las mesas de nuestro padron")
    ap.add_argument("--listar", action="store_true", help="estado y sale")
    ap.add_argument("--reanudar", action="store_true", help="ignora lo ya consultado")
    ap.add_argument("--limite", type=int, default=0, help="máximo de mesas en esta corrida")
    ap.add_argument("--distrito", default=None, help="un solo distrito (04xxxx)")
    ap.add_argument("--pausa", type=float, default=0.6,
                    help="segundos entre llamadas; menos = mas rinde")
    ap.add_argument("--concurrencia", type=int, default=1,
                    help="peticiones simultaneas (el WAF puede cortar antes)")
    ap.add_argument("--auto-importar", action="store_true",
                    help="importar a la BD cada N mesas mientras se descarga")
    ap.add_argument("--importar-cada", type=int, default=50)
    ap.add_argument("--detallado", action="store_true", help="loguea tambien las no encontradas")
    ap.add_argument("--figuras", action="store_true",
                    help="bajar tambien el PDF/imagen de las actas en la misma sesion")
    ap.add_argument("--niveles-figuras", default=",".join(figuras_actas.NIVELES_POR_DEFECTO),
                    help="niveles de los que bajar figura (por defecto gobernador y distrital)")
    ap.add_argument("--comos-figura", default="pdf", help="pdf | imagen | pdf,imagen")
    ap.add_argument("--espera-captcha", type=int, default=900)
    ap.add_argument("--max-errores", type=int, default=5,
                    help="fallos SEGUIDOS antes de cortar (navegador irrecuperable)")
    ap.add_argument("--perfil", choices=("persistente", "efimero"),
                    default="persistente",
                    help=("persistente: reutiliza data/perfil_onpe (guarda el token "
                          "del WAF en disco, pero la pestana se degrade y hay que "
                          "relanzar). efimero: navegador limpio con la cookie "
                          "inyectada, que es lo que el modulo declara estable"))
    args = ap.parse_args()
    args.niveles_figuras = {n.strip() for n in args.niveles_figuras.split(",") if n.strip()}
    args.comos_figura = [c.strip() for c in args.comos_figura.split(",") if c.strip()]

    mesas = mesas_locales(args.distrito)
    hechas = set() if args.reanudar else ya_consultadas()
    pendientes = [m for m in mesas if f"{m['ubigeo']}|{m['mesa']}" not in hechas]
    if args.limite:
        pendientes = pendientes[:args.limite]

    print(f"Nuestro padron (Arequipa): {len(mesas)} mesas · ya consultadas {len(hechas)} · "
          f"a consultar ahora {len(pendientes)}")
    if args.listar:
        from collections import Counter
        c = Counter(m["ubigeo"] for m in mesas)
        print(f"  distritos: {len(c)}")
        for u, n in sorted(c.items(), key=lambda kv: -kv[1])[:10]:
            hechas_u = len([1 for k in hechas if k.startswith(u + '|')])
            print(f"    {u}: {n} mesas ({hechas_u} consultadas)")
        return 0
    if not pendientes:
        print("No queda nada por consultar.")
        return 0

    mapa = cargar_mapa_reniec()
    locales = indice_locales()
    print(f"Mapa RENIEC->INEI: {len(mapa)} distritos · indice de locales: {len(locales)}")
    if not mapa:
        print("  (sin mapa RENIEC se usara el nombre del local; para el mejor cruce "
              "ejecuta antes `cargar_resumen_arequipa.py --prioridad 0`)")

    perfil = PERFIL if args.perfil == "persistente" else None
    cliente = OnpeClient(headless=False, pausa=args.pausa, pausa_max=args.pausa + 1.5,
                         perfil_persistente=perfil, reintentos=2)
    await cliente.__aenter__()
    print(f"  navegador: {args.perfil} · pausa {args.pausa}s · concurrencia "
          f"{args.concurrencia}")

    t0 = time.time()
    ok = faltadas = bloqueos = figuras = 0
    AutoImport = _cargador_importador() if args.auto_importar else None
    desde_import = 0

    async def una(m):
        """Una mesa. Devuelve (resultado, error)."""
        try:
            return await consultar(cliente, m["mesa"], m["ubigeo"], mapa, locales), None
        except SesionVacia:
            return None, "captcha"
        except OnpeError as exc:
            return None, str(exc)[:110]

    def mostrar(m, res):
        if res["encontrada"]:
            detalle = " ".join(
                f"{(a['nivel'] or '?')[:4]}={a['electores_habiles']}h/"
                f"{a['votos_emitidos']}v" for a in res["actas"])
            print(f"  ENCONTRADA {m['ubigeo']} mesa {m['mesa']} "
                  f"({len(res['actas'])} actas) {detalle}", flush=True)
        elif args.detallado:
            print(f"  sin coincidir  {m['ubigeo']} mesa {m['mesa']}", flush=True)

    try:
        i = 0
        errores_seguidos = 0
        while i < len(pendientes):
            tanda = pendientes[i:i + args.concurrencia]
            resultados = await asyncio.gather(*(una(m) for m in tanda))
            i += len(tanda)

            caidas = 0
            for m, (res, err) in zip(tanda, resultados):
                if err == "captcha":
                    caidas += 1
                elif err:
                    errores_seguidos += 1
                    print(f"  ERROR mesa {m['mesa']}: {err}", flush=True)
                else:
                    errores_seguidos = 0
                    anotar(res)
                    if res["encontrada"]:
                        ok += 1
                        if res.get("reniec_aprendidos"):
                            print(f"        (+{res['reniec_aprendidos']} al mapa RENIEC; "
                                  f"total {len(mapa)})", flush=True)
                        if args.figuras:
                            bajadas = await bajar_figuras(
                                cliente, m["mesa"], m["ubigeo"], res["actas"],
                                args.niveles_figuras, tuple(args.comos_figura))
                            figuras += len(bajadas)
                    else:
                        faltadas += 1
                    mostrar(m, res)

            if errores_seguidos >= args.max_errores:
                print(f"\n" + "=" * 74 +
                      f"\n  {errores_seguidos} fallos seguidos: el navegador no se "
                      f"recupera.\n  Se corta aqui. Lo ya bajado esta a salvo en "
                      f"{JSONL.name};\n  relanza el comando para seguir donde quedo."
                      + "\n" + "=" * 74 + "\n", flush=True)
                break

            if caidas:
                bloqueos += 1
                m0 = tanda[0]
                print(f"  202 WAF pide CAPTCHA (tras {ok + faltadas} mesas, "
                      f"{time.time() - t0:.0f}s).", flush=True)
                print("\n" + "=" * 74 +
                      "\n  Resuelve el CAPTCHA en la pestana del navegador."
                      "\n  El script sigue solo cuando lo detecte.\n" + "=" * 74 + "\n")

                async def _prueba():
                    return await consultar(cliente, m0["mesa"], m0["ubigeo"], mapa, locales)
                res = await cliente.esperar_waf(_prueba, segundos=args.espera_captcha,
                                               etiqueta=f"mesa {m0['mesa']}")
                if res is None:
                    print("Sin resolver; se guarda el avance y se sale.")
                    break
                anotar(res)
                ok += 1 if res["encontrada"] else 0
                faltadas += 0 if res["encontrada"] else 1

            if AutoImport is not None and (ok + faltadas) - desde_import >= args.importar_cada:
                desde_import = ok + faltadas
                print(f"  -> importando a la BD ({ok + faltadas} mesas)...", flush=True)
                AutoImport()
                print(f"  -> importado. {ok + faltadas} mesas, "
                      f"{time.time() - t0:.0f}s", flush=True)
    finally:
        if AutoImport is not None:
            print("  -> importando el resto...", flush=True)
            AutoImport()
        await cliente.__aexit__(None, None, None)

    dt = max(time.time() - t0, 1)
    print(f"\n{ok} encontradas · {faltadas} sin coincidencia · {bloqueos} bloqueos · "
          f"{figuras} figuras · {cliente.reinicios} reinicios del navegador · "
          f"{dt:.0f}s · {ok / dt * 60:.0f} mesas/min")
    if ok and cliente.reinicios:
        # Ratio de referencia medido: con perfil persistente caia ~1 vez cada 2 mesas
        # (183 reinicios en 337 mesas). Si el efimero lo deja en negativo, ya esta.
        print(f"  (ratio de estabilidad: 1 reinicio cada {ok / cliente.reinicios:.1f} mesas)")
    print(f"Figuras en disco: {figuras_actas.resumen()}")
    print(f"Acumulado: {len(ya_consultadas())} mesas en {JSONL.name}")
    print("Reanuda con:  python onpe-scraper/buscar_mesas_locales.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))