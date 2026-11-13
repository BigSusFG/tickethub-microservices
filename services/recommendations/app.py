import os
import httpx
from fastapi import FastAPI, HTTPException

CONCERTS_URL = os.getenv("CONCERTS_URL", "http://concerts:8000")
app = FastAPI(title="Recommendation Service", version="1.0.0")


@app.get("/health")
def health():
    return {"service":"recommendations","status":"UP"}


@app.get("/recommendations")
def recommendations(concert_id: int, limit: int = 3):
    try:
        with httpx.Client(timeout=3.0) as client:
            current = client.get(f"{CONCERTS_URL}/concerts/{concert_id}")
            all_resp = client.get(f"{CONCERTS_URL}/concerts")
    except httpx.RequestError:
        raise HTTPException(503, "Concert service unavailable")
    if current.status_code != 200 or all_resp.status_code != 200:
        raise HTTPException(503, "Could not build recommendations")
    base = current.json()
    concerts = [c for c in all_resp.json() if c["id"] != concert_id]
    same_genre = [c for c in concerts if c["genre"] == base["genre"]]
    others = [c for c in concerts if c["genre"] != base["genre"]]
    return (same_genre + others)[: max(1, min(limit, 6))]
