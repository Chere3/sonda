<div align="center">

# sonda

**Un género musical nuevo cada semana, elegido por un modelo bayesiano que aprende de tu feedback.**

*Spotify mató su API de recomendaciones. Este proyecto construye la suya, sobre un mapa congelado de 6.291 géneros.*

[![CI](https://github.com/Chere3/sonda/actions/workflows/ci.yml/badge.svg)](https://github.com/Chere3/sonda/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-black.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/)

[English](README.md) · [Cómo funciona](#cómo-funciona) · [Instalación](#instalación)

![El mapa de 6.291 géneros](docs/img/mapa-generos.png)

</div>

## Por qué existe

Descubrir música se volvió más difícil. No porque los algoritmos empeoraran, sino porque los buenos dejaron de ser accesibles:

- **Noviembre de 2024** — Spotify deprecó `audio-features`, `audio-analysis`, `recommendations` y `related-artists` para toda aplicación nueva. Sin reemplazo ni lista de espera.
- **Febrero de 2026** — una segunda ronda retiró más endpoints de catálogo y limitó la búsqueda a 10 resultados.
- **Diciembre de 2023** — [Every Noise at Once](https://everynoise.com), el mejor mapa de géneros jamás construido, dejó de actualizarse cuando Spotify despidió a su creador.

La receta clásica de construir un recomendador sobre *danceability*, *energy* y *valence* está muerta. Este proyecto toma el camino contrario: reconstruye un espacio de géneros con lo que sigue siendo alcanzable y le pone encima un modelo pequeño y honesto.

El resultado es un ritual semanal. Cada viernes elige un género que nunca has escuchado, arma la playlist en Spotify **y** en YouTube Music, te escribe un informe explicando por qué eligió ese género para ti, y te pide que lo califiques. Tu calificación mueve el modelo entero.

## Cómo funciona

### 1. Un espacio de géneros hecho con lo que sobrevivió

Cada uno de los 6.291 géneros se convierte en un **vector de 70 dimensiones**:

| Dimensiones | Fuente | Qué captura |
|---:|---|---|
| 5 | Mapa de Every Noise: `x`, `y` y el RGB de cada etiqueta | La proyección original de Spotify sobre timbre, energía y lo orgánico frente a lo eléctrico |
| 1 | Tamaño de fuente de la etiqueta | Popularidad del género — invertida, es el **índice de rareza** |
| 64 | SVD truncada sobre la matriz género × artista, ponderada por TF-IDF | Qué géneros comparten público — filtrado colaborativo item-item |

La parte colaborativa es la interesante. Cada página de género lista unos 200 artistas representativos, ordenados por lo central que es cada uno. Eso da una matriz dispersa de **629.049 vínculos género-artista sobre 468.755 artistas**. Se pondera cada artista por `1/log(2+rank)`, se aplica IDF para que los artistas presentes en cientos de géneros pesen menos, se normaliza cada fila y se toman los 64 primeros vectores singulares.

El resultado se puede auditar directamente:

```console
$ sonda neighbors "bossa nova"
velha guarda · samba · brazilian jazz · violao · samba-jazz
```

El mapa está congelado en el 19-11-2023, lo cual da igual aquí: los géneros raros no caducan.

### 2. Un modelo que sabe lo que no sabe

La preferencia se modela con **regresión bayesiana lineal**:

$$y = \mathbf{w}^\top \phi(g) + \varepsilon, \qquad \varepsilon \sim \mathcal{N}(0, \beta^{-1}), \qquad \mathbf{w} \sim \mathcal{N}(0, \alpha^{-1} I)$$

¿Por qué no una red neuronal? **Una recomendación por semana son unas 50 etiquetas explícitas al año.** Con ese presupuesto una red memoriza en vez de generalizar. Un modelo lineal con posterior explícito da tres cosas que aquí importan más que la capacidad: cuantifica su incertidumbre, permite Thompson Sampling, y sigue siendo interpretable.

Poner $\alpha = d$ deja el prior calibrado a la escala de las calificaciones. Con $\alpha = 1$ el modelo cree a priori en ratings de ±8 y extrapola salvajemente fuera de la región donde tiene datos: una versión temprana de esto predijo −2,88 en una escala de −1 a 1.

### 3. Exploración que sale gratis

![Thompson Sampling](docs/img/thompson.png)

En vez de elegir la media posterior más alta, **Thompson Sampling** muestrea un vector de pesos del posterior y elige el mejor género *según esa muestra*. Donde el modelo está seguro, las muestras coinciden y explota; donde no lo está, varían mucho y a veces gana un desconocido. La exploración sale de la propia incertidumbre, sin epsilon ni temperatura que ajustar.

### 4. La rareza es un filtro, no una preferencia

![Filtro duro de rareza](docs/img/rareza.png)

Esto se aprendió por las malas. Con la rareza como término suave, la utilidad esperada siempre ganaba y el sistema recomendaba *metal* y *thrash metal* — rareza 0,02, de lo más masivo del mapa. **Un descubridor que recomienda metal no descubre nada.**

La novedad tenía el mismo problema: medir la distancia al *centroide* de todo lo que escuchas no dice nada, porque el centroide de 1.161 géneros cae en un punto medio que no corresponde a ninguna música real. Ahora es la distancia al conocido **más cercano**.

### 5. Calibración antes de tener datos

El arranque en frío se resuelve con **farthest point sampling**: cada pregunta es el género más lejano a todos los ya preguntados, así que 25 preguntas cubren el mapa entero. Cada una reproduce 30 segundos con `afplay`.

Una tanda real: `hip hop ugandés · louisiana blues · carnática · punk ruso · iskelmä · deathgrind · EBM · neurofunk · bluegrass · big band`.

## ¿Funciona?

Primera recomendación real, sobre alguien cuyo historial es Radiohead, The Weeknd, Kendrick Lamar y Rex Orange County:

| | |
|---|---|
| **Recomendado** | `melodic black metal` — rareza 0,98 |
| **El modelo predijo** | +0,22 ± 0,60 |
| **Calificación real** | **+0,6** ✅ dentro del intervalo predictivo |

El razonamiento era legible: la encuesta puso *psychedelic doom* en +1,0 y *symphonic black metal* en +0,6, mientras hundía toda la electrónica en −0,4. El modelo lo codificó como un peso negativo sobre `color_b`, el canal que en Every Noise corresponde a lo eléctrico y atmosférico. No una lista de géneros vetados: una dirección en el espacio.

## Instalación

Requiere macOS 14+, Python 3.12 y [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/Chere3/sonda.git
cd sonda
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e .

sonda init
sonda sync map                      # 6.291 géneros
sonda sync artists                  # ~200 artistas por género; reanudable, ~75 min

sonda auth lastfm --user USUARIO --key CLAVE
sonda auth spotify
sonda import lastfm && sonda import spotify
sonda build

sonda survey --n 25                 # escucha y califica: aquí el modelo obtiene sus negativos
sonda run-week                      # elige género, arma ambas playlists y escribe el informe
```

### Automatización y app

```bash
sonda schedule install   # viernes 09:00, con reintentos viernes 19:00 y sábado 13:00
sonda app install        # app nativa en la barra de menús
```

<div align="center">
  <img src="docs/img/app.png" alt="La app en la barra de menús" width="380">
</div>

## APIs muertas, y qué usar en su lugar

Todo verificado contra endpoints en vivo en septiembre de 2026:

| Endpoint | Estado | Alternativa |
|---|---|---|
| `audio-features`, `audio-analysis` | Muertos desde nov-2024 | Geometría de Every Noise + SVD |
| `recommendations`, `related-artists` | Muertos desde nov-2024 | Modelo bayesiano propio |
| `GET /artists/{id}/top-tracks` | **403** | `GET /search` con filtro `artist:` |
| `POST /playlists/{id}/tracks` | Deprecado feb-2026 | `POST /playlists/{id}/items` |
| `POST /users/{id}/playlists` | Cambiado | `POST /me/playlists` |
| `GET /search` | Vivo, `limit` máximo 10 | Consulta por artista |
| OAuth de YouTube Music | Token válido, **400** interno | Cabeceras del navegador |

## Créditos

Construido sobre [Every Noise at Once](https://everynoise.com) de Glenn McDonald, que mapeó 6.291 distinciones de género antes de que Spotify prescindiera de él. Este proyecto es un pequeño argumento a favor de que el mapa sobreviva a la empresa que dejó de pagarlo.

El scraping está limitado y cacheado; por favor manténlo así.

## Licencia

MIT — ver [LICENSE](LICENSE).
