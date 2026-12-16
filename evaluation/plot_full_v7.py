"""Plot synchronized 10-second occupancy and the original GD1 sample metrics."""
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter
import numpy as np
import pandas as pd

from evaluation.verify_full_v7 import BASE, CAMERAS, OUT

INK = "#142e45"
MODELS = [("yolo11n", "YOLO11n", "#956445", BASE), ("v7", "YOLO26n V7", "#006e78", OUT / "series")]


def main():
    report = json.loads((OUT / "report.json").read_bytes())
    plt.rcParams.update({"font.size": 11, "text.color": INK, "axes.labelcolor": INK,
                         "xtick.color": INK, "ytick.color": INK, "axes.titlecolor": INK,
                         "axes.titleweight": "bold", "font.family": "DejaVu Sans"})
    fig = plt.figure(figsize=(13, 8.2), facecolor="white")
    gs = fig.add_gridspec(2, 2, left=.08, right=.97, bottom=.16, top=.82,
                          wspace=.24, hspace=.56, height_ratios=[1.12, 1])
    top, left, right = fig.add_subplot(gs[0, :]), fig.add_subplot(gs[1, 0]), fig.add_subplot(gs[1, 1])
    fig.text(.08, .94, "Plaza   /   YOLO26n V7 và YOLO11n trên 7 camera", fontsize=19, weight="bold")
    fig.text(.08, .895, "Cùng 7 video, cùng cách hợp nhất theo vị trí và cùng nhãn GD1", fontsize=12)
    for ax in (top, left, right):
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0, pad=7)
        ax.grid(axis="y", color="#dbe6ef", linewidth=.8)
        ax.set_axisbelow(True)
    for index, (key, name, color, path) in enumerate(MODELS):
        df = pd.read_csv(path / "zones_10s.csv")
        series = df.groupby("start_tick").occupancy.sum(min_count=7)
        top.plot((series.index+50)/600, series, color=color, lw=1.9, label=name)
        metrics = report["gd1"][key]["per_camera"]
        for ax, field in [(left, "mae"), (right, "f1")]:
            values = [metrics[c][field] for c in CAMERAS]
            ax.bar(np.arange(7)+(index-.5)*.34, values, width=.32, color=color)
    for ax in (left, right):
        ax.set_xticks(np.arange(7), [c[-2:] for c in CAMERAS])
        ax.set_xlabel("Camera", labelpad=7)
    top.set_title("Số người trung bình sau hợp nhất mỗi 10 giây", loc="left", pad=12)
    top.set_xlim(0, 35)
    top.set_ylim(bottom=0)
    top.set_xlabel("Thời gian phát (phút)")
    top.legend(frameon=False, ncol=2, loc="upper right", bbox_to_anchor=(1.01, 1.24))
    left.set_title("Sai số đếm MAE (người)  ·  thấp hơn tốt hơn", loc="left", fontsize=12, pad=12)
    right.set_title("F1 qua vạch  ·  cao hơn tốt hơn", loc="left", fontsize=12, pad=12)
    right.set_ylim(0, 1)
    right.yaxis.set_major_formatter(PercentFormatter(xmax=1))
    fig.text(.08, .059, "Biểu đồ trên bỏ trống cửa sổ thiếu hình CAM07 và phần cuối chưa đủ 10 giây.", fontsize=10)
    fig.text(.08, .029, "Hai biểu đồ dưới dùng 30 ảnh và 3 clip mỗi camera, gồm cả mẫu hiệu chỉnh. Nhãn video chờ kiểm chứng độc lập.", fontsize=10)
    fig.savefig(OUT / "comparison.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    main()
