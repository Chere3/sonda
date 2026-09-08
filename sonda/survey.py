"""Cuestionario de calibracion.

El historial solo prueba lo que SI escuchas. El modelo tambien necesita saber que NO te
gusta, y necesita cubrir zonas del espacio donde no tienes ninguna escucha. Por eso el
cuestionario elige generos por *farthest point sampling*: cada siguiente genero es el que
esta mas lejos de todos los ya elegidos. Con 25 preguntas se cubre el mapa entero en vez
de 25 variantes del mismo rincon.
"""
from __future__ import annotations

import subprocess
from dataclasses import dataclass
from datetime import UTC

import httpx
import numpy as np

from .config import CACHE, USER_AGENT
from .db import connect
from .features import GenreSpace

# Escala: lo que el modelo recibe por cada respuesta.
SCALE = {"1": -0.9, "2": -0.4, "3": 0.0, "4": 0.6, "5": 1.0}
SCALE_HELP = "1 no · 2 meh · 3 neutral · 4 me gusta · 5 me encanta · r repetir · s saltar · q salir"


@dataclass
class Question:
    genre: str
    example: str
    preview_url: str | None
    rarity: float


def choose(space: GenreSpace, n: int = 25, min_rarity: float = 0.25,
           exclude: set[str] | None = None, seed: int | None = None) -> list[str]:
    """Farthest point sampling sobre los generos suficientemente raros."""
    exclude = exclude or set()
    ok = [i for i, name in enumerate(space.names)
          if name not in exclude and space.rarity[i] >= min_rarity]
    if not ok:
        return []
    rng = np.random.default_rng(seed)
    pool = np.array(ok)
    X = space.matrix[pool]

    first = int(rng.integers(len(pool)))
    picked = [first]
    dmin = np.linalg.norm(X - X[first], axis=1)
    while len(picked) < min(n, len(pool)):
        nxt = int(np.argmax(dmin))
        picked.append(nxt)
        dmin = np.minimum(dmin, np.linalg.norm(X - X[nxt], axis=1))
    return [space.names[pool[i]] for i in picked]


def questions(genres: list[str]) -> list[Question]:
    with connect() as conn:
        rows = {
            r["name"]: r
            for r in conn.execute(
                "SELECT name, example_label, preview_url, font_size FROM genres WHERE name IN "
                f"({','.join('?' * len(genres))})", genres)
        }
    out = []
    for g in genres:
        r = rows.get(g)
        if not r:
            continue
        label = (r["example_label"] or "").replace("&quot;", '"').removeprefix("e.g. ")
        out.append(Question(g, label, r["preview_url"], 0.0))
    return out


def play(url: str) -> subprocess.Popen | None:
    """Reproduce el preview de 30s con afplay (nativo de macOS)."""
    path = CACHE / "previews" / (url.rsplit("/", 1)[-1] + ".mp3")
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        try:
            resp = httpx.get(url, headers={"User-Agent": USER_AGENT}, timeout=20,
                             follow_redirects=True)
            resp.raise_for_status()
            path.write_bytes(resp.content)
        except httpx.HTTPError:
            return None
    return subprocess.Popen(["afplay", str(path)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def record(genre: str, rating: float) -> None:
    from datetime import datetime

    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO ratings (genre, rating, source, note, created_at) "
            "VALUES (?,?,?,?,?)",
            (genre, rating, "survey", None, datetime.now(UTC).isoformat()))
