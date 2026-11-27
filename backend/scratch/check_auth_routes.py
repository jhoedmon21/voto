import requests

resp = requests.get("http://localhost:8000/openapi.json", timeout=10)
data = resp.json()
for path, methods in data.get('paths', {}).items():
    if 'auth' in path:
        for method in methods:
            print(f"{method.upper():6} {path}")