"""Draw the high-side monitor and the sample-to-frame sequence from native startup records."""

import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from analyze import EV, RAW, bench
from matplotlib import font_manager
from matplotlib.patches import FancyBboxPatch, Polygon

DOC = bench.ROOT / "docs/research/array8-reference"
plt.rcParams.update(
    {
        "font.family": [
            next(
                (
                    n
                    for n in ("PingFang SC", "Noto Sans CJK SC", "Hiragino Sans GB")
                    if n in {x.name for x in font_manager.fontManager.ttflist}
                ),
                "DejaVu Sans",
            ),
            "DejaVu Sans",
        ],
        "font.size": 10,
        "axes.unicode_minus": False,
        "axes.spines.top": False,
        "axes.spines.right": False,
    }
)
TEAL = "#087b79"
NAVY = "#244b67"
RUST = "#a75434"
GREY = "#72818c"
PALE = "#eef5f3"


def draw_circuit():
    fig, ax = plt.subplots(figsize=(12.5, 5.5), layout="constrained")
    ax.set(xlim=(0, 14.4), ylim=(0, 7))
    ax.axis("off")

    def wire(x, y, color=NAVY):
        ax.plot(x, y, color=color, lw=1.6, solid_capstyle="round")

    def label(x, y, text, **opts):
        ax.text(
            x,
            y,
            text,
            ha=opts.get("ha", "center"),
            va="center",
            fontsize=opts.get("size", 10),
            color=opts.get("color", NAVY),
        )

    def block(x, y, w, h, title, sub):
        ax.add_patch(
            FancyBboxPatch(
                (x, y),
                w,
                h,
                boxstyle="round,pad=.035,rounding_size=.09",
                facecolor=PALE,
                edgecolor=TEAL,
                lw=1.4,
            )
        )
        label(x + w / 2, y + h * 0.64, title, size=11)
        label(x + w / 2, y + h * 0.30, sub, size=9, color=GREY)

    x = 1.25
    wire([x, x], [5.65, 6.25])
    wire([0.92, 1.58], [6.25, 6.25])
    label(1.3, 6.7, "监视器专用 LED 电源", size=11)
    wire([x, x], [5.65, 5.42])
    zz = [x] + [x + (0.12 if i % 2 == 0 else -0.12) for i in range(8)] + [x]
    wire(zz, np.linspace(5.42, 4.63, len(zz)))
    wire([x, x], [4.63, 3.95])
    label(0.9, 4.98, "1 kΩ", ha="right")
    label(0.8, 4.54, "RMON", ha="right", size=9)
    ax.add_patch(
        Polygon(
            [[0.98, 3.84], [1.52, 3.84], [1.25, 3.39]],
            closed=True,
            fill=False,
            edgecolor=NAVY,
            lw=1.6,
        )
    )
    wire([x, x], [3.95, 3.84])
    wire([0.95, 1.55], [3.36, 3.36])
    wire([x, x], [3.36, 2.98])
    for dx, dy in [(0, 0), (0.14, 0.08)]:
        ax.annotate(
            "",
            xy=(1.96 + dx, 3.64 + dy),
            xytext=(1.55 + dx, 3.49 + dy),
            arrowprops={"arrowstyle": "->", "color": TEAL},
        )
    label(2.2, 3.15, "常亮监视 LED", size=9)
    wire([1.48, 1.48], [2.08, 2.83])
    wire([1.36, 1.36], [2.12, 2.8])
    wire([1.48, 1.78, 1.78], [2.73, 2.73, 2.98])
    wire([1.78, x], [2.98, 2.98])
    wire([1.48, 1.78, 1.78], [2.16, 2.16, 1.58])
    wire([0.48, 1.36], [2.45, 2.45])
    label(0.45, 2.7, "栅偏置", size=9)
    wire([1.53, 2.03], [1.58, 1.58])
    wire([1.6, 1.96], [1.48, 1.48])
    wire([1.68, 1.88], [1.38, 1.38])
    label(2.8, 1.96, "监视像素恒流管", size=9)
    for y, yy in [(5.63, 5.28), (4.39, 4.57)]:
        wire([x, 2.4, 2.4, 3.35], [y, y, yy, yy])
        ax.plot([x], [y], marker="o", color=TEAL, ms=4)
    wire([1.89, 1.89], [5.63, 5.12], color=TEAL)
    wire([1.70, 2.08], [5.12, 5.12], color=TEAL)
    wire([1.70, 2.08], [4.98, 4.98], color=TEAL)
    wire([1.89, 1.89], [4.98, 4.39], color=TEAL)
    for yy in (5.63, 4.39):
        ax.plot([1.89], [yy], marker="o", color=TEAL, ms=3)
    label(2.27, 5.03, "1 pF", size=8)
    label(3.08, 5.45, "+", size=10)
    label(3.08, 4.40, "−", size=10)
    block(3.35, 4.18, 2.9, 1.55, "差分窗口比较", "97.25–101.75 mV")
    ax.annotate(
        "",
        xy=(7.0, 4.95),
        xytext=(6.26, 4.95),
        arrowprops={"arrowstyle": "->", "color": NAVY},
    )
    block(7.0, 4.18, 2.9, 1.55, "两级同步 · 连续四拍", "1 MHz，上电复位")
    ax.annotate(
        "",
        xy=(10.8, 4.95),
        xytext=(9.9, 4.95),
        arrowprops={"arrowstyle": "->", "color": NAVY},
    )
    block(10.8, 4.18, 2.9, 1.55, "释放帧计数器复位", "第 0 时隙开始输出")
    label(4.8, 3.61, "外接 Kelvin 取样，跨端 1 pF", size=9, color=GREY)
    label(8.46, 3.61, "参考离窗清空连续采样计数", size=9, color=GREY)
    label(12.25, 3.61, "就绪锁存至下一次复位", size=9, color=GREY)
    ax.annotate(
        "",
        xy=(11.2, 1.85),
        xytext=(13.57, 4.16),
        arrowprops={
            "arrowstyle": "->",
            "color": TEAL,
            "connectionstyle": "angle,angleA=-90,angleB=0",
        },
    )
    block(
        7.4, 1.20, 3.80, 1.27, "64 个像素的 PWM 端口", "每组四颗，每隔 16 µs 开启一组"
    )
    label(1.2, 0.66, "监视支路与阵列供电分开", size=9, color=GREY)
    fig.savefig(DOC / "startup-circuit.png", dpi=155)
    plt.close(fig)


