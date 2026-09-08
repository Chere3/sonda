"""Modelo de preferencia: regresion bayesiana lineal + Thompson Sampling.

Por que bayesiano y no una red neuronal: con una recomendacion por semana tendras ~50
observaciones explicitas al ano. Con esos datos una red memoriza y no generaliza. Un modelo
lineal con posterior explicito hace tres cosas que aqui importan mas que la capacidad:

  1. cuantifica su propia incertidumbre, asi que sabe cuando esta adivinando;
  2. permite Thompson Sampling, que explora exactamente donde no sabe, no al azar;
  3. es interpretable: los pesos dicen que dimensiones del sonido te gustan.

    y = w . phi(genero) + ruido,   ruido ~ N(0, 1/beta)
    prior:     w ~ N(0, 1/alpha I)
    posterior: S = (alpha I + beta Phi^T Phi)^-1 ,  m = beta S Phi^T y
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class Posterior:
    mean: np.ndarray          # (d,)
    cov: np.ndarray           # (d, d)
    alpha: float
    beta: float
    n_obs: int

    def predict(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Media y desviacion tipica predictiva para cada fila de X."""
        mu = X @ self.mean
        var = np.einsum("ij,jk,ik->i", X, self.cov, X) + 1.0 / self.beta
        return mu, np.sqrt(var)

    def sample_weights(self, rng: np.random.Generator) -> np.ndarray:
        return rng.multivariate_normal(self.mean, self.cov, method="eigh")


def fit(X: np.ndarray, y: np.ndarray, weights: np.ndarray | None = None,
        alpha: float | None = None, beta: float = 4.0) -> Posterior:
    """Ajusta el posterior. `weights` pondera cada observacion (confianza).

    Los ratings explicitos valen 1.0; la senal implicita del historial vale menos, porque
    "escucho mucho a este artista" es evidencia mas debil que "califique este genero".
    """
    d = X.shape[1]
    # alpha = d deja el prior calibrado a la escala de los ratings: con features
    # estandarizadas, E[(w.x)^2] = ||x||^2 / alpha ~ d/alpha = 1, que es justo el rango
    # de y en [-1, 1]. Con alpha=1 el modelo cree a priori en ratings de +-8 y extrapola
    # a lo loco fuera de la region donde tiene datos.
    if alpha is None:
        alpha = float(d)
    if len(y) == 0:
        return Posterior(np.zeros(d), np.eye(d) / alpha, alpha, beta, 0)

    w = np.ones(len(y)) if weights is None else np.asarray(weights, dtype=float)
    Xw = X * w[:, None]
    precision = alpha * np.eye(d) + beta * (Xw.T @ X)
    cov = np.linalg.inv(precision)
    mean = beta * cov @ (Xw.T @ y)
    return Posterior(mean, cov, alpha, beta, len(y))


def top_dimensions(post: Posterior, labels: list[str], n: int = 6) -> list[tuple[str, float, float]]:
    """Dimensiones con peso mas fuerte, con su incertidumbre. Para explicar el modelo."""
    sd = np.sqrt(np.diag(post.cov))
    order = np.argsort(-np.abs(post.mean))[:n]
    return [(labels[i], float(post.mean[i]), float(sd[i])) for i in order]
