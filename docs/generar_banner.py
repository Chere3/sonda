"""Banner 1600x900 para foro de Discord.

Zona segura: todo el contenido crítico dentro del 4:3 central (x de 0.125 a 0.875), que es
lo que sobrevive al recorte de la vista de galería.
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from sonda.db import connect

W, H = 1600, 900
BG = "#0b0e14"; FG = "#f0f6fc"; MUTED = "#9198a1"; ACC = "#ff4d7d"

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

# el mapa ocupa la mitad derecha del lienzo
ax.scatter(0.42 + nx*0.62, 0.06 + ny*0.88, c=cols, s=(size-95)*1.6,
           alpha=0.62, linewidths=0, zorder=1)

# velo horizontal: opaco a la izquierda (texto), transparente a la derecha (mapa)
grad = np.linspace(0, 1, 720).reshape(1, -1)
veil = np.zeros((2, 720, 4))
veil[..., :3] = 0.043
veil[..., 3] = np.clip(1.16 - grad*1.75, 0, 1)
ax.imshow(veil, extent=[0, 1, 0, 1], aspect="auto", zorder=2, interpolation="bilinear")

# --- texto, mitad izquierda, dentro de la zona segura ---
x0 = 0.145
ax.text(x0, 0.775, "sonda", color=FG, fontsize=82, fontweight="bold", va="center", zorder=6)
ax.plot([x0+0.004, x0+0.004], [0.44, 0.635], color=ACC, lw=4, zorder=6, solid_capstyle="round")
ax.text(x0+0.035, 0.598, "Un género musical nuevo", color=FG, fontsize=27, va="center", zorder=6)
ax.text(x0+0.035, 0.538, "cada semana, elegido por un", color=FG, fontsize=27, va="center", zorder=6)
ax.text(x0+0.035, 0.478, "modelo que sabe lo que no sabe.", color=FG, fontsize=27, va="center", zorder=6)

ax.text(x0, 0.355, "6.291 GÉNEROS   ·   70 DIMENSIONES", color=MUTED, fontsize=13.5,
        fontweight="bold", va="center", zorder=6)
ax.text(x0, 0.305, "REGRESIÓN BAYESIANA + THOMPSON SAMPLING", color=MUTED, fontsize=13.5,
        fontweight="bold", va="center", zorder=6)

ax.text(x0, 0.205, "Predijo +0.22 ± 0.60.  Le puse +0.6.", color=FG, fontsize=16, va="center", zorder=6)
ax.text(x0, 0.135, "github.com/Chere3/sonda", color=ACC, fontsize=17, fontweight="bold",
        va="center", zorder=6)

fig.savefig("docs/img/banner-discord.png", dpi=100, facecolor=BG)
print("ok")
