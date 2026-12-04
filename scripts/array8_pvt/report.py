"""Render display PVT tables and figures from the audited ledger."""
from pathlib import Path
import json

import numpy as np
import matplotlib as mpl
mpl.use('Agg')
from matplotlib import font_manager, pyplot as plt

ROOT=Path(__file__).resolve().parents[2]
DOC=ROOT/'docs/research/array8-corners'
EV=ROOT/'evidence/array8-pvt'
ALL=json.loads((EV/'pvt.json').read_text())['records']
INDIGO='#234960'
TEAL='#087e80'
ORANGE='#ab6239'
families={f.name for f in font_manager.fontManager.ttflist}
font=next(x for x in ('PingFang SC','Noto Sans CJK SC','Hiragino Sans GB','DejaVu Sans') if x in families)
mpl.rcParams.update({'font.family':font,'font.size':10,'axes.spines.top':False,'axes.spines.right':False,'axes.unicode_minus':False})


def name(c):
    return f"{'TT' if c[0]=='typical' else c[0].upper()} / {c[1]} °C / {c[2]}%"


def range_text(stats, places=3):
    return f"{stats['min']:.{places}f}–{stats['max']:.{places}f}"


def summary_frame(d):
    return f"| {name(d['corner'])} | {4 if d['column_group_offset_ns'] else 8} | {d['set_mV']} | {d['maxstep_ns']} | {range_text(d['full_5pct'])} | {range_text(d['absolute'])} | {range_text(d['relative'])} | {d['full_5pct']['passed']}/{d['absolute']['passed']}/{d['relative']['passed']} |"


def waveform():
    slow=[d for d in ALL if d['mode']=='frame' and d['corner']==['ss',85,95] and d['maxstep_ns']==100]
    fig,axes=plt.subplots(2,1,figsize=(9.0,5.3),sharex=True,layout='constrained')
    for d in sorted(slow,key=lambda d:(d['column_group_offset_ns'],-d['set_mV'])):
        a=np.loadtxt(ROOT/d['raw']/'trace.txt.gz')
        t=(a[:,0]-482e-6)*1e6
        pix=56
        sel=(t>-.15)&(t<1.6)
        settled=np.median(a[(t>-.7)&(t<-.1),68])
        lab=f"{4 if d['column_group_offset_ns'] else 8} 颗同时开，{d['set_mV']} mV"
        color=(ORANGE if d['set_mV']==497 else TEAL) if d['column_group_offset_ns'] else INDIGO
        style='--' if d['set_mV']==497 else '-'
        axes[0].plot(t[sel],a[sel,1+pix]*1e6,lw=1.6,color=color,ls=style,label=lab)
        axes[1].plot(t[sel],(a[sel,68]-settled)*1000,lw=1.6,color=color,ls=style,label=lab)
    axes[0].legend();axes[0].set_ylabel('像素 56 支路电流（µA）')
    axes[1].set_ylabel('共享 BIAS 相对脉冲前（mV）');axes[1].set_xlabel('相对第二帧第 8 行起始时间（µs）')
    axes[0].set_title('慢工艺 / 85 °C / 供电 95% · 同一位置的最低灰阶脉冲',loc='left',color=INDIGO,weight='bold')
    for ax in axes:
        ax.axvline(0,color='#899ba4',lw=.7);ax.axvline(1.,color='#899ba4',lw=.7)
        ax.grid(axis='y',alpha=.18);ax.set_xlim(-.1,1.35)
    fig.savefig(DOC/'pvt-waveform.png',dpi=175);plt.close(fig)


