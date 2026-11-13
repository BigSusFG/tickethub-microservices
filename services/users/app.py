import os
import time
import uuid

import psycopg
from fastapi import FastAPI
from pydantic import BaseModel

DATABASE_URL = os.getenv("DATABASE_URL")
app = FastAPI(title="User Service", version="1.0.0")


class UserUpsert(BaseModel):
    name: str
    email: str


def connect_retry():
    last = None
    for _ in range(30):
        try:
            return psycopg.connect(DATABASE_URL)
        except Exception as exc:
            last = exc
            time.sleep(1)
    raise last


def init_db():
    with connect_retry() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )


init_db()


@app.get("/health")
def health():
    return {"service":"users","status":"UP"}


@app.post("/users")
def upsert(req: UserUpsert):
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO users (id,name,email)
                VALUES (%s,%s,%s)
                ON CONFLICT (email) DO UPDATE SET name=EXCLUDED.name,updated_at=NOW()
                RETURNING id,name,email,created_at,updated_at
                """,
                (str(uuid.uuid4()), req.name.strip(), req.email.strip().lower()),
            )
            r = cur.fetchone()
    return {"id":r[0],"name":r[1],"email":r[2],"created_at":r[3].isoformat(),"updated_at":r[4].isoformat()}


@app.get("/users/{email}")
def get_user(email: str):
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id,name,email,created_at,updated_at FROM users WHERE email=%s", (email.lower(),))
            r = cur.fetchone()
    if not r:
        return {"found":False,"email":email}
    return {"found":True,"id":r[0],"name":r[1],"email":r[2],"created_at":r[3].isoformat(),"updated_at":r[4].isoformat()}
