"""Draw charge, current rise and pulse-level supply/return evidence from R3 waveforms."""
import json

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
import numpy as np

from run import EVIDENCE, GAP, PATTERNS, PROBES, ROOT, START, WORK
from analyze import native

DOC=ROOT/'docs/research/array8-corners'
TEAL='#14787c'; BLUE='#345c87'; AMBER='#ae6038'; MUTED='#58737c'


def configure():
    families={f.name for f in font_manager.fontManager.ttflist}
    font=next((f for f in ['PingFang SC','Noto Sans CJK SC','Hiragino Sans GB','DejaVu Sans'] if f in families))
    plt.rcParams.update({'font.family':[font,'DejaVu Sans'],'font.size':11,'axes.unicode_minus':False,
                         'axes.spines.top':False,'axes.spines.right':False})


def plot_groups(report):
    a,_=native(WORK/'step-50ns'); groups=report['groups']
    fig,(ax,ar)=plt.subplots(1,2,figsize=(11,4.8),layout='constrained')
    opts=[('r3','8 颗 · 单行',TEAL),('r34','16 颗 · 相邻两行',BLUE),
          ('r2345','32 颗 · 相邻四行','#7e6a97'),('all','64 颗 · 全阵列',AMBER)]
    for name,label,color in opts:
        start=START+GAP*list(PATTERNS).index(name)
        t=(a[:,0]*1e6-start)*1000
        within=(t>=-15)&(t<=410)
        ax.plot(t[within],a[within,28]*1e6,label=label,color=color,lw=1.6)
    ax.set(xlabel='从 PWM 上升沿开始（ns）',ylabel='中心附近像素 27 的 LED 电流（µA）',title='同一颗像素的电流建立过程')
    ax.legend(frameon=False,fontsize=9)
    labels=['单行','相邻两行','分隔两行','相邻四行','间隔四行','八行']
    xx=np.arange(len(labels))
    for i,case in enumerate(groups.values()):
        lo,hi=case['min_local_pct'],case['max_local_pct']
        ar.vlines(i,lo,hi,color=TEAL,lw=3)
        ar.scatter(i,(lo+hi)/2,s=30,color=TEAL)
    ar.axhspan(-2,2,color='#e2f0e8',zorder=0)
    ar.axhline(-2,color=MUTED,lw=.9,ls='--')
    ar.text(.03,.94,'淡绿色为 ±2% 规格',transform=ar.transAxes,va='top',fontsize=9,color=MUTED)
    ar.set(xticks=xx,xticklabels=labels,ylabel='最低码电荷相对本地基准的误差（%）',title='同一组内所有点亮像素的误差范围')
    ar.tick_params(axis='x',rotation=24)
    fig.savefig(DOC/'row-group-waveforms.png',dpi=160)
    plt.close(fig)


def plot_bias():
    result=json.loads((EVIDENCE/'bias.json').read_text())
    fig,(ax,ar)=plt.subplots(1,2,figsize=(10.8,4.3),layout='constrained')
    for name,label,color in [('bias-control','原电路',AMBER),('bias-10nF','临时并联理想 10 nF',TEAL)]:
        trace,sha=native(WORK/name)
        assert sha==result['data'][name]['wave_sha256']
        t=(trace[:,0]*1e6-result['pulse_us'])*1000
        mask=(t>=-25)&(t<550)
        ax.plot(t[mask],trace[mask,1+PROBES.index('v(bias)')],color=color,lw=1.6,label=label)
        ar.plot(t[mask],trace[mask,28]*1e6,color=color,lw=1.6,label=label)
    ax.set(xlabel='从 64 路 PWM 同时上升开始（ns）',ylabel='共享偏置端电压（V）',title='偏置端瞬间失去多少电压')
    ar.set(xlabel='相同时间轴（ns）',ylabel='像素 27 的 LED 电流（µA）',title='偏置变化如何影响电流建立')
    ax.legend(frameon=False,fontsize=9,loc='center right')
    ar.legend(frameon=False,fontsize=9,loc='center right')
    fig.savefig(DOC/'bias-cause.png',dpi=160)
    plt.close(fig)


def plot_banks(report,prev):
    bank=report['bank_result'];old=prev['cases']['stagger_fine']
    fig,(ax,ar)=plt.subplots(1,2,figsize=(10.8,4.5),layout='constrained')
    data=np.asarray([old['relative_pct'],bank['local_error_pct']])
    for values,name,col in zip(data,['逐行 · 8 个同时开启','半行 · 4 个同时开启'],[AMBER,TEAL]):
        ax.plot(np.arange(64),values,color=col,lw=1.25,label=name)
    ax.axhline(-2,color=MUTED,ls='--',lw=1)
    ax.set(xlabel='像素序号（逐行 0 至 63）',ylabel='电荷相对本地基准的偏差（%）',title='完整第二帧的 64 个最低码')
    ax.legend(frameon=False,fontsize=9)
    for name,col,trace,off in [
            ('8 路',AMBER,ROOT/old['source']/'trace.txt.gz',258+3*32),
            ('4 路',TEAL,WORK/'banks-50ns/trace.txt.gz',258+3*32)]:
        a=np.loadtxt(trace)
        t=(a[:,0]*1e6-off)*1000
        mask=(t>=-20)&(t<=180)
        ar.plot(t[mask],a[mask,1:65].sum(axis=1)*1e3,color=col,label=name,lw=1.5)
    ar.set(xlabel='从像素 27 所在行的左半组打开开始（ns）',ylabel='64 颗 LED 支路电流之和（mA）',title='同一行左侧开通时的瞬时总电流')
    ar.legend(frameon=False)
    fig.savefig(DOC/'row-bank-comparison.png',dpi=160)
    plt.close(fig)


if __name__=='__main__':
    configure()
    DOC.mkdir(parents=True,exist_ok=True)
    current=json.loads((EVIDENCE/'pulse.json').read_text())
    prior=json.loads((ROOT/'evidence/array8-active-display/qualified-pixels.json').read_text())['variants']['r3']
    plot_groups(current);plot_banks(current,prior);plot_bias()
