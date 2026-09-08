# Contribuir a sonda

Gracias por el interés. Las ideas más bienvenidas son las que hacen las recomendaciones
**más raras y más certeras**.

## Qué ayuda más

- **Mejores features de género.** El espacio actual son 5 dimensiones geométricas, 1 de rareza
  y 64 latentes. Fuentes como MusicBrainz, ListenBrainz o los dumps congelados de AcousticBrainz
  (7,5 millones de grabaciones, disponibles aunque el proyecto cerró en 2022) podrían añadir
  descriptores reales de audio.
- **Estrategias de exploración.** Thompson Sampling sobre un modelo lineal es un punto de
  partida, no el final.
- **Otras plataformas.** Apple Music, Tidal, Bandcamp.
- **Localización.** El sistema funciona en cualquier idioma; los informes se generan en español.

## Reglas del proyecto

**1. Verifica las APIs externas contra su documentación actual, nunca de memoria.**
La mitad del trabajo de este repositorio fue rodear endpoints que murieron sin aviso. Si tu
cambio toca Spotify, Last.fm o YouTube Music, comprueba el endpoint en vivo y di en el PR qué
comprobaste.

**2. Simplicidad.** El código mínimo que resuelve el problema. Sin abstracciones para un solo
uso, sin configurabilidad que nadie pidió.

**3. Los comentarios explican el porqué, no el qué.** Especialmente cuando algo parece raro:
casi siempre es porque la alternativa obvia falla por una razón concreta que merece quedar
escrita.

**4. Nada de secretos en el repositorio.** Las credenciales viven en `~/.sonda/secrets.json`
con permisos 600.

## Antes de abrir un PR

```bash
uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/python -m ruff check sonda tests
.venv/bin/python -m pytest tests
```

Ambos corren también en CI, en macOS.

## Sobre el scraping

El ingest de Every Noise at Once está limitado en velocidad y cacheado en disco. Si trabajas
sobre esa parte, mantén las pausas entre peticiones y usa la caché local en vez de volver a
descargar. El sitio es un archivo histórico mantenido por nadie: no lo castiguemos.
