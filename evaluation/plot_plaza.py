"""Draw a metric site plan from calibrated camera centres, axes and landmark observations."""

import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import numpy as np

from evaluation.check_plaza_calibration import check_landmarks
from spatial.plaza import Camera, ROOT, load_config


def render(output):
    cfg = load_config()
    result = check_landmarks(cfg)
    ink, slate, teal, orange = "#123049", "#46647b", "#007f79", "#b74813"
    fig = plt.figure(figsize=(13, 6.25), facecolor="white")
    fig.text(.06, .91, "PLAZA 01    /    GD4.1", color=teal, weight="bold", size=11)
    fig.text(.06, .83, "Vị trí 7 camera và 25 mốc chung trên mặt sân", color=ink, size=21, weight="bold")
    ax = fig.add_axes([.055, .17, .89, .61])
    ax.set_aspect("equal")
    ax.set_xlim(-13.5, 29)
    ax.set_ylim(-6.5, 13.5)
    ax.set_xticks(np.arange(-9, 28, 3))
    ax.set_yticks(np.arange(-3, 10, 3))
    ax.text(1.018, -.055, "Y (m)", transform=ax.transAxes, va="center", color=slate)
    ax.set_ylabel("X (m)", loc="top", rotation=0, labelpad=-13, color=slate)
    ax.tick_params(colors=slate, length=0, pad=5)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.add_patch(Rectangle((-9, -3), 36, 12, facecolor="#edf6f7", edgecolor="#91b4bc", lw=1))
    for y in range(-9, 28, 3):
        ax.plot([y, y], [-3, 9], color="#d1e5e8", lw=.8)
    for x in range(-3, 10, 3):
        ax.plot([-9, 27], [x, x], color="#d1e5e8", lw=.8)
    for label, mark in result["landmarks"].items():
        x, y = mark["center_m"]
        ax.scatter(y, x, color=teal, s=36, edgecolors="white", zorder=4)
        if label in {"P01", "P06", "P09", "P12", "P15", "P21", "P25"}:
            ax.annotate(label, (y, x), xytext=(6, 3), textcoords="offset points", color=teal, fontsize=8)
    offsets = [(-2.7, 2.65), (0, -1.15), (0, 1.2), (1.4, 2.65), (0, -1.15), (0, -1.15), (2.4, .05)]
    for (name, params), (dy, dx) in zip(cfg["cameras"].items(), offsets):
        cam = Camera(params)
        x, y = cam.center[:2]
        vx, vy = cam.R[2, :2] / np.linalg.norm(cam.R[2, :2])
        ax.annotate("", (y + 3*vy, x + 3*vx), (y, x),
                    arrowprops=dict(arrowstyle="-|>", color=orange, lw=1.8, mutation_scale=14))
        if name in ("CAM01", "CAM04"):
            ax.text(y + 3*vy + .15, x + 3*vx - .2, name[-2:], color=orange, size=8)
        ax.scatter(y, x, s=67, edgecolors="white", color=ink, zorder=5)
        ax.annotate(name, (y, x), xytext=(y+dy, x+dx), va="center", ha="center",
                    weight="bold", fontsize=10, color=ink,
                    arrowprops=dict(arrowstyle="-", color=slate) if name in ("CAM01", "CAM04") else None)
    fig.text(.06, .065, "●  Tâm camera", color=ink, weight="bold")
    fig.text(.235, .065, "→  Hướng nhìn", color=orange, weight="bold")
    fig.text(.41, .065, "●  Mốc đối chiếu", color=teal, weight="bold")
    fig.text(.94, .065, "Lưới WILDTRACK  ·  36 × 12 m  ·  Mỗi ô 3 m", color=slate, ha="right")
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "artifacts/runs/gd41/map.png")
    render(parser.parse_args().out)
