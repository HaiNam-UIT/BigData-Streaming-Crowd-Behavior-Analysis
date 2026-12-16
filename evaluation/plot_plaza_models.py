"""Draw the paired seven-camera benchmark from aggregated metrics."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from evaluation.benchmark_plaza_models import CAMERAS, MODELS, OUT


def vi(x, decimals=2):
    return f"{x:.{decimals}f}".replace(".", ",")


def plot(report, output):
    names = ["YOLO11n", "YOLO11s", "YOLO26n"]
    colors = ["#1d5192", "#b0491b", "#087366"]
    ink, muted = "#112f45", "#405c73"
    rows = [report["models"][m] for m in MODELS]
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "text.color": ink,
                         "ytick.color": ink, "xtick.color": muted})
    fig = plt.figure(figsize=(13.5, 7.6), facecolor="#f8fafb")
    fig.text(.055, .93, "So sánh ba mô hình đếm người tại Plaza", weight="bold", fontsize=20)
    fig.text(.055, .882, "7 camera   /   Cùng ảnh đầu vào, vùng đếm và ByteTrack   /   Ngưỡng 0,30   /   RTX 3050 Ti",
             color=muted, fontsize=11)
    for j, (label, color) in enumerate(zip(names, colors)):
        fig.text(.63+.112*j, .93, "●  "+label, color=color, weight="bold", fontsize=12)

    def panel(pos, title, subtitle):
        ax = fig.add_axes(pos, facecolor="none")
        ax.text(0, 1.18, title, transform=ax.transAxes, weight="bold", fontsize=13)
        ax.text(0, 1.069, subtitle, transform=ax.transAxes, color=muted, fontsize=10)
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.tick_params(length=0)
        ax.set_axisbelow(True)
        return ax

    def bars(ax, values, labels, decimals, target=None):
        order = np.arange(len(values))
        ax.barh(order, values, height=.55, color=colors)
        ax.set_yticks(order, labels)
        ax.invert_yaxis()
        ax.set_xticks([])
        cap = max([*values, target or 0]) * 1.25
        ax.set_xlim(0, cap)
        for i, v in enumerate(values):
            ax.text(v+cap*.018, i, vi(v, decimals), va="center", weight="bold")
        if target:
            ax.axvline(target, color=muted, lw=1.2, ls="--", zorder=3)
            ax.axvline(target, color="white", lw=.8, ls=":", zorder=4)

    for i, (scope, title, subtitle) in enumerate([
            ("test", "Kiểm thử · 115 ảnh", "MAE sau tracking, người/ảnh  ↓"),
            ("dense", "Cảnh đông · 16 ảnh", "MAE trên tập chỉnh ngưỡng  ↓"),
            ("speed", "Tốc độ detector · FP16", "Ảnh/giây  ↑     Vạch đứt ở 70 ảnh/giây")]):
        ax = panel([.086+i*.32, .55, .223, .22], title, subtitle)
        if scope == "speed":
            bars(ax, [r["speed"]["16"]["fps"] for r in rows], names, 1, 70)
        else:
            bars(ax, [r["counts"]["ALL"][scope]["tracked"]["mae"] for r in rows], names, 3)
    ax = panel([.086, .135, .86, .265], "Sai số đếm theo camera",
               "MAE sau tracking, người/ảnh  ↓     Tổng hợp cả 30 ảnh mỗi camera, gồm tập chỉnh ngưỡng và kiểm thử")
    x = np.arange(len(CAMERAS))
    for j, row in enumerate(rows):
        heights = [row["counts"][c]["all"]["tracked"]["mae"] for c in CAMERAS]
        rects = ax.bar(x+(j-1)*.25, heights, width=.225, color=colors[j])
        ax.bar_label(rects, labels=[vi(v) for v in heights], fontsize=9, padding=3)
    ax.set_xticks(x, CAMERAS)
    ax.set_yticks([])
    ax.set_xlim(-.55, 6.55)
    ax.margins(y=.15)
    ax.tick_params(pad=8)
    fig.text(.055, .04, "Tốc độ đo trên lô 7 ảnh có sẵn trong bộ nhớ. Chưa tính đọc video, mạng, tracking, Kafka, Spark hoặc lưu trữ.",
             fontsize=10, color=muted)
    fig.savefig(output, dpi=130)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, default=OUT/"summary.json")
    parser.add_argument("--out", type=Path, default=OUT/"summary.png")
    args = parser.parse_args()
    plot(json.loads(args.report.read_text(encoding="utf8")), args.out)
