"""Draw the traceable injection circuit and plots directly from un-decimated native currents."""

import argparse
import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Circle, Polygon
from run import DOC, EV, RAW

NAVY, TEAL, AMBER, MUTED = "#224555", "#087d79", "#b36d44", "#5e7078"
plt.rcParams.update(
    {
        "font.sans-serif": ["PingFang SC", "Noto Sans CJK SC", "DejaVu Sans"],
        "font.size": 11,
        "axes.unicode_minus": False,
        "axes.spines.top": False,
        "axes.spines.right": False,
    }
)


def circuit():
    fig, ax = plt.subplots(figsize=(11, 4.9), layout="constrained")
    fig.suptitle(
        "参考端的噪声如何进入电流镜", fontweight="bold", color=NAVY, fontsize=16
    )

    def line(*points, color=NAVY, lw=1.7):
        a, b = zip(*points)
        ax.plot(a, b, color=color, lw=lw, solid_capstyle="round")

    def text(x, y, s, **options):
        ax.text(
            x,
            y,
            s,
            ha=options.pop("ha", "center"),
            va="center",
            color=options.pop("color", NAVY),
            fontsize=options.pop("fontsize", 10),
            **options,
        )

    def dot(x, y):
        ax.add_patch(Circle((x, y), 0.054, color=NAVY))

    def ground(x, y):
        for i in range(3):
            line(
                (x - 0.19 + 0.05 * i, y - 0.06 * i), (x + 0.19 - 0.05 * i, y - 0.06 * i)
            )

    def pmos(x, y):
        # Source up, drain down. Devices share CTRL by named net, bulk tied to source.
        line((x, y + 0.59), (x, y + 0.35), (x - 0.2, y + 0.35))
        line((x - 0.2, y + 0.40), (x - 0.2, y - 0.40))
        line((x - 0.2, y - 0.35), (x, y - 0.35), (x, y - 0.59))
        line((x - 0.31, y + 0.36), (x - 0.31, y - 0.36))
        ax.add_patch(Circle((x - 0.38, y), 0.065, ec=NAVY, fc="white", lw=1.6))

    def res(x1, y1, x2, y2):
        d = np.array([x2 - x1, y2 - y1])
        u = d / np.linalg.norm(d)
        normal = np.array([-u[1], u[0]])
        pts = (
            [(x1, y1)]
            + [
                tuple(
                    np.array([x1, y1])
                    + d * i / 10
                    + normal * (0.095 if i % 2 else -0.095)
                )
                for i in range(1, 10)
            ]
            + [(x2, y2)]
        )
        line(*pts)

    text(2.25, 5.28, "板端 DAC 与输出阻抗", fontweight="bold", fontsize=12)
    text(7.2, 5.28, "误差放大与调节支路", fontweight="bold", fontsize=12)
    text(12.2, 5.28, "复制到输出支路", fontweight="bold", fontsize=12)
    ax.axvline(4.3, ymin=0.09, ymax=0.90, ls="--", lw=0.8, color="#bdced0")
    ax.axvline(10.1, ymin=0.09, ymax=0.90, ls="--", lw=0.8, color="#bdced0")
    x = 0.95
    line((x, 3.55), (x, 2.74))
    ax.add_patch(Circle((x, 2.36), 0.38, ec=NAVY, fc="#f5faf9", lw=1.6))
    text(x, 2.51, "+")
    text(x, 2.22, "−")
    line((x, 1.98), (x, 1.58))
    ground(x, 1.58)
    line((x, 3.55), (2.0, 3.55))
    res(2, 3.55, 3.1, 3.55)
    line((3.1, 3.55), (5.15, 3.55))
    text(2.56, 3.98, "Rout = 50 Ω")
    text(1.5, 1.05, "VDAC + e(t)", fontweight="bold")
    text(1.5, 0.63, "码 1988 = 497 mV")
    ax.add_patch(
        Polygon(
            [[5.15, 2.34], [6.47, 3.16], [5.15, 3.98]],
            closed=True,
            fc="#edf5f4",
            ec=NAVY,
            lw=1.7,
        )
    )
    text(5.31, 3.56, "−")
    text(5.31, 2.82, "+")
    text(4.52, 3.84, "VSET")
    text(5.78, 3.16, "A", fontweight="bold")
    line((6.47, 3.16), (7.36, 3.16))
    text(6.82, 3.47, "CTRL")
    pmos(7.8, 3.16)
    line((7.8, 3.75), (7.8, 4.42))
    text(7.8, 4.72, "VREF")
    text(8.05, 3.23, "XR_PREG", ha="left")
    line((7.8, 2.57), (7.8, 1.98))
    dot(7.8, 1.98)
    line((7.8, 1.98), (4.72, 1.98), (4.72, 2.82), (5.15, 2.82))
    text(6.30, 2.22, "SENSE")
    line((7.8, 1.98), (7.8, 1.75))
    res(7.8, 1.75, 7.8, 0.94)
    line((7.8, 0.94), (7.8, 0.66))
    ground(7.8, 0.66)
    text(7.42, 1.33, "5 kΩ", ha="right")
    text(7.24, 0.98, "RSET", ha="right")
    line((7.8, 1.98), (9.1, 1.98), (9.1, 1.48))
    line((8.89, 1.48), (9.31, 1.48))
    line((8.89, 1.37), (9.31, 1.37))
    line((9.1, 1.37), (9.1, 0.66))
    ground(9.1, 0.66)
    text(9.35, 1.10, "30 pF", ha="left")
    text(8.2, 0.31, "RSET 与 SENSE 对地电容外接", fontsize=9, color=MUTED)
    pmos(12.05, 3.16)
    line((12.05, 3.75), (12.05, 4.42))
    text(12.05, 4.72, "VREF")
    line((10.92, 3.16), (11.60, 3.16))
    text(11.12, 3.48, "CTRL")
    text(12.35, 3.23, "XR_POUT", ha="left")
    line((12.05, 2.57), (12.05, 2.19))
    text(12.25, 2.39, "REFOUT", ha="left", fontsize=9)
    ax.add_patch(plt.Rectangle((11.28, 1.68), 1.54, 0.51, ec=NAVY, fc="white", lw=1.5))
    text(12.05, 1.93, "偏置隔离开关", fontsize=9)
    line((12.05, 1.68), (12.05, 1.17))
    text(12.05, 0.95, "BIAS", fontweight="bold")
    text(12.05, 0.48, "接镜像参考管与像素选通管", fontsize=9)
    ax.set(xlim=(0.1, 14), ylim=(0.2, 5.65), aspect="equal")
    ax.axis("off")
    DOC.mkdir(parents=True, exist_ok=True)
    fig.savefig(DOC / "noise-circuit.png", dpi=165)
    plt.close(fig)


