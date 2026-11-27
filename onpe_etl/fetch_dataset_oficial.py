#!/usr/bin/env python
"""Vía ALTERNATIVA sin CAPTCHA — dataset oficial "resultados por mesa".

datosabiertos.gob.pe publica el dataset ONPE de resultados por mesa (API
CKAN pública, sin AWS WAF). Este conector:

 1. LISTA los datasets del grupo ONPE (paginado, ritmo respetuoso 1.5 s).
 2. DESCARGA los recursos zip/csv elegidos y FILTRA las filas de Arequipa
    (por ubigeo 04 o por mesa del padrón local), canonalizando las cabeceras
    al formato que consume el importador oficial (app.importar_onpe_actas).
    Un CSV de salida por dataset: data/onpe/erm2026/resultados_onpe_<nivel>_arequipa.csv
 3. IMPORTA cada CSV filtrado con el importador oficial (upsert idempotente
    por hash_origen en la zona onpe_*). Para probar sin tocar la BD real:
    set DATABASE_URL=sqlite:///.../prueba.db antes de --importar.
 4. OPCIONAL --descargar-imagenes: baja cada imagen de acta referenciada
    (imagen_ref en BD) a backend/storage/actas/. Si una URL cae detrás del
    WAF, se salta y se reporta; NO se evaden controles.

Uso (desde la raíz del repo):
    backend\\venv\\Scripts\\python.exe onpe_etl\\fetch_dataset_oficial.py --listar
    backend\\venv\\Scripts\\python.exe onpe_etl\\fetch_dataset_oficial.py --buscar texto
    backend\\venv\\Scripts\\python.exe onpe_etl\\fetch_dataset_oficial.py --descargar SLUG [SLUG ...]
    backend\\venv\\Scripts\\python.exe onpe_etl\\fetch_dataset_oficial.py --importar [archivo]
    backend\\venv\\Scripts\\python.exe onpe_etl\\fetch_dataset_oficial.py --descargar-imagenes
"""
from __future__ import annotations

import argparse
import csv
import io
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import (DIR_BACKEND, PAUSA_SEG, PADRON_CSV, RAIZ_REPO, UBIGEO_DEPT,
                    USER_AGENT, log)

# Reutilizar la maquinaria probada del crawler del repo (stdlib only).
sys.path.insert(0, str(RAIZ_REPO / "onpe-scraper"))
import crawler_nombres_locales as crawler  # noqa: E402

ZONA = RAIZ_REPO / "onpe-scraper" / "data" / "onpe" / "erm2026"
PATRON_SALIDA = "resultados_onpe_{clave}_arequipa.csv"

CLAVES_RESULTADO = ("resultado", "escrutinio", "voto", "votaci", "mesa", "acta")

# Renombrado de cabeceras históricas de la ONPE -> nombres que consume el
# importador (RESERVADAS de app.importar_onpe_actas). Sólo alias EXACTOS:
# las columnas de organizaciones no se tocan (org:*).
RENOMBRAR = {
    "nromesa": "mesa", "numeromesa": "mesa", "mesadesufragio": "mesa",
    "numerodemesa": "mesa", "nmesa": "mesa", "codigomesa": "mesa",
    "mesaelectoral": "mesa", "numeromesaelectoral": "mesa",
    "ubigeoinei": "ubigeo", "codigoubigeo": "ubigeo", "ubdigi": "ubigeo",
    "estadodelacta": "estado", "estadodeacta": "estado",
    "electoreshabiles": "electores", "electoreshabilespormesa": "electores",
    "totaldevotantes": "votantes", "cantidaddevotantes": "votantes",
    "votosblancos": "blancos", "votosnulos": "nulos", "votosimpugnados": "impugnados",
    "organizacionpolitica": "organizacion", "agrupacionpolitica": "organizacion",
    "urlimagen": "imagen", "imagenacta": "imagen", "urlacta": "imagen",
}


def _canon(h: str) -> str:
    return re.sub(r"[^a-z]", "", (h or "").lower())


def inferir_clave(slug: str) -> str:
    """Palabra clave para nombrar el CSV filtrado (nivel si se puede deducir)."""
    s = slug.lower()
    if "consejero" in s:
        return "consejero"
    if "gobernador" in s:
        return "regional"
    if "provincial" in s:
        return "provincial"
    if "distrital" in s:
        return "distrital"
    return re.sub(r"[^a-z0-9]+", "_", s)[:30] or "dataset"


# ---------------------------------------------------------------------------
# Padrón local -> set de mesas de Arequipa (filtro robusto si no hay ubigeo)
# ---------------------------------------------------------------------------
def mesas_arequipa() -> set[str]:
    mesas: set[str] = set()
    with open(PADRON_CSV, encoding="utf-8") as fh:
        for fila in csv.DictReader(fh):
            m = (fila.get("mesa") or "").strip()
            if m:
                mesas.add(m)
    return mesas


