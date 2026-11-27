import requests
import os

# Disable any proxy settings
os.environ['NO_PROXY'] = 'localhost,127.0.0.1'
os.environ['no_proxy'] = 'localhost,127.0.0.1'

session = requests.Session()
session.trust_env = False

url = "http://127.0.0.1:8000/api/auth/login"
data = {"email": "admin@computoarequipa.gob.pe", "contrasena": "Admin.Arequipa2026"}

try:
    resp = session.post(url, json=data, timeout=10)
    print(f"Status: {resp.status_code}")
    print(f"Response: {resp.text}")
except Exception as e:
    print(f"Error: {e}")
    import traceback
    traceback.print_exc()