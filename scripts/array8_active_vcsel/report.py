"""Build the Chinese VCSEL section strictly from characterized operating points and frame results."""
from pathlib import Path
import json
from circuit import ROOT,DOC,EV,OUT


def read(name):
    return json.loads((EV/name).read_text())

def observations():
    dc=read('dc.json');bus=read('dc-ref-bus.json')+read('dc-revisions.json')
    wake=read('wake.json');rx=read('rx.json');dac=read('dac.json')
    frames={r['case']:r for p in sorted(EV.glob('frame-*.json')) for r in [json.loads(p.read_text())]}
    baseline=json.loads((ROOT/'evidence/array8-vcsel/summary.json').read_text())['cases']
    row=lambda corner,typ:next(z for z in wake if z['corner']==corner and z['mode']==typ and not z.get('quiet_data',False) and 'fine' not in z['case'])
    cases=['sshotlow','tt25','ffcoldhigh']
    dctable=[]
    for z in dc:
        if z['corner']!='sshotlow' or z['awake']!=64 or z['resistor_scale']!=1:continue
        cur=z['current_mA']; labs={'top-bottom':'四主干上下端','row-taps':'逐行理想触点','ideal':'理想供回母线'}
        name=labs.get(z['feed'],z['feed'].replace('contact-','逐行触点，Ω/点 '))
        ref={'real':'本地电流镜','clamp':'本地电流镜＋休眠电路','board':'原板端设定'}[z['kind']]
        dctable.append(f"| {name} | {ref} | {min(z['set_mV']):.3f}–{max(z['set_mV']):.3f} | {z['active_pass']}/64 |")
    bustable=[]
    for z in sorted((v for v in bus if v['awake']==64),key=lambda r:(r['reference_bus_ohm_per_segment'],r.get('quiet_bus_fed_both_ends',False))):
        bustable.append(f"| {z['reference_bus_ohm_per_segment']:g} Ω | {'两端' if z.get('quiet_bus_fed_both_ends') else '单端'} | {min(z['set_mV']):.3f}–{max(z['set_mV']):.3f} | {z['active_pass']}/64 |")
    sstable=[]
    for k in ('sleep','clamp','slew'):
        z=row('sshotlow',k);tti=z['turnoff_below_1uA_ns']
        sstable.append(f"| "+{'sleep':'VSET 拉低','clamp':'VSET 拉低＋隔离钳位','slew':'隔离钳位＋200 ns 设定缓升'}[k]+f" | {z['steady_idle_uA']:.3g} | {f'{tti:.2f}' if tti is not None else '未达到'} | {z['wake_within_1pct_of_3mA_ns']:.1f} | {z['wake_peak_mA']:.3f} |")
    rxtable=[]
    for case,a in rx.items():
        q=a['aggregate'];rxtable.append(f"| {case} | {q['fixed']['passed']}/64 | {q['trained']['passed']}/64 | {q['fixed']['min_time_UI']:.4f} → {q['trained']['min_time_UI']:.4f} | {q['trained']['payload_errors']} |")
    frametable=[]
    for name,z in frames.items():
        lab=next(k for k in sorted(baseline,key=len,reverse=True) if name.startswith('frame-'+k+'-'))
        if z['wake']:
            state=f"休眠后，保护间隔 {z['gate_guard_ns']:.0f} ns"+('，Gear2' if name.endswith('gear') else '')
        else:
            state='持续使能'
        if name.endswith('wake-sync'):continue # Independent same-case solver equivalence is reported in prose.
        a=z['score'];frametable.append(f"| {lab} | {state} | {a['train_errors']} / {a['errors']} | {a['one_sided_margin_UI']:.4f} | {a['worst_signed_margin_uAeq']:.3f} | {z['source_positive_pJ']:.3f} |")
    joint=read('rx-actual-wake.json')
    joined=[]
    for case,a in joint.items():
        q=a['aggregate']['trained'];joined.append(f"| {case} | {q['passed']}/64 | {q['min_time_UI']:.4f} | {q['min_amplitude_uAeq']:.2f} | {q['payload_errors']} |")
    for case,a in read('rx-extended-guard.json').items():
        q=a['aggregate']['trained'];joined.append(f"| {case}，4.5 µs | {q['passed']}/64 | {q['min_time_UI']:.4f} | {q['min_amplitude_uAeq']:.2f} | {q['payload_errors']} |")
    calibrated=[]
    for name,suffix in [('SS6.4',''),('SS6.4-holdout',''),('SS6.4','-guard4500-sync'),('SS6.4-holdout','-guard4500-sync'),('TT8.8',''),('SS8.8','')]:
        z=read('trained-'+name+suffix+'.json')
        calibrated.append(f"| {name} | {'4.5' if suffix else '1.049'} | {z['passed']}/64 | {z['min_time_UI']:.4f} | {z['min_amp_uAeq']:.2f} | {z['errors']} |")
    energies=read('guard-energy.json');ge=energies[1]
    waiting=read('readiness.json')
    starttimes='、'.join(f"{z['guard_ns_when_both_1pct']/1000:.3f}" for z in waiting)
    dinfo=[x for x in dac if x['corner']=='sshotlow' and x['Rsegment_ohm']==1000]
    d10=[x for x in dac if x['corner']=='sshotlow' and x['Rsegment_ohm']==10000]
    err=lambda v:max(abs(x['trim_uAeq']-x['code']) for x in v)
    ps=next(x for x in dc if x['corner']=='sshotlow' and x['feed']=='contact-0.1' and x['awake']==1 and x['kind']=='real')['positive_tile_mW']
    off=next(x for x in dc if x['corner']=='sshotlow' and x['feed']=='contact-0.1' and x['awake']==1 and x['kind']=='clamp')['positive_tile_mW']
    qdat=[x for x in bus if x['awake']==1]
    qs=next(x for x in qdat if x.get('quiet_data',False)); activeq=next(x for x in qdat if not x.get('quiet_data',False))
    successful=[read(p.name) for p in sorted(EV.glob('tile-wake-*.json'))]
    tile=[]
    for z in successful:
        cc=z.get('servo_compensation_pF',5);tap=z.get('extra_point_feed_spacing',0)
        descr={0:'原 36 对',-1:'中心加 1 对',1:'每路加 1 对',2:'隔行隔列加 16 对'}[tap]
        tile.append(f"| {z['skew_per_row_ns']} ns | {descr} | {cc:g} pF / {z['step_ns']:g} ns | {z['min_victim_mA']:.3f}–{z['max_victim_mA']:.3f} | {z['max_peak_driver_mA']:.3f} | {z['idle63_tile_mW']:.1f} |")
    txt=f"""# 850 nm VCSEL 阵列的本地设定、逐路接收门槛与休眠

这里保留 8×8、3/7 mA、150 fF、0.5 Ω / 0.2 nH 封装、原输入级 330 Ω 和原接收 5 GHz。SS、TT、FF 分别检查硅驱动慢热低压、典型、快冷高压，已引用的 VCSEL 光电数据仍为 25 °C。一组直流实验联立 64 份有源驱动器和 GDS 电源、回流电阻。激光发射时域及光学汇合的各自范围在下文给出。

![主参考、逐路电流镜、睡眠输出开关和接收门槛DAC实际连接](vcsel-schematic.png)

## 使 150 mV 电流设定跟随每个像素的地

前一阶段将板端的 150 mV 和 326.3 mV 直接送到像素。电流检测和局部稳压反馈使用像素的地。两处地电位不同，检测电阻实际分到的电压随位置改变。

新电路在板端用 GF180 PMOS 差分输入的双级放大器、NMOS 和 15 kΩ 形成负反馈，板端精密 150 mV 输入决定约 10 µA 的主电流。两只二极管连接 PMOS 产生共源共栅偏置 G1、G2。每路两只 32/4 µm 的 PMOS 复制电流，经串联的 17.632 kΩ 和 15 kΩ 流到本路地。于是 VSET 约为本地地加 150 mV，VREGSET 约为本地地加 326.3 mV。电阻下端与该像素的检测源极和调节器分压下端取同一个地抽头。该连接需要在实际有源版图中用独立感测支路落实。

主参考只实例化一次，每个发射器有一对镜像管和两只本地分压电阻。保留的外部边界是一个以板端地为基准的精密 150 mV 源，片上带隙及其上电仍待设计。电流镜供电和两条栅极偏置的布线会引入新的空间误差。

| 慢热 3/7 mA 棋盘，激光电源和回流 | 设定电路 | VSET 相对本地地（mV） | 通过电流 ±1% |
|---|---|---:|---:|
{chr(10).join(dctable)}

逐行馈电案例在每轨 4 根纵向主干的 8 个行交点和底部端点分别送电，共 36 处。有限触点版本在每处加同值串联电阻。该电阻是对键合和上游馈点的灵敏度假设。0.1 Ω/点下把本地两只电阻同步改变 ±0.5%，SS、TT、FF 棋盘九组条件均为 64/64。慢热下两只电阻同时降低 1%，64 路均越过电流误差下限。电阻之间的相对误差、独立检测电阻与 MOS 随机失配仍需另行测试。

![板端与本地参考条件下的阵列电流误差热图](vcsel-reference-map.png)

**为什么还要给参考正电源单独布线。** 另把每行八个发射器的模拟参考正电源、G1 和 G2 沿行连接，相邻给定相同串联电阻。上游 0.1 Ω/点的激光电源和回流保持相同。参考正电源同时给原有伺服放大器供电，其电流在供电线上产生压降。实际栅源电压随距离改变，镜像电流因此出现梯度。

| 参考线路假设段电阻 | 参考沿行馈入 | 本地 VSET（mV） | 合格通道 |
|---:|---|---:|---:|
{chr(10).join(bustable)}

参考网应从两端或多点供电。行内参考电源的电阻和负载应由版图和封装提取。本轮 GDS 几何只覆盖激光电源与回流。[64 路直流证据](../../../evidence/array8-active-vcsel/dc.json) · [参考线两端馈入](../../../evidence/array8-active-vcsel/dc-revisions.json)

## 使发光通道进入真正的低电流状态

低码时，基流支路约 3 mA，调制支路的 4 mA 被导向假负载。关闭一路需要同时处理这两条电流。初版用 MOS 开关把 VSET 切到本地地。低设定附近的有限放大增益、输出摆幅和器件特性仍留下电流。改版给基流、尾流输出 NMOS 各加一对 CMOS 传输门及一个对本地地的栅极放电 NMOS。休眠时断开两组输出管的控制栅，立即放电，同时降低 VSET。激光与假负载稳压器、精密参考和模拟回路保持有电。

| 慢热，低码进入休眠 2 µs | 睡眠导电电流（µA） | 降至 1 µA 并保持的时间（ns） | 恢复并保持 3 mA ±1%（ns） | 唤醒峰值（mA） |
|---|---:|---:|---:|---:|
{chr(10).join(sstable)}

时间从 1 ns 控制边沿结束计起，持续区间截至下次切换或仿真终点。极低关断电流仅表明已低于 1 µA 的仿真判据，数值受低电流延拓和求解容差影响。给 VSET 加 20 kΩ / 10 pF 缓升是一次失败对照。隔离后反馈控制栅可积累误差，重新接入时的瞬态取决于控制环状态。仅减缓设定电压会使慢热峰值达到 {row('sshotlow','slew')['wake_peak_mA']:.2f} mA、快冷达到 {row('ffcoldhigh','slew')['wake_peak_mA']:.2f} mA。保留快设定和独立栅极钳位在三角的峰值均低于 3.04 mA。有限步长对照见原始结果。

![睡眠瞬间和唤醒后微秒尺度光源电流波形](vcsel-wake.png)

在每轨 0.1 Ω/点的真实几何共用电源网，固定中心为高码，其余 63 路都保持低码时，64 套发端的正向总供能约 {ps/1000:.3f} W。关闭这 63 路的两组输出栅极后为 {off/1000:.3f} W。另在 0.25 Ω/段双端模拟参考布线下，同样保持 63 路休眠，将它们的两条外部命令同时置高，让两个上游 CMOS 输出都维持低，从而减少输入衰减电阻的直流功耗。该成对直流对照从 {activeq['positive_tile_mW']/1000:.3f} W 降至 {qs['positive_tile_mW']/1000:.3f} W。双高是休眠协议中的命令组合。稳压器泄放电阻、偏置和参考仍持续耗电。以上是固定码工作点，不按 6.4 Gb/s 除算已交付位能耗。

### 63 路睡眠是否会影响还在工作的那一路

单独的慢热 ngspice 瞬态把 64 份驱动同时接入共用 G1/G2 和 0.1 Ω/点的 GDS 供电/回流。中心第 27 路持续发高码，其余 63 路从棋盘码进入睡眠，随后恢复原码。下表中每一行均以真实瞬态电流计算。分行模式让每一行比前一行晚 80 ns 切换。测试观察连续高码电流和任何一颗发光器件的峰值，动态光串扰另行重放。

| 每行错开 | 供电与回流触点 | 电流环补偿 / 最大步长 | 持续高码中心电流（mA） | 阵列最大瞬时电流/颗（mA） | 63 路休眠窗口功率（mW） |
|---:|---|---:|---:|---:|---:|
{chr(10).join(tile)}

原供回流上错开开关能分散瞬时总电流，但未消除中心反馈观察到的地电位变化。地的突然回落会在光源电流环跟随期间引起短暂上冲。把基流和尾流的补偿电容从 5 pF 改成 1.5 pF，中心过冲反而加剧。沿原 GDS 节点给持续高码中心单独增加一对 0.2 Ω 的供回路径，中心电流就保持在 6.986–7.021 mA。给偶数行、偶数列的 16 个位置增加相同路径时，中心仍冲至 7.150 mA，说明接入位置很重要。给 64 个像素各增加一对，中心电流维持 6.997–7.001 mA，所有发光器件的最大瞬时电流为 7.037 mA。把最大步长从 2 ns 减半到 1 ns 后，中心的极值差小于 1 nA。尚需设计能提供这些端口的实际顶层金属、封装分流和地弹网络，并用任意位置受扰的实载序列验证。

![63 路逐行开关时中心像素导电电流以及本地地弹](vcsel-tile-wake.png)

## 把 4 位本地判决电压接回原接收波形

实验设接收输出 62.5 µAeq 对应 600 mV，每个 µAeq 对应 2 mV。原仿真归一化量与真实 TIA 电压的关系尚须标定。每路用 15 段电阻连接 600 mV 和 630 mV，在 16 个抽头各用一对 GF180 CMOS 开关选择门槛，静态负载 10 MΩ 并联 50 fF。上游参考电压、互补选择码与校准控制在测试边界。在慢热工况，10 kΩ/段时相对理想码的最大误差约 {err(d10):.2f} µAeq。降到 1 kΩ/段后为 {err(dinfo):.2f} µAeq，最高正向轨供能约每路 {max(z['positive_rail_uW'] for z in dinfo):.2f} µW，低压参考吸收的功率独立记账。实际 TIA、比较器、时钟、基准生成器和译码器需要另计功耗。此处直接检验 DAC 的 DC 输出与固定接收模型的组合。

各通道用训练段 448 个已知码元计算高、低两组接收电平的均值，取两者中点并选择最接近的实际 DAC 电平。随后固定各码和单路冻结的采样相位，再评分 4,096 个有效载荷位。独立种子试验沿用上一帧选出的 64 个码。直接邻居的串入光功率取直接耦合的 2%，斜邻居 0.5%。通过条件是每路训练与载荷均零错、幅度至少 7.5 µAeq、单侧时间至少 0.37 UI。

| 上一阶段发射波形，64 路错开 PRBS 相位 | 固定门槛通过 | 逐路 DAC 通过 | 最差时间（UI） | 改后全阵列错位数 / 262,144 |
|---|---:|---:|---:|---:|
{chr(10).join(rxtable)}

![逐路数字码和固定采样时刻下的接收波形](vcsel-threshold.png)

## 用改后的发射器和实际重启码流检查接收

每组重新求解完整 GF180 发射器、跟随本地地的镜像参考、栅极隔离与钳位、原有输入和激光器封装。休眠初态采用关闭通道的直流解。使能后发送与冻结试验逐位相同的完整帧。下表使用原来单通道训练得到的采样相位。收发命令带宽、光源动态、5 GHz 接收响应和负载不变。对每帧所有正向源端口积分再除以 4,096 个尝试有效位，含一整组主参考，但这里驱动一条数据通道。阵列只能按每 64 路共用一次主参考计费。以 SS6.4 对照，原单路活动的冻结发端约 {baseline['SS6.4']['source']['isolated_energy_pJ_per_bit']['positive']:.3f} pJ/尝试有效位。接收端功耗仍须独立验证。

| 模式 | 发射状态 | 训练错 / 载荷错 | 最差时间（UI） | 最低幅度（µAeq） | 发端 pJ/尝试有效位 |
|---|---|---:|---:|---:|---:|
{chr(10).join(frametable)}

深睡通道的初始状态由休眠直流解给定。持续低码使能后，慢热、典型、快冷两支电流环同时进入并维持 3 mA / 4 mA ±1% 的时间依次为 {starttimes} µs。慢热 1.049 µs 时分别只有 2.495 和 3.732 mA。前文 2 µs 短睡后重新建立低码约需 0.799 µs，两种初始状态不能共用一个恢复时间。依此选 4.5 µs 深睡保护间隔，第一位前慢热电流达到 3.001 与 3.978 mA。原相位下单通道从 0.3153 UI 提高到 0.4127 UI，独立码型为 0.4182 UI。零保护对照出现 2,061/4,096 错位。零保护梯形积分在唤醒沿失去收敛，改用 Gear2 完整求解并留存两份记录。其余快速帧使用冻结的位周期/40 最大步长，4.5 µs 的慢建立段允许 0.5 ns。对 1.049 µs 在两种求解方案下复算，单侧时间偏差低于 0.00001 UI，能耗偏差低于 0.00001 pJ/尝试位。[深睡偏置建立](../../../evidence/array8-active-vcsel/readiness.json)

4.5 µs 等待与正式一帧发送需要分别计费。本次慢热 6.4 Gb/s 训练用帧的等待耗能 {ge['guard_nJ']:.2f} nJ，发送窗约 {ge['frame_pJ_per_attempt']:.3f} pJ/尝试有效位，其中单份共享主参考约 0.039 pJ/位。若每次只发 4,096 位就回到深睡，按从使能到最后一位的总供能计算，代价为 {ge['guard_plus_one_frame_pJ_per_attempt']:.2f} pJ/尝试有效位，有效吞吐 {ge['one_frame_payload_rate_including_guard_Gbps']:.3f} Gb/s。若后续帧各保持 640 ns 且无需重复等待，算术上连续至少八帧才可令含唤醒的净速率超过 3.2 Gb/s。多帧的温度漂移和稳态吞吐仍需系统试验。[端口积分和突发吞吐](../../../evidence/array8-active-vcsel/guard-energy.json)

将改后完整发射波形投入 64 路光耦合模型，在同样的相位、光学串扰和前面已经确定的 DAC 码下再评估一遍。每个光学位置独立评分，所有位置共享一个发射单元的原生波形并按数据相位错开。此重放与包含金属、64 份发射器及真实关断边沿的共电源瞬态分别运行。

| 唤醒后的 64 路重放（默认 1.049 µs） | 通过 | 最低时间（UI） | 最低幅度（µAeq） | 载荷错 / 262,144 |
|---|---:|---:|---:|---:|
{chr(10).join(joined)}

短保护间隔的真实发端波形在慢热 6.4 Gb/s 下使历史 DAC 码和冻结相位的阵列时间余量降到 0.2530 UI。为判断是否只须调整接收，另用 448 个已知训练码在每路实测 DAC 的 16 个电平以及冻结相位左右 0.375 UI 范围内的 25 个相位之间选择，步进为 1/32 UI。先减少训练错位，达到 7.5 µAeq 幅度后取训练段最差单侧时间最大的组合。第一次训练选出的 64 个电平码和相位随后锁定，在独立种子帧上逐路原样使用。这里验证时钟校准算法与电阻串 DAC，实际相位插值器仍须设计。

| 真发端重放＋逐路电平与相位校准 | 保护间隔（µs） | 通过 | 最低时间（UI） | 最低幅度（µAeq） | 载荷错 / 262,144 |
|---|---:|---:|---:|---:|---:|
{chr(10).join(calibrated)}

短保护时训练和留出帧各只有 13/64 达标。把深睡保护延至 4.5 µs，原 DAC 码、原相位本已能通过 64 路，两端施加 ±2 mV 的门槛偏移时通过数亦保持 64/64；留出帧在更差的偏移方向仍有 0.3874 UI。联合校准后留出帧最小 0.4034 UI、16.67 µAeq。慢热角 8.8 Gb/s 在 1.049 µs 保护下，即使联合校准仍有 3,598 个载荷错位，没有合格通道；本轮未验证延长该速率的保护间隔能否解决。[冻结 DAC 下两种保护时间](../../../evidence/array8-active-vcsel/rx-extended-guard.json) · [冻结校准的独立帧](../../../evidence/array8-active-vcsel/trained-SS6.4-holdout-guard4500-sync.json)

![慢热两支电流环冷启动和 64 路独立码型的时间余量](vcsel-deep-recovery.png)

通道工作点、眼图阈值和短时间内的观察错位数都有了直接对照。继续研发时需校准实物光路的空间耦合、温度相关阈值电流、本地比较器失调与噪声、睡眠唤醒过程中的激光开启延迟，并对参考与控制布线完成有源版图及寄生提取。完整链路 BER 和实硅能耗仍待台架。

[复现实验](../../../scripts/array8_active_vcsel/README.md) · [原始网表生成器](../../../scripts/array8_active_vcsel/circuit.py) · [关断与唤醒](../../../evidence/array8-active-vcsel/wake.json) · [逐路 DAC](../../../evidence/array8-active-vcsel/dac.json) · [实际唤醒波形重放](../../../evidence/array8-active-vcsel/rx-actual-wake.json) · [逐项核对](../../../evidence/array8-active-vcsel/validation.json)
"""
    (DOC/'vcsel.md').write_text(txt)
if __name__=='__main__':observations()