def startup_figure(pair):
    fig,axes=plt.subplots(2,1,figsize=(9.1,5.4),sharex=True,layout='constrained')
    for d in sorted(pair,key=lambda r:r.get('extra_wait_us',0)):
        a=np.loadtxt(ROOT/d['raw']/'trace.txt.gz')
        t=a[:,0]*1e6;sel=(t>=.1)&(t<=38)
        start=16+d.get('extra_wait_us',0);color=INDIGO if start==16 else TEAL
        style='-' if start==16 else '--'
        lab=f'上电后 {start} µs 发首码'
        axes[0].plot(t[sel],a[sel,67]*1e6,ls=style,color=color,lw=1.5,label=lab)
        axes[1].plot(t[sel],a[sel,57]*1e6,ls=style,color=color,lw=1.5,label=lab)
    target=pair[-1]['off_state_monitor_reference_uA']
    axes[0].axhspan(.99*target,1.01*target,alpha=.18,color='#5e986e',label='稳定参考 ±1%')
    axes[0].set_title('低温低压下，提前发送的第一个最低码会遇到尚在建立的参考源',loc='left',weight='bold',color=INDIGO)
    axes[0].set_ylabel('参考监视支路（µA）')
    axes[1].set_ylabel('56 号像素支路（µA）');axes[1].set_xlabel('理想板端电源施加后的时间（µs）')
    for ax in axes:
        ax.grid(axis='y',alpha=.18);ax.set_xlim(.1,38)
        for x in (16,32):ax.axvline(x,color='#899ba4',lw=.7,ls=':')
    axes[0].legend(fontsize=8,loc='lower right')
    fig.savefig(DOC/'pvt-startup.png',dpi=175);plt.close(fig)


def coverage():
    records_by_key={d['key']:d for d in ALL}
    decisions=json.loads((EV/'coverage.json').read_text())['corners']
    grouped=[records_by_key[c['source']] for c in decisions if c['source']]
    if not grouped:return
    grouped.sort(key=lambda d:(['ss','typical','ff','sf','fs'].index(d['corner'][0]),*d['corner'][1:]))
    fig,axs=plt.subplots(2,1,figsize=(11,6.),sharex=True,layout='constrained')
    colors=dict(ss=ORANGE,typical=INDIGO,ff=TEAL,sf='#865687',fs='#5e733e')
    for i,d in enumerate(grouped):
        for ax,field in zip(axs,('absolute','relative')):
            low,high=d[field]['min'],d[field]['max']; col=colors[d['corner'][0]]
            ax.plot([i,i],[low,high],color=col,lw=3)
            ax.plot([i,i],[low,high],'.',color=col,ms=6)
    for ax,limits,title in zip(axs,((98,102),(-2,2)),('每颗最低码整帧电荷（pC）','相对本地同组直流误差（%）')):
        for v in limits: ax.axhline(v,color='#b45e4b',lw=.8,ls='--')
        ax.set_ylabel(title);ax.grid(axis='y',alpha=.18)
    relative_high=max(d['relative']['max'] for d in grouped)
    relative_low=min(d['relative']['min'] for d in grouped)
    if relative_high<0:
        axs[1].set_ylim(min(-2.,relative_low)-.12,max(relative_high,-.65)+.15)
        axs[1].text(.01,.95,'相对偏差合格区间 −2% 至 +2%',transform=axs[1].transAxes,va='top',fontsize=8,color=INDIGO)
    axs[0].set_title('各工况 64 颗像素的最小值与最大值 · 四颗同时开，497 mV',loc='left',weight='bold',color=INDIGO)
    axs[1].set_xticks(range(len(grouped)),[f"{'TT' if d['corner'][0]=='typical' else d['corner'][0].upper()}\n{d['corner'][1]}°\n{d['corner'][2]}%" for d in grouped],fontsize=7)
    axs[1].set_xlabel('MOS 工艺 / 芯片温度 / 同向供电比例')
    fig.savefig(DOC/'pvt-grid.png',dpi=175);plt.close(fig)


