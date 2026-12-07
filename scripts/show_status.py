import json
import os
import requests

r = requests.get(os.getenv("TICKETHUB_GATEWAY", "http://localhost:8000").rstrip("/") + "/api/system/status", timeout=10)
r.raise_for_status()
print(json.dumps(r.json(), indent=2))
