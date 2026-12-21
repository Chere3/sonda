"""CLI de sonda."""
from __future__ import annotations

import asyncio
from datetime import UTC

import typer
from rich.console import Console
from rich.progress import BarColumn, Progress, TextColumn, TimeRemainingColumn
from rich.table import Table

from . import db
from .config import DB_PATH, ensure_dirs

app = typer.Typer(no_args_is_help=True, add_completion=False, help="Descubrimiento semanal de generos musicales.")
sync_app = typer.Typer(no_args_is_help=True, help="Ingest de fuentes de datos.")
app.add_typer(sync_app, name="sync")
console = Console()


@app.command()
def init() -> None:
    """Crea ~/.sonda y la base de datos."""
    ensure_dirs()
    db.init()
    console.print(f"[green]Listo[/green] · base en {DB_PATH}")


@sync_app.command("map")
def sync_map(refresh: bool = typer.Option(False, help="Ignora la cache y vuelve a descargar")) -> None:
    """Descarga el mapa de generos de Every Noise at Once."""
    from .sources import everynoise

    db.init()
    with console.status("Descargando el mapa de generos..."):
        n = asyncio.run(everynoise.sync_map(refresh=refresh))
    console.print(f"[green]{n}[/green] generos en la base.")


@sync_app.command("artists")
def sync_artists(
    limit: int = typer.Option(0, help="Solo los N generos mas populares que falten (0 = todos)"),
    concurrency: int = typer.Option(4, help="Descargas en paralelo"),
    delay: float = typer.Option(0.25, help="Pausa entre peticiones, en segundos"),
) -> None:
    """Descarga los artistas representativos de cada genero. Reanudable."""
    from .sources import everynoise

    db.init()
    total = limit or _pending()
    if not total:
        console.print("Nada pendiente. Todos los generos ya tienen artistas.")
        return

    with Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("{task.completed}/{task.total}"),
        TimeRemainingColumn(),
        console=console,
    ) as prog:
        task = prog.add_task("generos", total=total)

        def on_done(done: int, of: int, name: str, n_artists: int) -> None:
            prog.update(task, completed=done, description=f"{name[:28]:<28}")

        n = asyncio.run(
            everynoise.sync_artists(limit=limit or None, concurrency=concurrency, delay=delay, progress=on_done)
        )
    console.print(f"[green]{n}[/green] generos con artistas.")


@app.command()
def status() -> None:
    """Estado de la base de datos."""
    db.init()
    with db.connect() as conn:
        genres = conn.execute("SELECT COUNT(*) c FROM genres").fetchone()["c"]
        scraped = conn.execute("SELECT COUNT(*) c FROM genres WHERE artists_scraped=1").fetchone()["c"]
        links = conn.execute("SELECT COUNT(*) c FROM genre_artists").fetchone()["c"]
        artists = conn.execute("SELECT COUNT(DISTINCT artist) c FROM genre_artists").fetchone()["c"]
        listens = conn.execute("SELECT COUNT(*) c FROM listens").fetchone()["c"]
        ratings = conn.execute("SELECT COUNT(*) c FROM ratings").fetchone()["c"]

    t = Table(show_header=False, box=None)
    t.add_row("generos", f"{genres:,}")
    t.add_row("  con artistas", f"{scraped:,}")
    t.add_row("vinculos genero-artista", f"{links:,}")
    t.add_row("artistas unicos", f"{artists:,}")
    t.add_row("escuchas importadas", f"{listens:,}")
    t.add_row("ratings", f"{ratings:,}")
    console.print(t)


def _pending() -> int:
    with db.connect() as conn:
        return conn.execute("SELECT COUNT(*) c FROM genres WHERE artists_scraped=0").fetchone()["c"]


if __name__ == "__main__":
    app()


auth_app = typer.Typer(no_args_is_help=True, help="Credenciales (se guardan en ~/.sonda/secrets.json, chmod 600).")
app.add_typer(auth_app, name="auth")


@auth_app.command("lastfm")
def auth_lastfm(user: str = typer.Option(..., help="Tu usuario de Last.fm"),
                key: str = typer.Option(..., help="API key de last.fm/api/account/create")) -> None:
    """Guarda y verifica credenciales de Last.fm."""
    from .config import set_secret
    from .sources import lastfm

    set_secret("lastfm_api_key", key)
    set_secret("lastfm_user", user)
    info = lastfm.check(user)
    console.print(f"[green]OK[/green] · {info['name']} · {info['playcount']:,} scrobbles")


