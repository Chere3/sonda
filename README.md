# sonda

Descubrimiento semanal de géneros musicales, con un modelo de preferencia que aprende de tu feedback.

Un género nuevo por semana, elegido por un modelo que sabe lo que ya escuchas, cuánta
incertidumbre tiene sobre ti, y hacia dónde vale la pena empujarte. Sin límite de rareza.

## Por qué está construido así

Spotify **deprecó en noviembre de 2024** los endpoints `audio-features`, `audio-analysis`,
`recommendations` y `related-artists` para aplicaciones nuevas, y en febrero de 2026 recortó
más superficie de la API (búsqueda limitada a 10 resultados, endpoints de catálogo retirados).
No hay reemplazo oficial ni lista de espera. El "algoritmo tipo Spotify" clásico —
danceability, energy, valence — ya no se puede alimentar con datos de Spotify.

Así que el espacio de features se construye desde otras fuentes:

| Capa | Fuente | Qué aporta |
|---|---|---|
| Geometría | [Every Noise at Once](https://everynoise.com) | 6.291 géneros con posición 2D y color RGB: 5 dimensiones de la proyección original de Spotify |
| Rareza | Tamaño de fuente del mapa | Proxy directo de popularidad del género |
| Colaborativa | ~200 artistas por género | SVD truncada sobre la matriz género×artista con TF-IDF: 64 dimensiones latentes |
| Perfil | Last.fm, Spotify | Tus artistas → cobertura ponderada de cada género |

El mapa de Every Noise está congelado desde el 19-11-2023 (Glenn McDonald dejó Spotify), lo
cual es irrelevante aquí: los géneros raros no caducan.

## El modelo

Regresión bayesiana lineal con Thompson Sampling.

Con una recomendación por semana tendrás unas 50 observaciones explícitas al año. Con esos
datos una red neuronal memoriza en vez de generalizar. Un modelo lineal con posterior
explícito da tres cosas que aquí importan más que la capacidad:

1. **Cuantifica su incertidumbre**, así que sabe cuándo está adivinando.
2. **Thompson Sampling**: en vez de elegir la media predictiva más alta, muestrea pesos del
   posterior y elige el mejor según esa muestra. Cuando el modelo está seguro explota; cuando
   no, explora. La exploración sale de la incertidumbre, sin epsilon que ajustar.
3. **Es interpretable**: los pesos dicen qué dimensiones del sonido te gustan.

La selección semanal combina utilidad esperada + rareza + novedad (distancia a lo que ya
escuchas), con exclusión dura de lo ya conocido, calificado o recomendado.

## Uso

```bash
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -e .

sonda init
sonda sync map               # 6.291 géneros
sonda sync artists           # artistas por género (~75 min, reanudable)
sonda auth lastfm --user TU_USUARIO --key TU_API_KEY
sonda import lastfm
sonda build
sonda profile                # qué dice tu historial que ya escuchas
sonda next                   # el género de la semana
sonda rate "hardvapour" 0.8 --note "sorprendentemente bueno"
```

## El ciclo semanal

```bash
sonda run-week            # elige género, arma playlists, escribe el dossier y notifica
sonda week                # qué toca esta semana
sonda history             # semanas anteriores y cómo las calificaste
```

`run-week` es idempotente: si la semana ya tiene género, no hace nada.

### Automatización

```bash
sonda schedule install    # lunes 9:00, con reintentos lunes 19:00 y martes 13:00
sonda schedule status
```

Usa `StartCalendarInterval` de launchd, no un intervalo: si el Mac está dormido a la hora
prevista, launchd lanza el trabajo al despertar en vez de perder la semana. Los reintentos
existen porque el proyecto puede vivir en un disco externo que no siempre está montado.

### App nativa

```bash
sonda app install         # compila Sonda.app y la instala en ~/Applications
```

Aplicación SwiftUI en la barra de menús, compilada con SwiftPM sin Xcode. Muestra el género
de la semana teñido con el color que Every Noise le asigna, las métricas del modelo, enlaces
a ambas playlists y al dossier, y los botones de calificación. No duplica lógica: consulta al
CLI por JSON.

## El dossier

Cada semana Claude escribe un dossier del género vía Agent SDK (sesión de Claude Code, sin
API key). Recibe únicamente datos verificados —artistas reales del género con sus oyentes y
etiquetas de Last.fm, las métricas del modelo, las calificaciones previas— y tiene prohibido
inventar fechas, discografías o historia. Un dossier con datos falsos es peor que no tener
dossier: envenena la confianza en todo el sistema.

## Notas sobre las APIs (verificado en septiembre de 2026)

Endpoints caídos para aplicaciones nuevas, todos rodeados:

| Endpoint | Estado | Alternativa usada |
|---|---|---|
| `audio-features`, `audio-analysis` | muerto desde nov-2024 | geometría de Every Noise + SVD |
| `recommendations`, `related-artists` | muerto desde nov-2024 | modelo propio |
| `/artists/{id}/top-tracks` | 403 | `/search` con filtro `artist:` |
| `/playlists/{id}/tracks` | deprecado feb-2026 | `/playlists/{id}/items` |
| `/users/{id}/playlists` (crear) | cambiado | `/me/playlists` |
| YouTube Music OAuth | 400 en el endpoint interno | cabeceras del navegador |

Datos y credenciales en `~/.sonda/` (`secrets.json` con permisos 600). Nada de secretos en el repo.
