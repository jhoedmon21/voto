#!/usr/bin/env python
"""Descarga las FIGURAS de las actas (PDF y/o imagen escaneada) de la ONPE.

Las actas ya estan bajadas como datos por `buscar_mesas_locales.py`
(`data/mesas_onpe.jsonl`). Aqui se baja el archivo de cada una de las que
interesan: por defecto **gobernador (regional)** y **distrital**, que son las
dos que pidio el usuario, pero `--niveles` cambia la seleccion.

Salida: ``backend/storage/actas_onpe/<nivel>/<mesa>.pdf|jpg`` (el backend ya
sirve ``/storage``). Se anota en ``data/figuras.jsonl`` y el resultado se puede
reanudar: si el archivo ya esta en disco con tamano > 0, se salta.

Uso:
    python onpe-scraper/bajar_figuras_actas.py --listar
    python onpe-scraper/bajar_figuras_actas.py --limite 20
    python onpe-scraper/bajar_figuras_actas.py --niveles regional,distrital --limite 0
    python onpe-scraper/bajar_figuras_actas.py --solo-imagen
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # pragma: no cover
    pass
sys.path.insert(0, str(Path(__file__).resolve().parent))

from onpe_client import OnpeClient, OnpeError, PERFIL, SesionVacia  # noqa: E402

# El modulo compartido trae `ya_tenida`/`ruta_destino`, que ya sabe donde queda
# cada figura. Este script keepia sus propias copias y se desincronizaron: aqui se
# decide mirando el DISCO, no el log.
import figuras_actas  # noqa: E402

RAIZ = Path(__file__).resolve().parent
DATA = RAIZ / "data"
JSONL_MESAS = DATA / "mesas_onpe.jsonl"
LOG = DATA / "figuras.jsonl"
DESTINO = RAIZ.parent / "backend" / "storage" / "actas_onpe"

NIVELES_POR_DEFECTO = ("regional", "distrital")
EXT_PDF = {".pdf"}
EXT_IMG = (".jpg", ".jpeg", ".png")


def actas_interesadas(niveles: set[str]) -> list[dict]:
    """(mesa, nivel, id_acta) de lo que falta descargar."""
    if not JSONL_MESAS.exists():
        return []
    ultimos: dict[str, dict] = {}
    for linea in JSONL_MESAS.read_text(encoding="utf-8").splitlines():
        if not linea.strip():
            continue
        try:
            reg = json.loads(linea)
        except json.JSONDecodeError:
            continue
        ultimos[f"{reg.get('ubigeo')}|{reg.get('mesa')}"] = reg

    salida = []
    for reg in ultimos.values():
        for acta in reg.get("actas") or []:
            nivel = (acta.get("nivel") or "").strip()
            if nivel not in niveles or not acta.get("id_acta"):
                continue
            salida.append({"mesa": reg.get("mesa"), "ubigeo": reg.get("ubigeo"),
                           "nivel": nivel, "id_acta": acta["id_acta"]})
    salida.sort(key=lambda a: (a["nivel"], a["ubigeo"] or "", a["mesa"] or ""))
    return salida


def ruta_destino(nivel: str, mesa: str, como: str) -> Path:
    return figuras_actas.ruta_destino(nivel, mesa, como)


def anotar(reg: dict) -> None:
    DATA.mkdir(exist_ok=True)
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(reg, ensure_ascii=False) + "\n")


async def main() -> int:
    ap = argparse.ArgumentParser(description="Descarga figuras (PDF/imagen) de actas ONPE")
    ap.add_argument("--niveles", default=",".join(NIVELES_POR_DEFECTO),
                    help="comma: regional,consejero,provincial,distrital")
    ap.add_argument("--limite", type=int, default=20)
    ap.add_argument("--solo-imagen", action="store_true")
    ap.add_argument("--solo-pdf", action="store_true")
    ap.add_argument("--reanudar", action="store_true", help="no confiar en el log de figuras")
    ap.add_argument("--pausa", type=float, default=2.5)
    ap.add_argument("--espera-captcha", type=int, default=900)
    ap.add_argument("--listar", action="store_true")
    args = ap.parse_args()

    niveles = {n.strip() for n in args.niveles.split(",") if n.strip()}
    pendientes = actas_interesadas(niveles)

    # Lo que hay DE VERDAD en disco manda, no lo que diga el log: `figuras.jsonl`
    # puede no existir (nunca se escribio) y entonces `ya_descargadas()` devuelve
    # vacio. Antes de arreglarlo, `--listar`esia de este modo:
    #
    #     actas conocidas: 511 · ya descargadas: 491 · a bajar ahora: 20
    #
    # Los 491 no eran descargas: era `len(pendientes) - len(faltan)` DESPUES de
    # aplicar `--limite`, o sea, "las que no tocan este lote". Con cero figuras
    # en disco, el informe decia que casi todo estaba hecho.
    ya_en_disco = [] if args.reanudar else [
        a for a in pendientes if figuras_actas.ya_tenida(a["nivel"], a["mesa"])]
    # `--reanudar` significa "vuelve a bajarlo todo, aunque este en disco": es
    # lo que hace falta cuando lo que hay en disco salio a medias o viene de una
    # corrida anterior con otro criterio.
    faltan = list(pendientes) if args.reanudar else [
        a for a in pendientes if not figuras_actas.ya_tenida(a["nivel"], a["mesa"])]
    total_pendientes = len(faltan)
    if args.limite:
        faltan = faltan[:args.limite]

    print(f"Niveles: {', '.join(sorted(niveles))}")
    print(f"Actas conocidas: {len(pendientes)} · ya en disco: {len(ya_en_disco)} "
          f"· pendientes: {total_pendientes} · en esta tanda: {len(faltan)}")
    if args.listar:
        from collections import Counter
        print("  por nivel:", dict(Counter(a["nivel"] for a in pendientes)))
        print("  destino:", DESTINO)
        return 0
    if not faltan:
        print("No queda nada por descargar.")
        return 0

    comos = ["pdf"] if args.solo_pdf else (["imagen"] if args.solo_imagen else ["pdf", "imagen"])

    cliente = OnpeClient(headless=False, pausa=args.pausa, pausa_max=args.pausa + 1.5,
                         perfil_persistente=PERFIL, reintentos=2)
    await cliente.__aenter__()

    t0 = time.time()
    ok = fallos = bloqueos = 0
    try:
        for i, acta in enumerate(faltan, start=1):
            mesa, nivel, id_acta = acta["mesa"], acta["nivel"], acta["id_acta"]
            guardado = False

            for como in comos:
                destino = ruta_destino(nivel, mesa, como)
                if destino.exists() and destino.stat().st_size > 0:
                    ok += 1
                    guardado = True
                    break
                try:
                    datos, tipo = await cliente.descargar_acta(id_acta, como=como)
                except SesionVacia:
                    bloqueos += 1
                    print(f"  [{i}/{len(faltan)}] 202 WAF pide CAPTCHA ({nivel} {mesa})")
                    print("\n" + "=" * 74 +
                          "\n  Resuelve el CAPTCHA en la pestana del navegador.\n"
                          + "=" * 74 + "\n")

                    async def _p(c=como, a=id_acta):
                        return await cliente.descargar_acta(a, como=c)
                    r = await cliente.esperar_waf(_p, segundos=args.espera_captcha,
                                                 etiqueta=f"{nivel} {mesa}")
                    datos, tipo = r if r else (None, "captcha no resuelto")
                except OnpeError as exc:
                    print(f"  [{i}/{len(faltan)}] ERROR {nivel} {mesa}: {str(exc)[:110]}")
                    fallos += 1
                    continue

                if datos is None:
                    motivo = str(tipo)
                    if "404" in motivo or "sin archivo" in motivo.lower():
                        print(f"  [{i}/{len(faltan)}] {nivel} {mesa}: la ONPE no publica archivo")
                    else:
                        print(f"  [{i}/{len(faltan)}] {nivel} {mesa}: {motivo[:90]}")
                    continue

                destino.write_bytes(datos)
                ok += 1
                guardado = True
                print(f"  [{i}/{len(faltan)}] {nivel} {mesa} {como}: {len(datos)} bytes "
                      f"({tipo}) -> {destino.name}")
                anotar({"mesa": mesa, "ubigeo": acta["ubigeo"], "nivel": nivel,
                        "id_acta": id_acta, "formato": como, "bytes": len(datos),
                        "content_type": tipo, "archivo": str(destino),
                        "descargado_at": datetime.now(timezone.utc).isoformat()})
                # Con un formato basta; el otro es extra.
                break

            if not guardado and not fallos:
                fallos += 1
    finally:
        await cliente.__aexit__(None, None, None)

    print(f"\n{ok} archivos · {fallos} errores · {bloqueos} bloqueos · {time.time() - t0:.0f}s")
    print(f"Carpeta: {DESTINO}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))