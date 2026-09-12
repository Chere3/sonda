"""Cliente de YouTube Music via ytmusicapi (no oficial, pero es lo unico que hay:
YouTube Music no expone API publica para playlists personales).

Autenticacion OAuth: requiere credenciales de Google Cloud del tipo
"TVs and Limited Input devices" con la YouTube Data API v3 habilitada.
El token se guarda en ~/.sonda/ytmusic_oauth.json y se refresca solo.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from ..config import HOME, ensure_dirs, secret, set_secret
from ..db import connect

OAUTH_PATH = HOME / "ytmusic_oauth.json"
BROWSER_PATH = HOME / "ytmusic_browser.json"
DIA_PROFILES = Path("~/Library/Application Support/Dia/User Data").expanduser()
BROWSERS = ("chrome", "brave", "arc", "edge", "vivaldi", "firefox")


class YTMusicError(RuntimeError):
    pass


def request_device_code(client_id: str) -> dict:
    """Paso 1 del device flow: pide el codigo que el usuario teclea en google.com/device.

    Implementado a mano en vez de usar ytmusicapi.setup_oauth porque aquel llama a input()
    y revienta con EOFError cuando no hay terminal interactiva.
    """
    import httpx
    from ytmusicapi.constants import OAUTH_CODE_URL, OAUTH_SCOPE, OAUTH_USER_AGENT

    resp = httpx.post(OAUTH_CODE_URL, json={"client_id": client_id, "scope": OAUTH_SCOPE},
                      headers={"User-Agent": OAUTH_USER_AGENT}, timeout=30)
    resp.raise_for_status()
    return resp.json()


def poll_for_token(client_id: str, client_secret: str, device_code: str,
                   interval: int = 5, timeout: int = 900) -> None:
    """Paso 2: espera a que autorices en el navegador y guarda el token."""
    import time

    import httpx
    from ytmusicapi.constants import OAUTH_TOKEN_URL, OAUTH_USER_AGENT

    ensure_dirs()
    deadline = time.time() + timeout
    while time.time() < deadline:
        resp = httpx.post(OAUTH_TOKEN_URL, json={
            "client_id": client_id,
            "client_secret": client_secret,
            "device_code": device_code,
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
        }, headers={"User-Agent": OAUTH_USER_AGENT}, timeout=30)
        data = resp.json()
        if "access_token" in data:
            data["expires_at"] = int(time.time()) + int(data.get("expires_in", 3600))
            OAUTH_PATH.write_text(json.dumps(data, indent=1))
            OAUTH_PATH.chmod(0o600)
            set_secret("ytmusic_client_id", client_id)
            set_secret("ytmusic_client_secret", client_secret)
            return
        if data.get("error") not in ("authorization_pending", "slow_down"):
            raise YTMusicError(f"Google devolvio: {data.get('error')} {data.get('error_description','')}")
        time.sleep(interval + (5 if data.get("error") == "slow_down" else 0))
    raise YTMusicError("Se agoto el tiempo esperando la autorizacion.")


def setup_browser(headers_raw: str) -> None:
    """Autenticacion por cabeceras del navegador.

    Es la via que funciona: el OAuth de dispositivo obtiene un token valido para la
    YouTube Data API, pero el endpoint interno de YouTube Music lo rechaza con un 400
    (bug conocido de ytmusicapi, issues #676/#677). Las cabeceras hay que copiarlas a
    mano porque las cookies que hacen falta son HttpOnly y ninguna pagina puede leerlas.

    Hay que copiarlas desde una ventana de incognito: YouTube rota las cookies de las
    pestanas abiertas y con ello invalida la copia; la sesion de incognito, cerrada sin
    hacer logout, no se rota y dura meses. Copiadas del navegador normal duraron un dia.
    """
    from ytmusicapi import setup as yt_setup

    ensure_dirs()
    headers_raw = headers_raw.strip()
    # Basta con pegar el valor de la cookie: ytmusicapi solo mira `authorization` para
    # decidir que es una sesion de navegador y recalcula el SAPISIDHASH en cada peticion.
    if not headers_raw.lower().startswith("cookie:") and "\ncookie:" not in headers_raw.lower():
        headers_raw = f"cookie: {headers_raw}"
    if "authorization:" not in headers_raw.lower():
        headers_raw += "\nauthorization: SAPISIDHASH marcador"
    if "x-goog-authuser:" not in headers_raw.lower():
        headers_raw += "\nx-goog-authuser: 0"
    if "__Secure-3PAPISID" not in headers_raw:
        raise YTMusicError(
            "Esas cabeceras no sirven: falta la cookie __Secure-3PAPISID. "
            "Copia las de una peticion POST a /youtubei/v1/browse estando dentro de tu cuenta.")
    yt_setup(filepath=str(BROWSER_PATH), headers_raw=headers_raw)
    BROWSER_PATH.chmod(0o600)


def account_name() -> str:
    """Nombre de la cuenta; falla si YouTube trata la sesion como deslogueada.

    `search` responde igual sin sesion, asi que no sirve para validar las cabeceras:
    con ella una copia invalida pasaba la comprobacion y fallaba dias despues en launchd.
    """
    try:
        return client().get_account_info()["accountName"]
    except Exception as e:
        raise YTMusicError(
            "YouTube Music trata esa sesión como deslogueada. Copia las cabeceras desde "
            "una ventana de incógnito (ver `sonda auth ytmusic-browser --help`).") from e


def _browser_cookies():
    """(nombre, funcion que devuelve las cookies de youtube.com) por navegador, Dia primero."""
    import rookiepy

    for db in sorted(DIA_PROFILES.glob("*/Cookies")):
        yield f"Dia/{db.parent.name}", lambda db=db: rookiepy.chromium_based(str(db), ["youtube.com"])
    for name in BROWSERS:
        yield name, lambda name=name: getattr(rookiepy, name)(["youtube.com"])


def refresh_from_browser(log=print) -> str:
    """Lee las cookies de youtube.com del navegador y las guarda como sesion. Devuelve la cuenta.

    Las cabeceras pegadas a mano desde el navegador normal caducan en un dia porque YouTube
    las rota en las pestanas abiertas; el almacen del navegador siempre tiene la copia
    vigente. rookiepy descifra el almacen (la clave vive en el Llavero: la primera vez macOS
    pide permiso). Dia no esta en la lista de rookiepy, por eso se lee por ruta. Se prueba
    cada navegador hasta que YouTube acepte la sesion.
    """
    for name, read in _browser_cookies():
        try:
            cookies = read()
        except Exception:
            continue
        if not {"__Secure-3PAPISID", "SID"} <= {c["name"] for c in cookies}:
            continue
        setup_browser("; ".join(f"{c['name']}={c['value']}" for c in cookies))
        try:
            who = account_name()
        except YTMusicError:
            continue
        log(f"sesión de YouTube Music leída de {name}: {who}")
        return who
    raise YTMusicError("Ningún navegador instalado tiene sesión de YouTube Music.")


def ensure_session(log=print) -> None:
    """Si YouTube rechaza la sesion guardada (o no la hay), la relee del navegador."""
    try:
        account_name()
    except YTMusicError:
        log("la sesión de YouTube Music no vale; la releo del navegador...")
        refresh_from_browser(log)


def client():
    """Prefiere la sesion de navegador; cae a OAuth si es lo unico que hay."""
    from ytmusicapi import OAuthCredentials, YTMusic

    if BROWSER_PATH.exists():
        return YTMusic(str(BROWSER_PATH))
    if not OAUTH_PATH.exists():
        raise YTMusicError("Sin sesion de YouTube Music. Corre: sonda auth ytmusic-browser")
    cid, cs = secret("ytmusic_client_id"), secret("ytmusic_client_secret")
    if not cid or not cs:
        raise YTMusicError("Faltan las credenciales de Google Cloud para YouTube Music.")
    return YTMusic(str(OAUTH_PATH), oauth_credentials=OAuthCredentials(client_id=cid, client_secret=cs))


def import_history() -> int:
    """Historial reciente de reproduccion como senal implicita."""
    yt = client()
    now = datetime.now(UTC).isoformat()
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