@auth_app.command("diego-os")
def auth_diego_os(host: str = typer.Option(..., help="usuario@maquina donde corre diego-os")) -> None:
    """Guarda el destino SSH y hace un primer envio."""
    from .config import set_secret

    set_secret("diego_os_ssh", host)
    push_cmd()


@app.command("export")
def export_cmd() -> None:
    """El JSON que se envia a diego-os."""
    import json as _json

    from . import diego_os

    db.init()
    print(_json.dumps(diego_os.build(), ensure_ascii=False))


@app.command("push")
def push_cmd() -> None:
    """Envia elecciones y ratings a diego-os."""
    from . import diego_os

    db.init()
    try:
        console.print(f"[green]Enviado[/green] · {diego_os.push()}")
    except RuntimeError as e:
        console.print(f"[red]Falló:[/red] {e}")
        raise typer.Exit(1) from e


@auth_app.command("show")
def auth_show() -> None:
    """Que credenciales hay configuradas (sin mostrar los valores)."""
    from .config import secrets

    data = secrets()
    if not data:
        console.print("Sin credenciales. Empieza por: [bold]sonda auth lastfm[/bold]")
        return
    for k, v in sorted(data.items()):
        shown = v if k.endswith("user") else f"{v[:4]}...{v[-2:]}"
        console.print(f"  {k:<22} {shown}")


@app.command("import")
def import_cmd(source: str = typer.Argument("lastfm", help="lastfm | spotify")) -> None:
    """Importa tu historial de escucha."""
    from .config import secret
    from .sources import lastfm

    db.init()
    if source == "spotify":
        from .sources import spotify

        with console.status("Importando tu historial de Spotify..."):
            counts = spotify.import_profile()
        console.print(f"[green]{counts.pop('filas')}[/green] filas importadas · "
                      + " · ".join(f"{k}: {v}" for k, v in counts.items()))
        return
    if source != "lastfm":
        raise typer.BadParameter("Fuentes: lastfm, spotify")
    user = secret("lastfm_user")
    if not user:
        raise typer.BadParameter("Corre primero: sonda auth lastfm")
    with console.status(f"Importando historial de {user}..."):
        n = lastfm.import_top_artists(user)
    console.print(f"[green]{n}[/green] filas de escucha importadas.")


@app.command()
def build() -> None:
    """Construye el espacio vectorial de generos y lo guarda en cache."""
    from . import features

    with console.status("Construyendo el espacio de generos (SVD)..."):
        space = features.build()
        features.save(space)
    console.print(f"[green]{len(space)}[/green] generos en {space.matrix.shape[1]} dimensiones.")


def profile_cmd(top: int = typer.Option(25, "--top", help="Cuantos generos mostrar")) -> None:
    """Que generos dice tu historial que ya escuchas."""
    from . import profile

    affs = profile.affinities()
    if not affs:
        console.print("Sin historial. Corre: [bold]sonda import lastfm[/bold]")
        return
    t = Table("genero", "cobertura", "artistas", "ejemplos")
    for a in sorted(affs.values(), key=lambda a: -a.coverage)[:top]:
        t.add_row(a.genre, f"{a.coverage:.1%}", str(a.n_artists), ", ".join(a.top_artists[:3]))
    console.print(t)
    console.print(f"\n{len(affs)} generos con alguna senal · "
                  f"{len(profile.known_genres())} por encima del umbral de 'ya lo conozco'")


app.command("profile")(profile_cmd)


@app.command()
def neighbors(genre: str, n: int = typer.Option(10, "-n")) -> None:
    """Generos mas cercanos a uno dado. Para auditar que el espacio tiene sentido."""
    from . import features

    space = features.load() if features.EMBED_PATH.exists() else features.build()
    if genre not in space.index:
        console.print(f"[red]No existe el genero[/red] '{genre}'")
        raise typer.Exit(1)
    t = Table("genero", "distancia")
    for name, d in features.neighbors(space, genre, n):
        t.add_row(name, f"{d:.2f}")
    console.print(t)


