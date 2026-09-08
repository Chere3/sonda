"""Banner 1600x900 para foro de Discord.

Zona segura: todo el contenido crítico dentro del 4:3 central (x de 0.125 a 0.875), que es
lo que sobrevive al recorte de la vista de galería.

Tipografía: San Francisco, la del sistema de macOS, siguiendo la regla de Apple de usar
SF Pro Display a partir de 20 pt y SF Pro Text por debajo — Text tiene mayor espaciado
entre letras y aperturas más amplias para que el texto pequeño no se cierre.
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager as fm

from sonda.db import connect

W, H = 1600, 900
BG = "#0b0e14"; FG = "#f0f6fc"; MUTED = "#9198a1"; ACC = "#ff4d7d"

FONTS = "/Library/Fonts/SF-Pro-{}.otf"


def sf(variant: str, size: float) -> fm.FontProperties:
    """SF Pro Display para titulares, SF Pro Text para cuerpo, como manda Apple."""
    return fm.FontProperties(fname=FONTS.format(variant), size=size)


DISPLAY_BOLD = lambda s: sf("Display-Bold", s)          # noqa: E731
DISPLAY_REG = lambda s: sf("Display-Regular", s)        # noqa: E731
TEXT_SEMI = lambda s: sf("Text-Semibold", s)            # noqa: E731
TEXT_REG = lambda s: sf("Text-Regular", s)              # noqa: E731

with connect() as c:
    rows = c.execute("SELECT x, y, r, g, b, font_size FROM genres").fetchall()
gx = np.array([r["x"] for r in rows], float); gy = np.array([r["y"] for r in rows], float)
cols = np.array([[r["r"]/255, r["g"]/255, r["b"]/255] for r in rows])
size = np.array([r["font_size"] for r in rows], float)
nx = (gx - gx.min()) / (gx.max() - gx.min())
ny = 1 - (gy - gy.min()) / (gy.max() - gy.min())

fig = plt.figure(figsize=(W/100, H/100), dpi=100, facecolor=BG)
ax = fig.add_axes([0, 0, 1, 1]); ax.set_facecolor(BG)
ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")

ax.scatter(0.42 + nx*0.62, 0.06 + ny*0.88, c=cols, s=(size-95)*1.6,
           alpha=0.62, linewidths=0, zorder=1)

# velo horizontal: opaco a la izquierda (texto), transparente a la derecha (mapa)
grad = np.linspace(0, 1, 720).reshape(1, -1)
veil = np.zeros((2, 720, 4))
veil[..., :3] = 0.043
veil[..., 3] = np.clip(1.16 - grad*1.75, 0, 1)
ax.imshow(veil, extent=[0, 1, 0, 1], aspect="auto", zorder=2, interpolation="bilinear")

x0 = 0.145
ax.text(x0, 0.775, "sonda", color=FG, fontproperties=DISPLAY_BOLD(84), va="center", zorder=6)
ax.plot([x0+0.004, x0+0.004], [0.44, 0.635], color=ACC, lw=4, zorder=6, solid_capstyle="round")
for i, line in enumerate(["Un género musical nuevo",
                          "cada semana, elegido por un",
                          "modelo que sabe lo que no sabe."]):
    ax.text(x0+0.035, 0.598 - i*0.060, line, color=FG,
            fontproperties=DISPLAY_REG(27), va="center", zorder=6)

ax.text(x0, 0.355, "6.291 GÉNEROS   ·   70 DIMENSIONES", color=MUTED,
        fontproperties=TEXT_SEMI(13.5), va="center", zorder=6)
ax.text(x0, 0.305, "REGRESIÓN BAYESIANA + THOMPSON SAMPLING", color=MUTED,
        fontproperties=TEXT_SEMI(13.5), va="center", zorder=6)
ax.text(x0, 0.205, "Predijo +0.22 ± 0.60.  Le puse +0.6.", color=FG,
        fontproperties=TEXT_REG(16.5), va="center", zorder=6)
ax.text(x0, 0.135, "github.com/Chere3/sonda", color=ACC,
        fontproperties=TEXT_SEMI(17), va="center", zorder=6)

fig.savefig("docs/img/banner-discord.png", dpi=100, facecolor=BG)
print("docs/img/banner-discord.png")
