"""Refresh the startup report's measured tables from the independently scored native traces."""

import json

from analyze import EV, bench

DOC = bench.ROOT / "docs/research/array8-reference/startup.md"
START = "<!-- measured-startup-begin -->"
END = "<!-- measured-startup-end -->"
LABELS = {
    "stiff-normal": "500 mV，同步上电",
    "stiff-late": "500 mV，参考迟到 14 µs",
    "single-budget-low": "码 1986，低电流端",
    "single-budget-high": "码 1986，高电流端",
    "single1985-budget-low": "码 1985，低电流端",
    "single1985-budget-high": "码 1985，高电流端",
}


def number(v, decimals):
    return f"{v:.{decimals}f}".replace("-", "−")


def span(values, decimals=3):
    return "–".join(
        number(v, max(5, decimals) if abs(v) < 0.1 else decimals) for v in values
    )


def refresh():
    data = json.loads((EV / "summary.json").read_text())
    rows = {
        (x["case"], x["release_mode"]): x for x in data["frames"] if x["step_ns"] == 250
    }
    lines = [
        "## 首帧验证结果",
        "",
        "参考电源延迟 14 µs 时，固定 16 µs 开帧会丢掉开头四颗像素的最低码。窗口将第一个时隙自动移到 36 µs 后，64 颗恢复。正常同步上电时，两种时序均合格，窗口放行进一步缩小首组误差。两组固定码各自对低、高电流端保留相同的负载、供电、参考电阻与取样窗口。每颗像素须同时满足全亮 95–105 µA、首帧最低码 98–102 pC、对本地四颗常亮基准的电荷偏差在 ±2% 以内。",
        "",
        "| 冷启动条件 | 放行方式与时刻 | 首组四颗（pC） | 末行八颗（pC） | 全阵列（pC） | 相对本地直流误差 | 三项合格 |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for case, name in LABELS.items():
        for mode in ("fixed", "window"):
            row = rows.get((case, mode))
            if not row:
                continue
            label = "固定" if mode == "fixed" else "窗口"
            lines.append(
                f"| {name} | {label} {row['start_us']} µs | {span(row['first_group_pC'])} | {span(row['last_row_pC'])} | {span(row['q_pC'])} | {span(row['local_pct'], 2)}% | {row['passed_joint']}/64 |"
            )
    lines.extend(
        [
            "",
            "固定 16 µs 的迟到场景中，最后一行八颗全部合格。逐像素积分指出错误集中在编号 0–3。近零的小负值来自有符号的支路电流积分，其中包含电容充放电及数值残差。[逐像素编号、所在行列、直流值与首帧电荷](../../../evidence/array8-ref-start/pixel-audit.csv)",
            "",
            '<figure><img src="startup-first-frame.png" alt="窗口取样的启动波形与64颗像素首帧电荷，参考迟到时固定开帧的前4个像素缺失"><figcaption>上图为监视电阻两端的真实压差，阴影为允许窗口。下图每个点代表一颗像素的整帧电荷，阴影为 98–102 pC。</figcaption></figure>',
            "",
            '<figure><img src="startup-pulse.png" alt="第一个像素在参考迟到和DAC两个联合端点下的原生支路电流波形"><figcaption>各条波形以本次第 0 槽对齐，背景色为 1 µs 逻辑高电平。左图固定早开时，命令已发出，参考电流尚未建立，LED 支路只有开关瞬态。右图两个 DAC 端点的波形均已建立。</figcaption></figure>',
            "",
            "### 放行前电流建立到什么程度",
            "",
            "| 冷启动条件 | 全亮 64 颗的直流范围（µA） | 首 PWM 前 4 µs 监视支路（µA） | 相对同工况稳态均值的最大偏差 |",
            "|---|---:|---:|---:|",
        ]
    )
    for case, name in LABELS.items():
        rec = rows[(case, "window")]
        lines.append(
            f"| {name} | {span(rec['full_uA'])} | {span(rec['monitor_preceding_4us_uA'])} | {number(rec['monitor_preceding_4us_max_deviation_from_DC_pct'], 3)}% |"
        )
    lines.extend(
        [
            "",
            f"前 4 µs 统计使用原生已接受时间点并对区间两端插值，稳态均值取同工况的 53.9–63.9 µs 空白区间。正常窗口工况将最大时间步从 250 ns 减至 125 ns 后，64 颗中最大的电荷变化为 {number(data['normal_step_delta_pC'], 6)} pC，放行时刻均为 22 µs。含 100 kHz 纹波的两个端点，同组长脉冲在相同纹波相位相隔 10 µs 的最大残余变化为 {number(max(data['dc'][k]['group_endpoint_drift_same_phase_uA'] for k in ('single-budget-low', 'single-budget-high')), 6)} µA。",
            "",
        ]
    )
    difference = max(abs(r["supply_minus_branches_frame_pC"]) for r in data["frames"])
    lines.extend(
        [
            f"另在 VARRAY 电源端积分，并与 64 条 LED 支路的电荷和相减。{len(data['frames'])} 次完整首帧（含时间步复算）中，差值绝对值最大为 {number(difference, 5)} pC，每帧支路总量约 6,000–6,400 pC。此项可发现漏算像素或电流方向写反。",
            "",
        ]
    )
    low, high = (data["dc"][k] for k in ("single-budget-low", "single-budget-high"))
    lines.extend(
        [
            f"同一码值下，低、高端的设定电阻平均电流 V(SENSE)/RSET 分别为 {number(low['set_resistor_mean_uA'], 3)} 与 {number(high['set_resistor_mean_uA'], 3)} µA。独立监视 LED 则分别为 {number(low['monitor_steady_mean_uA'], 3)} 与 {number(high['monitor_steady_mean_uA'], 3)} µA。监视支路与各像素使用同一偏置，但输出管漏极电压、供电和回流压降不同，因此仍需在实际像素支路判断电荷。",
            "",
        ]
    )
    lines.extend(
        [
            "### 把参考 DAC 降低一个码会怎样",
            "",
            "满量程 1.024 V、12 位 DAC 的一步为 0.25 mV。在 5 kΩ 电阻上，对应理想参考电流下降 0.05 µA。1 µs 导通时间给出约 −0.05 pC 的一阶电荷估计。同一误差端点的空白观察、直流与首帧网表已逐行核对，只有 DAC 电压源的直流设定值改变。下表逐像素比较两次完整首帧。电荷余量取 64 颗中离 98 或 102 pC 门槛最近的距离。",
            "",
            "| 同一误差端点 | 首帧时刻 1986 → 1985 | 逐颗电荷差 1985 − 1986（pC） | 码 1986 电荷余量（pC） | 码 1985 电荷余量（pC） |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for endpoint, c in data["fixed_code_step_1986_to_1985"].items():
        lines.append(
            f"| {'低电流端' if endpoint == 'low' else '高电流端'} | {c['frame_start_1986_us']} → {c['frame_start_1985_us']} µs | {span(c['delta_range_pC'], 5)} | {number(c['worst_margin_1986_pC'], 5)} | {number(c['worst_margin_1985_pC'], 5)} |"
        )
    lines.extend(
        [
            "",
            f"正常 500 mV 首帧的时间步复算最大差为 {number(data['normal_step_delta_pC'] * 1000, 3)} fC，供读者与单码电荷差对照。这两个 SS 冷启动端点离 98 pC 下限最近，降低一个码会消耗约 0.05 pC 的首帧下侧余量。固定码的最终选择还取决于快冷高压和慢热低压的稳态上下限。",
            "",
            '<figure><img src="startup-code-step.png" alt="同一像素更改一个DAC码后的首帧电荷差，以及64颗中距电荷门槛最近的一颗"><figcaption>左图每点对应同一颗像素两条原生首帧积分之差，1 fC = 0.001 pC。右图给出两个码在每个启动端点的绝对电荷余量。</figcaption></figure>',
            "",
        ]
    )
    for row in data["blocked"]:
        label = (
            "板端参考轨控制在 0 V，监视命令保持高"
            if "absent" in row["name"]
            else "参考轨正常，单独禁止监视支路"
        )
        lines.append(
            f"- {label}。运行 {row['observed_us']} µs，首帧放行 0 次。后 256 µs，64 支路最高绝对电流为 {number(row['peak_abs_current_after_64us_uA'] * 1e6, 3)} pA，逐像素电荷 {span(row['q_pC'], 6)} pC。"
        )
    historical = data["historical_unloaded_crosscheck"]
    lines.extend(
        [
            "",
            "### 取样支路对阵列的影响",
            "",
            f"加 1 kΩ 前，上一阶段同一 R3、500 mV、5 kΩ、相同 SS 冷角和供电的稳态监视电流为 {number(historical['unloaded_monitor_final_uA'], 5)} µA。插入后为 {number(historical['loaded_quiet_monitor_mean_uA'], 5)} µA，下降 {number(historical['unloaded_monitor_final_uA'] - historical['loaded_quiet_monitor_mean_uA'], 5)} µA。用原始 560 µs 无取样网表的平坦段重算，64 颗的全亮电流最大变化为 {number(historical['full_pixel_max_abs_delta_uA'], 6)} µA，同四颗常亮的最大变化为 {number(historical['matched_pixel_max_abs_delta_uA'], 6)} µA。这组基线从工作点开始、最大步长 550 ns。另从原始零储能 104 µs 网表的 95–99.9 µs 全亮窗口重算，最大变化为 {number(historical['cold_start_full_pixel_max_abs_delta_uA'], 6)} µA。两份基线的网表、波形、日志和提取模型均校验 SHA-256。[历史参照、当前分母和原生记录哈希](../../../evidence/array8-ref-start/summary.json)",
        ]
    )
    if data["sensor_loading"]:
        row = data["sensor_loading"]
        lines.extend(
            [
                "",
                f"本轮另用 0 V 电流探针取代取样电阻，直接施加直流校核图样，从同一零储能条件、同一 250 ns 最大时间步跑满 424 µs。在相同的安静时刻 63.9 µs，监视电流从 {number(row['monitor_uA'][0], 6)} 降至 {number(row['monitor_uA'][1], 6)} µA，变化 {number((1 - row['monitor_uA'][1] / row['monitor_uA'][0]) * 100, 4)}%。取样前后 64 颗全亮和同组常亮的最大变化分别为 {number(row['full_pixel_max_abs_delta_uA'], 6)} µA 与 {number(row['matched_pixel_max_abs_delta_uA'], 6)} µA。",
            ]
        )
    text = DOC.read_text()
    block = START + "\n" + "\n".join(lines) + "\n" + END
    if START in text:
        a, text_b = text.split(START, 1)
        _, b = text_b.split(END, 1)
        text = a + block + b
    else:
        text = text.replace(
            "## 监视电路与放行条件", block + "\n\n## 监视电路与放行条件"
        )
    DOC.write_text(text)


if __name__ == "__main__":
    refresh()
