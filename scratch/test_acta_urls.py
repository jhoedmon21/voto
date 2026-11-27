import urllib.request
import sys

# Patrones comunes de URLs de actas ONPE
base_urls = [
    "https://resultadoelectoral.onpe.gob.pe/actas/",
    "https://resultadoelectoral.onpe.gob.pe/img/actas/",
    "https://resultadoelectoral.onpe.gob.pe/resources/actas/",
    "https://www.onpe.gob.pe/actas/",
]

# Estructura típica: departamento/provincia/distrito/mesa
# Arequipa = 04, provincias 0401-0408, distritos 6 dígitos, mesas 6 dígitos
test_paths = [
    "04/0401/040112/040112_000001.jpg",
    "04/0401/040112/040112_000001.pdf",
    "04/0401/040112/000001.jpg",
    "040112/000001.jpg",
    "acta_040112_000001.jpg",
    "040112_000001.jpg",
]

headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}

for base in base_urls:
    for path in test_paths:
        url = base + path
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                ct = resp.headers.get('content-type', '')
                length = resp.headers.get('content-length', '?')
                if resp.status == 200 and ('image' in ct or 'pdf' in ct or int(length or 0) > 1000):
                    print(f"✓ FOUND: {url} [{ct}, {length} bytes]")
                else:
                    print(f"  {resp.status}: {url} [{ct}, {length}]")
        except urllib.error.HTTPError as e:
            if e.code != 404:
                print(f"  HTTP {e.code}: {url}")
        except Exception as e:
            print(f"  ERR: {url} -> {e}")

# También probar la API de resultados (a veces hay endpoints JSON)
api_endpoints = [
    "https://resultadoelectoral.onpe.gob.pe/api/actas/04/0401/040112",
    "https://resultadoelectoral.onpe.gob.pe/api/v1/actas/040112/000001",
    "https://api.onpe.gob.pe/actas/040112/000001",
]

print("\n--- API endpoints ---")
for url in api_endpoints:
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = resp.read()[:200]
            print(f"✓ API: {url} -> {data}")
    except Exception as e:
        print(f"  ERR: {url} -> {e}")