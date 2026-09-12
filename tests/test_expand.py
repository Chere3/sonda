"""Fusión de recomendadores de artistas."""
from sonda.expand import fuse


def test_fuse_premia_el_consenso():
    """Un artista que aparece en tres listas gana a uno que va primero en una sola."""
    assert fuse([["x", "y", "z"], ["y", "w"], ["q", "y"]])[0] == "y"


def test_fuse_unifica_nombres_por_normalizacion():
    assert fuse([["Cradle Of Filth"], ["cradle of filth"]]) == ["Cradle Of Filth"]


def test_fuse_conserva_el_orden_dentro_de_una_lista():
    assert fuse([["a", "b", "c"]]) == ["a", "b", "c"]
