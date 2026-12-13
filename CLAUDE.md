# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Qué es

`sonda` recomienda un género musical nuevo por semana con regresión bayesiana lineal + Thompson Sampling sobre un espacio de 6.291 géneros reconstruido a partir de Every Noise at Once. Es un proyecto personal, sólo macOS 14+ / Python 3.12 / arm64 (`[tool.uv].environments` lo restringe). Código, comentarios, docs y mensajes de commit van en español.

## Comandos

```bash
# entorno (uv, no pip/poetry)
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e ".[dev]"

# lint y tests (lo mismo que corre CI en macos-latest)
.venv/bin/python -m ruff check sonda tests
.venv/bin/python -m pytest tests
.venv/bin/python -m pytest tests/test_model.py::test_aprende_una_direccion   # un test
.venv/bin/python -m pytest tests --cov=sonda --cov-report=term-missing        # con cobertura

# app de macOS (SwiftPM, sin Xcode)
swift build -c release --package-path macapp/SondaApp   # lo que corre CI
zsh macapp/build.sh                                      # empaqueta macapp/dist/Sonda.app
sonda app install                                        # compila, copia a ~/Applications y escribe ~/.sonda/cli_path
```

El CLI se ejecuta como `sonda` (entry point `sonda.cli:app`) o `.venv/bin/sonda`. Extras opcionales: `.[spotify]` (spotipy) y `.[ytmusic]` (ytmusicapi); los módulos que los usan los importan de forma perezosa dentro de cada comando.

Ruff: `line-length = 100`, reglas `E F I UP B SIM C4 RUF`, `E501` ignorada. Los tests están en español y no tocan red ni `~/.sonda`.

## Arquitectura

Todo el estado vive en `~/.sonda` (sobreescribible con `SONDA_HOME`): `sonda.db` (SQLite, esquema en `db.py`), `genre_space.pkl` (espacio vectorial cacheado), `cache/everynoise/` (HTML crudo), `dossiers/`, `secrets.json` (chmod 600; cada secreto también se puede pasar como env `SONDA_<KEY>`), `logs/`.

Flujo de datos, en el orden en que un usuario lo ejecuta:

1. **Ingest** (`sources/everynoise.py`) → tablas `genres` y `genre_artists`. Scraping con regex sobre el HTML de everynoise.com, cacheado en disco, con semáforo y pausa entre peticiones. `sync artists` es reanudable vía la columna `artists_scraped`. Los parsers tienen tests contra fragmentos reales del sitio: si cambia el marcado, fallan.
2. **Historial** (`sources/lastfm.py`, `sources/spotify.py`, `sources/ytmusic.py`) → tabla `listens`. Señal implícita, sólo positiva.
3. **Espacio de géneros** (`features.py`) → `GenreSpace` con 70 dims: 5 de geometría del mapa, 1 de rareza (rank invertido del `font_size`), 64 de SVD truncada sobre la matriz género×artista TF-IDF. Todo estandarizado y recortado a ±4σ (sin el recorte la varianza predictiva explota en los géneros raros). `sonda build` lo guarda en pickle; casi todos los comandos hacen `features.load() if EMBED_PATH.exists() else features.build()`.
4. **Perfil** (`profile.py`) traduce artistas escuchados a cobertura ponderada por género. `known_genres()` (≥ 8% de cobertura o ≥ 3 artistas) define lo que "ya conoces" y se excluye de la recomendación. `norm()` conserva alfabetos no latinos a propósito; hay un test de regresión.
5. **Modelo** (`model.py`) es regresión bayesiana lineal pura en numpy, sin dependencia de la base. `alpha = d` por defecto para calibrar el prior a la escala [-1, 1]; los ratings explícitos pesan 1.0 y la señal implícita `IMPLICIT_WEIGHT = 0.3`.
6. **Selección** (`select.py`): `training_set()` arma X/y/w desde `ratings` + perfil; `pick()` muestrea pesos del posterior (Thompson), puntúa `z(utilidad) + λ·z(rareza) + μ·z(novedad)` y aplica exclusiones duras. `min_rarity` es un filtro duro, no un peso: como término suave el modelo recomendaba "metal". La novedad es distancia al género conocido más cercano, no al centroide.
7. **Ciclo semanal** (`weekly.py::run`) es lo que dispara launchd cada viernes (día de lanzamientos): elige género, arma la playlist desde los artistas más centrales del género (no por búsqueda del nombre) más los que devuelve `expand.py`, la crea en Spotify y YouTube Music, genera el dossier y escribe una fila en `weekly`. Es idempotente por `week_start` (lunes ISO, aunque el disparo sea viernes; los reintentos del sábado caen en la misma semana). Cada plataforma falla de forma independiente sin abortar el ciclo.
   - **Expansión de artistas** (`expand.py`): tres recomendadores independientes (artistas de los géneros vecinos en el espacio, `artist.getSimilar` de Last.fm y "related artists" de YouTube Music) fusionados con Reciprocal Rank Fusion, excluyendo los artistas de la página y los que el usuario ya escucha. Spotify sólo resuelve ids: `related-artists` da 403 y el filtro `genre:` de `/search` devuelve vacío.