# ---------------------------------------------------------------------------
# Listado
# ---------------------------------------------------------------------------
def listar(cli, texto: str) -> None:
    slugs = crawler.descubrir_datasets(cli, refrescar=True)
    if texto:
        slugs = [s for s in slugs if texto.lower() in s.lower()]
    log(f"Datasets del grupo ONPE: {len(slugs)}" + (f" (filtro {texto!r})" if texto else ""))
    for slug in slugs:
        recs = crawler.recursos_de_dataset(cli, slug)
        if not recs:
            continue
        marcado = " [POSIBLE RESULTADO]" if any(
            k in slug.lower() for k in CLAVES_RESULTADO) else ""
        print(f"{slug.rsplit('/', 1)[-1]}{marcado}")
        for r in recs:
            print(f"    [{r['formato']:4}] {r['titulo'] or r['url'][-60:]} "
                  f"({r.get('tamano') or '?'} bytes)")


# ---------------------------------------------------------------------------
# Descarga + filtrado
# ---------------------------------------------------------------------------
def _recurso_principal(recs: list[dict]) -> dict:
    def orden(r):
        nombre = (r["titulo"] or r["url"]).lower()
        es_resultado = any(k in nombre for k in CLAVES_RESULTADO)
        es_diccionario = "diccionario" in nombre
        f = r["formato"]
        return (1 if es_diccionario else 0,
                0 if (es_resultado and not es_diccionario and f in ("zip", "csv")) else 1,
                0 if f == "zip" else 1 if f == "csv" else 2)
    return sorted(recs, key=orden)[0]


def descargar(cli, slugs: list[str]) -> list[Path]:
    salidas: list[Path] = []
    for slug in slugs:
        recs = crawler.recursos_de_dataset(cli, slug)
        if not recs:
            log(f"[aviso] {slug}: sin recursos descargables; se omite.")
            continue
        rec = _recurso_principal(recs)
        ZONA.mkdir(parents=True, exist_ok=True)
        nombre = rec["url"].split("?")[0].split("/")[-1] or "recurso.bin"
        destino = ZONA / f"{slug.rsplit('/', 1)[-1][:80]}__{nombre}"
        log(f"Descargando {rec['url'][:80]} …")
        estado, crudo, _ = cli.get(rec["url"])
        destino.write_bytes(crudo)
        log(f"OK {destino.name} ({len(crudo) / 1_000_000:.1f} MB, HTTP {estado})")
        salidas.append(filtrar_arequipa(destino, inferir_clave(slug)))
    return salidas


def _decodificar(raw: bytes) -> str:
    if b"\x00" in raw[:1000]:
        for enc in ("utf-16", "utf-16-le", "utf-16-be"):
            try:
                return raw.decode(enc)
            except (ValueError, UnicodeDecodeError):
                continue
    for enc in ("utf-8-sig", "latin-1"):
        try:
            return raw.decode(enc)
        except (ValueError, UnicodeDecodeError):
            continue
    raise SystemExit("[error] encoding ilegible del recurso")


def _filas_texto(texto: str) -> tuple[list[str], list[list[str]]]:
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    try:
        dialecto = csv.Sniffer().sniff(texto[:8192], delimiters=",;|\t")
    except csv.Error:
        dialecto = csv.excel
    filas = list(csv.reader(io.StringIO(texto), dialect=dialecto))
    if not filas:
        raise SystemExit("[error] CSV vacío")
    return filas[0], filas[1:]


def filtrar_arequipa(origen: Path, clave: str) -> Path:
    """Filtra filas de Arequipa y canonaliza cabeceras para el importador."""
    mesas = mesas_arequipa()
    if origen.suffix.lower() == ".zip":
        with zipfile.ZipFile(origen) as z:
            candidatos = [n for n in z.namelist() if n.lower().endswith(".csv")]
            if not candidatos:
                raise SystemExit(f"[error] ZIP sin CSV: {origen}")
            elegido = max(candidatos, key=lambda n: z.getinfo(n).file_size)
            texto = _decodificar(z.read(elegido))
    elif origen.suffix.lower() in (".xlsx", ".xls"):
        import openpyxl
        wb = openpyxl.load_workbook(origen, read_only=True)
        ws = wb.active
        texto = "\n".join(";".join("" if c is None else str(c) for c in fila)
                          for fila in ws.iter_rows(values_only=True))
    else:
        texto = _decodificar(origen.read_bytes())

    cabecera, filas = _filas_texto(texto)

    # canonalizar cabeceras (alias históricos -> RESERVADAS del importador)
    cabecera = [RENOMBRAR.get(_canon(c), c) for c in cabecera]
    col_mesa = next((i for i, c in enumerate(cabecera) if _canon(c) == "mesa"), None)
    col_ubigeo = next((i for i, c in enumerate(cabecera) if _canon(c) == "ubigeo"), None)
    if col_mesa is None and col_ubigeo is None:
        raise SystemExit(f"[error] sin columna mesa/ubigeo. Cabecera: {cabecera[:14]}")

    def es_arequipa(fila: list[str]) -> bool:
        if col_ubigeo is not None and col_ubigeo < len(fila):
            u = re.sub(r"\D", "", fila[col_ubigeo] or "")
            if u.startswith(UBIGEO_DEPT):
                return True
        if col_mesa is not None and col_mesa < len(fila):
            m = re.sub(r"\D", "", fila[col_mesa] or "")
            if len(m) == 6 and m in mesas:
                return True
        return False

    destino = ZONA / PATRON_SALIDA.format(clave=clave)
    with open(destino, "w", newline="", encoding="utf-8-sig") as fh:
        escritor = csv.writer(fh, dialecto=csv.excel)
        escritor.writerow(cabecera)
        kept = 0
        for fila in filas:
            if es_arequipa(fila):
                escritor.writerow(fila)
                kept += 1
    log(f"Filtrado {clave}: {kept}/{len(filas)} filas de Arequipa -> {destino.name}")
    return destino


