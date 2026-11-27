import urllib.request

url = "https://resultadoelectoral.onpe.gob.pe/main/actas"
req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'})
try:
    with urllib.request.urlopen(req, timeout=30) as resp:
        html = resp.read().decode('utf-8')
    print(f"Length: {len(html)}")
    print(html[:3000])
except Exception as e:
    print(f"Error: {e}")