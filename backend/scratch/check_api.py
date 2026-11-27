import urllib.request, json

with urllib.request.urlopen("http://localhost:8000/openapi.json") as resp:
    data = json.load(resp)

print("Title:", data.get('info', {}).get('title'))
print("Version:", data.get('info', {}).get('version'))
print("\nPaths:")
for path, methods in data.get('paths', {}).items():
    for method in methods:
        if not path.startswith('/docs'):
            print(f"  {method.upper():6} {path}")