"""Render site/og-rsa-2048.png (1200x630) for site/rsa-2048.html.

    python -I tools/og/rsa2048_og.py

Uses matplotlib. Fonts: Georgia and Consolas when present (Windows), else matplotlib defaults.
"""
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "site", "og-rsa-2048.png")
BG, INK, MUTED, ACCENT, LINE, OPEN = "#f6f4ee", "#191b1f", "#555b66", "#1f6f5c", "#dcd8cd", "#8a5f00"


def font(path, fallback):
    return font_manager.FontProperties(fname=path) if os.path.exists(path) else font_manager.FontProperties(family=fallback)


F = "C:/Windows/Fonts/"
SERIF_B = font(F + "georgiab.ttf", "serif")
SERIF_I = font(F + "georgiai.ttf", "serif")
MONO = font(F + "consola.ttf", "monospace")
MONO_B = font(F + "consolab.ttf", "monospace")
SANS = font(F + "segoeui.ttf", "sans-serif")

with open(os.path.join(ROOT, "data", "rsa2048.json"), encoding="utf-8") as f:
    N = json.load(f)["modulus"]

fig = plt.figure(figsize=(12, 6.3), dpi=100)
fig.patch.set_facecolor(BG)
ax = fig.add_axes([0, 0, 1, 1])
ax.set_xlim(0, 1200)
ax.set_ylim(630, 0)
ax.axis("off")

for y in range(32, 630, 32):  # ledger rules
    ax.plot([0, 1200], [y, y], color=ACCENT, alpha=0.06, lw=1)

# brand mark
ax.add_patch(FancyBboxPatch((72, 58), 40, 40, boxstyle="round,pad=0,rounding_size=9", fc=ACCENT, ec="none"))
for x in (83, 89, 95, 101):
    ax.plot([x, x], [68, 88], color=BG, lw=3, solid_capstyle="round")
ax.plot([78, 106], [83, 73], color=BG, lw=3, solid_capstyle="round")
ax.text(126, 79, "Fairtally", fontproperties=SERIF_B, fontsize=26, color=INK, va="center")
ax.text(1128, 79, "RSA-2048 CHECKER", fontproperties=MONO_B, fontsize=15, color=ACCENT, va="center", ha="right")

ax.text(72, 210, "Is RSA-2048 broken?", fontproperties=SERIF_B, fontsize=66, color=INK, va="center")
ax.text(72, 300, "Paste the factors. Check it in one second.", fontproperties=SERIF_I, fontsize=36, color=ACCENT, va="center")

# the number, faded, with the check
ax.add_patch(FancyBboxPatch((72, 362), 1056, 136, boxstyle="round,pad=0,rounding_size=14", fc="#ffffff", ec=LINE, lw=1.5, zorder=3))
for i, row in enumerate([N[0:70], N[70:140], N[140:188] + "..."]):
    ax.text(96, 392 + i * 32, row, fontproperties=MONO, fontsize=15.5, color=MUTED, alpha=0.75 - i * 0.22, va="center", zorder=4)
ax.text(1104, 470, "p \u00d7 q = N ?", fontproperties=MONO_B, fontsize=24, color=OPEN, va="center", ha="right", zorder=4)

ax.text(72, 560, "fairtallylabs.com/rsa-2048.html", fontproperties=MONO_B, fontsize=22, color=INK, va="center")
ax.text(1128, 560, "Runs in your browser. Nothing is sent.", fontproperties=SANS, fontsize=17, color=MUTED, va="center", ha="right")

fig.savefig(OUT, dpi=100, facecolor=BG)
print("wrote", OUT)