8. **Dossier** (`dossier.py`) llama a Claude vía `claude_agent_sdk.query` con `allowed_tools=[]`, sin API key (usa la sesión de Claude Code). El prompt recibe sólo datos verificados (artistas con oyentes y etiquetas de Last.fm, métricas, ratings) y prohíbe inventar hechos. No relajar esa regla.
9. **Mapa de gusto** (`graph.py`): los géneros con feedback (ratings explícitos + hasta 40 implícitos), enlazados a sus 3 vecinos por coseno, agrupados con clustering jerárquico y con layout de fuerzas calculado en Python; la fuerza del enlace es parecido × magnitud del feedback de ambos extremos. Lo dibuja `GraphView.swift`.
10. **Calibración** (`survey.py`): farthest point sampling sobre el espacio para cubrir el mapa entero con 25 preguntas; reproduce previews de 30 s con `afplay`.

La **app de menú** (`macapp/SondaApp`, SwiftUI) no tiene lógica propia: `SondaCLI.swift` ejecuta el binario apuntado por `~/.sonda/cli_path` y decodifica el JSON de `sonda week --json`, `history --json`, `run-week --json` y `graph --json`. Si cambias esos JSON, actualiza los `Decodable` en `SondaCLI.swift`. El campo `reason` de `weekly` lleva las métricas serializadas como JSON dentro de un string.

`cli.py` es un único módulo Typer con sub-apps `sync`, `auth`, `schedule` y `app`; las importaciones pesadas (numpy, scipy, fuentes) van dentro de cada comando para que el arranque del CLI sea rápido.

## Reglas del proyecto (de CONTRIBUTING.md)

- **Verifica las APIs externas contra su documentación actual, nunca de memoria.** Spotify mató `audio-features`, `recommendations`, `related-artists`, `top-tracks` (403) y movió la creación de playlists a `POST /me/playlists` e ítems a `/playlists/{id}/items`; `search` limita a 10. El OAuth de YouTube Music da 400 y por eso existe `auth ytmusic-browser`. Las cabeceras pegadas a mano caducan en un día (YouTube rota las cookies de las pestañas abiertas), así que `weekly.run` relee la sesión del almacén del navegador con rookiepy (`ytmusic.ensure_session`) cuando YouTube la rechaza. La tabla completa está en el README. Si tocas `sources/`, comprueba el endpoint en vivo y dilo en el PR.
- **Simplicidad**: código mínimo, sin abstracciones de un solo uso ni configurabilidad no pedida.
- **Los comentarios explican el porqué, no el qué.** Buena parte de lo que parece raro en el código (alpha = d, recorte a ±4σ, filtro duro de rareza, novedad al vecino más cercano, `norm()` Unicode) es una decisión que ya falló de la otra forma; el docstring lo cuenta.
- **Scraping**: mantén las pausas y la caché local de Every Noise; el sitio es un archivo que nadie mantiene.
- Nunca commitees `data/`, `*.db` ni secretos.