def report():
    screens=[d for d in ALL if d['mode']=='screen' and not d.get('from_nominal') and 'uic' not in d['key'] and 'nodeset' not in d['key']]
    screening=[d for d in screens if d['set_mV']==500 and not d['column_group_offset_ns']]
    grids=[d for d in ALL if d['mode']=='grid']
    frames=[d for d in ALL if d['mode']=='frame' and 'denominator' in d]
    parts=['# 同一块 8×8 显示版图在不同硅工艺、温度和供电下的最低灰阶','',
          '[本阶段总览](README.md) · [有源版图与电路](../array8-active/display-layout.md) · [确定性角点逐颗数据](../../../evidence/array8-pvt/pvt.json)','',
          '## 参考电流稳定以后，为什么 1 µs 脉冲仍会失准','',
          '电流源栅极由公共 BIAS 驱动。开关接通时，驱动电路先给栅极和布线寄生电容充电。脉冲前缘失去的电荷在 1 µs 最低码中占比最大。减少同时接入的栅极数可以缩小 BIAS 的瞬时扰动，也会让同一颗像素在脉冲内流过更多电荷。只查看相对误差会漏掉绝对亮度代理量偏高的像素。','',
          '以第八行的 56 号像素为例，抽取网表中的 X0 与 X77 组成 CMOS 反相器。PWM 拉高时 X409 把 BIAS 接到输出管 X154 的栅极 G56，X247 截止。电流由 VARRAY 经阳极测量段、LED、X154 返回地网络。PWM 拉低时 X409 关断，X247 给 G56 放电。不同像素的 X409 连接到同一条有分布阻抗的偏置线。同时选通的栅极越多，偏置节点需要提供的瞬时充电电流越大。','',
          '![公共参考和像素的选通、下拉及输出管连接](../array8-active/display-circuit.png)','',
          'R3 保留先前已修订的共享供电、偏置与回流网。下图可对照八行阵列和参考宏的实际位置。数值实验全部使用同一原生提取网表。','',
          '![同一参考宏及8×8像素的实际有源版图](../array8-active/active-gds.png)','',
          '沿用 R3 整块分布 RC、全部 64 个发光支路、359 只 MOS 和原板端参考。电流分别从每一颗 LED 的串联零伏探针读取。帧长 256 µs，最低码由 10 ns 上升、990 ns 高平台与 10 ns 下降构成。按半幅交点计宽 1 µs。测试采用以下三条同时成立的判据。','',
          '|观察量|通过条件|用途|','|---|---|---|',
          '|64 颗全亮，每颗直流电流|95–105 µA|检查100 µA档稳态偏差|',
          '|每颗最低码的帧电荷 Q|98–102 pC|检查从100 µA × 1 µs得到的绝对目标|',
          '|Q / (本颗同组常亮电流 × 1 µs) − 1|±2%|分离稳态增益和短脉冲建立误差|','',
          '原时序每 32 µs 开一整行。修改后的时序按同一行的左四颗、右四颗分组，每 16 µs 开一组。每颗像素仍每帧收到一个脉冲，修改不增加平均开通时间。第二个可调量是已有板端 VSET，固定 RSET = 5 kΩ。500 mV 对应理想 100 µA，497 mV 对应 99.4 µA。500 → 497 mV 是对整块阵列统一的设定实验。判据始终按产品原定的 100 µA 和 100 pC 计算。','',
          '## 保持发光负载一致','',
          '驱动硅温度取 −40、27、85 °C。输出照旧连接独立的合成二极管，每颗使用同一模型，其实例温度锁定在 27 °C。独立恒流夹具在三种环境给出相同的 2.800011 V（100 µA），去掉实例温度控制后读数为 2.771698、2.800011、2.821364 V。相同负载便于归因，电气积分还不能代替亮度、结温或光效测量。[六组负载夹具记录](../../../evidence/array8-pvt/led-temperature-control.json)','',
          '3.3 V 控制、缓冲、保护与参考电源和 5 V 阵列、参考像素 LED 电源一起乘 0.95、1.00 或 1.05。驱动信号高电平随 3.3 V 同比变化。使用 GF180 确定性 MOS 库与 res_typical，片内模型电阻按该库温度规则变化，提取的普通布线 R/C、封装、板端设定和电阻固定。本节的同向供电扫描和系统章节的独立双域扫描回答不同问题。','',
          '## 从最后一行的快速筛查定位副作用','',
          '保留全部 64 颗真实电路，只给最后一行最低码。短窗内对每颗探针积分，窗外采用该颗已测的关断直流补足到 256 µs。原调度积分窗为 24 µs，四颗同开时每个半行为 16 µs。该方法用于筛选候选改法和安排慢速仿真。受初态、脉冲历史和积分步长影响，最后几百分之一百分点以完整第二帧复测决定。','',
          '|末行条件|同时开|VSET (mV)|绝对电荷 (pC)|相对误差 (%)|绝对 / 相对通过颗数（共 8）|','|---|---:|---:|---:|---:|---:|']
    for d in screens:
        if d['corner'] not in (['ss',85,95],['ff',-40,105],['typical',27,100],['sf',85,95],['fs',85,95],['sf',-40,105],['fs',-40,105]):continue
        parts.append(f"| {name(d['corner'])} | {4 if d['column_group_offset_ns'] else 8} | {d['set_mV']} | {range_text(d['absolute'])} | {range_text(d['relative'])} | {d['absolute']['passed']}/{d['relative']['passed']} |")
    trimmed=[d for d in screens if d['column_group_offset_ns']==16000]
    lookup={(tuple(d['corner']),d['set_mV']):d for d in trimmed}
    slow=('ss',85,95); fast=('ff',-40,105)
    if all((c,v) in lookup for c in (slow,fast) for v in (497,500)):
        lo0=lookup[slow,500]['absolute']['min'];lo1=lookup[slow,497]['absolute']['min']
        hi0=lookup[fast,500]['absolute']['max'];hi1=lookup[fast,497]['absolute']['max']
        ga=(lo0-lo1)/3;gb=(hi0-hi1)/3
        parts+=['',f"用同一末行两点求局部灵敏度，慢热低压最小电荷每降低 1 mV 约减 {ga:.3f} pC，快冷高压最大电荷约减 {gb:.3f} pC。若将这个局部斜率作线性外推，两组末行分别要求 VSET ≥ {497+(98-lo1)/ga:.2f} mV 和 ≤ {497+(102-hi1)/gb:.2f} mV。497 mV 落在交集内。区间只来自两个确定性末行实验，跨像素失配、外部电阻误差和温漂需要单独建立预算。"]
    recoveries=[d for d in ALL if d['corner']==['ss',-40,95] and d['mode']=='screen' and d['set_mV']==500
                and (d.get('from_nominal') or d['key'].endswith('_nodeset'))]
    if len(recoveries)==2:
        a,b=recoveries
        delta=max(abs(np.array(a['pulse_pC'])-b['pulse_pC']))
        parts+=['','## 区分低温偏置求解与电路误差','',
                'SS、−40 °C、双域低压时，直接求初始工作点在动态与真 gmin 步进以及电源步进中发生过收敛困难。第一种复算把相邻已收敛工况的节点电压作为最初的 Newton 猜测，后续电路约束完全释放。第二种让电路从额定供电的稳态出发，在 0.1–0.4 µs 把外部电源移到 95%，随后保持电源，至 16 µs 才开始最低码测量。两种设置使用同一个发光负载、布线与驱动电路。','',
                f"两种方法对末行八颗的逐颗最大差只有 {delta:.5f} pC。该对照支持对此稳定工作分支的脉冲评估。真实冷启动和上电斜率鲁棒性仍需用规定的电源次序、最慢/最快斜率、保护与参考使能时序另外测试。"]
    direct=next((d for d in ALL if d['key']=='ss_-40_95_screen_w0_v500_s300_d0'),None)
    if direct and len(recoveries)==2:
        init=direct['reference_startup']['monitor_uA']
        diff=max(abs(np.array(direct['pulse_pC'])-recoveries[0]['pulse_pC']))
        parts+=['',f"原直接求解后来也完成了瞬态。监视像素在 0、8、15 µs 分别为 {init[0]:.3f}、{init[2]:.3f}、{init[3]:.3f} µA，初始解对应的电流与稳定工作点相距很大。该路径与预置路径的末行逐颗电荷还相差最多 {diff:.3f} pC，记录第一帧必须同时说明上电历史。"]
    cold_pair=[d for d in ALL if d['corner']==['ss',-40,95] and d['mode']=='screen' and '_uic' in d['key'] and d['set_mV']==500]
    if cold_pair:
        parts+=['','从零初始储能施加理想板端电源时，首个最低码另作成对试验。两份网表中 64 路 PWM 时刻统一移动，随后各测量窗随之移动。供电、温度、RSET、同组开通数、开通宽度和边沿全部保持相同。','',
                '|首个最低码时刻 (µs)|发码前参考监视支路 (µA)|稳定到末段参考的 ±1% (µs)|末行 Q (pC)|同组相对误差 (%)|绝对 / 相对合格像素（各8）|',
                '|---:|---:|---:|---:|---:|---:|']
        for d in sorted(cold_pair,key=lambda r:r.get('extra_wait_us',0)):
            entered=d['startup_monitor_settled_within_1pct_us'];status='首码前尚未稳定' if entered is None else f'{entered:.2f}'
            parts.append(f"| {16+d.get('extra_wait_us',0)} | {d['before_first_code_monitor_uA']:.3f} | {status} | {range_text(d['absolute'])} | {range_text(d['relative'])} | {d['absolute']['passed']}/{d['relative']['passed']} |")
        if len(cold_pair)>=2:
            startup_figure(cold_pair)
            parts+=['','![同一零储能初态下，参考电流建立与16/32微秒首脉冲的原生时域波形](pvt-startup.png)']
        parts+=['','稳定时间取最后一次离开 ±1% 区间后重新进入并保持至首码之前的实际样点。此处 1% 是观察参考支路准备状态的诊断门槛。最低灰阶仍以同一 ±2% 电荷判据决定。']
    parts+=['','## 原生分布 RC 的整帧和精度复核','',
            '下表每点积分完整第二帧 [258,514] µs，覆盖 64 颗。每个编组另跑原生晶体管瞬态至同一组稳定常亮，以该组稳态逐颗重新定分母。步长是求解器允许的最大步长，边缘处会自动减小。每颗的第一帧、第二帧和完整签名保存在数据文件中。','',
            '|工况|同时开|VSET (mV)|步长 (ns)|全亮 (µA)|第二帧 (pC)|相对偏差 (%)|通过数 DC/Q/相对（各 64）|','|---|---:|---:|---:|---:|---:|---:|---:|']
    parts.extend(summary_frame(d) for d in frames)
    final_497=[d for d in frames if d['set_mV']==497 and d['maxstep_ns']==100]
    if len(final_497)>=2:
        low=min(d['absolute']['min'] for d in final_497)-98
        high=102-max(d['absolute']['max'] for d in final_497)
        parts+=['',f"两个极端的第二帧在固定 497 mV 下，最小绝对下沿裕量 {low:.3f} pC，最小上沿裕量 {high:.3f} pC。结合上面的局部参考灵敏度，最紧的一侧只有约 1 mV 的板端参考误差预算。实际预算还要容纳 RSET、参考分辨率与失配。"]
    if frames:
        waveform()
        parts+=['','![相对于第二帧最后一行开通时刻，支路电流与共享偏置的实测仿真波形](pvt-waveform.png)','',
                '以下对第二帧第八行的 56 号像素单独积分。有效指令从上升沿 50% 交点至下降沿 50% 交点。脉冲外电荷包括关断尾部、布线的电容耦合电流与其他组在本帧切换的影响。BIAS 峰峰值使用同一脉冲附近约 1.45 µs 的实际端口电压。','',
                '|工况|同时开 / VSET(mV)|开始 100 ns 电荷(pC)|指令窗口内 (pC)|全帧其余时间 (pC)|BIAS 峰峰(mV)|','|---|---:|---:|---:|---:|---:|']
        for d in frames:
            if d['maxstep_ns']!=100:continue
            e=d['edge_decomposition_pixel56']
            parts.append(f"| {name(d['corner'])} | {4 if d['column_group_offset_ns'] else 8} / {d['set_mV']} | {e['leading_100ns_pC']:.3f} | {e['on_command_pC']:.3f} | {e['outside_command_pC']:.3f} | {e['bias_pp_mV']:.2f} |")
    parts+=['','## 第一次完整帧的工艺温压扫描','',
            '在 [16,272] µs 积分整阵列 64 颗实际电荷，每组使用本工况的同组直流。粗筛最大步长 550 ns，准静态段利用自适应步长，开关边沿仍为 10 ns。格点须按实测覆盖阅读。正反限值附近以 100/50 ns 第二帧复核。','',
            '|工况|VSET (mV)|全亮 (µA)|整帧 (pC)|相对偏差 (%)|通过数 DC/Q/相对（各 64）|','|---|---:|---:|---:|---:|---:|']
    for d in sorted(grids,key=lambda d:(['ss','typical','ff','sf','fs'].index(d['corner'][0]),*d['corner'][1:],d['set_mV'])):
        ramp=f" · 从{d.get('start_rail_pct',100)}%预置" if d.get('from_nominal') else ''
        parts.append(f"| {name(d['corner'])}{ramp} | {d['set_mV']} | {range_text(d['full_5pct'])} | {range_text(d['absolute'])} | {range_text(d['relative'])} | {d['full_5pct']['passed']}/{d['absolute']['passed']}/{d['relative']['passed']} |")
    if grids or frames:
        coverage()
    if (DOC/'pvt-grid.png').is_file():
        parts+=['','![角点下64颗像素的最小与最大电荷及相对偏差](pvt-grid.png)']
    ledger=json.loads((EV/'coverage.json').read_text())
    if ledger['refinements']:
        parts+=['','相同工况、相同编组和参考设置的数值复核。下表给出 64 颗中的最大差异。','',
                '|工况与设置|比较对象|最大电荷差 (pC)|最大相对误差差 (百分点)|通过状态不同的像素数|','|---|---|---:|---:|---:|']
        by_key={d['key']:d for d in ALL}
        for item in ledger['refinements']:
            fine=by_key[item['fine']];coarse=by_key[item['comparison']]
            kind='第二帧 100/50 ns' if coarse['mode']=='frame' else '首帧 550 ns / 第二帧 50 ns'
            parts.append(f"| {name(fine['corner'])} · {4 if fine['column_group_offset_ns'] else 8}颗 / {fine['set_mV']} mV | {kind} | {item['max_delta_pC']:.5f} | {item['max_delta_pp']:.5f} | {item['mismatched_decisions']} |")
    base_rows=ledger['baseline_last_row'];direct_ok=sum(r['direct_start']=='completed' for r in base_rows)
    ramp_ok=sum(r['screen_source'] is not None and r['direct_start']!='completed' for r in base_rows)
    parts+=['',f"原时序 500 mV 的独立末行筛查清单包含 {len(base_rows)} 项，其中 {direct_ok} 项从目标供电直接求初态并得到完整记录，{ramp_ok} 项通过额定供电预置后测得。剩余 {len(base_rows)-direct_ok-ramp_ok} 项还没有完整记录。该清单独立于 497 mV 的全阵列验证。"]
    if ledger['solver_failures']:
        parts+=['','求解失败的原始尝试也保留在清单中。']
        for failure in ledger['solver_failures']:
            parts.append(f"- `{failure['key']}` 的求解器报告 `{failure['reason'][0]}`。失败网表与日志哈希可用于复查。")
    decisions=ledger['corners']
    counts={status:sum(c['review']==status for c in decisions) for status in ('passed','failed','pending')}
    parts+=['',f"全片固定 497 mV 和四分组的 31 项验证清单中，{counts['passed']} 项三条判据同时通过，{counts['failed']} 项越限，{counts['pending']} 项仍待取得完整波形和对应分母。每个工况优先采用较细步长的第二帧，其他工况采用第一完整帧。[逐角清单与个别像素极值](../../../evidence/array8-pvt/coverage.json)",'','## 证据的覆盖范围与复算','',
            f'末行原时序短窗原生筛查已有 {len(screening)} 个不同工况。全阵列每点的绝对电荷、匹配分组直流、极值像素编号、源端电荷守恒差和原始波形 SHA-256 可在逐颗数据中查看。三个稳态读数检查最后若干微秒期间的最大峰峰漂移，限值 0.025 µA。电流角点仿真与光学测量、良率资格之间仍需要实测像素、时间温度档案、器件统计和板级样件建立对应关系。','',
            '在已恢复 R3 与前级参考输入的环境中，用项目含 NumPy 的 Python 执行。网表生成器首先核对 R3 原生 PEX 指纹。对混合角另传 --corner sf:85:95 等参数。对修改方案的整帧基准与步长复核使用同样角点和分组。','',
            '```sh',
            'python scripts/array8_pvt/check_led.py',
            'python scripts/array8_pvt/run.py --jobs 4',
            'python scripts/array8_pvt/run.py --mode grid --step 550 --subphase 16000 --jobs 4',
            'python scripts/array8_pvt/run.py --corner ss:85:95 --mode dc --subphase 16000 --set-mv 497',
            'python scripts/array8_pvt/run.py --corner ss:85:95 --mode frame --step 100 --subphase 16000 --set-mv 497',
            'python scripts/array8_pvt/run.py --corner ss:85:95 --mode frame --step 50 --subphase 16000 --set-mv 497',
            'python scripts/array8_pvt/score.py --require-complete',
            'python scripts/array8_pvt/report.py','```','',
            '用 `python scripts/array8_pvt/replay.py` 列出已归档的实验，再传入完整 run key 即可复算其同一组参数。在包含原始证据的目录会先核验现有网表和波形哈希。在已恢复上游输入、尚无该次输出的独立目录会重新发起 ngspice 求解并比对数值。','']
    checked=[d for d in ALL if 'q_source_minus_pixels_pC' in d]
    if checked:
        discrepancy=max(checked,key=lambda r:abs(r['q_source_minus_pixels_pC']))
        delta=abs(discrepancy['q_source_minus_pixels_pC']);total=sum(discrepancy['charge_pC'])
        checks=f"源端交叉核算对每个整帧积分 VARRAY 端口总电流，与 64 个 LED 探针的有符号电荷和比较。在 {len(checked)} 次完整记录中，最大差为 {delta:.3f} pC，占该帧总电荷 {100*delta/total:.5f}%。该差值同时包含首尾储存在原生寄生电容中的净电荷变化和数值积分残差。"
        position=parts.index('## 证据的覆盖范围与复算')+2
        parts[position:position]=[checks,'']
    selection={d['key']:d for d in ALL}
    resolved=[selection[r['source']] for r in decisions if r['source']]
    if resolved:
        samples=[(q,d,k) for d in resolved for k,q in enumerate(d['charge_pC'])]
        lo,lo_run,lo_k=min(samples,key=lambda x:x[0]);hi,hi_run,hi_k=max(samples,key=lambda x:x[0])
        worst,bad_run,bad_k=max([(v,d,k) for d in resolved for k,v in enumerate(d['relative_pct'])],key=lambda x:abs(x[0]))
        fn=lambda k:f'第{k//8+1}行第{k%8+1}列'
        matched=[d for d in ALL if d['mode'] in ('grid','frame') and 'relative' in d
                 and d['set_mV']==497 and d['column_group_offset_ns']==16000]
        all_lo=min(d['absolute']['min'] for d in matched);all_hi=max(d['absolute']['max'] for d in matched)
        parts[3:3]=['',f"**四颗同时点亮、全片参考设为 497 mV 后，{counts['passed']}/{len(decisions)} 个计划工况已同时满足全亮直流、最低码绝对电荷及本地相对误差三项判据。** 逐角优先选用较细第二帧的 {len(resolved)*64} 个像素与工况组合，整帧电荷为 {lo:.3f}–{hi:.3f} pC。低端在 {name(lo_run['corner'])} 的{fn(lo_k)}，高端在 {name(hi_run['corner'])} 的{fn(hi_k)}。最紧的局部动态偏差为 {worst:.3f}%，位于 {name(bad_run['corner'])} 的{fn(bad_k)}。把不同初态的首帧与步长复核全部计入，已观察的电荷包络为 {all_lo:.3f}–{all_hi:.3f} pC。这些都是同一份 8×8 版图在确定性参数模型下的电气结果。"]
    (DOC/'pvt.md').write_text('\n'.join(parts))

if __name__=='__main__':report()