# ---------------------------------------------------------------------------
# Importación (importador oficial, idempotente por hash)
# ---------------------------------------------------------------------------
def importar(archivos: list[Path]) -> None:
    for archivo in archivos:
        cmd = [sys.executable, "-m", "app.importar_onpe_actas",
               "--archivo", archivo.name, "--nivel", "todos",
               "--actualizar-electores"]
        log(f"Importador: {archivo.name} (--nivel todos --actualizar-electores)")
        resultado = subprocess.run(cmd, cwd=DIR_BACKEND, check=False)
        if resultado.returncode != 0:
            raise SystemExit(f"[error] importador terminó con código {resultado.returncode}")


# ---------------------------------------------------------------------------
# Imágenes de actas (imagen_ref en BD; URLs bajo WAF se descartan, no se evaden)
# ---------------------------------------------------------------------------
def descargar_imagenes() -> None:
    import urllib.request
    from app.core.database import SessionLocal
    from app.core.models import OnpeActa

    storage = DIR_BACKEND / "storage" / "actas"
    storage.mkdir(parents=True, exist_ok=True)
    db = SessionLocal()
    try:
        refs = (db.query(OnpeActa.id, OnpeActa.numero_mesa, OnpeActa.ubigeo,
                         OnpeActa.imagen_ref)
                .filter(OnpeActa.imagen_ref.isnot(None)).all())
        log(f"Actas con imagen referenciada: {len(refs)}")
        ok = bloqueadas = 0
        for acta_id, mesa, ubigeo, ref in refs:
            if not ref or not ref.startswith("http"):
                continue
            ext = ".pdf" if ".pdf" in ref.lower() else ".jpg"
            destino = storage / f"{ubigeo or UBIGEO_DEPT}_{mesa}_{mesa}{ext}"
            if destino.exists():
                ok += 1
                continue
            time.sleep(PAUSA_SEG)
            try:
                req = urllib.request.Request(ref, headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=30) as r:
                    cuerpo = r.read()
                ctype = r.headers.get("content-type", "")
                if len(cuerpo) > 2000 and ("image" in ctype or "pdf" in ctype
                                          or cuerpo[:4] == b"%PDF"):
                    destino.write_bytes(cuerpo)
                    acta = db.get(OnpeActa, acta_id)
                    acta.imagen_ref = f"/storage/actas/{destino.name}"
                    ok += 1
                else:
                    bloqueadas += 1
            except Exception:
                bloqueadas += 1
        db.commit()
        log(f"Imágenes: {ok} OK | {bloqueadas} bloqueadas/sin imagen.")
    finally:
        db.close()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main() -> int:
    parser = argparse.ArgumentParser(description="Dataset oficial ONPE sin CAPTCHA")
    grupo = parser.add_mutually_exclusive_group(required=True)
    grupo.add_argument("--listar", action="store_true")
    grupo.add_argument("--buscar", default=None, help="listar filtrando por texto")
    grupo.add_argument("--descargar", nargs="+", default=None, metavar="SLUG",
                       help="descargar datasets y filtrar Arequipa")
    grupo.add_argument("--importar", nargs="*", default=None, metavar="archivo",
                       help="importar CSVs filtrados (sin args: todos los resultados_onpe_*)")
    grupo.add_argument("--descargar-imagenes", action="store_true")
    args = parser.parse_args()

    cli = crawler.Cliente(pausa=PAUSA_SEG)
    if args.listar or args.buscar:
        listar(cli, args.buscar or "")
    elif args.descargar:
        archivos = descargar(cli, args.descargar)
        if archivos:
            log("Siguiente: --importar " + " ".join(a.name for a in archivos))
    elif args.importar is not None:
        if args.importar:
            archivos = [ZONA / a for a in args.importar]
        else:
            archivos = sorted(ZONA.glob("resultados_onpe_*_arequipa.csv"))
        if not archivos:
            raise SystemExit("[error] no hay resultados_onpe_*_arequipa.csv en la zona")
        importar(archivos)
    elif args.descargar_imagenes:
        descargar_imagenes()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
