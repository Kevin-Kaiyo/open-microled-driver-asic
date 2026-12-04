"""Draw native waveforms and write the Chinese reference-tolerance report."""

import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from diagram import DOC, font
from review import EV
from run import OUT

TEAL = "#08786f"
NAVY = "#23465b"
ORANGE = "#af5837"
LABELS = {
    "ff-zero": "有限输出阻抗，其他误差置零",
    "ff-dac-high": "仅 DAC 静态误差正端",
    "ff-dac-low": "仅 DAC 静态误差负端",
    "ff-rset-low": "仅 RSET −1%",
    "ff-rset-high": "仅 RSET +1%",
    "ff-rset-0p1-low": "仅 RSET −0.1%",
    "ff-ripple-plus": "仅 62.5 kHz 纹波，+0.5 mV 峰值",
    "ff-wide-plus": "原规格，联合正端、慢干扰 +0.5 mV",
    "ff-wide-minus": "原规格，联合负端、慢干扰 −0.5 mV",
    "ff-wide-sine": "原规格，联合正端、周期纹波",
    "ff-only-0p1": "只收紧 RSET 至 ±0.1%，其余取原规格正端",
    "ff-narrow-plus": "修订固定设定，快冷正端",
    "ff-narrow-minus": "修订固定设定，快冷负端",
    "ss-narrow-plus": "修订固定设定，慢热正端",
    "ss-narrow-minus": "修订固定设定，慢热负端",
    "ff-narrow-sine": "修订固定设定，快冷正端、周期纹波",
    "ss-narrow-sine": "修订固定设定，慢热负端、周期纹波",
    "ff-one-code-lower": "再降一个码，快冷正端",
    "ss-one-code-lower": "再降一个码，慢热负端",
}


def trace(name):
    f = OUT / name / "trace.txt.gz"
    return np.loadtxt(f)


def figures(data):
    font()
    fig, (left, right) = plt.subplots(1, 2, figsize=(11, 4.4), layout="constrained")
    native = [
        ("ff-zero", "497 mV，误差置零", NAVY),
        ("ff-wide-plus", "497 mV，原规格正端", ORANGE),
        ("ff-narrow-plus", "496.5 mV，修订正端", TEAL),
    ]
    for name, label, color in native:
        a = trace(name)
        t = (a[:, 0] * 1e6 - 258) * 1000
        k = (t >= -30) & (t <= 1120)
        left.plot(t[k], a[k, 1] * 1e6, label=label, color=color, lw=1.5)
        index = (t >= 190) & (t <= 990)
        right.plot(t[index], a[index, 1] * 1e6, color=color, lw=1.8, label=label)
    left.set(
        xlabel="自第二帧 0 号像素指令上升沿起（ns）",
        ylabel="0 号 LED 支路电流（µA）",
        title="同一个 1 µs 最低码脉冲",
    )
    right.set(
        xlabel="同一指令上升沿后的时间（ns）",
        ylabel="电流平台（µA）",
        title="放大稳态平台，观察电流偏移",
    )
    left.legend(frameon=False, fontsize=9, loc="lower center")
    for ax in (left, right):
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(axis="y", alpha=0.18)
    fig.savefig(DOC / "reference-budget-pulse.png", dpi=160)
    plt.close(fig)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6), layout="constrained")
    for ax, names, title in zip(
        axes,
        (
            ("ff-wide-plus", "ff-narrow-plus", "ff-one-code-lower"),
            ("ss-narrow-minus", "ss-one-code-lower"),
        ),
        ("快冷高压，联合正端", "慢热低压，联合负端"),
    ):
        for name in names:
            r = data["cases"][name]
            code = r["config"]["code"]
            color = {1988: ORANGE, 1986: TEAL, 1985: NAVY}[code]
            ax.plot(
                np.arange(64),
                r["charge_pC"],
                color=color,
                lw=1.3,
                label=f"{code} 码 · {code * 0.25:g} mV",
            )
        bound = 102 if ax == axes[0] else 98
        ax.axhspan(98, 102, color="#e5f2ec")
        q = np.concatenate([data["cases"][name]["charge_pC"] for name in names])
        low = min(bound, q.min())
        high = max(bound, q.max())
        pad = max(0.04, 0.08 * (high - low))
        ax.set(
            ylim=(low - pad, high + pad),
            xlim=(-1, 64),
            title=title,
            xlabel="像素编号（按行 0–63）",
            ylabel="第二帧支路电荷（pC）",
        )
        ax.axhline(bound, ls="--", lw=1, color="#527568")
        ax.legend(frameon=False, fontsize=9)
        ax.spines[["top", "right"]].set_visible(False)
    fig.savefig(DOC / "reference-budget-charge.png", dpi=160)
    plt.close(fig)


