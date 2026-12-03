"""Create the Chinese display verification tables and a pair of spatial current/electrical-charge maps."""
import json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

from figures import DOC, EV, BLUE


def current_maps(rows):
    fig,axes=plt.subplots(2,2,figsize=(8.6,6.7),layout='constrained')
    for i,field in enumerate(('full_dc','cases')):
        values=[np.asarray(s['full_dc']['current_uA'] if i==0 else s['cases']['stagger_fine']['charge_pC']).reshape(8,8) for s in rows]
        low=min(map(np.min,values));high=max(map(np.max,values))
        for j,v in enumerate(values):
            ax=axes[i,j]
            im=ax.imshow(v,cmap='cividis',vmin=low,vmax=high,aspect='auto')
            ax.set(xlabel='列',ylabel='行',xticks=[0,3,7],yticks=[0,3,7])
            ax.set_title(('初版' if j==0 else '加宽回流的修订版')+(' · 全亮直流' if i==0 else ' · 分行错相最低码'),fontsize=12)
            ax.text(.02,.04,f'{v.min():.3f}–{v.max():.3f}',transform=ax.transAxes,bbox=dict(facecolor='white',alpha=.9,edgecolor='none'),fontsize=10)
        fig.colorbar(im,ax=list(axes[i]),shrink=.89,label=('µA' if i==0 else 'pC'))
    fig.suptitle('8×8 有源版图 · 同一位置在修改前后的电流与电荷',color=BLUE,fontweight='bold',fontsize=15)
    fig.savefig(DOC/'display-current-map.png',dpi=170)
    plt.close(fig)