def waveform(records):
    fig, axes = plt.subplots(1, 2, figsize=(11.2, 4.6), layout="constrained")
    selected = [
        ("quiet", 0.0, MUTED, "静音"),
        ("frame-pos", 0.5, TEAL, "0.5 mV 峰值"),
        ("frame-stress", 2.0, AMBER, "2 mV 峰值"),
    ]
    ax = axes[0]
    plateau_time = np.linspace(0.35, 0.9, 120)
    inset = ax.inset_axes([0.28, 0.39, 0.56, 0.28])
    for case, _, col, name in selected:
        a = np.loadtxt(RAW / f"{case}-h100/trace.txt.gz")
        us = (a[:, 0] - 258e-6) * 1e6
        kk = (us >= -0.08) & (us < 1.17)
        ax.plot(us[kk], a[kk, 1] * 1e6, lw=1.4, color=col, label=name)
        plateau = np.interp(plateau_time, us, a[:, 1]) * 1e6
        if case == "quiet":
            baseline = plateau
        inset.plot(plateau_time, (plateau - baseline) * 1000, color=col, lw=1.0)
    inset.set_title("平台电流相对静音的变化（nA）", fontsize=8)
    inset.tick_params(labelsize=7)
    inset.set_xticks([0.4, 0.6, 0.8])
    ax.set(
        xlabel="距第二帧首个 PWM 上升沿（µs）",
        ylabel="0号像素 LED 电流（µA）",
        title="同一像素的 1 µs 脉冲",
    )
    ax.legend(frameon=False, fontsize=9, loc="lower center")
    ax = axes[1]
    for case, _, col, name in selected:
        q = records[(case, 100)]["q_pC"]
        ax.plot(range(64), q, ".-", ms=3, lw=1.1, color=col, label=name)
    ax.axhline(102, color="#8d5651", lw=1, ls="--")
    ax.text(62, 102.022, "102 pC 上限", ha="right", color="#73463f", fontsize=9)
    ax.set(
        xlabel="像素序号（每4颗同一相位）",
        ylabel="整帧电荷（pC）",
        title="低频扰动在不同位置留下的电荷",
    )
    ax.set_xlim(-1, 65)
    fig.savefig(DOC / "noise-pulse.png", dpi=155)
    plt.close(fig)


def frequency(records):
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.4), layout="constrained")
    names = ["frame", "group", "slot4"]
    tags = ["3.91 kHz", "62.5 kHz", "250 kHz"]
    x = np.arange(3)
    quiet = records[("quiet", 200)]
    for sign, marker, col in (("pos", "o", TEAL), ("neg", "s", AMBER)):
        rec = [records[(band + "-" + sign, 200)] for band in names]
        # Absence of a connecting line avoids claiming a frequency sweep between three tests.
        axes[0].plot(
            x + (0.04 if sign == "pos" else -0.04),
            [r["high_margin_pC"] for r in rec],
            marker,
            color=col,
            ms=7,
            label=("首脉冲中心正峰" if sign == "pos" else "首脉冲中心负峰"),
        )
    axes[0].axhline(
        quiet["high_margin_pC"], color=MUTED, ls="--", lw=1, label="静音对照"
    )
    axes[0].axhline(0, color="#aa7972", lw=0.9)
    axes[0].set(
        xticks=x,
        xticklabels=tags,
        ylabel="距离 102 pC 的最小余量（pC）",
        title="两种输入相位下的空间最差值",
    )
    axes[0].legend(fontsize=9, frameon=False)
    ax = axes[1]
    for band, col, name in [
        ("frame-pos", TEAL, "3.91 kHz"),
        ("group-pos", AMBER, "62.5 kHz"),
        ("slot4-pos", NAVY, "250 kHz"),
    ]:
        d = np.asarray(records[(band, 200)]["q_pC"]) - quiet["q_pC"]
        ax.plot(range(64), d, ".-", ms=2, lw=1.2, label=name, color=col)
    ax.axhline(0, color=MUTED, lw=0.6)
    ax.set(
        xlabel="像素序号",
        ylabel="与静音对照的电荷差（pC）",
        title="正峰对齐同一组时的逐颗误差",
    )
    ax.legend(frameon=False, fontsize=9)
    fig.savefig(DOC / "noise-frequency.png", dpi=155)
    plt.close(fig)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--schematic-only", action="store_true")
    opt = p.parse_args()
    circuit()
    if not opt.schematic_only:
        report = json.loads((EV / "noise.json").read_text())
        records = {(r["case"], r["step_ns"]): r for r in report["cases"]}
        waveform(records)
        frequency(records)
