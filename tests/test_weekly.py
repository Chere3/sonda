from datetime import date

from sonda.weekly import week_start


def test_la_semana_empieza_en_viernes():
    assert week_start(date(2026, 9, 11)) == "2026-09-11"  # viernes
    assert week_start(date(2026, 9, 12)) == "2026-09-11"  # sábado, misma semana
    assert week_start(date(2026, 9, 7)) == "2026-09-04"   # lunes, semana del viernes anterior
    assert week_start(date(2026, 9, 10)) == "2026-09-04"  # jueves, aún la semana anterior