def waves(summary):
    colors = {"normal": TEAL, "late": RUST, "absent": GREY}
    names = {
        "normal": "同步上电",
        "late": "参考轨推迟 14 µs",
        "absent": "参考轨保持 0 V",
    }
    fig, (a, b) = plt.subplots(2, 1, figsize=(10, 6.6), layout="constrained")
    for c in ("normal", "late", "absent"):
        data = np.loadtxt(RAW / f"stiff-{c}-prime-h250" / "trace.txt.gz")
        t = data[:, 0] * 1e6
        a.plot(t, data[:, 65] * 1e3, lw=1.35, label=names[c], color=colors[c])
        gate = json.loads((EV / f"stiff-{c}-prime-h250.json").read_text())["release_us"]
        if gate:
            a.axvline(gate, color=colors[c], ls="--", lw=0.8)
            a.text(gate + 0.4, 78, f"{gate} µs", color=colors[c])
    a.axhspan(bench.LOW_MV, bench.HIGH_MV, color="#cbe8de", alpha=0.7)
    a.set(
        xlim=(0, 53),
        ylim=(-4, 116),
        xlabel="上电后时间（µs）",
        ylabel="监视电阻压降（mV）",
        title="实线为物理支路压降，虚线为首帧第 0 槽",
    )
    a.legend(frameon=False, fontsize=9, loc="lower right")
    for r in summary["frames"]:
        if r["case"] not in ("stiff-normal", "stiff-late") or r["step_ns"] != 250:
            continue
        rec = json.loads((EV / (r["name"] + ".json")).read_text())
        x = np.arange(64)
        b.plot(
            x,
            rec["charge_pC"],
            lw=1.05,
            marker=".",
            ms=3,
            color=colors[r["case"].removeprefix("stiff-")],
            ls="-" if r["release_mode"] == "window" else ":",
            label=f"{names[r['case'].removeprefix('stiff-')]} · {r['start_us']} µs · "
            + ("窗口放行" if r["release_mode"] == "window" else "固定放行"),
        )
    b.axhspan(98, 102, color="#d6e9e1", alpha=0.65)
    b.set(
        xticks=[0, 3, 8, 16, 24, 32, 40, 48, 56, 63],
        xlim=(-1, 64),
        xlabel="像素编号，逐行 0–63",
        ylabel="首帧最低码电荷（pC）",
        title="早开使首组低电荷，窗口决定整帧起点",
    )
    b.legend(frameon=False, fontsize=8, ncol=2)
    fig.savefig(DOC / "startup-first-frame.png", dpi=155)
    plt.close(fig)


