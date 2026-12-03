"""Draw paired model maps using the per-pixel results of run.py."""
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'docs/research/array8-first'
S=json.loads((ROOT/'evidence/array8-display/summary.json').read_text())['cases']
plt.rcParams.update({'font.family':'sans-serif','font.sans-serif':['PingFang SC','Noto Sans CJK SC','DejaVu Sans'],
                     'axes.unicode_minus':False,'font.size':11})


def maps(axis, frame, field, unit, title):
    values=[np.asarray(S[feed+'_'+frame][field]).reshape(8,8) for feed in ('corner_1R','corners_1R')]
    lo=min(a.min() for a in values)
    hi=max(a.max() for a in values)
    image=None
    for n,(ax,arr) in enumerate(zip(axis,values,strict=True)):
        image=ax.imshow(arr,vmin=lo,vmax=hi,cmap='viridis',origin='upper')
        ax.set_xticks([0,3,7]);ax.set_yticks([0,3,7])
        ax.set_xlabel('列');ax.set_ylabel('行')
        ax.set_title(('单角供电' if n==0 else '四角供电')+' · '+title,fontweight='bold',fontsize=12)
        for i in ([0] if n==0 else [0,7,56,63]):
            y,x=divmod(i,8)
            ax.plot(x,y,marker='s',fillstyle='none',markersize=12,markeredgecolor='white',markeredgewidth=1.6)
        ax.text(0.5,-.23,f'{arr.min():.3f} – {arr.max():.3f} {unit}',ha='center',transform=ax.transAxes)
    plt.colorbar(image, ax=axis, shrink=.80, label=unit)


fig,axes=plt.subplots(2,2,figsize=(9,8.5),layout='constrained')
maps(list(axes[0]),'full64','current_uA','µA','全亮直流')
maps(list(axes[1]),'min64','charge_pC','pC','最低灰阶单帧净电荷')
fig.suptitle('8×8 显示驱动仿真  |  改变供电与回流接点',fontweight='bold')
fig.supxlabel('白色方框是供电和接地点。每段电源线与回流线均假设为 1 Ω，接点 0.1 Ω。',fontsize=11)
OUT.mkdir(parents=True,exist_ok=True)
fig.savefig(OUT/'display-maps.png',dpi=170,bbox_inches='tight')
plt.close(fig)

fig,(ax,ix)=plt.subplots(2,1,figsize=(9.3,6.3),layout='constrained')
colors=['#245873','#bd6c30']
for label,key,delay,color in [('64 路同相','corners_1R_min64',0,colors[0]),
                            ('每行错开 32 个时隙','corners_stagger_min64',96,colors[1])]:
    raw=np.loadtxt(ROOT/'build/array8-display'/key/'data.txt.gz')
    t=(raw[:,0]-258e-6)*1e6
    full=(t>=-.5)&(t<255)
    ax.plot(t[full],-raw[full,65]*1000,label=label,color=color,lw=1.6)
    around=(t>=delay-.03)&(t<=delay+.35)
    ix.plot((t[around]-delay)*1000,raw[around,67],label=label,color=color,lw=1.8)
ax.set(xlabel='本帧开始后的时间（µs）',ylabel='64 颗 LED 合计电流（mA）',title='每像素均保持 1/256 占空比')
ax.legend(frameon=False,loc='upper right')
ix.set(xlabel='中心像素本行上升沿后的时间（ns）',ylabel='中心 BIAS 对理想地（V）',title='中心像素（行 3，列 3）对应开通时刻')
for a in (ax,ix):
    a.spines[['top','right']].set_visible(False)
    a.grid(alpha=.17)
fig.savefig(OUT/'display-phase.png',dpi=170,bbox_inches='tight')
plt.close(fig)
