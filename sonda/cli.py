"""CLI de sonda."""
from __future__ import annotations

import asyncio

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
def import_cmd(source: str = typer.Argument("lastfm", help="lastfm")) -> None:
    """Importa tu historial de escucha."""
    from .config import secret
    from .sources import lastfm

    db.init()
    if source != "lastfm":
        raise typer.BadParameter("Por ahora solo 'lastfm'.")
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
                        seed=seed, n_candidates=show)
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
    from datetime import datetime, timezone

    if not -1.0 <= rating <= 1.0:
        raise typer.BadParameter("El rating va de -1.0 a 1.0")
    db.init()
    with db.connect() as conn:
        if not conn.execute("SELECT 1 FROM genres WHERE name=?", (genre,)).fetchone():
            console.print(f"[red]No existe el genero[/red] '{genre}'")
            raise typer.Exit(1)
        conn.execute(
            "INSERT OR REPLACE INTO ratings (genre, rating, source, note, created_at) VALUES (?,?,?,?,?)",
            (genre, rating, "manual", note or None, datetime.now(timezone.utc).isoformat()),
        )
    console.print(f"[green]Anotado[/green] · {genre} = {rating:+.1f}")
