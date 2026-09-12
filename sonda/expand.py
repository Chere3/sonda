"""Expansion de artistas para la playlist: mas alla de la pagina de Every Noise.

La pagina de un genero lista entre 100 y 200 artistas, pero un genero no termina donde
termina su pagina. Aqui se consultan tres recomendadores independientes y se fusionan:

  1. vecinos en nuestro espacio de generos: artistas centrales de los generos mas cercanos
     al elegido (filtrado item-item sobre la matriz genero x artista; local, sin red);
  2. Last.fm `artist.getSimilar`: filtrado colaborativo de Last.fm sobre scrobbles,
     sembrado con los artistas mas centrales del genero;
  3. YouTube Music "related artists": el recomendador de Google, con la misma semilla.

Las tres listas vienen en escalas incomparables (una distancia, un match 0..1, un orden
opaco), asi que se combinan con Reciprocal Rank Fusion: score = sum 1/(k + rango). Es lo
mas simple que funciona y premia a los artistas en los que varias fuentes coinciden, que es
justo la senal de "esto si pertenece al genero". Cada fuente puede fallar sin tumbar a las
demas.

Se excluyen los artistas de la pagina (ya van en la playlist) y los que el usuario ya
escucha: una playlist de descubrimiento no deberia contener tu propia biblioteca.

Spotify no sirve para esto: `related-artists` da 403 y el filtro `genre:` de /search
devuelve vacio (verificado en septiembre de 2026). Solo se usa para resolver ids.
"""
from __future__ import annotations

import math
from collections.abc import Callable, Iterable

from . import features, profile
from .db import connect

RRF_K = 10


def neighbor_artists(space: features.GenreSpace, genre: str, n_genres: int = 8,
                     per_genre: int = 40) -> list[str]:
    score: dict[str, float] = {}
    with connect() as conn:
        for name, d in features.neighbors(space, genre, n_genres):
            rows = conn.execute(
                "SELECT artist, rank FROM genre_artists WHERE genre=? AND spotify_id IS NOT NULL "
                "ORDER BY rank LIMIT ?", (name, per_genre))
            for r in rows:
                # un genero mas cercano pesa mas; dentro de el, un artista mas central pesa mas
                score[r["artist"]] = score.get(r["artist"], 0.0) + 1.0 / (1.0 + d) / math.log(2.0 + r["rank"])
    return sorted(score, key=lambda a: -score[a])


def lastfm_similar(seeds: list[str], per_seed: int = 20) -> list[str]:
    from .sources.lastfm import _call

    score: dict[str, float] = {}
    for s in seeds:
        for a in _call("artist.getSimilar", artist=s, limit=per_seed)["similarartists"]["artist"]:
            score[a["name"]] = score.get(a["name"], 0.0) + float(a["match"])
    return sorted(score, key=lambda a: -score[a])


def ytmusic_related(seeds: list[str]) -> list[str]:
    from .sources import ytmusic

    yt = ytmusic.client()
    score: dict[str, float] = {}
    for s in seeds:
        res = yt.search(s, filter="artists", limit=1)
        if not res or profile.norm(res[0].get("artist", "")) != profile.norm(s):
            continue
        related = yt.get_artist(res[0]["browseId"]).get("related", {}).get("results", [])
        for i, r in enumerate(related):
            if r.get("title"):
                score[r["title"]] = score.get(r["title"], 0.0) + 1.0 / (1 + i)
    return sorted(score, key=lambda a: -score[a])


def fuse(lists: Iterable[list[str]], k: int = RRF_K) -> list[str]:
    """Reciprocal Rank Fusion. Los nombres se unifican con profile.norm para que
    'Cradle Of Filth' y 'cradle of filth' cuenten como el mismo artista."""
    score: dict[str, float] = {}
    label: dict[str, str] = {}
    for lst in lists:
        for i, a in enumerate(lst):
            key = profile.norm(a)
            score[key] = score.get(key, 0.0) + 1.0 / (k + i)
            label.setdefault(key, a)
    return [label[key] for key in sorted(score, key=lambda key: -score[key])]


def _spotify_id(name: str) -> str | None:
    """Primero la base local (cualquier genero), luego la busqueda de Spotify."""
    from .sources import spotify

    with connect() as conn:
        row = conn.execute(
            "SELECT spotify_id FROM genre_artists WHERE LOWER(artist)=LOWER(?) "
            "AND spotify_id IS NOT NULL LIMIT 1", (name,)).fetchone()
    if row:
        return row["spotify_id"]
    try:
        return spotify.search_artist(name)
    except spotify.SpotifyError:
        return None


def expand(genre: str, space: features.GenreSpace, n: int = 10, n_seeds: int = 6,
           log: Callable[..., None] = print) -> list[tuple[str, str]]:
    """Artistas (nombre, spotify_id) fuera de la pagina del genero, por consenso."""
    with connect() as conn:
        page = {profile.norm(r["artist"]) for r in
                conn.execute("SELECT artist FROM genre_artists WHERE genre=?", (genre,))}
        seeds = [r["artist"] for r in conn.execute(
            "SELECT artist FROM genre_artists WHERE genre=? ORDER BY rank LIMIT ?", (genre, n_seeds))]
        heard = {profile.norm(r["artist"]) for r in
                 conn.execute("SELECT DISTINCT artist FROM listens")}

    sources: list[tuple[str, Callable[[], list[str]]]] = [
        ("vecinos", lambda: neighbor_artists(space, genre)),
        ("Last.fm", lambda: lastfm_similar(seeds)),
        ("YouTube Music", lambda: ytmusic_related(seeds)),
    ]
    lists = []
    for name, fn in sources:
        try:
            lists.append(fn())
        except Exception as e:
            log(f"expansión por {name} falló: {e}")

    out: list[tuple[str, str]] = []
    for a in fuse(lists):
        key = profile.norm(a)
        if key in page or key in heard:
            continue
        sid = _spotify_id(a)
        if sid:
            out.append((a, sid))
        if len(out) >= n:
            break
    return out
