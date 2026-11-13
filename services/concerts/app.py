import os
import time
import psycopg
from fastapi import FastAPI, HTTPException

DATABASE_URL = os.getenv("DATABASE_URL")
app = FastAPI(title="Concert Service", version="1.0.0")

SEED = [
    (1, "Neon Pulse", "Lumen Drive", "Arena Ciudad", "CDMX", "2026-12-05T20:30:00-06:00", "Electro Pop", 950, "/posters/neon-pulse.svg", "Luces, sintetizadores y un show inmersivo."),
    (2, "Sinfonia Nocturna", "Orquesta Metropolitana", "Auditorio Central", "CDMX", "2026-12-12T19:00:00-06:00", "Clasica", 780, "/posters/sinfonia-nocturna.svg", "Una noche de repertorio sinfonico y piano."),
    (3, "Rock Capital", "Voltaje Norte", "Foro Capital", "CDMX", "2026-12-18T21:00:00-06:00", "Rock", 1100, "/posters/rock-capital.svg", "Rock alternativo en formato de gran escenario."),
    (4, "Jazz Under Lights", "Blue Avenue Quartet", "Teatro Metropolitano", "CDMX", "2027-01-09T20:00:00-06:00", "Jazz", 820, "/posters/jazz-lights.svg", "Jazz contemporaneo con visuales de ciudad."),
    (5, "Aurora Fest", "Marea Solar", "Parque Bicentenario", "CDMX", "2027-01-17T16:00:00-06:00", "Indie", 690, "/posters/aurora-fest.svg", "Festival indie de tarde y noche."),
    (6, "Retro Synth Live", "Pixel Hearts", "Pepsi Center", "CDMX", "2027-01-24T20:30:00-06:00", "Electro Pop", 890, "/posters/retro-synth.svg", "Sonido synthwave, neon y visuales retro."),
    (7, "Acustico 360", "Valeria Luna", "Teatro Insurgentes", "CDMX", "2027-02-06T19:30:00-06:00", "Pop", 760, "/posters/acustico-360.svg", "Concierto intimo con escenario central."),
    (8, "Metal Horizon", "Iron District", "Arena Ciudad", "CDMX", "2027-02-20T21:00:00-06:00", "Metal", 1250, "/posters/metal-horizon.svg", "Produccion de alto impacto y sonido envolvente."),
]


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
                CREATE TABLE IF NOT EXISTS concerts (
                    id INTEGER PRIMARY KEY,
                    title TEXT NOT NULL,
                    artist TEXT NOT NULL,
                    venue TEXT NOT NULL,
                    city TEXT NOT NULL,
                    event_date TIMESTAMPTZ NOT NULL,
                    genre TEXT NOT NULL,
                    min_price NUMERIC(10,2) NOT NULL,
                    image_url TEXT NOT NULL,
                    description TEXT NOT NULL
                )
                """
            )
            cur.executemany(
                """
                INSERT INTO concerts
                (id, title, artist, venue, city, event_date, genre, min_price, image_url, description)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (id) DO NOTHING
                """,
                SEED,
            )


init_db()


@app.get("/health")
def health():
    return {"service": "concerts", "status": "UP"}


@app.get("/concerts")
def list_concerts():
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, title, artist, venue, city, event_date, genre, min_price, image_url, description
                FROM concerts
                ORDER BY event_date
                """
            )
            rows = cur.fetchall()
    return [
        {
            "id": r[0], "title": r[1], "artist": r[2], "venue": r[3], "city": r[4],
            "event_date": r[5].isoformat(), "genre": r[6], "min_price": float(r[7]),
            "image_url": r[8], "description": r[9]
        }
        for r in rows
    ]


@app.get("/concerts/{concert_id}")
def get_concert(concert_id: int):
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, title, artist, venue, city, event_date, genre, min_price, image_url, description
                FROM concerts WHERE id=%s
                """,
                (concert_id,),
            )
            r = cur.fetchone()
    if not r:
        raise HTTPException(404, "Concert not found")
    return {
        "id": r[0], "title": r[1], "artist": r[2], "venue": r[3], "city": r[4],
        "event_date": r[5].isoformat(), "genre": r[6], "min_price": float(r[7]),
        "image_url": r[8], "description": r[9]
    }