def next_cmd(
    seed: int = typer.Option(None, help="Semilla para reproducir la eleccion"),
    rarity: float = typer.Option(0.35, help="Peso de la rareza"),
    novelty: float = typer.Option(0.25, help="Peso de la novedad"),
    min_rarity: float = typer.Option(0.5, help="Filtro duro: 0 admite mainstream, 1 solo rarezas"),
    show: int = typer.Option(8, help="Cuantos candidatos mostrar"),
) -> None:
    """Calcula el genero de la semana (sin guardarlo todavia)."""
    import numpy as np

    from . import features, model, select

    space = features.load() if features.EMBED_PATH.exists() else features.build()
    X, y, w, stats = select.training_set(space)
    post = model.fit(X, y, w) if len(y) else model.fit(
        np.zeros((0, space.matrix.shape[1])), np.zeros(0))

    console.print(f"[dim]modelo: {stats['explicitos']} ratings explicitos, "
                  f"{stats['implicitos']} senales implicitas[/dim]\n")

    cands = select.pick(space, post, rarity_weight=rarity, novelty_weight=novelty,
                        min_rarity=min_rarity, seed=seed, n_candidates=show)
    if not cands:
        console.print("[red]Sin candidatos.[/red]")
        raise typer.Exit(1)

    t = Table("#", "genero", "score", "prediccion", "±", "rareza", "novedad", "puente desde")
    for i, c in enumerate(cands, 1):
        t.add_row(str(i), c.genre, f"{c.score:.2f}", f"{c.mean:+.2f}", f"{c.sd:.2f}",
                  f"{c.rarity:.2f}", f"{c.novelty:.2f}",
                  ", ".join(g for g, _ in c.nearest_known[:2]))
    console.print(t)


app.command("next")(next_cmd)


@app.command()
def rate(genre: str, rating: float = typer.Argument(..., help="-1.0 (odio) a 1.0 (amor)"),
         note: str = typer.Option("", help="Por que")) -> None:
    """Califica un genero. Cada rating reajusta el modelo."""
    from datetime import datetime

    if not -1.0 <= rating <= 1.0:
        raise typer.BadParameter("El rating va de -1.0 a 1.0")
    db.init()
    with db.connect() as conn:
        if not conn.execute("SELECT 1 FROM genres WHERE name=?", (genre,)).fetchone():
            console.print(f"[red]No existe el genero[/red] '{genre}'")
            raise typer.Exit(1)
        conn.execute(
            "INSERT OR REPLACE INTO ratings (genre, rating, source, note, created_at) VALUES (?,?,?,?,?)",
            (genre, rating, "manual", note or None, datetime.now(UTC).isoformat()),
        )
    console.print(f"[green]Anotado[/green] · {genre} = {rating:+.1f}")
    from .diego_os import push_quietly

    push_quietly()


@auth_app.command("spotify")
def auth_spotify(
    client_id: str = typer.Option(None, help="Solo si aun no lo has guardado"),
    client_secret: str = typer.Option(None, help="Solo si aun no lo has guardado"),
    no_browser: bool = typer.Option(False, help="Imprime la URL en vez de abrir el navegador"),
) -> None:
    """Autoriza tu cuenta de Spotify (Authorization Code + PKCE, servidor local)."""
    from .config import set_secret
    from .sources import spotify

    if client_id:
        set_secret("spotify_client_id", client_id)
    if client_secret:
        set_secret("spotify_client_secret", client_secret)
    console.print(f"[dim]Redirect URI que debe estar registrada en tu app: {spotify.REDIRECT}[/dim]")
    name = spotify.authorize(open_browser=not no_browser)
    console.print(f"[green]OK[/green] · sesion de Spotify para [bold]{name}[/bold]")


@auth_app.command("ytmusic")
def auth_ytmusic(
    client_id: str = typer.Option(..., help="Client ID de Google Cloud (tipo 'TVs and Limited Input devices')"),
    client_secret: str = typer.Option(..., help="Client secret correspondiente"),
) -> None:
    """Autoriza YouTube Music. Te dara un codigo para pegar en google.com/device."""
    from .sources import ytmusic

    ytmusic.setup(client_id, client_secret)
    console.print("[green]OK[/green] · sesion de YouTube Music guardada")


