"""Generacion del dossier semanal con Claude, via Agent SDK (sesion de Claude Code, sin API key).

Al modelo se le dan SOLO datos verificados -- artistas reales del genero con sus oyentes y
etiquetas de Last.fm, las metricas del modelo, los generos que el usuario ya escucha -- y se
le prohibe explicitamente inventar historia, fechas o discografias. Un dossier con datos
falsos es peor que no tener dossier: envenena la confianza en todo el sistema.
"""
from __future__ import annotations

import asyncio
from datetime import date

from .config import DOSSIERS, ensure_dirs
from .db import connect
from .weekly import genre_artists

PROMPT = """Escribe en español de México un dossier breve sobre el género musical «{genre}»
para alguien que lo va a escuchar durante una semana por primera vez.

DATOS VERIFICADOS (son los únicos hechos que puedes afirmar):

Métricas del modelo de recomendación:
- rareza del género: {rarity:.2f} sobre 1 (1 = de los menos masivos de 6.291 géneros)
- predicción de cuánto le gustará: {mean:+.2f} en una escala de -1 a 1
- incertidumbre del modelo: ±{sd:.2f}
- novedad respecto a lo que ya escucha: {novelty:.2f}
- géneros suyos más cercanos a este: {bridge}

Lo que el usuario calificó en su encuesta de calibración:
{ratings}

Géneros que ya escucha habitualmente: {known}

Artistas centrales del género, con oyentes y etiquetas reales de Last.fm:
{artists}

REGLAS:
- No inventes fechas, países, nombres de discos, formación de bandas ni anécdotas
  históricas. Si no está arriba, no lo afirmes. Puedes describir el sonido en términos
  generales y usar las etiquetas de Last.fm, que sí son datos.
- Explica por qué este género le tocó a ESTE usuario, conectándolo con sus calificaciones
  concretas de arriba. Esa conexión es lo más valioso del dossier.
- Propón un orden de entrada de 4 o 5 artistas, de lo más accesible a lo más exigente,
  justificando el orden con las etiquetas de Last.fm.
- Markdown, entre 250 y 400 palabras. Sin preámbulo ni despedida.
- Empieza directamente con el encabezado «## Qué es».
"""


def _context(genre: str, metrics: dict) -> dict:
    from .profile import affinities
    from .sources.lastfm import _call

    lines = []
    for name, _ in genre_artists(genre, 8):
        try:
            a = _call("artist.getInfo", artist=name)["artist"]
            tags = ", ".join(t["name"] for t in a["tags"]["tag"][:4])
            lines.append(f"- {name}: {int(a['stats']['listeners']):,} oyentes · etiquetas: {tags}")
        except Exception:
            lines.append(f"- {name}: (sin datos de Last.fm)")

    with connect() as conn:
        rated = conn.execute(
            "SELECT genre, rating FROM ratings ORDER BY rating DESC").fetchall()
    ratings = "\n".join(f"- {r['genre']}: {r['rating']:+.1f}" for r in rated) or "- (ninguna todavía)"

    affs = affinities()
    known = ", ".join(sorted(affs, key=lambda g: -affs[g].coverage)[:10])

    return {
        "genre": genre,
        "artists": "\n".join(lines),
        "ratings": ratings,
        "known": known,
        "bridge": ", ".join(metrics.get("puente", [])) or "ninguno cercano",
        "rarity": metrics.get("rareza", 0.0),
        "mean": metrics.get("prediccion", 0.0),
        "sd": metrics.get("incertidumbre", 0.0),
        "novelty": metrics.get("novedad", 0.0),
    }


async def _ask(prompt: str) -> str:
    from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, TextBlock, query

    options = ClaudeAgentOptions(allowed_tools=[], max_turns=1)
    out: list[str] = []
    async for msg in query(prompt=prompt, options=options):
        if isinstance(msg, AssistantMessage):
            out += [b.text for b in msg.content if isinstance(b, TextBlock)]
    return "\n".join(out).strip()


def generate(genre: str, metrics: dict, spotify_url: str | None = None,
             ytmusic_url: str | None = None, week: str | None = None) -> str:
    """Escribe el dossier y devuelve la ruta."""
    ensure_dirs()
    body = asyncio.run(_ask(PROMPT.format(**_context(genre, metrics))))

    week = week or date.today().isoformat()
    slug = genre.replace(" ", "-").replace("/", "-")
    path = DOSSIERS / f"{week}-{slug}.md"

    head = [f"# {genre} — semana del {week}", ""]
    if spotify_url:
        head.append(f"**Spotify:** {spotify_url}")
    if ytmusic_url:
        head.append(f"**YouTube Music:** {ytmusic_url}")
    head += ["", f"*rareza {metrics.get('rareza',0):.2f} · predicción {metrics.get('prediccion',0):+.2f} "
                 f"± {metrics.get('incertidumbre',0):.2f} · novedad {metrics.get('novedad',0):.2f}*", ""]
    tail = ["", "---", "", "Cuando termines la semana:", "",
            f'```\nsonda rate "{genre}" 0.6 --note "por qué"\n```', "",
            "De -1.0 a 1.0. Ese número mueve el modelo entero, no solo este género."]

    path.write_text("\n".join(head) + body + "\n" + "\n".join(tail) + "\n")
    return str(path)