def main():
    data = json.loads((EV / "results.json").read_text())
    assert data["complete"]
    rows = data["cases"]
    figures(data)

    def table(names):
        lines = [
            "| 电路与误差组合 | 每颗 Q 范围，pC | 电荷余量，pC | 本地误差，% | 全亮，µA | 绝对 / 本地 / 全亮 |",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for n in names:
            r = rows[n]
            lines.append(
                f"| {LABELS[n]} | {r['min_pC']:.3f}–{r['max_pC']:.3f} | {r['min_margin_pC']:+.3f} | {r['rel_min_pct']:.3f} 至 {r['rel_max_pct']:.3f} | {r['min_full_uA']:.3f}–{r['max_full_uA']:.3f} | {r['absolute_pass']} / {r['relative_pass']} / {r['full_pass']} |"
            )
        return "\n".join(lines)

    ff = data["original"]["ff"]
    a, b = rows["ff-wide-plus"], rows["ff-narrow-plus"]
    weakest = min(
        rows[k]["min_margin_pC"]
        for k in (
            "ff-narrow-plus",
            "ff-narrow-minus",
            "ss-narrow-plus",
            "ss-narrow-minus",
        )
    )
    fine = max(r["max_delta_pC"] for r in data["fine_checks"])
    old_case = rows["ff-zero"]
    qdiff = max(abs(np.array(old_case["charge_pC"]) - ff["charge_pC"]))
    limits = (
        "均在三项限值内"
        if all(
            rows[k]["all_pass"] == 64
            for k in (
                "ff-narrow-plus",
                "ff-narrow-minus",
                "ss-narrow-plus",
                "ss-narrow-minus",
            )
        )
        else "仍有像素越限"
    )
    text = f"""# 参考 DAC 与 5 kΩ 设定电阻的容差能用掉多少电荷余量

快工艺、−40 °C、双电源高 5% 时，原参考取 497 mV，最重像素的一帧电荷达 {ff["max_pC"]:.3f} pC，距离 102 pC 上限仅 {102 - ff["max_pC"]:.3f} pC。给 DAC、电阻和慢干扰同时施加原规格的正向误差后，该像素升至 {a["max_pC"]:.3f} pC。此工况的 64 颗像素中，{a["absolute_pass"]} 颗满足绝对电荷要求。保持同一份 GF180MCU-D 版图，收紧器件误差并把固定 DAC 码从 1988 调到 1986，四组快冷和慢热边界{limits}，最紧绝对余量为 **{weakest:.3f} pC**。[逐像素数据与波形哈希](../../../evidence/array8-ref-budget/results.json)

## 设定电流怎样传到像素

板端 DAC 通过 50 Ω 输出阻抗驱动误差放大器的 VSET 输入。共享参考的 PMOS 差分对分别读 VSET 和 SENSE。两只调节 PMOS 共用 CTRL。PREG 使 SENSE 接近 VSET，RSET 将该电压转换为参考电流。POUT 的电流经保护隔离和二极管接法的参考管建立 BIAS。各像素的选通管在最低码期间接通 BIAS，输出 NMOS 从 LED 阴极吸收电流。50 Ω 与 5 kΩ 处于不同支路，不能按串联分压估算误差。[参考宏的原理网表](../../../layout/startup_v3/startup_test_macro.spice)

![板端DAC、真正的设定电阻与共享参考镜像支路](reference-servo.png)

近似式 ISET ≈ VSENSE / RSET 给出误差方向。DAC 偏高会增大电流。RSET 偏低也会增大电流。小变化下 ΔI/I ≈ ΔV/V − ΔR/R。由原版图 497、500 mV 两组相同的四颗错相扫描计算逐像素差商，快冷电荷斜率为 {ff["previous_grid_charge_slope_pC_per_mV"][0]:.4f}–{ff["previous_grid_charge_slope_pC_per_mV"][1]:.4f} pC/mV，慢热为 {data["original"]["ss"]["previous_grid_charge_slope_pC_per_mV"][0]:.4f}–{data["original"]["ss"]["previous_grid_charge_slope_pC_per_mV"][1]:.4f} pC/mV。用快冷高侧斜率估算，0.203 pC 相当于约 **0.98 mV**。一个 0.25 mV 码步约影响 0.052 pC。5 kΩ 的 1% 公差在此工作点等效约 4.97 mV，已大于可用误差预算。最终通过数由重新求解的晶体管电路决定。[原多角波形数据](../../../evidence/array8-pvt/pvt.json)

## 如何把误差加进实际网表

| 板端参数 | 原规格预算 | 修订固定设定 |
|---|---:|---:|
| DAC 分辨率与满量程 | 12 位，1.024 V，0.25 mV/LSB | 相同 |
| 请求码与名义输出 | 1988，497.00 mV | 1986，496.50 mV |
| 输出阻抗 | 50 Ω | 50 Ω |
| 偏置误差 | ±0.50 mV | ±0.10 mV |
| 增益误差（乘以请求电压） | ±0.10% | ±0.02% |
| 所用码的积分非线性 | ±0.5 LSB | ±0.5 LSB |
| 5 kΩ 在该工作温度的总容差 | ±1%（另检 ±0.1%） | ±0.1% |
| 注入 DAC 内部 Thevenin 电压源的扰动 | ±0.50 mV 峰值 | 相同 |

这些是本次设定的端口性能要求。本轮采用的三个名义电压都恰好落在可用码上，舍入误差均为零。每个算例的码值在放行前已设好，固定码运行不激励 DAC 更新时的毛刺或建立时间。实际驱动源的慢变输出为 VDAC = 码 × 0.25 mV × (1 + 增益误差) + 偏置误差 + 码非线性 + 干扰电压。取正端时三个 DAC 静态误差取正、RSET 取低、扰动取正。取负端时全部反向。以原预算正端为例，静态 DAC 自身偏高 1.122 mV，再加 +0.5 mV 慢扰动，源电压为 498.622 mV，RSET 为 4,950 Ω。温度对离散器件精度的影响包含在给定的总误差上限内。例如，假设电阻在 25 °C 的初始公差为 ±0.05%，从 25 °C 到 −40 °C 温差为 65 K，要守住 ±0.10% 的总预算，在老化和自热占用预算前，电阻温度系数的绝对值至多约 0.05% / 65 K = 7.7 ppm/K。选型时要按工作温度核对器件保证值。

分别使用连续两个 256 µs 帧进行积分，每组四颗按相邻 16 µs 错相，每颗的半幅导通时间为 1 µs。稳态积分窗口取第二帧 258–514 µs。整帧带符号积分保留了 LED 模型的位移电流。原台架保留全阵列共 359 只 MOS 和共用参考、有源像素的原有提取 R/C，LED 固定 27 °C，R3 参考宏常使能。两组固定码从零储能初态施加板端电源阶跃，参考合格后放行。相关首帧结果见[冷启动验证](startup.md)。

每个算例在两帧之后保持原来的 DAC、RSET 和噪声，测 64 路全亮，再分别保持各个四颗组导通。每组持续接近 46 µs。对周期纹波，逐颗分母取与实际短脉冲同相的 1 µs 长导通积分。另存逐组完整周期平均作对照。全亮在稳定的 16 µs 内检查每颗实际电流的上下幅值。两次同相窗口电流最大差为 {data["max_last_two_period_delta_uA"]:.5f} µA。三条门限为全亮 95–105 µA、单帧 98–102 pC、相对本地电荷 ±2%。负的电荷余量表示越限。

## 快冷高压下，哪个误差先越限

{table(["ff-zero", "ff-dac-high", "ff-dac-low", "ff-rset-low", "ff-rset-high", "ff-rset-0p1-low", "ff-ripple-plus", "ff-wide-plus", "ff-wide-minus", "ff-wide-sine", "ff-only-0p1"])}

原规格联合正端在首个像素开通前，从仿真波形读取的 SENSE 电压为 {a["reference_readback"]["preframe_sense_mV"]:.3f} mV，经 4,950 Ω 得 {a["reference_readback"]["preframe_Iset_uA"]:.3f} µA，监视支路为 {a["reference_readback"]["preframe_monitor_uA"]:.3f} µA。修订正端的监视支路为 {b["reference_readback"]["preframe_monitor_uA"]:.3f} µA。共享参考偏移先作用在电流镜，再传给所有像素。50 Ω 驱动高阻 MOS 输入时，瞬时充放电仍会改变芯片端电压。在修订快冷正端的第二帧，DAC 内部电压源恒为 {b["reference_readback"]["second_frame_source_mV"][0]:.4f} mV，50 Ω 两端最大压差为 {b["reference_readback"]["peak_DAC_series_drop_uV"]:.1f} µV。此压差已随波形纳入电荷积分。

“慢干扰”在每个独立网表内向上或向下保持 0.5 mV，代表变化远慢于整个观测帧的偏移。周期纹波使用 62.5 kHz 正弦，周期与每组启动间隔相同，高峰或低谷对准每一组点亮的中心附近。周期算例沿用相同电路重新求解。静态正负端覆盖所列偏差同时同向时的响应，其他噪声频率的放大、随机尾部与器件内部噪声另需检查。

![相同像素的原始电流上升沿、平台与参考修改前后比较](reference-budget-pulse.png)

## 改变精度与码值后，冷端和热端分别剩多少

{table(["ff-narrow-plus", "ff-narrow-minus", "ss-narrow-plus", "ss-narrow-minus", "ff-narrow-sine", "ss-narrow-sine", "ff-one-code-lower", "ss-one-code-lower"])}

原方案只改设定电阻的对照仍在快冷正端得到 {rows["ff-only-0p1"]["max_pC"]:.3f} pC。修订方案同时降低板端 DAC 在工作温度的允许偏置与增益残差，用 5 kΩ ±0.1% 设定电阻，再以固定码 1986 留出高侧空间。在同一套器件要求下将请求码再降一档至 1985，快冷高侧余量从 {b["min_margin_pC"]:.3f} 变为 {rows["ff-one-code-lower"]["min_margin_pC"]:.3f} pC，慢热低侧从 {rows["ss-narrow-minus"]["min_margin_pC"]:.3f} 变为 {rows["ss-one-code-lower"]["min_margin_pC"]:.3f} pC。两个端点的余量此消彼长。此单码敏感性比较只涵盖表中两个温压误差组合。

![64 个像素的最低码电荷，分别放大快冷上界和慢热下界](reference-budget-charge.png)

有限输出阻抗、其他误差置零的对照与上阶段理想 497 mV 精细第二帧逐颗相比，电荷最大变化 {qdiff:.4f} pC。该差值包含求解步长的影响。对 1986 码的快冷正端和慢热负端，把求解器允许的最大时步由 250 降到 125 ns，逐颗第二帧电荷最多改变 {fine:.5f} pC。细步长快冷正端到上限余 {rows["ff-narrow-plus-h125"]["min_margin_pC"]:.5f} pC，慢热负端到下限余 {rows["ss-narrow-minus-h125"]["min_margin_pC"]:.5f} pC，两端各有 {rows["ff-narrow-plus-h125"]["all_pass"]} 和 {rows["ss-narrow-minus-h125"]["all_pass"]} 颗同时符合三项要求。两次求解均在 MOS 开关边沿自适应缩小真实时步。ngspice 在部分算例的初始工作点求解中自动更换策略。例如 1985 码快冷正端先尝试电导步进和源步进，之后以瞬态工作点法收敛，并运行到 1,346 µs。该数值过程与从零储能初态施加板端电源阶跃的冷启动仿真分别记录。独立分段积分重算了 {data["native_runs"]} 份原生波形、{data["verified_steps"]:,} 个采样时刻。两种积分算法的最大电荷差为 {data["maximum_charge_reintegration_residual_pC"]:.2e} pC。

保留原 ±1% 电阻和原 DAC 的另一种做法，是以板端实测输出选择每片或每种工况的码。这样可吸收稳定的码偏差和实际电阻值，对校准之后的参考漂移、噪声和片内逐像素失配仍需保留独立余量。主报告另列这一方案在未参与选码的像素上的仿真数据。若产品要求一次出厂写码覆盖全温，仍须跨温保存同一设定重新验证。[校准及冷启动整合报告](README.md)

针对器件选型，应将温度范围内的增益、偏置、非线性、参考源漂移及电阻初始误差和温漂分配到上述预算。台架还需要测 VSET 端和 SENSE 端的干扰谱、DAC 实际驱动负载和 RSET 自热。两个确定性工艺、冻结的 LED、名义互连和定义的板端等效源限定了这次结论。制造离散、光学亮度与实物参考 DAC 仍待验证。

## 如何复跑

先依上一轮[归档与工艺依赖恢复说明](../array8-corners/reproduce.md)恢复上游 R3 提取网表、参考模型和角点原生数据。在仓库根运行以下命令。独立重算可将 `ARRAY8_REF_BUDGET_RERUN` 指向一个新建空目录，重新生成的波形、紧凑数据和报告会保留各自的相对路径。默认原始输出在 `build/array8-ref-budget`。

```sh
python scripts/array8_ref_budget/run.py --jobs 4
python scripts/array8_ref_budget/run.py ff-narrow-plus ss-narrow-minus --step 125 --jobs 2
python scripts/array8_ref_budget/review.py --complete
python scripts/array8_ref_budget/diagram.py
python scripts/array8_ref_budget/report.py
```
"""
    (DOC / "budget.md").write_text(text)


if __name__ == "__main__":
    main()
