import urllib.request

urls = [
    "https://resultadoelectoral.onpe.gob.pe/main/actas",
    "https://resultadoelectoral.onpe.gob.pe/",
    "https://www.onpe.gob.pe/",
]

for url in urls:
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            html = resp.read().decode('utf-8')
        print(f"{url}: {len(html)} chars")
        if html:
            print(html[:2000])
    except Exception as e:
        print(f"{url}: Error - {e}")