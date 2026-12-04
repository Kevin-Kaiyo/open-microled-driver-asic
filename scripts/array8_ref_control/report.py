"""Generate the measurement-calibration and digital replay section from checked results."""

import json
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
from matplotlib import font_manager
from matplotlib import pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
EV = ROOT / "evidence/array8-ref-control"
DOC = ROOT / "docs/research/array8-reference"


def read(name):
    return json.loads((EV / name).read_text())


def main():
    selection = read("selection.json")
    gate = read("gate.json")
    model = read("code-budget.json")
    by_spec = {x["spec"]: x for x in model["specs"]}
    families = {f.name for f in font_manager.fontManager.ttflist}
    font = next(
        x
        for x in ["PingFang SC", "Hiragino Sans GB", "Noto Sans CJK SC", "DejaVu Sans"]
        if x in families
    )
    plt.rcParams.update(
        {
            "font.family": [font, "DejaVu Sans"],
            "axes.unicode_minus": False,
            "font.size": 11,
            "axes.spines.top": False,
            "axes.spines.right": False,
        }
    )
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.5), layout="constrained", sharey=True)
    table = []
    meter = []
    for ax, group in zip(axes, selection, strict=True):
        records = [
            read(name + ".json") for name in [group["initial"], *group["validated"]]
        ]
        initial = records[0]
        label = "电流偏高端" if initial["sign"] == 1 else "电流偏低端"
        ax.axhspan(98, 102, color="#deede8")
        ax.axhline(98, color="#657a78", lw=0.8, ls="--")
        ax.axhline(102, color="#657a78", lw=0.8, ls="--")
        ax.axvspan(-0.5, 7.5, color="#8398aa", alpha=0.16)
        for i, (r, color) in enumerate(
            zip(records, ["#ab673c", "#086a69", "#4d6890"], strict=True)
        ):
            style = ["-", "-", "--"][i]
            ax.plot(
                range(64),
                r["charge_pC"],
                lw=1.1,
                ls=style,
                marker="." if i < 2 else None,
                ms=3,
                color=color,
                label=f"码 {r['code']} · {r['phase_deg']}°",
            )
            table.append(
                f"| {label} | {r['RSET_ohm']:,} | {r['code']} | {r['phase_deg']}° | {r['Q_range'][0]:.3f}–{r['Q_range'][1]:.3f} | {r['good']}/64 | {r['held_out_good']}/56 |"
            )
        meter.append(
            f"| {label} | {initial['first_row_meter_pC']:.5f} | {initial['actual_row_mean_pC']:.5f} | {group['shared_code']} | {group['shared_code'] * 0.25:.2f} |"
        )
        ax.set(
            title=f"{label} · RSET = {initial['RSET_ohm']:,} Ω",
            xlim=(-1, 64),
            xlabel="像素序号（灰带内八颗参与校准）",
        )
        ax.legend(frameon=True, framealpha=0.94, edgecolor="none", fontsize=9, loc="best")
    axes[0].set_ylabel("第二个完整帧的最低码电荷（pC）")
    fig.savefig(DOC / "trim-charge.png", dpi=155)
    plt.close(fig)
    native = [r for r in gate["replays"] if "source" in r]
    assert native and any(r.get("matched_pwm_commands") == 64 for r in native)
    words = sum(r["checked_pixel_slots"] for r in native)
    matches = [r for r in native if r.get("matched_pwm_commands") == 64]
    synth = gate["synthesis"]
    text = (
        """# 用仿真采得的首行电荷给整块阵列选码

这组试验保留既有 R3 的 359 只 MOS、完整互连寄生与固定失配样本 8111。在快工艺、−40 °C、双电源 +5% 下，DAC 起始设定为 497 mV（码 1988）。分别施加偏置 ±0.5 mV、增益误差 ±0.1%、局部码非线性 ±0.125 mV 和 5 kΩ 电阻 ±1%。每次取使电流同时偏大的组合或同时偏小的组合。输出阻抗 50 Ω，叠加 31.25 kHz、0.5 mV 峰值的正弦扰动。角点与误差幅度是实验假设。

## 不用逐颗电流就能写入校准码吗

校准使用第一帧第 0–7 号像素。对板端 VARRAY 总电流在 16–48 µs 的两个点亮组窗内积分，除以 8 得首行每颗平均电荷 Q。更新码取最接近 **1988 × 100 pC / Q** 的整数。代码在每个误差端点独立训练一次，再锁定到全部 64 颗。表中“实际首行”来自同时导出的八条独立支路，用于检查供电端读数。实际仪器需区分去耦电容电流与 LED 支路电流，并校准带宽、零偏及时间基准。

| 设定 | 板端首行平均，pC | 实际首行平均，pC | 全阵列新码 | 标称输出，mV |
|---|---:|---:|---:|---:|
"""
        + "\n".join(meter)
        + """

| 容差方向 | RSET，Ω | 参考码 | 纹波相位 | 64 颗电荷，pC | 三项同时通过 | 未训练像素 |
|---|---:|---:|---:|---:|---:|---:|
"""
        + "\n".join(table)
        + """

<figure><img src="trim-charge.png" alt="宽规格参考两端在校准前后及纹波反相时的64颗电荷"><figcaption>每个点是一颗像素。阴影横带表示 98–102 pC 验收区。两组调整后的曲线使用相同参考码，仅改变正弦扰动的初相。</figcaption></figure>

计分采用第二帧 272–528 µs 的有符号阳极支路积分，包含开关边沿及余下暗时隙。电荷训练只用第一帧的一个公共端口。每个运行在 528–529 µs 关闭交流扰动，再于同一静态误差、温压和抽样下测全亮稳态与四颗同组的直流分母。本页的相对误差以静态工作点为分母，噪声专项另外用相位匹配的长导通波形检验动态建立。各运行从 MOS 内部读回相同的 64 组阈值及迁移率抽样。[实际选码依据](../../../evidence/array8-ref-control/selection.json) · [重跑和核算](reproduce.md)

## 选择固定码的余量怎么估算

另从上一轮快冷和慢热各 64 颗的完整帧出发，用每颗在 497 与 500 mV 的有限差分斜率先估算可用码。估算按电压除以电阻计算参考，允许输入扰动达到正负峰值。相应像素的线性近似用于筛选值得运行的网表。

"""
    )
    text += f"原宽规格在两个端点没有共同的合格码。收紧规格后估算的合格码为 {', '.join(str(c) for c in by_spec['precision']['passing_codes'])}。模型中最均衡的是码 {by_spec['precision']['best']['code']}，预测距最近界限约 {by_spec['precision']['best']['charge_headroom_pC']:.3f} pC。实际晶体管级数据见[固定码端点复测](budget.md)。[逐颗斜率和估算结果](../../../evidence/array8-ref-control/code-budget.json)\n\n"
    spec = read("spectrum.json")[-1]
    intrinsic = spec["intrinsic_rms_pC"]
    scale = spec["extra_DAC_rms_pC_per_1nV_per_sqrtHz"]
    text += f"""## 怎样把 DAC 噪声谱换算成电荷

对于能给出输出电压噪声谱密度的 DAC，还可以单独算出随机误差。在快冷高压下让第 0 至 3 颗保持导通，取上一轮最靠近高侧界限的第 0 颗。使用含 50 Ω 输出阻抗的 497 mV 参考，保留 5 kΩ 设定电阻。小信号交流分析从 DAC 注入端扫至像素电流。10 Hz 处增益为 {spec["low_frequency_transfer_uA_per_mV"]:.3f} µA/mV。再用 ngspice 的噪声分析求出整个工作点的电流噪声谱。仿真所用器件、电阻和合成 LED 的噪声参数均来自当前网表。该噪声分析使用 Sparse 求解器，本报告的开关瞬态使用 KLU。[ngspice 47 手册](https://ngspice.sourceforge.io/docs.html)

对平稳噪声，1 µs 矩形电流积分窗的频率权重为 T × sinc(fT)，其中 sinc(x) = sin(πx)/(πx)。将电流的单边功率谱乘以权重的平方，在 10 Hz–1 MHz 内积分并开方，器件自身等效电荷为 **{intrinsic:.4f} pC RMS**。另假设 DAC 输出白噪声密度在该频段恒定，且与像素噪声独立，两项方差可以相加。下表用两个假定密度展示供应商规格如何带入计算。

| 外加 DAC 噪声密度 | 仅 DAC 折算电荷 RMS | 加入模型固有噪声后的 RMS |
|---|---:|---:|
| 20 nV/√Hz | {20 * scale:.4f} pC | {(intrinsic**2 + (20 * scale) ** 2) ** 0.5:.4f} pC |
| 100 nV/√Hz | {100 * scale:.4f} pC | {(intrinsic**2 + (100 * scale) ** 2) ** 0.5:.4f} pC |

这项估算只覆盖导通稳态和指定频段。PWM 开关边沿的时变增益、范围外噪声、实际 DAC 低频谱，以及像素之间的噪声相关性均有待测量。RMS 与确定性纹波的峰值含义不同，两者不能直接相加当作最大偏差或良率。对数频轴每十倍频程分别取 16、32 个间隔复算。[原生谱密度与积分核查](../../../evidence/array8-ref-control/spectrum.json)

"""
    text += f"""## 从监视电流到数字首帧

两级同步寄存器把窗口比较器输出送入 1 MHz 时钟域。同步后连续四拍有效才把 ready 置位。中途出现一个无效样本就重新计数，ready 锁存至外部复位。下一拍解除像素控制器的同步复位，加载图案并输出第零槽。正常、合格不足四拍后重试、运行中复位、一直抖动四类条件都在数字回归中有覆盖。

比较器的模拟输入级和失调在本阶段用行为模型表示。数字寄存器、计数和 PWM 用可综合 Verilog 实现。在 {len(native)} 份实际提取电路波形的逐拍比较结果上，用 Icarus 复核 {words:,} 个像素时隙。在 {len(matches)} 个按就绪时刻启动的首帧台架中，另对照了 64 条 SPICE 驱动源与 RTL 中每颗唯一的开通时隙。模拟端采用顺序回放，到放行边沿前检查实际波形的判决一致性。[RTL 模块](../../../rtl/array8_display_startup.v) · [逐案例回放记录](../../../evidence/array8-ref-control/gate.json)

同一份 GF180 七轨库，参考就绪控制使映射触发器从 {synth["baseline_flops"]} 增到 {synth["flipflops"]} 个，映射面积由 {synth["baseline_um2"]:,.0f} 增到 {synth["area_um2"]:,.0f} µm²。这里覆盖逻辑综合。异步输入的亚稳态、物理放置与时序、比较器共模范围和外部复位仍需设计与验证。
"""
    sense = read("sense-check.json")
    early, delayed = sense["frames"]
    prime = read(sense["prime"] + ".json")
    raw = ROOT / "build/array8-ref-control"
    arr = np.loadtxt(raw / sense["prime"] / "trace.gz")
    fig, ax = plt.subplots(1, 2, figsize=(11, 4.2), layout="constrained")
    ax[0].axhspan(496.25 * 0.99, 496.25 * 1.01, color="#deede8", label="±1% 电压窗口")
    ax[0].plot(
        arr[:, 0] * 1e6, arr[:, 65] * 1000, color="#086a69", label="SENSE 节点仿真"
    )
    ax[0].set(
        xlabel="上电经过时间（µs）",
        ylabel="电压（mV）",
        xlim=(0, 31),
        title="设定电阻上的端电压",
    )
    for f, label, c in [
        (early, "固定放行", "#af6035"),
        (delayed, "就绪后放行", "#405d80"),
    ]:
        a = np.loadtxt(raw / f["case"] / "trace.gz")
        ax[0].axvline(f["time_us"], ls="--", lw=1.3, color=c, label=label)
        ax[1].plot(
            a[:, 0] * 1e6 - f["time_us"],
            a[:, 1] * 1e6,
            color=c,
            label=f"{label} · {f['time_us']} µs",
            lw=1.6,
        )
    ax[1].set(
        xlabel="距该帧第零槽开始（µs）",
        ylabel="第 0 颗 LED 支路电流（µA）",
        xlim=(-0.1, 1.3),
        title="分别对齐第一颗像素的开通边沿",
    )
    for axis in ax:
        axis.legend(frameon=False, fontsize=9)
    fig.savefig(DOC / "sense-start.png", dpi=155)
    plt.close(fig)
    text += f"""## 能否直接监视设定电阻

另在 SENSE 并接 10 MΩ 与 1 pF，观察 5 kΩ 设定电阻上的电压。门限为设定 496.25 mV 的 ±1%，同样经过两级同步并连续确认四拍。这里用码 1985、设定电阻 4995 Ω，DAC 静态偏置、增益、局部非线性均取较高端，并保持恒定。慢工艺、−40 °C、低供电及 64 个 LED 模型与主冷启动台架相同。独立常亮监视 LED 在此接法下保持原接线，提供交叉读数。

SENSE 窗口准许第 {prime["sense_first_us"]} µs 放行，独立监视电流窗口算出的时刻为 {prime["monitor_first_us"]} µs。此前四微秒内的监视电流为 {prime["monitor_4us_range_uA"][0]:.3f}–{prime["monitor_4us_range_uA"][1]:.3f} µA。固定第 {early["time_us"]} µs 放行时，通过 {early["passes"]}/64，电荷 {early["charge_pC"][0]:.3f}–{early["charge_pC"][1]:.3f} pC。按 SENSE 放行后，通过 {delayed["passes"]}/64，电荷 {delayed["charge_pC"][0]:.3f}–{delayed["charge_pC"][1]:.3f} pC。[交叉读数与逐帧记录](../../../evidence/array8-ref-control/sense-check.json)

<figure><img src="sense-start.png" alt="设定电阻端从上电进入电压窗口以及过早放行和按电压窗口放行时首颗LED的电流"><figcaption>左图用上电时刻作为零点。右图把两种放行方式的第一个像素脉冲分别对齐，便于判断 1 µs 内实际建立的电流。</figcaption></figure>

SENSE 取样能看见设定侧建立过程。若电流镜输出侧故障，设定电阻仍可能处在正常窗口内。上表验证的是这一组供电、负载和误差端点。需要检测输出故障时，应单独验证能观察镜像输出的监视支路。
"""
    (DOC / "control.md").write_text(text)


if __name__ == "__main__":
    main()
