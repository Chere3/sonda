"""Cliente de YouTube Music via ytmusicapi (no oficial, pero es lo unico que hay:
YouTube Music no expone API publica para playlists personales).

Autenticacion OAuth: requiere credenciales de Google Cloud del tipo
"TVs and Limited Input devices" con la YouTube Data API v3 habilitada.
El token se guarda en ~/.sonda/ytmusic_oauth.json y se refresca solo.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from ..config import HOME, ensure_dirs, secret, set_secret
from ..db import connect

OAUTH_PATH = HOME / "ytmusic_oauth.json"


class YTMusicError(RuntimeError):
    pass


def setup(client_id: str, client_secret: str, open_browser: bool = True) -> None:
    """Flujo de dispositivo: imprime un codigo que pegas en google.com/device."""
    from ytmusicapi.setup import setup_oauth

    ensure_dirs()
    setup_oauth(client_id=client_id, client_secret=client_secret,
                filepath=str(OAUTH_PATH), open_browser=open_browser)
    set_secret("ytmusic_client_id", client_id)
    set_secret("ytmusic_client_secret", client_secret)
    OAUTH_PATH.chmod(0o600)


def client():
    from ytmusicapi import OAuthCredentials, YTMusic

    if not OAUTH_PATH.exists():
        raise YTMusicError("Sin sesion de YouTube Music. Corre: sonda auth ytmusic")
    cid, cs = secret("ytmusic_client_id"), secret("ytmusic_client_secret")
    if not cid or not cs:
        raise YTMusicError("Faltan las credenciales de Google Cloud para YouTube Music.")
    return YTMusic(str(OAUTH_PATH), oauth_credentials=OAuthCredentials(client_id=cid, client_secret=cs))


def import_history() -> int:
    """Historial reciente de reproduccion como senal implicita."""
    yt = client()
    now = datetime.now(timezone.utc).isoformat()
    rows = []
    for item in yt.get_history():
        for a in item.get("artists") or []:
            if a.get("name"):
                rows.append(("ytmusic", a["name"], item.get("title"), 1, None, now))
    with connect() as conn:
        conn.execute("DELETE FROM listens WHERE source='ytmusic'")
        conn.executemany(
            "INSERT INTO listens (source, artist, track, playcount, played_at, imported_at) "
            "VALUES (?,?,?,?,?,?)", rows)
    return len(rows)


def search_song(query: str) -> str | None:
    """videoId de la mejor coincidencia."""
    res = client().search(query, filter="songs", limit=1)
    return res[0]["videoId"] if res else None


def create_playlist(title: str, description: str, video_ids: list[str]) -> str:
    """Crea la playlist privada y devuelve su URL."""
    pid = client().create_playlist(title=title, description=description[:300],
                                   privacy_status="PRIVATE", video_ids=video_ids or None)
    if isinstance(pid, dict):
        raise YTMusicError(f"YouTube Music rechazo la playlist: {pid}")
    return f"https://music.youtube.com/playlist?list={pid}"
