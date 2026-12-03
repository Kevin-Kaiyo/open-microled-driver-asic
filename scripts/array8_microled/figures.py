"""Publication figures from stage evidence, with TT fixture and optical assumptions on each panel."""

import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from bench import BUILD, EV, ROOT
from matplotlib import font_manager

OUT = ROOT / "docs/research/array8-first"


def chinese_font():
    candidates = (
        "PingFang SC",
        "Noto Sans CJK SC",
        "Hiragino Sans GB",
        "Microsoft YaHei",
    )
    for family in candidates:
        try:
            prop = font_manager.FontProperties(family=family)
            font_manager.findfont(prop, fallback_to_default=False)
            return family
        except ValueError:
            pass
    return "DejaVu Sans"


def draw():
    plt.rcParams.update(
        {
            "font.family": [chinese_font(), "DejaVu Sans"],
            "axes.unicode_minus": False,
            "font.size": 10,
            "axes.spines.top": False,
            "axes.spines.right": False,
        }
    )
    data = json.loads((EV / "summary.json").read_text())
    fig, axes = plt.subplots(
        1,
        3,
        figsize=(13.6, 4.5),
        layout="constrained",
        gridspec_kw={"width_ratios": [1.05, 1, 1.12]},
    )
    navy = "#18566d"
    orange = "#ab602d"

    def cases(mode):
        return sorted(
            (
                c
                for c in data["cases"]
                if round(c["rate_Gbps"], 1) == 1.6
                and (
                    (mode == "sync" and c["solver"] == "symmetry_reduced")
                    or (
                        mode == "independent"
                        and c["solver"] == "explicit"
                        and (c["mode"] == "independent" or c["active"] == 1)
                    )
                )
            ),
            key=lambda c: c["active"],
        )

    for mode, color, label, mark in [
        ("sync", navy, "同相数据", "o"),
        ("independent", orange, "独立数据", "s"),
    ]:
        items = cases(mode)
        for ax, k in zip(axes[:2], [0.0, 0.01]):
            ax.plot(
                [1, 2, 3, 4],
                [
                    next(
                        row["timing_ps"]
                        for row in c["center_scores"]
                        if row["coupling_per_neighbor"] == k
                    )
                    for c in items
                ],
                marker=mark,
                color=color,
                label=label,
                ls="-" if mode == "sync" else "--",
            )
            ax.axhline(200, color="#66747c", ls=":", lw=1)
            ax.set_xticks([1, 2, 3, 4], [1, 4, 16, 64])
            ax.set_xlabel("并发发光通道数")
    axes[0].set_title("共享供电，光串扰设为零")
    axes[1].set_title("每个相邻发射器耦合 1%")
    for ax in axes[:2]:
        ax.set_ylabel("中心通道最差单侧余量（ps）")
        ax.grid(axis="y", alpha=0.18)
        ax.legend(frameon=False, fontsize=9)
    c = cases("independent")[-1]
    lane = np.array(
        next(
            row["lanes_id_timing_ps_margin_uAeq_errors"]
            for row in c["center_scores"]
            if row["coupling_per_neighbor"] == 0.01
        )
    )
    values = np.full((8, 8), np.nan)
    for idx, ps, *unused in lane:
        values[int(idx) // 8, int(idx) % 8] = ps
    im = axes[2].imshow(
        values, origin="upper", cmap="cividis", interpolation="nearest", aspect="equal"
    )
    axes[2].plot(
        [3],
        [3],
        marker="s",
        markersize=17,
        markerfacecolor="none",
        markeredgecolor="white",
    )
    axes[2].set_xticks([0, 3, 7])
    axes[2].set_yticks([0, 3, 7])
    axes[2].set_xlabel("列")
    axes[2].set_ylabel("行")
    axes[2].set_title("64 路独立数据 · 假设邻道耦合 1%")
    fig.colorbar(im, ax=axes[2], shrink=0.78, label="各通道余量（ps）")
    fig.suptitle(
        "MicroLED B   |   8×8 阵列，净 1.6 Gb/s/通道，TT，评分 88 个码元", fontsize=15
    )
    fig.savefig(OUT / "microled-array.png", dpi=160)
    plt.close(fig)

    single = np.load(BUILD / "array-1.6G-n1-sync/center_excerpt.npz")
    multi = np.load(BUILD / "array-1.6G-n64-independent/center_excerpt.npz")
    u = multi["time_UI"]
    fig, (top, bottom) = plt.subplots(
        2, 1, sharex=True, figsize=(8.8, 5.1), layout="constrained"
    )
    top.plot(u, 1000 * (3.3 - single["vdd_V"]), color=navy, label="仅中心通道开启")
    top.plot(u, 1000 * (3.3 - multi["vdd_V"]), color=orange, label="64 路独立数据")
    top.set_ylabel("VDD 相对 3.3 V的压降（mV）")
    bottom.plot(u, multi["RX_0.0"], color=navy, label="邻道光耦合 0%")
    bottom.plot(
        u, multi["RX_0.03"], color=orange, ls="--", label="各近邻 / 直接通道 3%"
    )
    bottom.axhline(62.5, color="#57676f", ls=":", label="固定判决门槛 62.5")
    phase = data["rate_training_phases_UI"]["1.6"]
    sampling = np.arange(47, 57) + phase
    valid = sampling[(sampling >= u[0]) & (sampling <= u[-1])]
    bottom.scatter(valid, np.interp(valid, u, multi["RX_0.0"]), s=16, color=navy)
    for ax in (top, bottom):
        ax.legend(frameon=False, ncol=2, fontsize=9)
        ax.grid(alpha=0.18)
        ax.set_xlim(48, 58)
    bottom.set_ylabel("中心接收信号（µAeq）")
    bottom.set_xlabel("从码流起点算起的时间（线路 UI，每 UI 为 540.54 ps）")
    fig.suptitle("同一组中心数据位   |   供电与光耦合的影响", fontsize=15)
    fig.savefig(OUT / "microled-waveform.png", dpi=160)
    plt.close(fig)

    draw_bandwidth()


def draw_bandwidth():
    plt.rcParams.update(
        {"font.family": [chinese_font(), "DejaVu Sans"], "axes.unicode_minus": False}
    )
    bw = json.loads((EV / "three-gbps-bandwidth.json").read_text())
    rows = bw["rows"]
    taus = sorted({r["optical_tau_ps"] for r in rows}, reverse=True)
    widths = sorted({r["rx_3db_GHz"] for r in rows})
    grid = np.array(
        [
            [
                next(
                    r["timing_ps"]
                    for r in rows
                    if r["optical_tau_ps"] == t and r["rx_3db_GHz"] == w
                )
                for w in widths
            ]
            for t in taus
        ]
    )
    fig, ax = plt.subplots(figsize=(7.5, 4.4), layout="constrained")
    im = ax.imshow(grid, aspect="auto", cmap="cividis", vmin=0, vmax=120)
    for i, row in enumerate(grid):
        for j, v in enumerate(row):
            ax.text(
                j,
                i,
                f"{v:.1f}",
                ha="center",
                va="center",
                color="white" if v < 65 else "#122e42",
                weight="bold",
            )
    fig.colorbar(im, ax=ax, label="最差单侧接收余量（ps）")
    ax.set_yticks(range(len(taus)), [int(v) for v in taus])
    ax.set_xticks(range(len(widths)), [int(v) for v in widths])
    ax.set_xlabel("接收器 3 dB 带宽（GHz）")
    ax.set_ylabel("MicroLED 光学时间常数（ps）")
    ax.set_title(
        "3.2 Gb/s 单路 · 相同晶体管电流波形\n4096 个载荷位，时间门槛 100 ps，0 表示存在判决错误"
    )
    fig.savefig(OUT / "microled-bandwidth.png", dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    draw()