def first_pulse(summary):
    colors = [RUST, TEAL]
    cases = [
        (("stiff-late", "fixed"), ("stiff-late", "window")),
        (("single-budget-low", "window"), ("single-budget-high", "window")),
    ]
    labels = [("固定放行", "参考就绪后放行"), ("低电流端", "高电流端")]
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.0), layout="constrained", sharey=True)
    for panel, group in enumerate(cases):
        ax = axes[panel]
        for idx, key in enumerate(group):
            row = next(
                r
                for r in summary["frames"]
                if (r["case"], r["release_mode"]) == key and r["step_ns"] == 250
            )
            native = np.loadtxt(RAW / row["name"] / "trace.txt.gz")
            time = native[:, 0] * 1e6 - row["start_us"]
            keep = (time >= -0.20) & (time <= 1.18)
            ax.plot(
                time[keep],
                native[keep, 1] * 1e6,
                ls="-" if idx == 0 else "--",
                lw=1.55,
                color=colors[idx],
                label=f"{labels[panel][idx]}，{row['start_us']} µs",
            )
        ax.axvspan(0.005, 1.005, color="#dceae5", alpha=0.45, zorder=-2)
        ax.axhline(0, lw=0.6, color=GREY)
        ax.set(
            xlim=(-0.075, 1.12),
            xlabel="相对本次第 0 槽的时间（µs）",
            title=("参考轨延迟 14 µs", "DAC 码 1986，两个误差端点")[panel],
        )
        ax.legend(fontsize=9, loc="center", frameon=False)
    axes[0].set_ylabel("首个像素的 LED 支路电流（µA）")
    fig.savefig(DOC / "startup-pulse.png", dpi=155)
    plt.close(fig)


def code_step(summary):
    detail = summary["fixed_code_step_1986_to_1985"]
    fig, (left, right) = plt.subplots(
        1, 2, figsize=(10, 3.7), layout="constrained", width_ratios=(1.75, 1)
    )
    for endpoint, color, label in (
        ("low", TEAL, "低电流端"),
        ("high", RUST, "高电流端"),
    ):
        row = detail[endpoint]
        left.plot(
            np.arange(64),
            np.array(row["delta_Q1985_minus_Q1986_pC"]) * 1000,
            color=color,
            lw=1.1,
            marker=".",
            ms=3,
            label=label,
        )
        right.plot(
            [0, 1],
            [row["worst_margin_1986_pC"], row["worst_margin_1985_pC"]],
            color=color,
            marker="o",
            label=label,
        )
    left.axhline(-50, color=GREY, lw=1, ls="--", label="理想小信号 −50 fC")
    left.set(
        xlim=(-2, 65),
        xlabel="像素编号",
        ylabel="首帧电荷差（fC）",
        title="逐像素的码 1985 减去码 1986",
    )
    left.legend(frameon=False, fontsize=8)
    right.set(
        xlim=(-0.2, 1.2),
        xticks=[0, 1],
        xticklabels=["1986", "1985"],
        xlabel="DAC 固定码",
        ylabel="电荷余量（pC）",
        title="64 颗中距门槛最近的一颗",
    )
    right.legend(frameon=False, fontsize=8)
    fig.savefig(DOC / "startup-code-step.png", dpi=155)
    plt.close(fig)


if __name__ == "__main__":
    DOC.mkdir(parents=True, exist_ok=True)
    draw_circuit()
    if (EV / "summary.json").is_file():
        doc = json.loads((EV / "summary.json").read_text())
        # The pictures require the native electrical frame and the preceding window record.
        # Matched DC is read independently by analyze.py when scoring the three acceptance limits.
        captures = []
        for source in sorted(EV.glob("*-frame-t*-h*.json")):
            row = json.loads(source.read_text())
            start = row["frame_start_us"]
            prime = json.loads((EV / f"{row['case']}-prime-h250.json").read_text())
            captures.append(
                {
                    "name": row["name"],
                    "case": row["case"],
                    "step_ns": row["maxstep_ns"],
                    "start_us": start,
                    "release_mode": "window"
                    if start == prime["release_us"]
                    else "fixed",
                }
            )
        doc["frames"] = captures
        available = {(r["case"], r["release_mode"]) for r in doc["frames"]}
        if {
            ("stiff-normal", "window"),
            ("stiff-late", "window"),
            ("stiff-late", "fixed"),
        } <= available:
            waves(doc)
        if {
            ("stiff-late", "window"),
            ("stiff-late", "fixed"),
            ("single-budget-low", "window"),
            ("single-budget-high", "window"),
        } <= available:
            first_pulse(doc)
        if len(doc.get("fixed_code_step_1986_to_1985", {})) == 2:
            code_step(doc)
