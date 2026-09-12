"""Esquema SQLite. Una sola base en ~/.sonda/sonda.db."""
from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

from .config import DB_PATH, ensure_dirs

SCHEMA = """
CREATE TABLE IF NOT EXISTS genres (
    name            TEXT PRIMARY KEY,
    slug            TEXT NOT NULL,   -- engenremap-<slug>.html
    x               REAL NOT NULL,   -- px en el mapa: denso/atmosferico <-> puntiagudo/rebotante
    y               REAL NOT NULL,   -- px en el mapa: organico <-> mecanico/electrico
    r               INTEGER NOT NULL,
    g               INTEGER NOT NULL,
    b               INTEGER NOT NULL,
    font_size       REAL NOT NULL,   -- % ; proxy de popularidad del genero
    example_track   TEXT,            -- spotify track id del ejemplo
    example_label   TEXT,            -- 'e.g. Artista "Cancion"'
    preview_url     TEXT,            -- mp3 de 30s del ejemplo
    artists_scraped INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS genre_artists (
    genre        TEXT NOT NULL REFERENCES genres(name),
    artist       TEXT NOT NULL,
    spotify_id   TEXT,
    rank         INTEGER NOT NULL,   -- 1 = mas representativo del genero
    PRIMARY KEY (genre, artist)
);
CREATE INDEX IF NOT EXISTS idx_ga_artist ON genre_artists(artist);
CREATE INDEX IF NOT EXISTS idx_ga_spotify ON genre_artists(spotify_id);

-- Escuchas importadas (last.fm, spotify, ytmusic). Senal implicita.
CREATE TABLE IF NOT EXISTS listens (
    source      TEXT NOT NULL,       -- lastfm | spotify | ytmusic
    artist      TEXT NOT NULL,
    track       TEXT,
    playcount   INTEGER,             -- si la fuente da agregados
    played_at   TEXT,                -- ISO8601 si es un evento
    imported_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_listens_artist ON listens(artist);

-- Feedback explicito sobre generos. El corazon del modelo.
CREATE TABLE IF NOT EXISTS ratings (
    genre      TEXT NOT NULL,
    rating     REAL NOT NULL,        -- -1.0 .. 1.0
    source     TEXT NOT NULL,        -- weekly | survey | implicit | manual
    note       TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY (genre, source, created_at)
);

-- Una fila por semana: que se recomendo y que paso.
CREATE TABLE IF NOT EXISTS weekly (
    week_start   TEXT PRIMARY KEY,   -- viernes (ver weekly.week_start)
    genre        TEXT NOT NULL,
    reason       TEXT,               -- por que lo eligio el modelo (json)
    dossier      TEXT,               -- ruta al md generado
    spotify_url  TEXT,
    ytmusic_url  TEXT,
    status       TEXT NOT NULL,      -- pending | delivered | rated
    created_at   TEXT NOT NULL
);
"""


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    ensure_dirs()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