@app.command()
def survey(
    n: int = typer.Option(25, help="Cuantos generos calificar"),
    min_rarity: float = typer.Option(0.25, help="0 = incluye mainstream, 1 = solo rarezas"),
    seed: int = typer.Option(None, help="Semilla para reproducir la seleccion"),
    no_audio: bool = typer.Option(False, help="No reproducir los previews"),
) -> None:
    """Calibracion: escucha 30s de generos que cubren todo el mapa y califica."""
    from .diego_os import push_quietly

    from . import features, profile
    from . import survey as sv

    space = features.load() if features.EMBED_PATH.exists() else features.build()
    with db.connect() as conn:
        already = {r["genre"] for r in conn.execute("SELECT DISTINCT genre FROM ratings")}
    picks = sv.choose(space, n=n, min_rarity=min_rarity,
                      exclude=already | profile.known_genres(), seed=seed)
    qs = sv.questions(picks)
    if not qs:
        console.print("[yellow]No quedan generos por calificar con ese filtro.[/yellow]")
        return

    console.print(f"[bold]{len(qs)} generos[/bold] elegidos para cubrir el mapa entero.")
    console.print(f"[dim]{sv.SCALE_HELP}[/dim]\n")

    done = 0
    for i, q in enumerate(qs, 1):
        proc = None
        while True:
            console.print(f"[bold cyan]{i}/{len(qs)}[/bold cyan]  [bold]{q.genre}[/bold]"
                          + (f"   [dim]{q.example}[/dim]" if q.example else ""))
            if proc is None and not no_audio and q.preview_url:
                proc = sv.play(q.preview_url)
                if proc is None:
                    console.print("[dim](sin preview disponible)[/dim]")
            ans = typer.prompt("  ", default="s", show_default=False).strip().lower()
            if proc:
                proc.terminate()
                proc = None
            if ans == "q":
                console.print(f"\n[green]{done}[/green] calificados.")
                push_quietly()
                return
            if ans == "r":
                continue
            if ans == "s":
                break
            if ans in sv.SCALE:
                sv.record(q.genre, sv.SCALE[ans])
                done += 1
                break
            console.print(f"  [red]?[/red] {sv.SCALE_HELP}")
    console.print(f"\n[green]{done}[/green] generos calificados. Corre [bold]sonda next[/bold].")
    push_quietly()


@auth_app.command("ytmusic-browser")
def auth_ytmusic_browser(
    file: str = typer.Option(None, help="Archivo con las cabeceras copiadas (si no, se pegan por stdin)"),
    auto: bool = typer.Option(False, "--auto", help="Leer las cookies del navegador (Dia, Chrome, Brave...) en vez de pegarlas"),
) -> None:
    """YouTube Music por cabeceras del navegador. Es la via que funciona; el OAuth de
    Google da 400 en el endpoint interno de YouTube Music (bug conocido de ytmusicapi).

    Con --auto se leen del almacen de cookies del navegador; es lo mismo que hace run-week
    solo cuando YouTube rechaza la sesion guardada.

    Como obtenerlas: abre una ventana de INCOGNITO, entra a music.youtube.com con tu cuenta,
    DevTools (Cmd+Opt+I) -> Network, filtra por 'browse', recarga, clic derecho en una
    peticion POST a /youtubei/v1/browse -> Copy -> Copy request headers. Pega aqui y termina
    con Ctrl+D. Tambien vale pegar solo el valor de la cookie (la cabecera `cookie:`).
    Luego cierra la ventana de incognito SIN cerrar sesion. Si las copias de tu navegador
    normal, YouTube las rota en cuanto sigues usandolo y en un dia dejan de servir.
    """
    import sys
    from pathlib import Path

    from .sources import ytmusic

    if auto:
        ytmusic.refresh_from_browser(log=console.print)
        return
    if file:
        raw = Path(file).read_text()
    else:
        console.print("[dim]Pega las cabeceras y termina con Ctrl+D:[/dim]")
        raw = sys.stdin.read()
    ytmusic.setup_browser(raw)
    console.print(f"[green]OK[/green] · sesión de YouTube Music de {ytmusic.account_name()}")


@app.command("import-ytmusic")
def import_ytmusic() -> None:
    """Importa tu historial de reproduccion de YouTube Music."""
    from .sources import ytmusic

    db.init()
    with console.status("Importando historial de YouTube Music..."):
        n = ytmusic.import_history()
    console.print(f"[green]{n}[/green] filas importadas.")


