"""Mapa de tu gusto: los generos con feedback, enlazados por parecido y agrupados.

Cada nodo es un genero sobre el que el modelo tiene senal: un rating explicito (-1..1) o
la afinidad implicita del historial (0..1, solo positiva). Cada nodo se enlaza con sus
vecinos mas parecidos en el espacio de generos, y la fuerza del enlace es el parecido por
la intensidad del feedback de ambos extremos: dos generos muy parecidos que te dan igual
casi no tiran el uno del otro en el modelo, asi que tampoco deben pesar en el dibujo.

El layout se calcula aqui y no en la app, que solo dibuja.
"""
from __future__ import annotations

import numpy as np
from scipy.cluster.hierarchy import fcluster, linkage

from . import features, profile
from .db import connect
from .select import IMPLICIT_SATURATION

K_NEIGHBORS = 3
MAX_IMPLICIT = 40     # el historial da cientos de generos; mas alla de esto es ruido visual


def feedback() -> dict[str, tuple[float, bool]]:
    """genero -> (feedback, explicito). Misma senal que usa `select.training_set`."""
    with connect() as conn:
        rated = conn.execute("SELECT genre, AVG(rating) r FROM ratings GROUP BY genre").fetchall()
    out = {r["genre"]: (float(r["r"]), True) for r in rated}
    implicit = sorted(((min(a.coverage / IMPLICIT_SATURATION, 1.0), g)
                       for g, a in profile.affinities().items() if g not in out), reverse=True)
    out |= {g: (s, False) for s, g in implicit[:MAX_IMPLICIT]}
    return out


def _layout(weights: np.ndarray, seed_xy: np.ndarray, iters: int = 300) -> np.ndarray:
    """Fuerzas simples: los enlaces atraen segun su fuerza y todos los nodos se repelen.
    Arranca de la proyeccion PCA para que sea determinista y conserve la forma global."""
    pos = seed_xy.copy()
    n = len(pos)
    for t in range(iters):
        step = 0.05 * (1 - t / iters) + 0.002
        d = pos[:, None, :] - pos[None, :, :]
        dist2 = (d ** 2).sum(-1) + 1e-4
        rep = (d / dist2[..., None]).sum(1) * (0.02 / n)
        att = -(weights[..., None] * d).sum(1)
        pos += step * (rep + att)
        pos -= pos.mean(0)
    span = pos.max(0) - pos.min(0)
    span[span == 0] = 1
    return (pos - pos.min(0)) / span


def colors(names: list[str]) -> dict[str, list[int]]:
    with connect() as conn:
        return {r["name"]: [r["r"], r["g"], r["b"]] for r in conn.execute(
            f"SELECT name, r, g, b FROM genres WHERE name IN ({','.join('?' * len(names))})", names)}


def build(space: features.GenreSpace, fb: dict[str, tuple[float, bool]],
          color: dict[str, list[int]] | None = None) -> dict:
    names = [g for g in fb if g in space.index]
    if not names:
        return {"nodes": [], "links": []}
    X = np.array([space.vec(g) for g in names])
    Xn = X / (np.linalg.norm(X, axis=1, keepdims=True) + 1e-9)
    sim = Xn @ Xn.T
    np.fill_diagonal(sim, -1)
    mag = np.array([abs(fb[g][0]) for g in names])
    val = np.array([fb[g][0] for g in names])

    links: dict[tuple[int, int], dict] = {}
    for i in range(len(names)):
        for j in np.argsort(-sim[i])[:K_NEIGHBORS]:
            s = float(sim[i, j])
            if s <= 0:
                continue
            a, b = sorted((i, int(j)))
            links[(a, b)] = {"source": a, "target": b, "similarity": round(s, 3),
                             "strength": round(s * (mag[a] + mag[b]) / 2, 3),
                             "feedback": round(float(val[a] + val[b]) / 2, 3)}

    n = len(names)
    if n >= 3:
        k = max(2, round(np.sqrt(n / 2)))
        clusters = fcluster(linkage(X, "average", metric="cosine"), k, "maxclust") - 1
    else:
        clusters = np.zeros(n, dtype=int)

    centered = X - X.mean(0)
    if n >= 3:
        _, _, vt = np.linalg.svd(centered, full_matrices=False)
        seed = centered @ vt[:2].T
        seed /= np.abs(seed).max() or 1
    else:
        seed = np.array([[-0.5, 0.0], [0.5, 0.0]])[:n]
    w = np.zeros((n, n))
    for (a, b), link in links.items():
        w[a, b] = w[b, a] = 0.05 + link["strength"]
    xy = _layout(w, seed)

    nodes = [{"name": g, "feedback": round(fb[g][0], 3), "explicit": fb[g][1],
              "cluster": int(clusters[i]), "x": round(float(xy[i, 0]), 4),
              "y": round(float(xy[i, 1]), 4), "color": (color or {}).get(g, [128, 128, 128])}
             for i, g in enumerate(names)]
    return {"nodes": nodes, "links": list(links.values())}
