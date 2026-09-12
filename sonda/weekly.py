"""El ciclo semanal: elegir genero, armar playlist, registrar la semana.

La playlist no es una busqueda por nombre de genero: se construye desde los artistas que
Every Noise considera mas representativos del genero (rank 1 = mas central), tomando sus
temas mas escuchados en Spotify. Asi la playlist define el genero por su centro, no por
lo que un buscador crea que significa la etiqueta. Al final se anaden artistas que no
estan en la pagina pero si en el genero segun varios recomendadores (ver expand.py).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from .db import connect


@dataclass
class Track:
    artist: str
    title: str
    uri: str
    rank: int


def week_start(d: date | None = None) -> str:
    """El viernes mas reciente (incluido hoy si es viernes).

    La semana empieza en viernes y no en lunes ISO porque el genero cambia con los
    lanzamientos ("New Music Friday"): un genero elegido a mano un lunes pertenece a la
    semana del viernes anterior y no bloquea el siguiente disparo del agente.
    """
    d = d or date.today()
    return (d - timedelta(days=(d.weekday() - 4) % 7)).isoformat()


def genre_artists(genre: str, limit: int = 30) -> list[tuple[str, str]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT artist, spotify_id FROM genre_artists WHERE genre=? AND spotify_id IS NOT NULL "
            "ORDER BY rank LIMIT ?", (genre, limit)).fetchall()
    return [(r["artist"], r["spotify_id"]) for r in rows]


def build_tracks(genre: str, n_artists: int = 20, per_artist: int = 2,
                 extra: list[tuple[str, str]] = (), market: str = "MX", progress=None) -> list[Track]:
    """`extra` son (nombre, spotify_id) fuera de la pagina; van despues de los centrales."""
    from .sources import spotify

    out: list[Track] = []
    for i, (name, sid) in enumerate(genre_artists(genre, n_artists) + list(extra), 1):
        try:
            tops = spotify.tracks_of_artist(name, sid, n=per_artist)
        except spotify.SpotifyError:
            continue
        for t in tops:
            out.append(Track(name, t["name"], t["uri"], i))
        if progress:
            progress(i, n_artists, name)
    return out


def record(genre: str, reason: str, spotify_url: str | None = None,
           ytmusic_url: str | None = None, dossier: str | None = None) -> str:
    ws = week_start()
    with connect() as conn:
        conn.execute(
            """INSERT INTO weekly (week_start, genre, reason, dossier, spotify_url, ytmusic_url,
                                   status, created_at)
               VALUES (?,?,?,?,?,?,?,?)
               ON CONFLICT(week_start) DO UPDATE SET
                 genre=excluded.genre, reason=excluded.reason, dossier=excluded.dossier,
                 spotify_url=excluded.spotify_url, ytmusic_url=excluded.ytmusic_url,
                 status=excluded.status""",
            (ws, genre, reason, dossier, spotify_url, ytmusic_url, "delivered",
             datetime.now(UTC).isoformat()))
    return ws


def notify(title: str, subtitle: str, message: str) -> None:
    """Notificacion nativa de macOS."""
    import subprocess

    def esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace('"', '\\"')

    subprocess.run(
        ["osascript", "-e",
         f'display notification "{esc(message)}" with title "{esc(title)}" '
         f'subtitle "{esc(subtitle)}" sound name "Glass"'],
        capture_output=True)


def interleave(tracks: list[Track]) -> list[Track]:
    """Una vuelta por artista antes de repetir, para que no salgan dos seguidos del mismo."""
    from collections import defaultdict

    by: dict[str, list[Track]] = defaultdict(list)
    for t in tracks:
        by[t.artist].append(t)
    order = sorted(by, key=lambda a: by[a][0].rank)
    out = []
    for i in range(max((len(v) for v in by.values()), default=0)):
        for a in order:
            if i < len(by[a]):
                out.append(by[a][i])
    return out


def run(genre: str | None = None, *, n_artists: int = 22, per_artist: int = 2, n_extra: int = 10,
        seed: int | None = None, min_rarity: float = 0.5, write_dossier: bool = True,
        log=print) -> dict:
    """El ciclo completo de la semana. Es lo que ejecuta launchd cada viernes."""
    import json

    import numpy as np

    from . import features, model, select

    ws = week_start()
    with connect() as conn:
        if conn.execute("SELECT 1 FROM weekly WHERE week_start=?", (ws,)).fetchone() and not genre:
            log(f"La semana {ws} ya tiene género. Nada que hacer.")
            return {"skipped": True, "week": ws}

    space = features.load() if features.EMBED_PATH.exists() else features.build()
    X, y, w, _stats = select.training_set(space)
    post = model.fit(X, y, w) if len(y) else model.fit(np.zeros((0, space.matrix.shape[1])), np.zeros(0))

    if genre:
        metrics = {"eleccion": "manual"}
        if genre not in space.index:
            raise ValueError(f"No existe el género '{genre}'")
        mu, sd = post.predict(space.vec(genre)[None, :])
        metrics |= {"rareza": float(space.rarity[space.index[genre]]),
                    "prediccion": float(mu[0]), "incertidumbre": float(sd[0]),
                    "novedad": 0.0, "puente": []}
    else:
        cands = select.pick(space, post, min_rarity=min_rarity, seed=seed, n_candidates=1)
        if not cands:
            raise RuntimeError("El modelo no encontró candidatos.")
        c = cands[0]
        genre = c.genre
        metrics = {"eleccion": "modelo", "rareza": c.rarity, "prediccion": c.mean,
                   "incertidumbre": c.sd, "novedad": c.novelty,
                   "puente": [g for g, _ in c.nearest_known]}
    log(f"género de la semana: {genre}")

    from .sources import ytmusic
    try:
        ytmusic.ensure_session(log)
    except Exception as e:
        log(f"YouTube Music sin sesión: {e}")

    log("armando la playlist...")
    extra = []
    if n_extra:
        from . import expand
        extra = expand.expand(genre, space, n=n_extra, log=log)
        if extra:
            log(f"fuera de la página: {', '.join(a for a, _ in extra)}")
    tracks = interleave(build_tracks(genre, n_artists=n_artists, per_artist=per_artist, extra=extra))
    if not tracks:
        raise RuntimeError(f"No se encontró ni un tema de '{genre}' en Spotify.")

    desc = (f"Género de la semana del {ws}. Rareza {metrics.get('rareza',0):.2f}. "
            f"Artistas centrales según Every Noise at Once, más afines vía Last.fm y YouTube Music.")
    name = f"sonda · {genre}"

    spotify_url = ytmusic_url = None
    try:
        from .sources import spotify
        spotify_url = spotify.create_playlist(name, desc, [t.uri for t in tracks], public=False)
        log(f"Spotify: {spotify_url}")
    except Exception as e:
        log(f"Spotify falló: {e}")

    try:
        from .sources import ytmusic
        yt = ytmusic.client()
        ids = []
        for t in tracks:
            r = yt.search(f"{t.artist} {t.title}", filter="songs", limit=1)
            if r:
                ids.append(r[0]["videoId"])
        if ids:
            ytmusic_url = ytmusic.create_playlist(name, desc, ids)
            log(f"YouTube Music: {ytmusic_url} ({len(ids)}/{len(tracks)} temas)")
    except Exception as e:
        log(f"YouTube Music falló: {e}")

    path = None
    if write_dossier:
        try:
            from . import dossier
            log("escribiendo el dossier con Claude...")
            path = dossier.generate(genre, metrics, spotify_url, ytmusic_url, week=ws)
            log(f"dossier: {path}")
        except Exception as e:
            log(f"El dossier falló: {e}")

    record(genre, json.dumps(metrics, ensure_ascii=False), spotify_url, ytmusic_url, path)
    notify("sonda · género de la semana", genre,
           f"{len(tracks)} temas listos. Rareza {metrics.get('rareza',0):.2f}.")
    return {"week": ws, "genre": genre, "tracks": len(tracks), "spotify": spotify_url,
            "ytmusic": ytmusic_url, "dossier": path, "metrics": metrics}
