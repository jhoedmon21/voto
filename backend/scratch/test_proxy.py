import requests

# Test through the FRONTEND proxy (port 3000 -> proxy -> backend 8000)
url = "http://127.0.0.1:3000/api/auth/login"
data = {"email": "admin@computoarequipa.gob.pe", "contrasena": "Admin.Arequipa2026"}

try:
    resp = requests.post(url, json=data, timeout=15)
    print(f"Status: {resp.status_code}")
    print(f"Response: {resp.text[:300]}")
except Exception as e:
    print(f"Error: {e}")

# Also test backend directly
url2 = "http://127.0.0.1:8000/api/health"
try:
    resp2 = requests.get(url2, timeout=10)
    print(f"\nBackend directo: {resp2.status_code} {resp2.text}")
except Exception as e:
    print(f"Backend directo Error: {e}")