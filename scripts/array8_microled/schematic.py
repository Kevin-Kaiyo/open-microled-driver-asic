"""Draw the logic supply actually used in the explicit 8x8 testbench."""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from bench import ROOT
from figures import chinese_font
from matplotlib.patches import Rectangle


def main():
    plt.rcParams.update(
        {
            "font.family": [chinese_font(), "DejaVu Sans"],
            "font.size": 11,
            "axes.unicode_minus": False,
        }
    )
    fig, ax = plt.subplots(figsize=(11, 3.9), layout="constrained")
    ax.set_xlim(-0.4, 11.4)
    ax.set_ylim(-1.0, 3.85)
    ax.set_aspect("equal")
    ax.axis("off")
    ink = "#123949"
    teal = "#30798c"

    def path(xs, ys):
        ax.plot(xs, ys, color=ink, linewidth=1.6, solid_capstyle="round")

    def ground(x, y):
        path([x - 0.18, x + 0.18], [y, y])
        path([x - 0.12, x + 0.12], [y - 0.065, y - 0.065])
        path([x - 0.065, x + 0.065], [y - 0.13, y - 0.13])

    def resistor(x1, x2, y):
        q = np.linspace(x1, x2, 9)
        path(q, [y] + [y + (0.12 if k % 2 else -0.12) for k in range(1, 8)] + [y])

    def label(x, y, s, **kw):
        ax.text(x, y, s, ha="center", va="center", color=ink, **kw)

    y = 2.45
    ax.add_patch(plt.Circle((0.4, 1.46), 0.31, fill=False, ec=ink, lw=1.6))
    label(0.4, 1.58, "+", fontsize=11)
    label(0.4, 1.32, "−", fontsize=11)
    path([0.4, 0.4, 1.4], [1.77, y, y])
    path([0.4, 0.4], [1.15, 0.12])
    ground(0.4, 0.12)
    label(1.05, 1.48, "3.3 V", fontsize=10)
    resistor(1.4, 2.3, y)
    label(1.85, 2.9, "1 Ω")
    path([2.3, 2.65], [y, y])
    for j in range(4):
        th = np.linspace(np.pi, 0, 28)
        xx = 2.65 + (j + 0.5) * 0.26 + 0.13 * np.cos(th)
        yy = y + 0.27 * np.sin(th)
        path(xx, yy)
    label(3.18, 3.0, "2 nH")
    path([3.69, 10.6], [y, y])
    label(5.85, 2.9, "VDD 共享节点", weight="bold")
    x = 4.6
    ax.scatter([x], [y], s=20, color=ink)
    path([x, x], [y, 1.96])
    yy = np.linspace(1.96, 1.26, 9)
    path([x] + [x + (0.1 if j % 2 else -0.1) for j in range(1, 8)] + [x], yy)
    label(3.98, 1.62, "0.2 Ω", fontsize=10)
    path([x, x], [1.26, 0.92])
    path([x - 0.22, x + 0.22], [0.92, 0.92])
    path([x - 0.22, x + 0.22], [0.79, 0.79])
    path([x, x], [0.79, 0.12])
    ground(x, 0.12)
    label(3.82, 0.86, "100 nF", fontsize=10)
    for xpos, name in [(6.15, "通道 0"), (7.7, "通道 27"), (10.05, "通道 63")]:
        ax.scatter([xpos], [y], s=20, color=ink)
        path([xpos, xpos], [y, 1.55])
        ax.add_patch(
            Rectangle((xpos - 0.57, 0.85), 1.14, 0.70, fc="#e4f0f0", ec=teal, lw=1.3)
        )
        label(xpos, 1.2, name, fontsize=10)
        path([xpos, xpos], [0.85, 0.12])
        ground(xpos, 0.12)
    label(8.87, 1.19, "⋯", fontsize=19)
    ax.text(
        0.12,
        3.48,
        "B 驱动器阵列采用共同的逻辑供电网络",
        ha="left",
        color=ink,
        fontsize=15,
        weight="bold",
    )
    ax.text(
        0.12,
        -0.46,
        "每个活动通道保留 46 只 MOS、输入级、封装模型与 MicroLED。VIN、VREF、VLED 各有共用电源支路。",
        ha="left",
        color=ink,
        fontsize=10,
    )
    fig.savefig(ROOT / "docs/research/array8-first/microled-shared-supply.png", dpi=165)
    plt.close(fig)


if __name__ == "__main__":
    main()
