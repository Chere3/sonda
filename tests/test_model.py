"""Regresión bayesiana lineal y selección."""
import numpy as np

from sonda.model import fit, top_dimensions


def test_posterior_vacio_es_el_prior():
    post = fit(np.zeros((0, 5)), np.zeros(0), alpha=2.0)
    assert np.allclose(post.mean, 0)
    assert np.allclose(post.cov, np.eye(5) / 2.0)
    assert post.n_obs == 0


def test_aprende_una_direccion():
    """Con datos que solo varían en la primera dimensión, el peso debe concentrarse ahí."""
    rng = np.random.default_rng(0)
    X = rng.normal(size=(200, 4))
    y = 0.8 * X[:, 0]
    post = fit(X, y, alpha=1.0, beta=10.0)
    assert post.mean[0] > 0.5
    assert np.abs(post.mean[1:]).max() < 0.2


def test_la_incertidumbre_baja_con_datos():
    rng = np.random.default_rng(1)
    X = rng.normal(size=(400, 6))
    y = X @ np.array([1.0, -0.5, 0, 0, 0, 0])
    pocos = fit(X[:5], y[:5])
    muchos = fit(X, y)
    x = X[:20]
    assert muchos.predict(x)[1].mean() < pocos.predict(x)[1].mean()


def test_prior_calibrado_a_la_escala_de_los_ratings():
    """Con alpha = d, la varianza predictiva a priori queda en torno a 1, que es el rango
    de los ratings. Con alpha=1 el modelo creía a priori en ratings de ±8."""
    d = 70
    post = fit(np.zeros((0, d)), np.zeros(0))
    x = np.ones((1, d)) / np.sqrt(d)
    _, sd = post.predict(x)
    assert 0.5 < sd[0] < 2.0


def test_los_pesos_son_interpretables():
    rng = np.random.default_rng(2)
    X = rng.normal(size=(150, 3))
    y = 2.0 * X[:, 2]
    post = fit(X, y, beta=10.0)
    assert top_dimensions(post, ["a", "b", "c"], 1)[0][0] == "c"
