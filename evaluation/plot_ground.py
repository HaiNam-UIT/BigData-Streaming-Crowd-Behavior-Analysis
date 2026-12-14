"""Draw a synchronised trajectory snapshot and zone intersections for GD4.2."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
import numpy as np
import pandas as pd

from spatial.plaza import BOUNDS, CAMERAS, ROOT

INK = "#142e45"
COLORS = ["#b52a51", "#6442af", "#00756b", "#974114", "#125acb", "#71143f", "#283649"]


def plot(run, out, tick):
    report = json.loads((run/"report.json").read_text(encoding="utf8"))
    if not 0 <= tick < report["ticks"]:
        raise ValueError("Tick outside session")
    zones = np.load(run/"masks.npz")["zones"]
    counts = np.array([i.bit_count() for i in range(128)])[zones]
    plt.rcParams.update({"text.color": INK, "axes.labelcolor": INK, "xtick.color": INK,
                         "ytick.color": INK, "axes.titleweight": "bold", "font.size": 10})
    fig = plt.figure(figsize=(15, 5.6), facecolor="white")
    ax = fig.add_axes([.048, .23, .595, .57])
    x0, x1, y0, y1 = BOUNDS
    palette = ["#f0f3f7", "#e2f1f0", "#bce3dd", "#8acfc8", "#5cbab7", "#389aa3",
               "#217785", "#165369"][:counts.max()+1]
    ax.imshow(counts, origin="lower", extent=(y0, y1, x0, x1), interpolation="nearest",
              cmap=ListedColormap(palette), vmin=-.5, vmax=counts.max()+.5)
    labels = []
    total = 0
    for name, color, marker in zip(CAMERAS, COLORS, "o^sDPXv", strict=True):
        df = pd.read_parquet(run/f"{name}.parquet", columns=["tick", "track_id", "zone_id", "x_m", "y_m"],
                             filters=[("tick", ">=", tick-20), ("tick", "<=", tick)])
        df = df[df.zone_id.notna()].dropna()
        current = df[df.tick == tick]
        total += len(current)
        for tid in current.track_id:
            path = df[df.track_id == tid]
            gaps = np.where(np.diff(path.tick) != 1)[0]
            if len(gaps):
                path = path.iloc[gaps[-1]+1:]
            ax.plot(path.y_m, path.x_m, color=color, lw=1.3, alpha=.85)
        missing = tick in report["cameras"][name]["missing_ticks"]
        labels.append(ax.scatter(current.y_m, current.x_m, color=color, marker=marker,
                                 s=66, edgecolors="white", linewidths=1, zorder=3,
                                 label=f"{name}  " + ("thiếu" if missing else str(len(current)))))
    ax.set(xticks=np.arange(y0, y1+1, 3), yticks=np.arange(x0, x1+1, 3), ylabel="X (m)")
    ax.set_xlabel("Y (m)", loc="right")
    ax.grid(color="white", alpha=.5, lw=.7)
    ax.legend(handles=labels, ncol=7, loc="upper center", bbox_to_anchor=(.5, 1.12),
              columnspacing=1.25, handletextpad=.15, frameon=False, fontsize=9)
    fig.text(.048, .932, "Điểm chân trong vùng đếm", fontsize=17, weight="bold")
    fig.text(.048, .87, f"Phút {tick//600:02d}:{tick%600/10:04.1f}   /   {total} quan sát từ 7 camera"
             "   /   Nét màu là quỹ đạo trong tối đa 2 giây gần nhất", fontsize=11)
    fig.text(.048, .16, "Số vùng đếm cùng phủ một ô", fontsize=10)
    for i, col in enumerate(palette):
        fig.text(.206+.024*i, .16, str(i), bbox=dict(facecolor=col, edgecolor="none", pad=5))
    fig.text(.048, .047, "Một người có thể xuất hiện ở nhiều camera. Mỗi ký hiệu là một quan sát riêng.",
             color="#476078", fontsize=10)
    hm = fig.add_axes([.685, .15, .296, .62])
    hm.set_title("Diện tích giao nhau (m²)", fontsize=15, pad=39, color=INK)
    matrix = np.full((7, 7), np.nan)
    for pair, value in report["zones"]["pairs_m2"].items():
        a, b = map(CAMERAS.index, pair.split("-"))
        matrix[a, b] = matrix[b, a] = value
    hm.imshow(matrix, cmap="BuGn", vmin=0, vmax=85)
    short = [c[-2:] for c in CAMERAS]
    hm.set(xticks=range(7), yticks=range(7), xticklabels=short, yticklabels=short)
    hm.xaxis.tick_top()
    for i, j in np.ndindex(matrix.shape):
        v = matrix[i, j]
        hm.text(j, i, "—" if i == j else f"{v:.2f}".replace(".", ",") if v else "0",
                ha="center", va="center", color="white" if v > 50 else INK, fontsize=8)
    for axis in (hm, ax):
        axis.tick_params(length=0, pad=6)
        for s in axis.spines.values():
            s.set_visible(False)
    fig.savefig(out, dpi=130)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=ROOT/"artifacts/runs/gd42")
    parser.add_argument("--tick", type=int, default=4670)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    plot(args.run, args.out, args.tick)
