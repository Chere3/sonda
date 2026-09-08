"""El ciclo semanal: elegir genero, armar playlist, registrar la semana.

La playlist no es una busqueda por nombre de genero: se construye desde los artistas que
Every Noise considera mas representativos del genero (rank 1 = mas central), tomando sus
temas mas escuchados en Spotify. Asi la playlist define el genero por su centro, no por
lo que un buscador crea que significa la etiqueta.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from .db import connect


@dataclass
class Track:
    artist: str
    title: str
    uri: str
    rank: int


def week_start(d: date | None = None) -> str:
    d = d or date.today()
    return (d - timedelta(days=d.weekday())).isoformat()


def genre_artists(genre: str, limit: int = 30) -> list[tuple[str, str]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT artist, spotify_id FROM genre_artists WHERE genre=? AND spotify_id IS NOT NULL "
            "ORDER BY rank LIMIT ?", (genre, limit)).fetchall()
    return [(r["artist"], r["spotify_id"]) for r in rows]


def build_tracks(genre: str, n_artists: int = 20, per_artist: int = 2,
                 market: str = "MX", progress=None) -> list[Track]:
    from .sources import spotify

    out: list[Track] = []
    for i, (name, sid) in enumerate(genre_artists(genre, n_artists), 1):
        try:
            tops = spotify.tracks_of_artist(name, sid, n=per_artist)
        except spotify.SpotifyError:
            continue
        for t in tops:
            out.append(Track(name, t["name"], t["uri"], i))
        if progress:
            progress(i, n_artists, name)
    return out


def record(genre: str, reason: str, spotify_url: str | None = None,
           ytmusic_url: str | None = None, dossier: str | None = None) -> str:
    ws = week_start()
    with connect() as conn:
        conn.execute(
            """INSERT INTO weekly (week_start, genre, reason, dossier, spotify_url, ytmusic_url,
                                   status, created_at)
               VALUES (?,?,?,?,?,?,?,?)
               ON CONFLICT(week_start) DO UPDATE SET
                 genre=excluded.genre, reason=excluded.reason, dossier=excluded.dossier,
                 spotify_url=excluded.spotify_url, ytmusic_url=excluded.ytmusic_url,
                 status=excluded.status""",
            (ws, genre, reason, dossier, spotify_url, ytmusic_url, "delivered",
             datetime.now(timezone.utc).isoformat()))
    return ws
