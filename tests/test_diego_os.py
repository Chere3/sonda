"""Exportación a diego-os: sólo campos públicos, y un fallo de envío nunca rompe nada."""
import json
import subprocess

import pytest

from sonda import db, diego_os


@pytest.fixture
def base(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "sonda.db")
    monkeypatch.setattr(db, "ensure_dirs", lambda: None)
    db.init()
    with db.connect() as conn:
        conn.execute("INSERT INTO genres (name, slug, x, y, r, g, b, font_size) VALUES ('mallsoft','m',0,0,0,0,0,1)")
        conn.execute("INSERT INTO genre_artists VALUES ('mallsoft','B',NULL,2), ('mallsoft','A',NULL,1)")
        conn.execute("INSERT INTO weekly VALUES ('2026-09-11','mallsoft',?,'/dossier.md','s','y','delivered','x')",
                     (json.dumps({"eleccion": "modelo", "rareza": 0.9}),))
        conn.execute("INSERT INTO ratings VALUES ('mallsoft', 0.6, 'manual', 'nota privada', '2026-09-12T00:00:00+00:00')")


def test_la_exportacion_no_lleva_notas_ni_dossiers(base):
    doc = diego_os.build()
    assert doc["weeks"][0]["artists"] == ["A", "B"] and doc["weeks"][0]["rarity"] == 0.9
    blob = json.dumps(doc)
    assert "nota privada" not in blob and "dossier" not in blob


def test_sin_destino_no_se_envia(base, monkeypatch):
    monkeypatch.setattr(diego_os, "target", lambda: None)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("no debía llamar a ssh"))
    diego_os.push_quietly()


def test_un_fallo_de_ssh_avisa_y_no_lanza(base, monkeypatch, capsys):
    monkeypatch.setattr(diego_os, "target", lambda: "yo@casa")
    monkeypatch.setattr(subprocess, "run",
                        lambda *a, **k: subprocess.CompletedProcess(a, 255, "", "Permission denied"))
    diego_os.push_quietly()
    out = capsys.readouterr()
    assert out.out == "" and "Permission denied" in out.err


def test_un_destino_que_parece_opcion_se_rechaza(base, monkeypatch):
    monkeypatch.setattr(diego_os, "target", lambda: "-oProxyCommand=x")
    with pytest.raises(RuntimeError):
        diego_os.push()
