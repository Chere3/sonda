"""Espacio vectorial de generos.

Cada genero se representa con:
  - 5 dims geometricas del mapa de Every Noise (x, y, r, g, b), que son la proyeccion
    original de Spotify sobre timbre / energia / organicidad;
  - 1 dim de rareza, derivada del tamano de fuente (proxy de popularidad);
  - k dims colaborativas: SVD truncada sobre la matriz genero x artista ponderada por
    TF-IDF. Dos generos quedan cerca si comparten publico, que es exactamente la senal
    que usaba el motor de recomendacion de Spotify antes de cerrarlo.
"""
from __future__ import annotations

import math
import pickle
from dataclasses import dataclass

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.linalg import svds

from .config import HOME
from .db import connect

EMBED_PATH = HOME / "genre_space.pkl"
N_LATENT = 64


@dataclass
class GenreSpace:
    names: list[str]
    matrix: np.ndarray          # (n_generos, n_dims) ya estandarizada
    rarity: np.ndarray          # (n_generos,) 0 = mainstream, 1 = rarisimo
    dim_labels: list[str]
    index: dict[str, int]

    def vec(self, genre: str) -> np.ndarray:
        return self.matrix[self.index[genre]]

    def __len__(self) -> int:
        return len(self.names)


def _load_rows():
    with connect() as conn:
        genres = conn.execute(
            "SELECT name, x, y, r, g, b, font_size FROM genres ORDER BY name"
        ).fetchall()
        links = conn.execute("SELECT genre, artist, rank FROM genre_artists").fetchall()
    return genres, links


def build(n_latent: int = N_LATENT) -> GenreSpace:
    genres, links = _load_rows()
    names = [g["name"] for g in genres]
    index = {n: i for i, n in enumerate(names)}

    # --- geometria del mapa ---
    geo = np.array([[g["x"], g["y"], g["r"], g["g"], g["b"]] for g in genres], dtype=float)

    # --- rareza: font-size grande = genero popular ---
    size = np.array([g["font_size"] for g in genres], dtype=float)
    rank = size.argsort().argsort() / max(len(size) - 1, 1)   # 0 = mas pequeno... 
    rarity = 1.0 - rank                                        # ...invertido: 1 = mas raro

    # --- matriz genero x artista, TF-IDF ---
    artists = sorted({link["artist"] for link in links})
    a_index = {a: i for i, a in enumerate(artists)}
    rows, cols, vals = [], [], []
    for link in links:
        gi = index.get(link["genre"])
        if gi is None:
            continue
        rows.append(gi)
        cols.append(a_index[link["artist"]])
        # un artista muy representativo del genero (rank bajo) pesa mas
        vals.append(1.0 / math.log(2.0 + link["rank"]))

    latent = np.zeros((len(names), 0))
    if vals:
        M = csr_matrix((vals, (rows, cols)), shape=(len(names), len(artists)))
        # IDF: un artista presente en muchos generos discrimina menos
        df = np.asarray((M > 0).sum(axis=0)).ravel()
        idf = np.log(len(names) / np.maximum(df, 1))
        M = M.multiply(idf)
        M = csr_matrix(M)
        # normaliza cada genero a norma 1 para que el numero de artistas no domine
        norms = np.sqrt(np.asarray(M.multiply(M).sum(axis=1)).ravel())
        norms[norms == 0] = 1.0
        M = csr_matrix(M.multiply(1.0 / norms[:, None]))

        k = min(n_latent, min(M.shape) - 1)
        u, s, _ = svds(M, k=k)
        order = np.argsort(-s)
        latent = u[:, order] * s[order]

    geo = _standardize(geo)
    latent = _standardize(latent) if latent.size else latent
    matrix = np.hstack([geo, rarity[:, None], latent])

    labels = ["map_x", "map_y", "color_r", "color_g", "color_b", "rareza"] + [
        f"latente_{i}" for i in range(latent.shape[1])
    ]
    return GenreSpace(names=names, matrix=matrix, rarity=rarity, dim_labels=labels, index=index)


def _standardize(a: np.ndarray, clip: float = 4.0) -> np.ndarray:
    """Estandariza y recorta a +-clip desviaciones.

    Sin el recorte, los generos mas atipicos (pocos artistas, rincones del mapa) salen con
    normas enormes, y la varianza predictiva del modelo -- que es cuadratica en la norma --
    se dispara justo en los candidatos raros que mas nos interesan.
    """
    mu = a.mean(axis=0)
    sd = a.std(axis=0)
    sd[sd == 0] = 1.0
    return np.clip((a - mu) / sd, -clip, clip)


def save(space: GenreSpace) -> None:
    EMBED_PATH.parent.mkdir(parents=True, exist_ok=True)
    with EMBED_PATH.open("wb") as fh:
        pickle.dump(space, fh)


def load() -> GenreSpace:
    with EMBED_PATH.open("rb") as fh:
        return pickle.load(fh)


def neighbors(space: GenreSpace, genre: str, n: int = 10) -> list[tuple[str, float]]:
    """Generos mas cercanos. Sirve para verificar que el espacio tiene sentido."""
    v = space.vec(genre)
    d = np.linalg.norm(space.matrix - v, axis=1)
    order = np.argsort(d)[1 : n + 1]
    return [(space.names[i], float(d[i])) for i in order]
