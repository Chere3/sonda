import sys
import types

import pytest

from sonda.sources import ytmusic


def _navegadores(monkeypatch, tmp_path, **por_navegador):
    """Stub de rookiepy: cada navegador devuelve su lista de cookies o lanza la excepción."""
    def lector(v):
        def leer(domains):
            if isinstance(v, Exception):
                raise v
            return v
        return leer

    stub = types.SimpleNamespace(chromium_based=lambda db, domains: [])
    for name in ytmusic.BROWSERS:
        setattr(stub, name, lector(por_navegador.get(name, [])))
    monkeypatch.setitem(sys.modules, "rookiepy", stub)
    monkeypatch.setattr(ytmusic, "DIA_PROFILES", tmp_path / "no-existe")


def test_toma_el_primer_navegador_con_sesion_valida(monkeypatch, tmp_path):
    sesion = [{"name": "SID", "value": "a"}, {"name": "__Secure-3PAPISID", "value": "b/c"}]
    _navegadores(monkeypatch, tmp_path, chrome=RuntimeError("sin llavero"),
                 brave=[{"name": "YSC", "value": "x"}], arc=sesion)
    guardado = []
    monkeypatch.setattr(ytmusic, "setup_browser", guardado.append)
    monkeypatch.setattr(ytmusic, "account_name", lambda: "Cheree")

    assert ytmusic.refresh_from_browser(log=lambda *_: None) == "Cheree"
    assert guardado == ["SID=a; __Secure-3PAPISID=b/c"]


def test_falla_si_ningun_navegador_tiene_sesion(monkeypatch, tmp_path):
    _navegadores(monkeypatch, tmp_path, chrome=[{"name": "YSC", "value": "x"}])
    monkeypatch.setattr(ytmusic, "setup_browser", lambda raw: pytest.fail("no debía guardar"))
    with pytest.raises(ytmusic.YTMusicError):
        ytmusic.refresh_from_browser(log=lambda *_: None)
