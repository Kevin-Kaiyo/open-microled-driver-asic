"""Write the combined-corner results page from the independently verified waveform ledger."""

import json

from calibration import bench
from workpaths import DOC

EV, ROOT = bench.EV, bench.ROOT
NAMES = {
    "hot": "SS 85 °C，双轨 −5%",
    "cold": "FF −40 °C，双轨 +5%",
    "hotLEDhigh": "SS 85 °C，逻辑 −5%，LED +5%",
    "coldLEDlow": "FF −40 °C，逻辑 +5%，LED −5%",
}


def span(rec, a, b, unit=""):
    return f"{rec[a]:.3f} 至 {rec[b]:.3f}{unit}"


def main():
    data = json.loads((EV / "joint-summary.json").read_text())
    cases = data["cases"]
    meter = json.loads((EV / "board-current.json").read_text())["results"]
    lookup = {
        (r["corner"], r["seed"], r["g"], r["mode"], r["vset_mV"]): r for r in cases
    }
    codes = {(r["corner"], r["seed"]): r for r in data["codes"]}
    result = []
    for c in ("hot", "cold"):
        trim = codes[(c, 8111)]
        for v in dict.fromkeys((500, trim["selected_mV"])):
            r = lookup[(c, 8111, 4, "frame", v)]
            result.append(
                f"| {NAMES[c]} | {v} | {span(r, 'full_min_uA', 'full_max_uA')} | {span(r, 'q_min_pC', 'q_max_pC')} | {span(r, 'relative_min_pct', 'relative_max_pct')} | {r['joint_pass']}/64 | {r['heldout_pass']}/56 |"
            )
    screens = []
    for c in ("hot", "cold", "hotLEDhigh", "coldLEDlow"):
        for seed in sorted({r["seed"] for r in cases if r["corner"] == c}):
            for g, v in dict.fromkeys(
                (
                    (8, 500),
                    (4, 500),
                    (
                        4,
                        codes.get(
                            (
                                {"hotLEDhigh": "hot", "coldLEDlow": "cold"}.get(c, c),
                                seed,
                            ),
                            {},
                        ).get("selected_mV", 500),
                    ),
                )
            ):
                r = lookup.get((c, seed, g, "screen", v))
                if r:
                    screens.append(
                        f"| {NAMES[c]} | {seed} | {g} | {v} | {span(r, 'q_min_pC', 'q_max_pC')} | {span(r, 'relative_min_pct', 'relative_max_pct')} | {r['joint_pass']}/16 |"
                    )
    training = []
    for c, seed in sorted(codes):
        r = codes[(c, seed)]
        training.append(
            f"| {NAMES[c]} | {seed} | {r['observed_mean_pC']:.4f} | {r['selected_mV']} |"
        )
    budget = []
    for r in data["local_linear_VSET_estimates"]:
        budget.append(
            f"| {NAMES[r['corner']]} | {r['selected_mV']} | {r['measured_charge_margin_pC']:.3f} | {r['sensitivity_pC_per_mV'][0]:.3f}–{r['sensitivity_pC_per_mV'][1]:.3f} | {r['estimated_VSET_min_mV']:.2f}–{r['estimated_VSET_max_mV']:.2f} |"
        )
    diag = []
    for tag, r in meter.items():
        diag.append(
            f"| {tag} | {r['groups']} | {r['all_rail_pC']:.4f} | {r['all_LED_pC']:.4f} | {r['max_abs_mean_error_pC']:.6f} |"
        )
    text = (
        """# 温压与局部失配同时存在时，怎样调回最低码

本实验问两个问题。共享偏置的建立速度能否支持 1 µs 短脉冲？同一块阵列上的所有像素，能否用同一参考电压同时落在 98–102 pC？前一个问题使用相同开通组合的局部稳态电流归一化，后一个问题直接积分 LED 支路。所有配置均保持 64 颗像素、同一 GDS 提取网表与同一合成 LED 模型。下表中同一随机种子对齐局部器件偏移。SS 与 FF 代表不同全局制造条件。改变温度不会将同一块实物硅从 SS 变成 FF。只对输出管的实际阈值与迁移率偏移另外读回以核对身份。

## 两个完整帧的独立样本

样本 8111 在前一批 16 个直流抽样之外单独选定，未按其表现挑选。每个数字周期长度为 256 µs，波形含两个周期，对 258–514 µs 积分。各角另跑全亮及对应四颗组的长时间导通以取得独立参考。下表的“同时达标”要求该像素全亮 95–105 µA、最低码绝对 98–102 pC、相对本地稳态 ±2% 三项均满足。最后一列仅计算未参加校准的第 1–7 行。

| 条件 | VSET，mV | 全亮电流，µA | 最低码电荷，pC | 相对误差，% | 同时达标 | 校准外像素达标 |
|---|---:|---:|---:|---:|---:|---:|
"""
        + "\n".join(result)
        + """

<figure><img src="joint-charge.png" alt="同一片虚拟阵列在慢热、快冷下64颗像素校准前后的电荷和局部归一化误差"><figcaption>每点是一颗实际接入提取电路的像素。阴影横带是验收区间，最左侧八颗用于确定共享 VSET。两列分别保留自己的工况设定。</figcaption></figure>

## 先减少同时开通数，再决定参考端需要改多少

八颗一起开通会同时给八只输出管的栅极充电。共享 BIAS 暂时下降，脉冲前沿少流过的电荷无法在原定关闭时刻后完全补回。每次开四颗可缩短这个过程。若稳态电流或镜像增益本来已偏高，恢复边沿也可能把绝对电荷推过上限。调 VSET 通过参考源与电流镜改变稳态电流，作用与调整开通的同时性不同。LED 电荷是电气量，光强取决于电流对应的出光效率和温度。

首轮筛查集中在首、末两行共 16 颗，含最低码脉冲、相同组合的长导通与最后的全阵列常亮。每组积分 12 µs，并加上实测暗电流对应的 244 µs。下表用于诊断短脉冲，完整帧结果见上表。相反方向的电源扰动使用同一个样本先复查 500 mV，再沿用训练时确定的参考设定。期间只改变 LED 电源。LED 电源标称 5 V，逻辑供电标称 3.3 V，二极管温度冻结 27 °C，仅改变驱动器温度。网表使用名义电阻和同一份提取互连。

| 条件 | 随机种子 | 同时开通数 | VSET，mV | 首末行电荷，pC | 相对误差，% | 同时达标 |
|---|---:|---:|---:|---:|---:|---:|
"""
        + "\n".join(screens)
        + """

## 校准需要测什么

第一行八颗分两次各开四颗，以八颗平均电荷选一个全阵列共用码。设首行平均为 Q₀，候选参考电压取 500 mV × 100 pC / Q₀，四舍五入到 1 mV，并限制在 475–525 mV。这个一阶比例只选一次电压，实际合格判定全部重新求解非线性晶体管网表。各温度分别选码，同一工况下冻结电压再看其他 56 颗。样本间独立漂移可使一个共享码的可用范围收窄。

| 条件 | 随机种子 | 首行平均电荷，pC | 全阵列共用 VSET，mV |
|---|---:|---:|---:|
"""
        + "\n".join(training)
        + """

训练时可逐组点亮，测量独立 VARRAY 供电端的电流，对整个组窗积分并除像素数。对于同一批典型角原生波形，直接积分全部 64 条 LED 支路形成交叉检查。支路总和与电源的差涵盖提取电容在窗口边界储存或释放的电荷。这个测试不包含仪器噪声、测量分辨率或外部封装去耦电流。单个共享探针只给出组平均。要看单颗离散还需逐颗寻址测量。

| 时序 | 每帧分组数 | VARRAY 一帧积分，pC | 全部 LED 支路，pC | 最大每颗平均偏差，pC |
|---|---:|---:|---:|---:|
"""
        + "\n".join(diag)
        + """

## 从电荷余量估算参考精度预算

两次实际电路求解给出每颗像素从 500 mV 到校准电压时的电荷改变量。以下斜率取每颗自己的 ΔQ/ΔV，再对 64 颗的允许区间取交集。实际电荷余量来自校准点的原生波形。最后一列是围绕这个工作点的一阶估算，适用于规划参考 DAC 精度和后续扫压范围。只有真正跑过的电压点可以列入仿真通过表。板级噪声、设定电阻公差及 LED 热漂移还会占用余量。

| 条件 | 校准 VSET，mV | 距最近电荷界限，pC | 灵敏度范围，pC/mV | 估算全阵列允许 VSET，mV |
|---|---:|---:|---:|---:|
"""
        + "\n".join(budget)
        + f"""

## 数据和证据范围

独立分析程序按端点插值和梯形积分复核 {data["traces_verified"]} 份原生波形、{data["rows_verified"]:,} 个时间点。相同工艺温压与种子的不同激励或设定之间，完成 {data["same_draw_comparisons"]} 次输出管失配数值一致性检查。每份明细保留网表、波形、日志、提取模型与抽样参数文件的 SHA-256。变温的参考 DAC、可查温度的控制逻辑、仪器噪声、实物 LED 结温与光学均匀性均待实物平台验证。[逐案例统计](../../../evidence/array8-joint/joint-summary.json) · [供电端积分误差](../../../evidence/array8-joint/board-current.json) · [重跑方法](reproduce.md)
"""
    )
    DOC.mkdir(parents=True, exist_ok=True)
    (DOC / "joint.md").write_text(text)


if __name__ == "__main__":
    main()
