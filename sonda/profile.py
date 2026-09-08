"""Tu perfil: de artistas escuchados a senal sobre generos.

El historial no dice "me gusta el vaporwave", dice "escuchas mucho a Macross 82-99".
Aqui se traduce lo segundo en lo primero: por cada genero calculamos que fraccion de sus
artistas representativos escuchas, ponderada por lo central que es cada artista en ese
genero y por cuanto lo escuchas.
"""
from __future__ import annotations

import math
import unicodedata
from dataclasses import dataclass

from .db import connect

# Umbral a partir del cual consideramos que un genero ya lo conoces y no tiene sentido
# "descubrirtelo". Se calibra con `sonda profile --show`.
KNOWN_THRESHOLD = 0.08


def norm(name: str) -> str:
    """Normaliza para comparar nombres de artista entre fuentes.

    Conserva alfanumericos Unicode, no solo ASCII: si se filtra a [a-z0-9], todo nombre
    en chino, cirilico o japones colapsa a la cadena vacia y acaba coincidiendo con
    cualquier otro. Ese bug hacia que el perfil dijera "escuchas lezginka y hokkien pop".
    """
    s = unicodedata.normalize("NFKD", name.casefold())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return "".join(c for c in s if c.isalnum())


@dataclass
class GenreAffinity:
    genre: str
    coverage: float      # 0..1 : cuanto del genero cubres
    n_artists: int       # cuantos de sus artistas escuchas
    top_artists: list[str]


def affinities() -> dict[str, GenreAffinity]:
    with connect() as conn:
        listens = conn.execute(
            "SELECT artist, MAX(COALESCE(playcount,1)) pc FROM listens GROUP BY artist"
        ).fetchall()
        links = conn.execute("SELECT genre, artist, rank FROM genre_artists").fetchall()

    if not listens:
        return {}

    # afinidad por artista: log del playcount, normalizada a 0..1
    heard = {}
    logs = {k: math.log1p(r["pc"]) for r in listens if (k := norm(r["artist"]))}
    top = max(logs.values()) or 1.0
    for k, v in logs.items():
        heard[k] = v / top

    totals: dict[str, float] = {}
    got: dict[str, float] = {}
    counts: dict[str, int] = {}
    tops: dict[str, list[tuple[float, str]]] = {}

    for link in links:
        g, a, rank = link["genre"], link["artist"], link["rank"]
        w = 1.0 / math.log(2.0 + rank)      # los artistas centrales definen mas el genero
        totals[g] = totals.get(g, 0.0) + w
        aff = heard.get(norm(a))
        if aff:
            got[g] = got.get(g, 0.0) + w * aff
            counts[g] = counts.get(g, 0) + 1
            tops.setdefault(g, []).append((aff, a))

    out: dict[str, GenreAffinity] = {}
    for g, total in totals.items():
        if g not in got:
            continue
        best = [a for _, a in sorted(tops[g], reverse=True)[:5]]
        out[g] = GenreAffinity(g, got[g] / total, counts[g], best)
    return out


def known_genres(threshold: float = KNOWN_THRESHOLD, min_artists: int = 3) -> set[str]:
    """Un genero donde ya escuchas 3 o mas artistas no es un descubrimiento, aunque su
    cobertura ponderada sea baja porque el genero tiene cientos de artistas."""
    return {g for g, a in affinities().items()
            if a.coverage >= threshold or a.n_artists >= min_artists}
