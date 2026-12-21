"""Envía las elecciones semanales y los ratings a diego-os (registro personal que corre en otra máquina).

diego-os no puede leer ~/.sonda: el Mac le empuja un JSON por SSH y allí `diego-os music receive` lo valida.
Sólo sale lo que se muestra: nada de notas, dossiers, historial de escucha ni secretos. Sin destino configurado
no se envía nada, y un fallo nunca rompe el comando que lo disparó.
"""
from __future__ import annotations

import json
import subprocess
from datetime import UTC, datetime

from .config import secret
from .db import connect

SCHEMA = "sonda-export/1"
REMOTE = "/home/diego/proyectos/diego-os/.venv/bin/diego-os music receive"
ARTISTS_PER_GENRE = 30


def build() -> dict:
    weeks = []
    with connect() as conn:
        for row in conn.execute("SELECT * FROM weekly ORDER BY week_start").fetchall():
            try:
                metrics = json.loads(row["reason"] or "{}")
            except ValueError:
                metrics = {}
            artists = [a["artist"] for a in conn.execute(
                "SELECT artist FROM genre_artists WHERE genre=? ORDER BY rank LIMIT ?",
                (row["genre"], ARTISTS_PER_GENRE))]
            weeks.append({
                "week_start": row["week_start"], "genre": row["genre"], "status": row["status"],
                "choice": metrics.get("eleccion"), "rarity": metrics.get("rareza"),
                "prediction": metrics.get("prediccion"), "uncertainty": metrics.get("incertidumbre"),
                "spotify_url": row["spotify_url"], "ytmusic_url": row["ytmusic_url"], "artists": artists,
            })
        ratings = [dict(r) for r in conn.execute(
            "SELECT genre, rating, source, created_at FROM ratings ORDER BY created_at")]
    return {"schema": SCHEMA, "generated_at": datetime.now(UTC).isoformat(), "weeks": weeks, "ratings": ratings}


def target() -> str | None:
    return secret("diego_os_ssh")


def push() -> str:
    """Devuelve la respuesta del receptor. Lanza RuntimeError si no llegó."""
    host = target()
    if not host:
        raise RuntimeError("Sin destino. Corre: sonda auth diego-os --host usuario@maquina")
    if host.startswith("-"):
        raise RuntimeError("Destino inválido")  # ssh lo leería como una opción
    try:
        r = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host, REMOTE],
            input=json.dumps(build(), ensure_ascii=False), capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired as e:
        raise RuntimeError("ssh tardó demasiado") from e
    if r.returncode != 0:
        lines = (r.stderr or "").strip().splitlines()
        raise RuntimeError(lines[-1] if lines else f"ssh salió con {r.returncode}")
    return r.stdout.strip()


def push_quietly() -> None:
    """Para después de run-week, rate y survey. Avisa por stderr (stdout puede ser JSON para la app)."""
    import sys

    if not target():
        return
    try:
        push()
    except Exception as e:
        print(f"aviso: no se pudo enviar a diego-os: {e}", file=sys.stderr)
