"""Rutas y credenciales. Los secretos viven en ~/.sonda/secrets.json, nunca en el repo."""
from __future__ import annotations

import json
import os
from pathlib import Path

HOME = Path(os.environ.get("SONDA_HOME", Path.home() / ".sonda"))
DB_PATH = HOME / "sonda.db"
CACHE = HOME / "cache"
DOSSIERS = HOME / "dossiers"
SECRETS = HOME / "secrets.json"

USER_AGENT = "sonda/0.1 (descubrimiento personal de generos; contacto: local)"


def ensure_dirs() -> None:
    for d in (HOME, CACHE, CACHE / "everynoise", DOSSIERS):
        d.mkdir(parents=True, exist_ok=True)


def secrets() -> dict[str, str]:
    if not SECRETS.exists():
        return {}
    return json.loads(SECRETS.read_text())


def secret(key: str) -> str | None:
    return os.environ.get(f"SONDA_{key.upper()}") or secrets().get(key)


def set_secret(key: str, value: str) -> None:
    ensure_dirs()
    data = secrets()
    data[key] = value
    SECRETS.write_text(json.dumps(data, indent=2))
    SECRETS.chmod(0o600)
