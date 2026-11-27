#!/usr/bin/env python
"""Saca del bundle TODOS los metodos del servicio de actas de la ONPE.

Pregunta que responde: existe algun endpoint que devuelva los votos de VARIAS
mesas en una sola llamada? Es la unica palanca real para bajar el numero de
CAPTCHAs, porque el WAF reparte un numero FIJO de llamadas por CAPTCHA humano
con independencia del ritmo (medido: 50-125 tanto a 130/min como a 278/min).

No se conecta a nada: solo lee el bundle que ya esta en disco.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # pragma: no cover
    pass

BUNDLE = Path(__file__).resolve().parent / "data" / "spa_bundle.js"
txt = BUNDLE.read_text(encoding="utf-8", errors="replace")

# La clase de servicio se reconoce por sus metodos conhecidos.
ancla = txt.find("listarActas(")
if ancla < 0:
    print("No se encontro listarActas: el bundle cambio.")
    raise SystemExit(1)

# Se toma la clase completa: desde su cabecera hasta el cierre del cuerpo.
inicio = txt.rfind("class", 0, ancla)
cuerpo = txt[inicio:inicio + 20000]

print("=" * 78)
print("METODOS DEL SERVICIO DE ACTAS")
print("=" * 78)

# `nombre(args){...}` dentro de la clase, minificado pero delimitado por la coma.
metodos = re.findall(r"([A-Za-z_$][\w$]{3,})\(([^)]{0,300})\)\s*\{", cuerpo)
vistos = set()
for nombre, args in metodos:
    if nombre in vistos:
        continue
    vistos.add(nombre)
    print(f"  {nombre}({args[:90]})")

print()
print("=" * 78)
print("URLS DE LA SPA (presentacion-backend)")
print("=" * 78)
urls = set()
for m in re.finditer(r"urlServidor\s*\+\s*[`\"']([^`\"']+)[`\"']", txt):
    urls.add(m.group(1))
for m in re.finditer(r"[`\"']([a-z-]+/[a-z0-9\-/{}$.]+)[`\"']", txt):
    u = m.group(1)
    if any(u.startswith(p) for p in ("actas", "resumen", "ubigeos", "proceso",
                                     "participacion", "reportes", "agrupacion")):
        urls.add(u)
for u in sorted(urls):
    print("  ", u)

print()
print("=" * 78)
print("¿ALGUNO ADMITE VARIAS MESAS / ACTAS A LA VEZ?")
print("=" * 78)
pistas = []
for pat, desc in [
    (r"codigoMesa\s*:\s*([^,}]+)", "codigoMesa:"),
    (r"codigo(?:s)?Mesa\s*:\s*\[", "codigoMesa como ARRAY"),
    (r"tamanio\s*:\s*(\w+)", "tamanio:"),
    (r"tamanio\s*:\s*\d{2,}", "tamanio con literal grande"),
    (r"join\([^)]*codigo", "codigo joined por comas"),
    (r"/bulk|masivo|masiva|batch|lote", "ruta bulk/lote"),
]:
    for m in re.finditer(pat, txt):
        ctx = txt[max(0, m.start() - 90):m.start() + 90].replace("\n", " ")
        pistas.append((desc, ctx))

for desc, ctx in pistas[:25]:
    print(f"  [{desc}]\n     ...{ctx}...")

if not pistas:
    print("  (ninguna: no hay nada que sugiera envio en lote)")