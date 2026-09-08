"""Parseo del HTML de Every Noise at Once.

Se prueba contra fragmentos reales del sitio: si Every Noise cambiara su marcado, estos
tests fallan y el ingest deja de dar silenciosamente cero géneros.
"""
from sonda.sources.everynoise import parse_genre_page, parse_map

MAPA = '''<div class=canvas role=main style="width: 1610px; height: 22683px; top: 64px">
<div id=item1 preview_url="https://p.scdn.co/mp3-preview/abc" class="genre scanme" scan=true
 style="color: #ad8907; top: 4997px; left: 783px; font-size: 160%" role=button tabindex=0
 onclick="playx(&quot;1V6gIisPpYqgFeWbMLI0bA&quot;, &quot;pop&quot;, this);"
 title="e.g. Demi Lovato &quot;Heart Attack&quot;">pop<a class=navlink href="engenremap-pop.html">&raquo;</a></div>
<div id=item2 preview_url="https://p.scdn.co/mp3-preview/def" class="genre scanme" scan=true
 style="color: #0a1b2c; top: 100px; left: 50px; font-size: 100%" role=button tabindex=0
 onclick="playx(&quot;xyz&quot;, &quot;mallsoft&quot;, this);"
 title="e.g. Cat System Corp. &quot;Palm Mall&quot;">mallsoft<a class=navlink href="engenremap-mallsoft.html">&raquo;</a></div>'''

PAGINA_GENERO = '''<div id=item1 preview_url="https://p.scdn.co/mp3-preview/ghi" class="genre scanme" scan=true
 style="color: #95a3cc; top: 105px; left: 984px; font-size: 160%" role=button tabindex=0
 onclick="playx(&quot;65r94rVdiMwqXyQFEr3tqT&quot;, &quot;Home&quot;, this);"
 title="e.g. Home &quot;Resonance&quot;">Home<a class=navlink href="artistprofile.html?id=2exebQUDoIoT0dXA8BcN1P">&raquo;</a></div>
<div id=item2 class="genre scanme" scan=true
 style="color: #95a3cc; top: 200px; left: 300px; font-size: 120%" role=button tabindex=0
 title="volver">Home<a class=navlink href="engenremap-vaporwave.html">&raquo;</a></div>'''


def test_parse_map_extrae_geometria_y_color():
    generos = parse_map(MAPA)
    assert [g.name for g in generos] == ["pop", "mallsoft"]

    pop = generos[0]
    assert pop.slug == "pop"
    assert (pop.x, pop.y) == (783.0, 4997.0)
    assert (pop.r, pop.g, pop.b) == (0xAD, 0x89, 0x07)
    assert pop.font_size == 160.0
    assert pop.example_track == "1V6gIisPpYqgFeWbMLI0bA"
    assert pop.preview_url.endswith("/abc")


def test_parse_map_maneja_colores_oscuros():
    """Un color como #0a1b2c no debe romper la conversión hexadecimal."""
    mallsoft = parse_map(MAPA)[1]
    assert (mallsoft.r, mallsoft.g, mallsoft.b) == (10, 27, 44)


def test_parse_genre_page_solo_devuelve_artistas():
    """Los enlaces de navegación a otros géneros no son artistas."""
    artistas = parse_genre_page(PAGINA_GENERO)
    assert len(artistas) == 1
    assert artistas[0].name == "Home"
    assert artistas[0].spotify_id == "2exebQUDoIoT0dXA8BcN1P"
    assert artistas[0].rank == 1
