"""Normalización de nombres de artista entre fuentes."""
from sonda.profile import norm


def test_normaliza_acentos_y_puntuacion():
    assert norm("Café Tacvba") == norm("cafe tacvba") == "cafetacvba"
    assert norm("Tyler, The Creator") == "tylerthecreator"


def test_conserva_alfabetos_no_latinos():
    """Regresión: filtrar a [a-z0-9] colapsaba estos nombres a la cadena vacía y hacía
    que todos coincidieran entre sí, produciendo un perfil que afirmaba que el usuario
    escuchaba hokkien pop, lezginka y tatar pop."""
    assert norm("龍安麗") != ""
    assert norm("Юлия Руцкая") != ""
    assert norm("龍安麗") != norm("Юлия Руцкая")


def test_nombres_distintos_no_colisionan():
    nombres = ["Dissection", "Windir", "Rotting Christ", "鸾音社", "Чэчкэ"]
    assert len({norm(n) for n in nombres}) == len(nombres)
