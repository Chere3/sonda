"""Cliente de Spotify: OAuth de usuario, historial y creacion de playlists.

Nota sobre la API en 2026: `audio-features`, `audio-analysis`, `recommendations` y
`related-artists` estan muertos para apps nuevas desde nov-2024, y en feb-2026 Spotify
retiro mas endpoints y bajo el limite de busqueda a 10. Aqui solo se usan endpoints
verificados como vivos: /me, /me/top/*, /me/player/recently-played, /search y
POST /me/playlists (la creacion de playlists cambio de /users/{id}/playlists a /me/playlists).
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import secrets as pysecrets
import threading
import time
import urllib.parse
import webbrowser
from datetime import UTC, datetime

import httpx

from ..config import USER_AGENT, secret, set_secret
from ..db import connect

API = "https://api.spotify.com/v1"
AUTH = "https://accounts.spotify.com/authorize"
TOKEN = "https://accounts.spotify.com/api/token"
REDIRECT = "http://127.0.0.1:8888/callback"
SCOPES = (
    "user-top-read user-read-recently-played user-library-read "
    "playlist-modify-private playlist-modify-public"
)


class SpotifyError(RuntimeError):
    pass


# ---------------------------------------------------------------- OAuth

class _Handler(http.server.BaseHTTPRequestHandler):
    code: str | None = None
    error: str | None = None

    def do_GET(self):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        _Handler.code = q.get("code", [None])[0]
        _Handler.error = q.get("error", [None])[0]
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        msg = "Listo, ya puedes cerrar esta pestana." if _Handler.code else f"Error: {_Handler.error}"
        self.wfile.write(f"<html><body style='font:16px system-ui;padding:3rem'>{msg}</body></html>".encode())

    def log_message(self, *args):  # silencio
        pass


def authorize(open_browser: bool = True) -> str:
    """Flujo Authorization Code + PKCE con servidor local. Devuelve el nombre del usuario."""
    cid = secret("spotify_client_id")
    if not cid:
        raise SpotifyError("Falta spotify_client_id.")

    verifier = pysecrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()
    ).decode().rstrip("=")
    state = pysecrets.token_urlsafe(16)

    url = f"{AUTH}?" + urllib.parse.urlencode({
        "client_id": cid,
        "response_type": "code",
        "redirect_uri": REDIRECT,
        "scope": SCOPES,
        "state": state,
        "code_challenge_method": "S256",
        "code_challenge": challenge,
    })

    _Handler.code = _Handler.error = None
    server = http.server.HTTPServer(("127.0.0.1", 8888), _Handler)
    threading.Thread(target=server.handle_request, daemon=True).start()

    if open_browser:
        webbrowser.open(url)
    else:
        print(url)

    for _ in range(300):
        if _Handler.code or _Handler.error:
            break
        time.sleep(1)
    server.server_close()

    if _Handler.error:
        raise SpotifyError(f"Spotify devolvio: {_Handler.error}")
    if not _Handler.code:
        raise SpotifyError("No llego el codigo de autorizacion (timeout).")

    resp = httpx.post(TOKEN, data={
        "grant_type": "authorization_code",
        "code": _Handler.code,
        "redirect_uri": REDIRECT,
        "client_id": cid,
        "code_verifier": verifier,
    }, timeout=30)
    if resp.status_code != 200:
        raise SpotifyError(f"Intercambio de token fallo: {resp.status_code} {resp.text}")
    _store_tokens(resp.json())
    return me()["display_name"]


def _store_tokens(data: dict) -> None:
    set_secret("spotify_access_token", data["access_token"])
    if data.get("refresh_token"):
        set_secret("spotify_refresh_token", data["refresh_token"])
    set_secret("spotify_expires_at", str(int(time.time()) + int(data.get("expires_in", 3600)) - 60))


def _token() -> str:
    tok = secret("spotify_access_token")
    exp = int(secret("spotify_expires_at") or 0)
    if tok and time.time() < exp:
        return tok
    refresh = secret("spotify_refresh_token")
    if not refresh:
        raise SpotifyError("Sin sesion de Spotify. Corre: sonda auth spotify")
    resp = httpx.post(TOKEN, data={
        "grant_type": "refresh_token",
        "refresh_token": refresh,
        "client_id": secret("spotify_client_id"),
    }, timeout=30)
    if resp.status_code != 200:
        raise SpotifyError(f"No se pudo refrescar el token: {resp.text}")
    _store_tokens(resp.json())
    return secret("spotify_access_token")


def _req(method: str, path: str, **kw) -> dict:
    resp = httpx.request(
        method, f"{API}{path}",
        headers={"Authorization": f"Bearer {_token()}", "User-Agent": USER_AGENT},
        timeout=30, **kw,
    )
    if resp.status_code == 429:
        raise SpotifyError(f"Rate limit; reintenta en {resp.headers.get('Retry-After','?')}s")
    if resp.status_code >= 400:
        raise SpotifyError(f"{method} {path} -> {resp.status_code} {resp.text[:200]}")
    return resp.json() if resp.content else {}


# ---------------------------------------------------------------- datos

def me() -> dict:
    return _req("GET", "/me")


def import_profile() -> dict:
    """Top artists y tracks en los tres horizontes + escuchas recientes."""
    now = datetime.now(UTC).isoformat()
    rows: list[tuple] = []
    counts = {}

    for term in ("short_term", "medium_term", "long_term"):
        data = _req("GET", f"/me/top/artists?limit=50&time_range={term}")
        items = data.get("items", [])
        counts[f"artists_{term}"] = len(items)
        for rank, a in enumerate(items, 1):
            # el rank se invierte en playcount sintetico: #1 pesa mas
            rows.append(("spotify", a["name"], None, 51 - rank, term, now))

        data = _req("GET", f"/me/top/tracks?limit=50&time_range={term}")
        items = data.get("items", [])
        counts[f"tracks_{term}"] = len(items)
        for rank, t in enumerate(items, 1):
            for a in t["artists"]:
                rows.append(("spotify", a["name"], t["name"], 51 - rank, term, now))

    data = _req("GET", "/me/player/recently-played?limit=50")
    items = data.get("items", [])
    counts["recientes"] = len(items)
    for it in items:
        t = it["track"]
        for a in t["artists"]:
            rows.append(("spotify", a["name"], t["name"], 1, it["played_at"], now))

    with connect() as conn:
        conn.execute("DELETE FROM listens WHERE source='spotify'")
        conn.executemany(
            "INSERT INTO listens (source, artist, track, playcount, played_at, imported_at) "
            "VALUES (?,?,?,?,?,?)", rows)
    counts["filas"] = len(rows)
    return counts


def search_track(query: str) -> dict | None:
    """Busca una cancion. Ojo: desde feb-2026 el limite maximo es 10."""
    data = _req("GET", "/search?" + urllib.parse.urlencode(
        {"q": query, "type": "track", "limit": 10}))
    items = data.get("tracks", {}).get("items", [])
    return items[0] if items else None


def search_artist(name: str) -> str | None:
    """Id del artista cuyo nombre coincide exactamente (sin distinguir mayusculas).

    Buscar por nombre trae homonimos ('Dissection' y 'Dissection (Lithuania)'), de ahi
    la comparacion estricta en vez de quedarse con el primer resultado.
    """
    q = urllib.parse.quote(name)
    data = _req("GET", f"/search?q={q}&type=artist&limit=10")
    for a in data.get("artists", {}).get("items", []):
        if a["name"].casefold() == name.casefold():
            return a["id"]
    return None


def tracks_of_artist(name: str, artist_id: str, n: int = 3) -> list[dict]:
    """Temas de un artista, por relevancia.

    /artists/{id}/top-tracks devuelve 403 para apps nuevas, asi que se usa /search con el
    filtro artist: y se descartan los resultados cuyo id de artista no coincide -- buscar
    por nombre trae homonimos y colaboraciones que no son del artista que pedimos.
    """
    q = urllib.parse.quote(f'artist:"{name}"')
    data = _req("GET", f"/search?q={q}&type=track&limit=10")
    out = []
    for t in data.get("tracks", {}).get("items", []):
        if any(a["id"] == artist_id for a in t["artists"]):
            out.append(t)
        if len(out) >= n:
            break
    return out


def add_items(playlist_id: str, uris: list[str]) -> None:
    """Anade temas en tandas de 100.

    El endpoint es /items: /playlists/{id}/tracks quedo deprecado en el rediseno de
    febrero de 2026 (el mismo que renombro tracks -> items en las respuestas) y responde 403.
    """
    for i in range(0, len(uris), 100):
        _req("POST", f"/playlists/{playlist_id}/items", json={"uris": uris[i:i + 100]})


def create_playlist(name: str, description: str, uris: list[str], public: bool = False) -> str:
    """Crea la playlist y devuelve su URL. Endpoint verificado: POST /me/playlists."""
    pl = _req("POST", "/me/playlists", json={
        "name": name, "description": description[:300], "public": public})
    add_items(pl["id"], uris)
    return pl["external_urls"]["spotify"]
