"""Build the Chinese research section from the audited native noise ledger."""

import json

from run import DOC, EV, F0


def fmt_range(seq, unit=""):
    return f"{min(seq):.3f} 至 {max(seq):.3f}{unit}"


def build():
    report = json.loads((EV / "noise.json").read_text())
    records = {(r["case"], r["step_ns"]): r for r in report["cases"]}
    clean = records[("quiet", 100)]
    pos = records[("frame-pos", 100)]
    stress = records[("frame-stress", 100)]
    over_limit = [str(i) for i, q in enumerate(stress["q_pC"]) if q > 102]
    modest = [r for r in report["cases"] if r["case"] not in ("quiet", "frame-stress")]
    narrowest = min(modest, key=lambda r: r["high_margin_pC"])
    table = []
    for name, label, step in [
        ("quiet", "静音", 100),
        ("frame-pos", "3.90625 kHz，首组正峰", 200),
        ("frame-neg", "3.90625 kHz，首组负峰", 200),
        ("group-pos", "62.5 kHz，首组正峰", 200),
        ("group-neg", "62.5 kHz，首组负峰", 200),
        ("slot4-pos", "250 kHz，首组正峰", 200),
        ("slot4-neg", "250 kHz，首组负峰", 200),
        ("three-spurs", "三个确定性频率", 200),
        ("noise-1701", "12 条谱线，随机相位 1701", 100),
        ("noise-1702", "12 条谱线，随机相位 1702", 100),
        ("frame-stress", "3.90625 kHz，首组正峰，压力对照", 100),
    ]:
        r = records[(name, step)]
        table.append(
            f"| {label} | {r['noise_peak_mV']:.3f} / {r['noise_rms_mV']:.3f} | {r['min_q_pC']:.3f}–{r['max_q_pC']:.3f} | {r['high_margin_pC']:.3f} | {r['absolute_pass']}/{r['local_pass']}/{r['all_pass']} |"
        )
    by_frequency = []
    for tag, h in (("frame-pos", 1), ("group-pos", 16), ("slot4-pos", 64)):
        r = records[(tag, 200)]
        signal = r["spectrum_all_on"][0]
        by_frequency.append(
            f"| {F0 * h / 1000:.5g} | {signal['sensed_gain_V_per_V']:.3f} | {signal['sensed_phase_deg']:.1f} | {signal['monitor_uA_per_mV']:.3f} | {signal['pixel0_uA_per_mV']:.3f} | {fmt_range(r['delta_to_quiet_pC'])} |"
        )
    controls = report["quiet_against_frozen"]
    max_step_delta = max(
        v["maximum_charge_change_pC"] for v in report["step_refinements"].values()
    )
    result = (
        f"""# 快冷高压下，参考端噪声会吃掉多少最低灰阶电荷余量

8×8 阵列使用原 R3 全寄生网表、快工艺、−40 °C 和两路电源 +5%。每次开四颗，相邻两组的开通起点相隔 16 µs，每个最低码的半幅脉宽为 1 µs。原有 102 pC 上限只比最强像素高 0.203 pC。这里把设定电阻固定为 5 kΩ、静态参考固定为 497 mV，单独检验 DAC 输出端的扰动。将板端输出阻抗设为 50 Ω 后，安静参考的最强像素为 **{clean["max_q_pC"]:.3f} pC**。所测输入峰值受限于 0.5 mV 的图案中，最紧上侧余量为 **{narrowest["high_margin_pC"]:.3f} pC**，该图案有 **{narrowest["all_pass"]}/64** 颗同时符合三项判据。其他部件的误差还会共同占用这段余量。[静态精度与电阻预算](budget.md)

## 参考端怎样影响每一次 1 µs 的导通

<figure><img src="noise-circuit.png" alt="板端电压源串联输出阻抗接到差分参考输入，PMOS 调节支路经外接设定电阻反馈，匹配 PMOS 将参考复制到 BIAS"><figcaption>DAC 的 12 位满量程取 1.024 V，1 LSB = 0.25 mV，码 1988 正好对应 497 mV。50 Ω 位于板端电压驱动器输出，5 kΩ 与 30 pF 并联接在调节管的 SENSE 端。放大器另有 N2 节点的 150 pF 补偿网络。内部差分级和补偿级在图中合并为 A，计算使用完整晶体管电路。双极性的 e(t) 加在 50 Ω 前，仿真同时保存 50 Ω 后的芯片 VSET 电压。</figcaption></figure>

静音仿真中，第二帧内芯片 VSET 与 DAC 内部开路电压之差为 **{fmt_range(clean["frame_pin_minus_source_range_mV"], " mV")}**。在随后 64 颗一起切到常亮的瞬间（{clean["native_max_pin_drop_time_us"]:.3f} µs），压差绝对值才达到 {clean["native_max_pin_minus_source_mV"]:.3f} mV。这是 50 Ω 输出电阻上的瞬态压降。当参考端 VSET 升高，输入对 XR_PD1 / XR_PD2 的电流向 SENSE 侧转移，N2 上升。XR_NSTAGE 随即下拉 CTRL，让 PMOS 调节管 XR_PREG 和复制管 XR_POUT 的源栅电压一同增加。前一支提高设定电阻上的电流，后一支提高 BIAS 对应的像素镜像电流。SENSE 的回授使调节过程逐渐稳定。在缓慢变化并且反馈充分时，电阻电流的变化量可用 ΔI ≈ ΔVSENSE / 5 kΩ 估算。0.5 mV 对应约 0.1 µA，持续 1 µs 相当于 0.1 pC，已经与剩余余量同一个数量级。频率升高后，参考环路的幅相、PWM 取样的相位以及脉冲积分窗共同决定结果。[实际参考源与输出网络](../../../layout/array8_active/r3/schematic.spice)

## 频率、相位与最差像素

第二帧从 258 µs 起逐颗积分至 514 µs，包含正、负瞬态电流。每种噪声的每组四颗随后保持长亮，开通约 12 µs 后，在与该组最低码相同的噪声相位取 1 µs 电流平均。每个对照都保留相同开通数、空间位置与电源回流。全部 64 颗同时常亮后再取连续 256 µs 均值。每行的三项计数依次为绝对电荷 98–102 pC 合格数、相对局部稳态 ±2% 合格数、包含全亮 95–105 µA 的三项同时合格数。

| 注入波形 | 峰值 / RMS，mV | 64 颗电荷范围，pC | 距 102 pC 的最小余量，pC | 绝对 / 相对 / 三项，颗 |
|---|---:|---:|---:|---:|
"""
        + "\n".join(table)
        + """

<figure><img src="noise-frequency.png" alt="不同频率的正负峰相位对整阵列最小电荷余量和每颗电荷变化的影响"><figcaption>不同像素组每隔 16 µs 点亮。第一组脉冲中心位于 258.505 µs。3.90625 kHz 正好每帧一个振荡周期，62.5 kHz 每组一个周期，250 kHz 每组四个周期。首组正峰与负峰由 DAC 输出端定义。取样的相位经过参考环路后还会移动。</figcaption></figure>

3.90625 kHz 的周期覆盖 16 个开通组，同一输入扰动可使不同组一部分增加电荷、一部分减少电荷。62.5 kHz 和 250 kHz 的周期分别为组间隔的 1 倍和四分之一，因此各组重复采到相同相位，空间差异主要由驱动版图与原有导通状态决定。判断最低码精度时，需要同时观察幅度、相位和逐颗电荷，单个全阵列平均电流会掩盖这些位置差别。

下表从全亮稳定后的 256 µs 电压、电流波形提取注入频率处的复数分量。增益为 SENSE 与 DAC 输出开路电压的幅度之比。后两列电流灵敏度分别由监视 LED 和像素 0 的原生支路读回。末列是第二显示帧逐颗与安静参考作差。三个频点提供独立观察，频点之间的峰值仍需更密扫频验证。

| 频率，kHz | SENSE 增益，V/V | SENSE 相位，° | 监视支路，µA/mV | 全亮像素 0，µA/mV | 各像素脉冲 ΔQ，pC |
|---|---:|---:|---:|---:|---:|
"""
        + "\n".join(by_frequency)
        + f"""

## 在同一频率提高噪声幅值

把 3.90625 kHz 正峰与第一组保持对齐，输入峰值从 0.5 mV 增至 2 mV，最大电荷从 **{pos["max_q_pC"]:.3f} 升至 {stress["max_q_pC"]:.3f} pC**，三项同时合格从 **{pos["all_pass"]}/64 变为 {stress["all_pass"]}/64**。将这一频率成分压回 0.5 mV，是同一晶体管电路、同一位置和同一步长的直接反向对照。DAC 的直流设定、像素的 PWM 脉宽和片内布线均使用同一版本。压力点中的越限像素序号为 {"、".join(over_limit)}，相对同相稳态分母仍有 {stress["local_pass"]}/64 颗合格。参考扰动同时抬高导通电流和同相稳态分母，因此相对判据能通过，绝对电荷仍会超过 102 pC。

<figure><img src="noise-pulse.png" alt="静音、0.5 mV 与2 mV峰值同相注入时像素0的原生电流脉冲及64颗整帧电荷"><figcaption>左侧三条电流曲线在整脉冲纵轴上接近重合，插图放大平台电流相对静音的差值。右侧每个点对应一颗像素的实际积分电荷。</figcaption></figure>

三频图案的频率为 3.90625、62.5、250 kHz，幅度分别为 0.25、0.15、0.10 mV，初相分别为 30°、170°、−40°。另外两组使用同一组 12 条离散谱线，频率跨度 3.90625–250 kHz，采用固定种子生成彼此独立的相位，保留完整系数。对连续时间峰值用细网格采样加导数上界归一化，保证输入绝对值不超过 0.5 mV。各图案以 256 µs 为周期。所有幅值来自工程假设，实际器件的噪声功率谱、低频漂移与板端供电干扰需由台架测定。本次瞬态计算只注入已知输入电压波形。器件模型的本征噪声另以四颗稳态点亮时的 10 Hz–1 MHz 小信号谱估算。器件噪声叠加到整帧开关瞬态的分布及板端实测谱仍待验证。有限样本及频点可用于定位敏感相位，量产失效率仍需统计数据。[四颗导通工作点的小信号谱计算](../../../scripts/array8_ref_control/spectrum.py)

## 如何独立复核

这组记录包含 {len(records)} 个原生 ngspice 瞬态与 {report["checked_rows"]:,} 个时间点。每个网表同时测量最低码、同组同相位稳态分母和全亮电流。安静参考与前一阶段采用理想输出阻抗的结果相比，64 颗电荷的最大差为 {controls["max_delta_charge_pC"]:.5f} pC，局部分母差为 {controls["max_delta_reference_uA"]:.5f} µA。静音及 3.90625 kHz 正峰两个案例将时间步长上限从 200 ns 减半，逐颗电荷最大变化 {max_step_delta:.5f} pC。开关边沿由 ngspice 自适应加密。积分复核使用原始浮点时间点。

从本轮归档恢复原始波形及[上一阶段复现说明](../array8-corners/reproduce.md)中的 R3 帧网表、全 RC、参考电路和模型输入后，在仓库根目录运行以下命令。对已经恢复的本阶段输出，分析与出图可直接从 `check.py` 开始。独立重跑求解时在新的工作副本中只恢复上游输入。

```sh
python scripts/array8_ref_noise/run.py quiet frame-pos frame-neg group-pos group-neg slot4-pos slot4-neg three-spurs --step 200 --jobs 3
python scripts/array8_ref_noise/run.py quiet frame-pos frame-stress noise-1701 noise-1702 --step 100 --jobs 3
python scripts/array8_ref_noise/check.py
python scripts/array8_ref_noise/figures.py
python scripts/array8_ref_noise/report.py
```

[逐颗电荷、相位对照与原件哈希](../../../evidence/array8-ref-noise/noise.json) · [各工况汇总 CSV](../../../evidence/array8-ref-noise/noise.csv)
"""
    )
    DOC.mkdir(parents=True, exist_ok=True)
    (DOC / "noise.md").write_text(result)


if __name__ == "__main__":
    build()
