"""Quick matplotlib preview of tools/build/geom.json (+ routes.json if present). System python."""
import json, os, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle, Polygon, Circle

HERE = os.path.dirname(os.path.abspath(__file__))
B = os.path.join(HERE, "build")
g = json.load(open(os.path.join(B, "geom.json")))
routes = json.load(open(os.path.join(B, "routes.json"))) if os.path.exists(os.path.join(B, "routes.json")) else None
win = [float(v) for v in sys.argv[2].split(",")] if len(sys.argv) > 2 else [-8, -3, g["W"] + 4, g["H"] + 8]
out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(B, "view.png")
layers = sys.argv[3].split(",") if len(sys.argv) > 3 else ["F", "B", "In2"]
scale = 14 if (win[2] - win[0]) > 60 else 40
fig, ax = plt.subplots(figsize=((win[2] - win[0]) * scale / 100, (win[3] - win[1]) * scale / 100), dpi=100)
ax.add_patch(Polygon(g["outline"], closed=True, fill=True, fc="#f4f7f4", ec="k", lw=1.2))
for c in g["courtyards"]:
    for p in c["polys"]:
        ax.add_patch(Polygon(p, closed=True, fill=False, ec="#c0c", lw=0.5))
for p in g["pads"]:
    col = "#888" if p["kind"] == "npth" else ("#c33" if p["net"] == "GND" else "#d90" if p["kind"] == "pth" else "#39c")
    if p["round"]:
        ax.add_patch(Circle((p["x"], p["y"]), (min(p["x1"] - p["x0"], p["y1"] - p["y0"])) / 2, fc=col, ec="none", alpha=.8))
    else:
        ax.add_patch(Rectangle((p["x0"], p["y0"]), p["x1"] - p["x0"], p["y1"] - p["y0"], fc=col, ec="none", alpha=.8))
if routes:
    colmap = {"F": "#d00", "B": "#06c", "In2": "#0a0", "In1": "#990"}
    for t in routes["tracks"]:
        if t["layer"] in layers:
            ax.plot([t["x1"], t["x2"]], [t["y1"], t["y2"]], color=colmap[t["layer"]], lw=max(0.6, t["w"] * scale * 0.72 / 2), alpha=.75,
                    solid_capstyle="round")
    for v in routes["vias"]:
        ax.add_patch(Circle((v["x"], v["y"]), 0.3, fc="#222", ec="none"))
    for f in routes.get("failed", []):
        ax.plot([f["x1"], f["x2"]], [f["y1"], f["y2"]], color="#f0f", lw=1.5, ls="--")
for c in g["courtyards"]:
    ax.text(c["x"], c["y"], c["ref"], fontsize=5 if scale < 20 else 9, ha="center", va="center", color="#000")
ax.set_xlim(win[0], win[2]); ax.set_ylim(win[3], win[1]); ax.set_aspect("equal")
ax.grid(True, lw=0.2); ax.tick_params(labelsize=6)
fig.tight_layout(); fig.savefig(out)
print(out)