@app.command()
def week(json_out: bool = typer.Option(False, "--json", help="Salida en JSON, para la app nativa")) -> None:
    """La semana en curso: genero, playlists y estado."""
    import json as _json

    db.init()
    from .weekly import week_start

    with db.connect() as conn:
        row = conn.execute("SELECT * FROM weekly WHERE week_start=?", (week_start(),)).fetchone()
        rating = None
        extra: dict = {}
        if row:
            r = conn.execute(
                "SELECT rating FROM ratings WHERE genre=? ORDER BY created_at DESC LIMIT 1",
                (row["genre"],)).fetchone()
            rating = r["rating"] if r else None
            g = conn.execute(
                "SELECT r, g, b, example_label, preview_url FROM genres WHERE name=?",
                (row["genre"],)).fetchone()
            if g:
                extra = {"color": [g["r"], g["g"], g["b"]],
                         "example": (g["example_label"] or "").replace("&quot;", '"').removeprefix("e.g. "),
                         "preview_url": g["preview_url"]}

    if json_out:
        print(_json.dumps((dict(row) | {"rating": rating} | extra) if row else {}, ensure_ascii=False))
        return
    if not row:
        console.print("Esta semana no tiene genero. Corre [bold]sonda next[/bold].")
        return
    console.print(f"[bold cyan]{row['genre']}[/bold cyan]  [dim]semana del {row['week_start']}[/dim]")
    if row["spotify_url"]:
        console.print(f"  Spotify        {row['spotify_url']}")
    if row["ytmusic_url"]:
        console.print(f"  YouTube Music  {row['ytmusic_url']}")
    if row["dossier"]:
        console.print(f"  dossier        {row['dossier']}")
    console.print(f"  estado         {row['status']}")


@app.command("run-week")
def run_week(
    genre: str = typer.Option(None, help="Forzar un genero en vez de dejar que elija el modelo"),
    seed: int = typer.Option(None, help="Semilla para reproducir la eleccion"),
    min_rarity: float = typer.Option(0.5, help="Filtro duro de rareza"),
    no_dossier: bool = typer.Option(False, help="No generar el dossier con Claude"),
    json_out: bool = typer.Option(False, "--json", help="Salida en JSON"),
) -> None:
    """Ciclo completo de la semana: elegir genero, crear playlists, dossier y notificar."""
    import json as _json

    from . import weekly

    db.init()
    log = (lambda *_a, **_k: None) if json_out else console.print
    try:
        res = weekly.run(genre=genre, seed=seed, min_rarity=min_rarity,
                         write_dossier=not no_dossier, log=log)
    except Exception as e:
        if json_out:
            print(_json.dumps({"error": str(e)}))
            raise typer.Exit(1) from e
        console.print(f"[red]Falló:[/red] {e}")
        raise typer.Exit(1) from e
    # Tambien cuando la semana ya estaba: es lo que mantiene fresco el envio a diego-os.
    from .diego_os import push_quietly

    push_quietly()
    if json_out:
        print(_json.dumps(res, ensure_ascii=False))
    elif not res.get("skipped"):
        console.print(f"\n[green]Listo[/green] · {res.get('genre')}")


sched_app = typer.Typer(no_args_is_help=True, help="Ejecucion automatica cada semana (launchd).")
app.add_typer(sched_app, name="schedule")


@sched_app.command("install")
def schedule_install(
    weekday: int = typer.Option(5, help="0=domingo, 1=lunes ... 5=viernes, 6=sabado"),
    hour: int = typer.Option(9, help="Hora (0-23)"),
    minute: int = typer.Option(0, help="Minuto"),
) -> None:
    """Instala el agente que corre el ciclo cada semana."""
    from . import schedule

    path = schedule.install(weekday, hour, minute)
    dias = ["domingo", "lunes", "martes", "miércoles", "jueves", "viernes", "sábado"]
    console.print(f"[green]Instalado[/green] · cada {dias[weekday]} a las {hour:02d}:{minute:02d}")
    console.print(f"[dim]{path}[/dim]")


@sched_app.command("uninstall")
def schedule_uninstall() -> None:
    """Quita el agente."""
    from . import schedule

    console.print("[green]Desinstalado[/green]" if schedule.uninstall() else "No estaba instalado.")


