import numpy as np

from sonda import graph
from sonda.features import GenreSpace


def _space():
    names = ["a1", "a2", "a3", "b1", "b2", "b3"]
    rng = np.random.default_rng(0)
    base = {"a": np.array([1.0, 0, 0, 0]), "b": np.array([0, 0, 1.0, 0])}
    m = np.array([base[n[0]] + 0.05 * rng.standard_normal(4) for n in names])
    return GenreSpace(names, m, np.zeros(6), ["d"] * 4, {n: i for i, n in enumerate(names)})


def test_agrupa_los_parecidos_y_la_fuerza_sigue_al_feedback():
    fb = {"a1": (1.0, True), "a2": (0.9, True), "a3": (0.1, False),
          "b1": (-0.9, True), "b2": (-0.8, True), "b3": (0.0, True), "fantasma": (1.0, True)}
    g = graph.build(_space(), fb)
    nodes = {n["name"]: n for n in g["nodes"]}
    assert "fantasma" not in nodes
    assert nodes["a1"]["cluster"] == nodes["a2"]["cluster"] != nodes["b1"]["cluster"]
    assert all(0 <= n["x"] <= 1 and 0 <= n["y"] <= 1 for n in g["nodes"])
    names = [n["name"] for n in g["nodes"]]
    by = {frozenset((names[link["source"]], names[link["target"]])): link for link in g["links"]}
    fuerte, debil = by[frozenset(("a1", "a2"))], by.get(frozenset(("b3", "a3")))
    assert fuerte["feedback"] > 0 and by[frozenset(("b1", "b2"))]["feedback"] < 0
    assert debil is None or debil["strength"] < fuerte["strength"]


def test_vacio():
    assert graph.build(_space(), {}) == {"nodes": [], "links": []}
