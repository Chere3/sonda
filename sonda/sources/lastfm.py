"""Import desde Last.fm. Solo necesita una api_key (gratis, sin revision, sin OAuth
para datos publicos): https://www.last.fm/api/account/create
"""
from __future__ import annotations

from datetime import datetime, timezone

import httpx

from ..config import USER_AGENT, secret
from ..db import connect

API = "https://ws.audioscrobbler.com/2.0/"
PERIODS = ("overall", "12month", "3month")


class LastfmError(RuntimeError):
    pass


def _call(method: str, **params) -> dict:
    key = secret("lastfm_api_key")
    if not key:
        raise LastfmError("Falta lastfm_api_key. Corre: sonda auth lastfm")
    resp = httpx.get(
        API,
        params={"method": method, "api_key": key, "format": "json", **params},
        headers={"User-Agent": USER_AGENT},
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    if "error" in data:
        raise LastfmError(f"Last.fm {data['error']}: {data.get('message')}")
    return data


def import_top_artists(user: str, limit: int = 1000) -> int:
    """Top artists de varios periodos. `overall` da el gusto de fondo; `3month` el actual."""
    now = datetime.now(timezone.utc).isoformat()
    rows = []
    for period in PERIODS:
        data = _call("user.getTopArtists", user=user, period=period, limit=limit)
        for a in data.get("topartists", {}).get("artist", []):
            rows.append(("lastfm", a["name"], None, int(a.get("playcount", 0)), period, now))

    with connect() as conn:
        conn.execute("DELETE FROM listens WHERE source='lastfm'")
        conn.executemany(
            "INSERT INTO listens (source, artist, track, playcount, played_at, imported_at) "
            "VALUES (?,?,?,?,?,?)",
            rows,
        )
    return len(rows)


def check(user: str) -> dict:
    """Comprueba que el usuario existe y devuelve su total de scrobbles."""
    data = _call("user.getInfo", user=user)
    u = data["user"]
    return {"name": u["name"], "playcount": int(u["playcount"]), "registered": u["registered"]["unixtime"]}