def main():
    stages=json.loads((EV/'qualified-pixels.json').read_text())['variants']
    current_maps([stages['pex'],stages['r3']])
    rows=[]
    for phase in ['sync','stagger_fine']:
        for key,name in [('ideal','理想新布线对照'),('cap','初版仅提取电容和金属标记电阻'),('pex','初版完整 R/C'),('r3','修订版完整 R/C')]:
            q=stages[key]['cases'][phase]
            rows.append(f'| {name} | '+('同相' if phase=='sync' else '逐行错相')+
                        f" | {q['min_charge_pC']:.3f}–{q['max_charge_pC']:.3f} | {q['min_local_pct']:+.3f}% 至 {q['max_local_pct']:+.3f}% | {q['pass_2pct']}/64 | {q['pass_absolute_100pC_2pct']}/64 |")
    s=stages['r3']
    q=s['cases']['stagger_fine']
    sync=s['cases']['sync']
    r1=stages['pex']
    diagnostics=json.loads((EV/'dc-diagnostics.json').read_text())
    false_full=diagnostics['r3_full']['single_op']['monitor_end_uA']
    true_full=diagnostics['r3_full']['constant_code_100us']['monitor_end_uA']
    data_table='\n'.join(rows)
    source=DOC/'display-charge.md'
    vals=f"""# 8×8 显示驱动的有源版图回归

修订版采用一个共享参考、64 路独立的五管输出，纳入供电、回流、偏置和像素内部布线电阻及电容。典型工艺、27 °C 下，逐行错相的最低码有 **{q['pass_2pct']}/64** 颗达到本地直流电荷的 ±2%。按统一的 100 pC 绝对目标计算，有 **{q['pass_absolute_100pC_2pct']}/64** 颗落在 98–102 pC。两项指标分别回答脉冲建立是否充分、最终电荷是否接近设计目标。[逐像素数表](../../../evidence/array8-active-display/qualified-pixels.json)

## 一颗像素如何使用共享参考

PWM 为高时，MN_PASS 把 BIAS 接到输出管 MN_OUT 的栅极，MN_CLAMP 关闭。电流从 5 V 的 VARRAY 经阳极金属、外部 MicroLED 和 MN_OUT 回到本地 VSS。PWM 为低时，反相器把 PWM_B 拉高，MN_CLAMP 将输出管栅极放电，使像素熄灭。64 个选择开关同时接向 BIAS 会引起比逐行开通更大的瞬态负载。

![一个像素的五只晶体管及其电源和参考接法](display-circuit.png)

电气边界包括原 39 管参考和监视支路、320 只局部 MOS、64 颗片外合成电气 LED。每个 PWM 引脚经 10 Ω 受控源驱动。台架保留独立 0.5 V 设定源、5 kΩ 检测电阻、100 Ω 与 15 nF 的参考轨滤波、150 pF 串阻补偿、30 pF 感测端补偿，以及原监视器的外部设定和长期使能。监视用 LED 持续点亮，由另一条 5 V 供电。阵列 AGND 接一个理想板地端口，参考宏 VSS 另外通过 1 Ω、5 nH 接回同一板地。两条回路经片内金属连通。外部 PWM、补偿件、独立基准、板端电源和 LED 均在仿真台架。芯片级启动、64 路保护与封装触点仍需后续验证。

## 全亮时，像素间的电流为什么不同

同一输出在离馈电点较远的位置会遇到更高回流阻抗。输出 NMOS 源端随本地 VSS 上升，实际栅源电压减小。初版全亮范围为 {r1['active_dc_min_uA']:.3f}–{r1['active_dc_max_uA']:.3f} µA，{r1['active_dc_pass_5pct']}/64 满足 100 µA ±5%。加强回流后，同条件范围变为 {s['active_dc_min_uA']:.3f}–{s['active_dc_max_uA']:.3f} µA，{s['active_dc_pass_5pct']}/64 合格。色图在每一行使用共同色标。[供电与回流版图](display-layout.md)

![初版与修订版的8×8全亮电流及最低码电荷热图](display-current-map.png)

## 最低码保住了多少余量

沿用上一轮的 256 个 1 µs 时隙和实测 RTL 转换时刻。台架用 10 ns 上升、下降沿与 990 ns 高电平平台重现 1 µs 的 50% 交点宽度。每行推迟 32 个时隙，同一帧内每颗像素仍导通一个时隙。对 258–514 µs 的第二个完整帧积分 LED 阳极支路的带符号电流，包含结电容分量。归一化分母对同相取所有像素高码时本位置的直流电流乘 1 µs，对错相取仅该行八颗高码时的本位置直流电流乘 1 µs。以下错相数据使用 50 ns 最大步长。ngspice 在开关边沿自适应缩短实际步长。

| 电路边界 | 时序 | 单像素电荷范围，pC | 相对本地电荷的误差 | 本地 ±2% | 统一 100 pC ±2% |
|---|---|---:|---:|---:|---:|
{data_table}

修订版同相最低码的帧内阵列 LED 峰值为 {sync['second_frame_peak_mA']:.3f} mA，错相为 {q['second_frame_peak_mA']:.3f} mA。共享 BIAS 端在第二帧的峰峰变化由 {sync['peak_to_peak_bias_at_port_mV']:.1f} mV 减至 {q['peak_to_peak_bias_at_port_mV']:.1f} mV。中心像素从输入上升沿起算达到本地稳态电流 90% 的时间，分别为 {sync['center_rise90_ns']:.1f} ns 与 {q['center_rise90_ns']:.1f} ns。波形图右下角色标放大像素间的微小差别，白框标出最差本地偏差。该点位于行 {q['worst_local_pixel']//8}、列 {q['worst_local_pixel']%8}。最大步长从 100 ns 减半后，逐颗电荷最大改变量为 {s['max_half_step_difference_pC']:.5f} pC。绝对准度还受到电流镜、基准、设定电阻、供电和随机失配的影响。

![修订后有源阵列的真实输出电流波形与最低电荷误差](display-pex-wave.png)

## 数值工作点的一个陷阱

初版提取电容和金属标记电阻的对照在单次直流求解中打印了完成，但监视电流约 48–51 µA。相同电路恒定输入后的瞬态演化显示，监视电流继续走向约 100 µA，用早先读数做分母会人为制造误差。该对照改用各固定图案 100 µs 建立、读回末 20 µs 的检查。修订版全亮时也出现过类似情况，单次直流求解给出 {false_full:.3f} µA 监视电流，相同设置和负载持续导通 100 µs 后为 {true_full:.3f} µA。修订版另用连续 18 个静态图案，覆盖全关、全开、各行与各列，每个保持 36 µs，比较结束前 6.0 至 0.2 µs 内各路电流。18 个图案均通过，末段逐像素最大漂移为 {s['maximum_dc_scoring_window_drift_uA']:.6f} µA。用像素所在行和列分别寻址，共查对 1,024 个开关状态。面积由独立的逐段积分复算。[工作点反例与独立核验](../../../evidence/array8-active-display/dc-diagnostics.json) · [修订版恒定图案原始证据](../../../evidence/array8-active-display/r3-steady.json)

这里报告 LED 电荷及电流。仍需在像素间测量光量、击穿或漏电失效、赖以产生灰度的短脉冲光效率与温度漂移。小幅调整最低码脉宽的独立对照见[脉宽灵敏度实验](display-trim.md)。当前实验的 1 MHz 是时隙时钟，PWM 周期为 256 µs，重复频率约 3.91 kHz。
"""
    source.write_text(vals)

if __name__=='__main__':
    main()
