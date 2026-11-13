import json
import requests

r = requests.get("http://localhost:8000/api/system/status", timeout=10)
print(json.dumps(r.json(), indent=2))