@sched_app.command("status")
def schedule_status() -> None:
    """Estado del agente."""
    from . import schedule

    for k, v in schedule.status().items():
        console.print(f"  {k:<12} {v}")


@app.command()
def history(
    limit: int = typer.Option(20, help="Cuantas semanas"),
    json_out: bool = typer.Option(False, "--json", help="Salida en JSON, para la app nativa"),
) -> None:
    """Las semanas anteriores y como las calificaste."""
    import json as _json

    db.init()
    with db.connect() as conn:
        rows = [dict(r) for r in conn.execute(
            """SELECT w.*, (SELECT rating FROM ratings r WHERE r.genre = w.genre
                            ORDER BY created_at DESC LIMIT 1) AS rating
               FROM weekly w ORDER BY week_start DESC LIMIT ?""", (limit,))]
    if json_out:
        print(_json.dumps(rows, ensure_ascii=False))
        return
    if not rows:
        console.print("Todavia no hay semanas. Corre [bold]sonda run-week[/bold].")
        return
    t = Table("semana", "genero", "rating", "spotify")
    for r in rows:
        t.add_row(r["week_start"], r["genre"],
                  f"{r['rating']:+.1f}" if r["rating"] is not None else "—",
                  "si" if r["spotify_url"] else "no")
    console.print(t)


@app.command("genres")
def genres_cmd(
    query: str = typer.Argument(..., help="Texto a buscar en el nombre del genero"),
    limit: int = typer.Option(15, help="Cuantos mostrar"),
) -> None:
    """Busca generos por nombre. Util para calificar algo que escuchaste por tu cuenta."""
    db.init()
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT name, font_size FROM genres WHERE name LIKE ? ORDER BY font_size DESC LIMIT ?",
            (f"%{query}%", limit)).fetchall()
    if not rows:
        console.print(f"Ningun genero contiene '{query}'.")
        return
    for r in rows:
        console.print(f"  {r['name']}")


app_app = typer.Typer(no_args_is_help=True, help="App nativa de la barra de menus.")
app.add_typer(app_app, name="app")


@app_app.command("install")
def app_install(
    open_app: bool = typer.Option(True, "--open/--no-open", help="Abrirla al terminar"),
) -> None:
    """Compila Sonda.app y la instala en ~/Applications."""
    import shutil
    import subprocess
    import sys
    from pathlib import Path

    from .config import HOME, ensure_dirs

    ensure_dirs()
    # La app necesita saber donde vive el CLI para poder llamarlo.
    binary = Path(sys.executable).parent / "sonda"
    (HOME / "cli_path").write_text(str(binary))

    root = Path(__file__).resolve().parent.parent / "macapp"
    if not (root / "build.sh").exists():
        console.print(f"[red]No encuentro macapp/ en {root}[/red]")
        raise typer.Exit(1)

    with console.status("Compilando Sonda.app..."):
        r = subprocess.run(["/bin/zsh", str(root / "build.sh")], capture_output=True, text=True)
    if r.returncode != 0:
        console.print(f"[red]La compilacion fallo:[/red]\n{r.stderr[-800:]}")
        raise typer.Exit(1)

    dest = Path("~/Applications").expanduser()
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / "Sonda.app"
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(root / "dist" / "Sonda.app", target)
    console.print(f"[green]Instalada[/green] · {target}")

    if open_app:
        subprocess.run(["open", str(target)])
        console.print("[dim]Busca el icono de ondas en la barra de menus.[/dim]")


@app.command()
def graph(json_out: bool = typer.Option(False, "--json", help="Salida en JSON, para la app nativa")) -> None:
    """Mapa de los generos con feedback: enlaces por parecido, grupos y fuerza segun tu feedback."""
    import json as _json

    from . import features
    from . import graph as _graph

    db.init()
    space = features.load() if features.EMBED_PATH.exists() else features.build()
    fb = _graph.feedback()
    g = _graph.build(space, fb, _graph.colors(list(fb)))
    if json_out:
        print(_json.dumps(g, ensure_ascii=False))
        return
    for c in sorted({n["cluster"] for n in g["nodes"]}):
        members = [n for n in g["nodes"] if n["cluster"] == c]
        console.print(f"[bold]grupo {c + 1}[/bold]  " + ", ".join(
            f"{n['name']} ({n['feedback']:+.1f})" for n in members))
