"""Render the compact Chinese architecture figure for the 8 x 8 experiment."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import font_manager
from matplotlib import pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs/research/array8-first/array-architecture.png"
INK, TEAL, LINE = "#183746", "#176a70", "#647d85"
EDGE, FILL, PAPER = "#bad0d2", "#edf5f4", "#ffffff"


def draw():
    # Physical dimensions match a single-column A4 report at 100% scale.
    width, height = 178, 72
    fig = plt.figure(figsize=(width / 25.4, height / 25.4), facecolor=PAPER)
    ax = fig.add_axes((0, 0, 1, 1), xlim=(0, width), ylim=(0, height))
    ax.axis("off")
    installed = {font.name for font in font_manager.fontManager.ttflist}
    family = next((s for s in ("PingFang SC", "Noto Sans CJK SC", "Hiragino Sans GB", "Microsoft YaHei") if s in installed), None)
    if family is None:
        raise RuntimeError("Install a Chinese font such as Noto Sans CJK SC before rendering.")

    def text(x, y, s, size=8.6, color=INK, bold=False, ha="center"):
        return ax.text(x, y, s, va="center", ha=ha, color=color, family=family,
                       fontsize=size, weight="bold" if bold else "normal", zorder=5)

    def box(x1, x2, y1, y2, color=FILL, modeled=False):
        ax.add_patch(FancyBboxPatch((x1, y1), x2-x1, y2-y1,
                                    boxstyle="round,pad=0,rounding_size=1.2", linewidth=.75,
                                    edgecolor=EDGE if not modeled else "#87999e",
                                    linestyle=(0, (3, 2)) if modeled else "solid",
                                    facecolor=color if not modeled else "#fafbfb"))

    def path(x, y, xx, yy):
        ax.add_patch(FancyArrowPatch((x, y), (xx, yy), shrinkA=0, shrinkB=0,
                                     arrowstyle="-|>", color=TEAL, mutation_scale=7, linewidth=.95))

    def identity(y, title, sub):
        text(.6, y+2.1, title, size=10.2, color=TEAL, bold=True, ha="left")
        text(.6, y-2.3, sub, size=8.05, ha="left")

    for y in [51.5, 30.4]:
        ax.plot((.6, 177.5), (y, y), color="#dce6e6", lw=.7)

    # Two inputs drive each physical output. Align arrow tips to the two input nets.
    identity(62.5, "显示", "PWM")
    box(22.5, 64.2, 63.4, 70.0)
    text(43.35, 66.7, "帧锁存 · 分行错相 PWM")
    box(22.5, 64.2, 54.7, 61.3)
    text(43.35, 58, "共享电流参考")
    box(75.4, 123.1, 55.7, 69.2)
    text(99.25, 65.1, "64 个五管恒流像素", bold=True)
    text(99.25, 59.9, "使能控制开关，偏置设定电流", size=8.0)
    path(64.3, 66.7, 75.1, 65.8)
    path(64.3, 58, 75.1, 59.1)
    path(123.3, 62.5, 130.7, 62.5)
    box(131, 177.3, 55.7, 69.2)
    text(154.15, 65.1, "64 路 LED 电流")
    text(154.15, 59.9, "逐像素积分最低灰阶电荷", size=8.1)

    identity(41.0, "MicroLED", "通信 B")
    box(22.5, 64.2, 42.0, 48.6)
    text(43.35, 45.3, "64 路 NRZ 数据")
    box(22.5, 64.2, 33.3, 39.9)
    text(43.35, 36.6, "VIN、VDD、VLED、VREF", size=8.15)
    box(75.4, 123.1, 34.25, 47.8)
    text(99.25, 43.6, "46 管电流转向驱动 × 64", bold=True)
    text(99.25, 38.4, "四条供电与参考轨共用", size=8.1)
    path(64.3, 45.3, 75.1, 44.4)
    path(64.3, 36.6, 75.1, 37.7)
    path(123.3, 41, 130.7, 41)
    box(131, 177.3, 34.25, 47.8, modeled=True)
    text(154.15, 43.6, "光学 τ = 200 ps → 接收 1 GHz", size=8.25)
    text(154.15, 38.4, "逐通道眼图与判决余量", size=8.1)

    identity(17.9, "VCSEL", "850 nm")
    box(22.5, 64.2, 19.1, 26.9)
    text(43.35, 23.0, "GDS 激光电源与回流")
    box(75.4, 123.1, 19.1, 26.9)
    text(99.25, 23.0, "64 套驱动 · 晶体管直流", bold=True)
    box(131, 177.3, 19.1, 26.9)
    text(154.15, 23.0, "逐路检查 3 / 7 mA")
    path(64.3, 23, 75.1, 23)
    path(123.3, 23, 130.7, 23)

    box(22.5, 64.2, 8.25, 16.05)
    text(43.35, 12.15, "单通道晶体管瞬态波形")
    box(75.4, 123.1, 8.25, 16.05, modeled=True)
    text(99.25, 12.15, "64 路码型重放 · 光串扰矩阵", size=8.35)
    box(131, 177.3, 8.25, 16.05, modeled=True)
    text(154.15, 12.15, "接收 5 GHz · 逐路判决")
    path(64.3, 12.15, 75.1, 12.15)
    path(123.3, 12.15, 130.7, 12.15)

    text(177.1, 2.7, "虚线框为光学与接收模型。VCSEL 两条路径分别计算。", size=7.8, color=LINE, ha="right")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT, dpi=240, facecolor=PAPER)
    plt.close(fig)


if __name__ == "__main__":
    draw()
