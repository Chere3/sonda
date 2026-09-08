"""Seleccion del genero de la semana.

Combina cuatro terminos, y cada uno responde a algo que pediste explicitamente:

  1. utilidad esperada     -> "que me guste"          (Thompson Sampling sobre el posterior)
  2. rareza                -> "no importa que sea raro"
  3. novedad               -> "un genero NUEVO"       (distancia a lo que ya escuchas)
  4. exclusiones duras     -> nada ya conocido, calificado o recomendado antes

Thompson Sampling merece una nota: en vez de elegir el genero con la media predictiva mas
alta, muestrea un vector de pesos del posterior y elige el mejor segun ESA muestra. Cuando
el modelo esta seguro, las muestras se parecen y explota; cuando no, varian mucho y explora.
La exploracion sale gratis de la incertidumbre, sin epsilon ni temperatura que ajustar.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

import numpy as np
from scipy.spatial.distance import cdist

from . import features, model, profile
from .db import connect

IMPLICIT_WEIGHT = 0.3        # una escucha vale menos que una calificacion explicita
IMPLICIT_SATURATION = 0.15   # coverage a partir del cual el gusto implicito es "pleno"


@dataclass
class Candidate:
    genre: str
    utility: float           # muestra de Thompson
    mean: float              # media predictiva
    sd: float                # incertidumbre
    rarity: float
    novelty: float
    score: float
    nearest_known: list[tuple[str, float]] = field(default_factory=list)


def training_set(space: features.GenreSpace) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict]:
    """Filas de entrenamiento a partir de ratings explicitos + historial."""
    with connect() as conn:
        rated = conn.execute(
            "SELECT genre, AVG(rating) r FROM ratings GROUP BY genre"
        ).fetchall()

    X, y, w = [], [], []
    used: set[str] = set()

    for row in rated:
        i = space.index.get(row["genre"])
        if i is None:
            continue
        X.append(space.matrix[i])
        y.append(float(row["r"]))
        w.append(1.0)
        used.add(row["genre"])

    affs = profile.affinities()
    for g, a in affs.items():
        if g in used:
            continue
        i = space.index.get(g)
        if i is None:
            continue
        strength = min(a.coverage / IMPLICIT_SATURATION, 1.0)
        X.append(space.matrix[i])
        y.append(strength)                       # solo positivos: el historial no prueba disgusto
        w.append(IMPLICIT_WEIGHT * strength)

    stats = {"explicitos": len(used), "implicitos": len(X) - len(used)}
    if not X:
        d = space.matrix.shape[1]
        return np.zeros((0, d)), np.zeros(0), np.zeros(0), stats
    return np.array(X), np.array(y), np.array(w), stats


def excluded() -> set[str]:
    with connect() as conn:
        rated = {r["genre"] for r in conn.execute("SELECT DISTINCT genre FROM ratings")}
        past = {r["genre"] for r in conn.execute("SELECT DISTINCT genre FROM weekly")}
    return rated | past | profile.known_genres()


def pick(space: features.GenreSpace, post: model.Posterior, *, rarity_weight: float = 0.35,
         novelty_weight: float = 0.25, min_rarity: float = 0.5, seed: int | None = None,
         n_candidates: int = 10) -> list[Candidate]:
    """min_rarity es un filtro DURO, no una preferencia.

    Un termino suave de rareza no basta: la utilidad esperada siempre tira hacia generos
    grandes y bien conectados, y el resultado era recomendar "metal" y "thrash metal".
    Si el proposito es descubrir, lo mainstream no deberia ni entrar en la lista.
    """
    rng = np.random.default_rng(seed)
    skip = excluded()
    mask = np.array([n not in skip and space.rarity[i] >= min_rarity
                     for i, n in enumerate(space.names)])
    if not mask.any():
        return []

    idx = np.flatnonzero(mask)
    X = space.matrix[idx]

    w_sample = post.sample_weights(rng)
    utility = X @ w_sample
    mean, sd = post.predict(X)

    # Novedad: distancia al genero conocido MAS CERCANO. Medirla contra el centroide de
    # todo lo que escuchas no dice nada: el centroide de 1.161 generos cae en un punto medio
    # que no corresponde a ninguna musica real, y entonces "metal" sale tan novedoso como
    # el gamelan. Lo que importa es si hay algo parecido en tu biblioteca.
    affs = profile.affinities()
    known_idx = [space.index[g] for g in affs if g in space.index]
    if known_idx:
        dist = cdist(X, space.matrix[known_idx]).min(axis=1)
        novelty = (dist - dist.min()) / max(np.ptp(dist), 1e-9)
    else:
        novelty = np.zeros(len(idx))

    rarity = space.rarity[idx]

    def z(a: np.ndarray) -> np.ndarray:
        return (a - a.mean()) / (a.std() or 1.0)

    score = z(utility) + rarity_weight * z(rarity) + novelty_weight * z(novelty)
    order = np.argsort(-score)[:n_candidates]

    out = []
    for j in order:
        g = space.names[idx[j]]
        out.append(
            Candidate(
                genre=g,
                utility=float(utility[j]),
                mean=float(mean[j]),
                sd=float(sd[j]),
                rarity=float(rarity[j]),
                novelty=float(novelty[j]),
                score=float(score[j]),
                nearest_known=_nearest_known(space, g, affs, n=3),
            )
        )
    return out


def _nearest_known(space: features.GenreSpace, genre: str, affs: dict, n: int = 3):
    """Generos que SI escuchas mas cercanos al candidato: el puente para explicar la eleccion."""
    if genre not in space.index or not affs:
        return []
    v = space.vec(genre)
    known = [(g, space.index[g]) for g in affs if g in space.index and g != genre]
    if not known:
        return []
    d = np.linalg.norm(space.matrix[[i for _, i in known]] - v, axis=1)
    order = np.argsort(d)[:n]
    return [(known[i][0], float(d[i])) for i in order]


def reason_json(c: Candidate, post: model.Posterior, space: features.GenreSpace) -> str:
    return json.dumps(
        {
            "utilidad_muestreada": round(c.utility, 3),
            "media_predictiva": round(c.mean, 3),
            "incertidumbre": round(c.sd, 3),
            "rareza": round(c.rarity, 3),
            "novedad": round(c.novelty, 3),
            "score": round(c.score, 3),
            "puente_desde": [g for g, _ in c.nearest_known],
            "observaciones_modelo": post.n_obs,
            "dimensiones_dominantes": [
                {"dim": d, "peso": round(m, 3)} for d, m, _ in model.top_dimensions(post, space.dim_labels, 5)
            ],
        },
        ensure_ascii=False,
    )
