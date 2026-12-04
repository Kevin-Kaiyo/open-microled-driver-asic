"""Plot the physical source of DC spread and the charge of every challenged pixel."""

import json
import numpy as np
import matplotlib

matplotlib.use("Agg")
from matplotlib import pyplot as plt, font_manager
from mismatch import EV, RAW, ROOT


def plot_pulses(frames, out):
    challenged = {
        r["case"]: r for r in frames if r["seed"] == 7102 and r["temp_C"] == 85
    }
    tags = [
        "frame-s7102-m1-t85-h350-ss-v95",
        "frame-s7102-m1-t85-h350-ss-v95-quad",
        "frame-s7102-m1-t85-h350-extend20-ss-v95",
    ]
    if not all(tag in challenged for tag in tags):
        return
    ref = challenged[tags[0]]
    worst = int(np.argmin(ref["q_pC"]))
    styles = [
        ("每组 8 颗 · 1.00 µs", "#865a40", "-"),
        ("每组 4 颗 · 1.00 µs", "#0f7382", "-"),
        ("每组 8 颗 · 1.02 µs", "#5c647e", "--"),
    ]
    fig, ax = plt.subplots(
        2,
        2,
        figsize=(11, 6.8),
        layout="constrained",
        gridspec_kw={"width_ratios": [1, 1.15]},
    )
    for tag, (label, color, linestyle) in zip(tags, styles):
        r = challenged[tag]
        raw = np.loadtxt(RAW / tag / "trace.gz")
        start = (
            258
            + 32 * (worst // 8)
            + (16 if r["pixels_per_group"] == 4 and worst % 8 >= 4 else 0)
        )
        t = (raw[:, 0] * 1e6 - start) * 1000
        edge = (t >= -50) & (t <= 1200)
        ax[0, 0].plot(
            t[edge], raw[edge, 1 + worst] * 1e6, label=label, color=color, ls=linestyle
        )
        ax[1, 0].plot(t[edge], raw[edge, 66] * 1000, color=color, ls=linestyle)
        ax[0, 1].plot(r["q_pC"], ".", color=color, label=label, markersize=4)
        ax[1, 1].plot(r["relative_pct"], ".", color=color, markersize=4)
    ax[0, 0].set(title=f"基线中电荷最低的像素 #{worst}", ylabel="LED 端口电流（µA）")
    ax[1, 0].set(ylabel="共享偏置端口电压（mV）", xlabel="相对本像素 PWM 上升沿（ns）")
    ax[0, 1].set(title="64 路第二帧积分电荷", ylabel="每帧电荷（pC）")
    ax[1, 1].set(
        ylabel="相对同组直流 × 1 µs 的偏差（%）",
        xlabel="像素编号，按行排列",
        xticks=[0, 8, 16, 24, 32, 40, 48, 56, 63],
    )
    for panel, limit in ((ax[0, 1], 98), (ax[1, 1], -2)):
        panel.axhline(limit, color="#973c45", lw=1, ls=":")
    ax[0, 0].legend(loc="lower center", fontsize=8)
    fig.savefig(out / "mismatch-pulses.png", dpi=170)
    plt.close(fig)


def plot_board_setting(data, out):
    calibration = data.get("same_die_board_calibration")
    if calibration is None:
        return
    rows = {r["case"]: r for r in data["frames"]}
    a = rows[calibration["baseline"]]
    b = rows[calibration["candidate"]]
    fig, (wave, pixels) = plt.subplots(1, 2, figsize=(10.8, 3.8), layout="constrained")
    pixels.axhspan(98, 102, color="#ecf3f1")
    pixels.axvspan(-0.5, 7.5, color="#ced8e4", alpha=0.65, label="用于选码的首行")
    for r, color in ((a, "#875637"), (b, "#167480")):
        raw = np.loadtxt(RAW / r["case"] / "trace.gz")
        # Pixel 53 is row 6, column 5, in the second four-pixel group.
        time_ns = (raw[:, 0] * 1e6 - (258 + 32 * 6 + 16)) * 1000
        on = (time_ns >= 100) & (time_ns <= 900)
        wave.plot(
            time_ns[on], raw[on, 54] * 1e6, color=color, label=f"VSET {r['vset_mV']} mV"
        )
        pixels.scatter(np.arange(64), r["q_pC"], s=12, color=color)
        pixels.scatter([53], [r["q_pC"][53]], s=65, facecolors="none", edgecolors=color)
    wave.set(
        title="像素 53 导通时的电流平台",
        xlabel="相对 PWM 上升沿（ns）",
        ylabel="LED 端口电流（µA）",
    )
    wave.legend(loc="center right", fontsize=8)
    pixels.axhline(98, color="#973c45", lw=1, ls=":")
    pixels.axhline(102, color="#973c45", lw=1, ls=":")
    pixels.set(
        title="相同四路并发，仅更改外部参考设定",
        xlabel="像素编号（空心圆标出 53 号）",
        ylabel="第二帧电荷（pC）",
        xlim=(-1, 64),
        xticks=[0, 8, 16, 24, 32, 40, 48, 56, 63],
    )
    pixels.legend(loc="upper left", fontsize=8)
    fig.savefig(out / "mismatch-reference.png", dpi=170)
    plt.close(fig)


def main():
    d = json.loads((EV / "summary.json").read_text())
    dc = json.loads((EV / "dc-screen.json").read_text())
    source = [r for r in dc if r["local"] and "repeat" not in r["case"]]
    nominal = np.asarray(next(r["current_uA"] for r in dc if not r["local"]))
    v = np.array([r["threshold_offsets_mV"] for r in source])
    y = np.array([r["current_uA"] for r in source]) - nominal
    v -= v.mean(axis=1, keepdims=True)
    y -= y.mean(axis=1, keepdims=True)
    font = next(
        (
            s
            for s in ("PingFang SC", "Noto Sans CJK SC", "Hiragino Sans GB")
            if s in {x.name for x in font_manager.fontManager.ttflist}
        ),
        "DejaVu Sans",
    )
    plt.rcParams.update(
        {
            "font.family": [font, "DejaVu Sans"],
            "font.size": 10,
            "axes.unicode_minus": False,
            "axes.spines.top": False,
            "axes.spines.right": False,
        }
    )
    out = ROOT / "docs/research/array8-corners"
    fig, (a, b) = plt.subplots(1, 2, figsize=(10.5, 3.7), layout="constrained")
    seq = np.arange(1, 17)
    s = d["screen"]
    a.axhspan(95, 105, color="#edf3f1")
    a.vlines(seq, s["tile_min_uA"], s["tile_max_uA"], linewidth=2, color="#317685")
    a.scatter(seq, s["tile_means_uA"], color="#174553", s=14)
    a.axhline(100, ls=":", color="grey")
    a.set(
        xlabel="随机阵列编号（种子 7101–7116）",
        ylabel="每颗像素的全亮电流（µA）",
        title="64 颗的范围和整组均值",
        xticks=[1, 4, 8, 12, 16],
        ylim=(94.7, 105.3),
    )
    b.scatter(v.ravel(), y.ravel(), s=9, c="#478492", alpha=0.27)
    b.set(
        xlabel="输出管相对本组平均的阈值偏差（mV）",
        ylabel="像素电流剩余偏差（µA）",
        title="扣除位置和整组偏移后的变化",
    )
    fig.savefig(out / "mismatch-threshold.png", dpi=170)
    plt.close(fig)
    plot_pulses(d["frames"], out)
    plot_board_setting(d, out)


if __name__ == "__main__":
    main()
