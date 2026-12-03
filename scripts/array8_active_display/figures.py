"""Draw the switch-level circuit and native extracted-current evidence for one display pixel."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Polygon
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT/'build/array8-active-display'
EV = ROOT/'evidence/array8-active-display'
DOC = ROOT/'docs/research/array8-active'
BLUE, TEAL, GRAY = '#253d53', '#007d79', '#587179'
plt.rcParams.update({'font.family':'sans-serif','font.sans-serif':['PingFang SC','Noto Sans CJK SC','DejaVu Sans'],
                     'axes.unicode_minus':False,'font.size':11})


def schematic():
    fig,axes=plt.subplots(1,3,figsize=(12.8,5.2),layout='constrained')
    fig.suptitle('一个显示像素的五只 MOS 与共享偏置',fontsize=18,fontweight='bold',color=BLUE)
    def wire(ax,*points):
        xs,ys=zip(*points)
        ax.plot(xs,ys,color=BLUE,linewidth=1.65,solid_capstyle='round')
    def label(ax,x,y,txt,**kw):
        ax.text(x,y,txt,color=kw.pop('color',BLUE),fontsize=kw.pop('fontsize',10),**kw)
    def dot(ax,x,y):
        ax.add_patch(Circle((x,y),.043,color=BLUE))
    def ground(ax,x,y):
        wire(ax,(x,y),(x,y-.18))
        for j,w in enumerate((.24,.16,.08)):
            wire(ax,(x-w,y-.19-j*.065),(x+w,y-.19-j*.065))
    def mos(ax,x,y,p=False):
        # D/S vertical terminals, gate to the left, body port to the right.
        for ym,yM in ((-.38,-.19),(-.095,.095),(.19,.38)):
            wire(ax,(x,y+ym),(x,y+yM))
        gate=x-.105
        wire(ax,(gate,y-.34),(gate,y+.34))
        wire(ax,(x,y+.28),(x+.35,y+.28),(x+.35,y+.57))
        wire(ax,(x,y-.28),(x+.35,y-.28),(x+.35,y-.57))
        wire(ax,(x+.12,y),(x+.74,y))
        left,right=(x+.17,x+.45) if p else (x+.45,x+.17)
        ax.annotate('',xy=(right,y),xytext=(left,y),arrowprops=dict(arrowstyle='-|>',color=BLUE,lw=1.3,mutation_scale=10))
        wire(ax,(gate,y),(x-.62,y))
        return x+.35
    for ax,title in zip(axes,['本地 CMOS 反相器','偏置选通与栅极放电','恒流输出与外部 MicroLED']):
        ax.set(xlim=(-.18,4.50),ylim=(-.5,4.45),aspect='equal')
        ax.axis('off')
        ax.set_title(title,fontsize=13,pad=0,color=TEAL,fontweight='bold')
    ax=axes[0]
    x=.95
    dx=mos(ax,x,3.05,True);mos(ax,x,1.13)
    wire(ax,(dx,3.62),(dx,3.98));label(ax,dx,4.06,'VBUF',ha='center')
    wire(ax,(dx,2.48),(dx,1.7));dot(ax,dx,2.12);wire(ax,(dx,2.12),(2.01,2.12))
    label(ax,2.06,2.12,'PWM_B[k]',va='center',color=TEAL)
    ground(ax,dx,.56);label(ax,dx,.04,'本地 VSS',ha='center')
    wire(ax,(.33,1.13),(.18,1.13),(.18,3.05),(.33,3.05));dot(ax,.18,2.13)
    label(ax,.12,2.13,'PWM[k]',ha='right',va='center',rotation=90,fontsize=9)
    for y,body,device in [(3.05,'VBUF','MP_INV  4 / 1'),(1.13,'VSS','MN_INV  2 / 1')]:
        label(ax,x+.84,y-.03,'B → '+body,va='center',fontsize=9)
        label(ax,2.04,y+.36,device,fontweight='bold',fontsize=9)
    ax=axes[1];x=1.0;dx=mos(ax,x,3.05);mos(ax,x,1.13)
    wire(ax,(dx,3.62),(dx,3.98));label(ax,dx,4.06,'BIAS（共享参考）',ha='center')
    wire(ax,(dx,2.48),(dx,1.70));dot(ax,dx,2.12);wire(ax,(dx,2.12),(2.05,2.12))
    label(ax,2.12,2.12,'VG[k] → 输出管栅极',va='center',color=TEAL)
    for y,gate,device in [(3.05,'PWM[k]','MN_PASS  2 / 1'),(1.13,'PWM_B[k]','MN_CLAMP  2 / 1')]:
        label(ax,.35,y+.12,gate,ha='center',fontsize=9)
        label(ax,x+.84,y-.03,'B → VSS',va='center',fontsize=9)
        label(ax,2.08,y+.36,device,fontweight='bold',fontsize=9)
    ground(ax,dx,.56);label(ax,dx,.04,'本地 VSS',ha='center')
    ax=axes[2];x=1.0;dx=mos(ax,x,.98)
    label(ax,.23,1.12,'VG[k]',ha='center',color=TEAL)
    label(ax,1.86,.98,'B → VSS',va='center',fontsize=9); label(ax,2.06,1.34,'MN_OUT  20 / 4',fontweight='bold',fontsize=9)
    ground(ax,dx,.41);label(ax,dx,-.08,'本地 VSS',ha='center')
    wire(ax,(dx,1.55),(dx,2.00));dot(ax,dx,1.78);label(ax,dx+.20,1.79,'K[k]（阴极）',va='center',fontsize=9)
    wire(ax,(dx-.22,2.00),(dx+.22,2.00))
    ax.add_patch(Polygon([(dx-.22,2.38),(dx+.22,2.38),(dx,2.02)],facecolor='white',edgecolor=BLUE,lw=1.5))
    for j in (0,.14):
        ax.annotate('',xy=(dx+.67+j,2.43+j),xytext=(dx+.31+j,2.21+j),arrowprops=dict(arrowstyle='->',color=TEAL,lw=1))
    label(ax,2.25,2.23,'MicroLED',va='center',fontsize=10)
    wire(ax,(dx,2.38),(dx,2.94));dot(ax,dx,2.68);label(ax,dx+.2,2.68,'A[k]（阳极）',va='center',fontsize=9)
    zig=[(dx,2.94),(dx-.13,3.01),(dx+.13,3.09),(dx-.13,3.17),(dx+.13,3.25),(dx-.13,3.33),(dx,3.40)]
    wire(ax,*zig);wire(ax,(dx,3.40),(dx,3.98));label(ax,dx,4.06,'VARRAY（5 V）',ha='center')
    label(ax,1.68,3.18,'布线与接触电阻',fontsize=9)
    fig.supxlabel('k 为像素编号，W / L 单位为 µm。体端 B 已标出。外部 PWM 激励对板端地定义，管子的栅源电压取本地两端之差。',fontsize=10,color=GRAY)
    DOC.mkdir(parents=True,exist_ok=True)
    fig.savefig(DOC/'display-circuit.png',dpi=160)
    plt.close(fig)


def waveforms(variant):
    data=json.loads((EV/'qualified-pixels.json').read_text())['variants'][variant]['cases']
    fig,axes=plt.subplots(2,2,figsize=(10.3,6.9),layout='constrained')
    for tag,offset,color,name in [('sync',0,'#446d8a','64 路同相'),('stagger_fine',96,'#b46039','按行错相')]:
        a=np.loadtxt(WORK/variant/tag/'trace.txt.gz')
        t=(a[:,0]-258e-6)*1e6
        cyc=(t>=-.1)&(t<=255)
        x=(t-offset)*1000
        win=(x>=-40)&(x<1050)
        axes[0,0].plot(t[cyc],a[cyc,1:65].sum(axis=1)*1000,color=color,label=name,lw=1.3)
        axes[0,1].plot(x[win],a[win,28]*1e6,color=color,label=name,lw=1.5)
        axes[1,0].plot(x[win],a[win,68],color=color,label=name,lw=1.5)
    axes[0,0].set(xlabel='第二帧起始后的时间（µs）',ylabel='总 LED 电流（mA）',title='64 颗 LED 的同时开通负载')
    axes[0,1].set(xlabel='相对本行开通时刻（ns）',ylabel='中心 LED 电流（µA）',title='中心像素，第二个最低灰阶脉冲')
    axes[1,0].set(xlabel='相对本行开通时刻（ns）',ylabel='共享偏置端电压（V）',title='同一端口的参考偏置响应')
    for ax in (axes[0,0],axes[0,1],axes[1,0]):
        ax.legend(loc='best',frameon=False,fontsize=9)
        ax.spines[['top','right']].set_visible(False)
        ax.grid(axis='y',alpha=.16)
    ax=axes[1,1]
    mat=np.array(data['stagger_fine']['relative_pct']).reshape(8,8)
    im=ax.imshow(mat,cmap='cividis',aspect='auto')
    r,c=np.unravel_index(np.abs(mat).argmax(),mat.shape)
    ax.scatter([c],[r],facecolor='none',edgecolor='white',marker='s',s=70,linewidth=1.25)
    ax.set(xticks=range(8),yticks=range(8),xlabel='像素列',ylabel='像素行',title=f'错相后最低码电荷误差 · {data["stagger_fine"]["pass_2pct"]}/64 通过')
    fig.colorbar(im,ax=ax,label='相对本地直流电荷误差（%，局部放大）')
    fig.suptitle('有源版图提取后的最低灰阶 · 积分第二个 256 µs 帧的 LED 电荷',fontweight='bold',color=BLUE)
    fig.savefig(DOC/'display-pex-wave.png',dpi=165)
    plt.close(fig)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--variant',help='Also draw extracted native waveforms after a full experiment')
    args=parser.parse_args()
    schematic()
    if args.variant:
        waveforms(args.variant)
