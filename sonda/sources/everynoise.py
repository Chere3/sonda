"""Ingest de Every Noise at Once.

El mapa esta congelado desde 2023-11-19 (Glenn McDonald dejo Spotify), pero eso no importa
para nuestro proposito: los generos raros no caducan. De cada genero sacamos:

  - posicion (x, y) en el mapa: dos ejes perceptuales reales
  - color rgb: tres dimensiones mas de la proyeccion original
  - font-size: proxy directo de popularidad -> nuestro indice de rareza
  - hasta ~200 artistas representativos con su id de Spotify
"""
from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass

import httpx

from ..config import CACHE, USER_AGENT
from ..db import connect

BASE = "https://everynoise.com"

# Un bloque por item: <div id=itemN ... style="color: #rrggbb; top: Npx; left: Npx; font-size: N%"
# ... title="e.g. ..." >NOMBRE<a class=navlink href="HREF"
ITEM = re.compile(
    r'<div id=item\d+(?P<pre>[^>]*?)'
    r'style="color: #(?P<hex>[0-9a-fA-F]{6}); top: (?P<top>-?\d+)px; left: (?P<left>-?\d+)px; '
    r'font-size: (?P<size>[\d.]+)%"'
    r'(?P<mid>.*?)>(?P<label>[^<]*)<a class=navlink href="(?P<href>[^"]+)"',
    re.DOTALL,
)
TRACK = re.compile(r'playx\(&quot;([A-Za-z0-9]+)&quot;')
TITLE = re.compile(r'title="([^"]*)"')
ARTIST_ID = re.compile(r'artistprofile\.html\?id=([A-Za-z0-9]+)')
GENRE_SLUG = re.compile(r'engenremap-([^.]+)\.html')
PREVIEW = re.compile(r'preview_url="([^"]+)"')


@dataclass
class Genre:
    name: str
    slug: str
    x: float
    y: float
    r: int
    g: int
    b: int
    font_size: float
    example_track: str | None
    example_label: str | None
    preview_url: str | None


@dataclass
class Artist:
    name: str
    spotify_id: str | None
    rank: int


def _items(html: str):
    for m in ITEM.finditer(html):
        hexcolor = m.group("hex")
        yield {
            "label": m.group("label").strip(),
            "href": m.group("href"),
            "x": float(m.group("left")),
            "y": float(m.group("top")),
            "size": float(m.group("size")),
            "r": int(hexcolor[0:2], 16),
            "g": int(hexcolor[2:4], 16),
            "b": int(hexcolor[4:6], 16),
            "mid": m.group("mid"),
            "pre": m.group("pre"),
        }


def parse_map(html: str) -> list[Genre]:
    out: list[Genre] = []
    for it in _items(html):
        slug_m = GENRE_SLUG.search(it["href"])
        if not slug_m or not it["label"]:
            continue
        track = TRACK.search(it["mid"])
        title = TITLE.search(it["mid"])
        out.append(
            Genre(
                name=it["label"],
                slug=slug_m.group(1),
                x=it["x"],
                y=it["y"],
                r=it["r"],
                g=it["g"],
                b=it["b"],
                font_size=it["size"],
                example_track=track.group(1) if track else None,
                example_label=title.group(1) if title else None,
                preview_url=(PREVIEW.search(it["pre"]).group(1) if PREVIEW.search(it["pre"]) else None),
            )
        )
    return out


def parse_genre_page(html: str) -> list[Artist]:
    out: list[Artist] = []
    rank = 0
    for it in _items(html):
        aid = ARTIST_ID.search(it["href"])
        if not aid or not it["label"]:
            continue
        rank += 1
        out.append(Artist(name=it["label"], spotify_id=aid.group(1), rank=rank))
    return out


async def _get(client: httpx.AsyncClient, path: str, cache_name: str | None = None) -> str:
    if cache_name:
        cached = CACHE / "everynoise" / cache_name
        if cached.exists() and cached.stat().st_size > 0:
            return cached.read_text(encoding="utf-8", errors="replace")
    resp = await client.get(f"{BASE}/{path}")
    resp.raise_for_status()
    text = resp.text
    if cache_name:
        (CACHE / "everynoise" / cache_name).write_text(text, encoding="utf-8")
    return text


async def sync_map(refresh: bool = False) -> int:
    """Descarga el mapa global y guarda los ~6.291 generos."""
    async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, timeout=60) as client:
        html = await _get(client, "", None if refresh else "index.html")
    genres = parse_map(html)
    with connect() as conn:
        conn.executemany(
            """INSERT INTO genres (name, slug, x, y, r, g, b, font_size, example_track, example_label, preview_url)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(name) DO UPDATE SET
                 slug=excluded.slug, x=excluded.x, y=excluded.y,
                 r=excluded.r, g=excluded.g, b=excluded.b,
                 font_size=excluded.font_size,
                 example_track=excluded.example_track,
                 example_label=excluded.example_label,
                 preview_url=excluded.preview_url""",
            [
                (g.name, g.slug, g.x, g.y, g.r, g.g, g.b, g.font_size, g.example_track,
                 g.example_label, g.preview_url)
                for g in genres
            ],
        )
    return len(genres)


async def sync_artists(limit: int | None = None, concurrency: int = 4, delay: float = 0.25,
                       progress=None) -> int:
    """Descarga la pagina de cada genero para sacar sus artistas. Reanudable."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT name, slug FROM genres WHERE artists_scraped = 0 ORDER BY font_size DESC"
        ).fetchall()
    if limit:
        rows = rows[:limit]
    if not rows:
        return 0

    sem = asyncio.Semaphore(concurrency)
    done = 0

    async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, timeout=60) as client:
        async def one(name: str, slug: str) -> None:
            nonlocal done
            async with sem:
                try:
                    html = await _get(client, f"engenremap-{slug}.html", f"g-{slug}.html")
                except httpx.HTTPError:
                    return
                await asyncio.sleep(delay)
            artists = parse_genre_page(html)
            with connect() as conn:
                conn.executemany(
                    """INSERT INTO genre_artists (genre, artist, spotify_id, rank) VALUES (?,?,?,?)
                       ON CONFLICT(genre, artist) DO UPDATE SET
                         spotify_id=excluded.spotify_id, rank=excluded.rank""",
                    [(name, a.name, a.spotify_id, a.rank) for a in artists],
                )
                conn.execute("UPDATE genres SET artists_scraped = 1 WHERE name = ?", (name,))
            done += 1
            if progress:
                progress(done, len(rows), name, len(artists))

        await asyncio.gather(*(one(r["name"], r["slug"]) for r in rows))
    return done
