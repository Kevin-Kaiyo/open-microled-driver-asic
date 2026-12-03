"""Compact electrical schematics and reproducible before/after plots for the VCSEL study."""
import json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import Circle, Polygon, Rectangle
from circuit import DOC, EV, OUT

TEAL='#137773';BLUE='#2a5374';COPPER='#b56530';GRAY='#72818a';RED='#ad4a45';DARK='#18363e'
font_names={x.name for x in font_manager.fontManager.ttflist}
plt.rcParams.update({'font.family':next((f for f in ['PingFang SC','Noto Sans CJK SC','Hiragino Sans GB'] if f in font_names),'sans-serif'),'axes.unicode_minus':False,'font.size':10})
def read(p):return json.loads(p.read_text())

def line(ax,*xy,color=TEAL,lw=1.6):
    ax.plot(*zip(*xy),color=color,lw=lw,solid_capstyle='round')
def text(ax,x,y,s,fs=9,**kw):
    ax.text(x,y,s,fontsize=fs,color=DARK,ha=kw.pop('ha','center'),va=kw.pop('va','center'),**kw)
def dot(ax,x,y):
    ax.add_patch(Circle((x,y),.065,facecolor=TEAL,edgecolor='none'))
def resistor(ax,x,top,bot,label,side='right'):
    mid=(top+bot)/2; h=(top-bot)*.24
    line(ax,(x,top),(x,mid+h));line(ax,(x,mid-h),(x,bot))
    ax.add_patch(Rectangle((x-.13,mid-h),.26,2*h,fill=False,color=DARK,lw=1.4))
    text(ax,x+(.28 if side=='right' else -.28),mid,label,8,ha='left' if side=='right' else 'right')
def mos(ax,x,y,ptype=False,left=True):
    # Source/drain terminate at y +/- .55, gate terminal at x +/- .55.
    sign=-1 if left else 1
    line(ax,(x,y+.55),(x,y+.30),(x+sign*.13,y+.30),color=DARK)
    line(ax,(x,y-.55),(x,y-.30),(x+sign*.13,y-.30),color=DARK)
    line(ax,(x+sign*.13,y-.34),(x+sign*.13,y+.34),color=DARK,lw=2.3)
    line(ax,(x+sign*.27,y-.32),(x+sign*.27,y+.32),color=DARK,lw=1.15)
    if ptype:
        ax.add_patch(Circle((x+sign*.345,y),.073,fill=False,edgecolor=DARK,lw=1.2))
    line(ax,(x+sign*.55,y),(x+sign*(.42 if ptype else .27),y),color=DARK)
def ground(ax,x,y):
    for i,w in enumerate([.5,.34,.15]):
        line(ax,(x-w/2,y-i*.09),(x+w/2,y-i*.09),color=DARK,lw=1.1)

def schematics():
    fig,aa=plt.subplots(1,3,figsize=(13.4,4.1),layout='constrained',gridspec_kw={'width_ratios':[1.28,1.08,1]})
    for ax in aa:ax.set(xlim=(0,10),ylim=(0,7));ax.axis('off')
    ax=aa[0];ax.set_title('一　共用主电流与逐像素本地参考',loc='left',color=DARK)
    line(ax,(3.7,6.45),(7.45,6.45));text(ax,5.7,6.72,'安静的模拟正电源 VREF')
    x1,x2=3.7,7.45
    for x in (x1,x2):
        line(ax,(x,6.45),(x,6.13));mos(ax,x,5.58,True,left=(x==x2))
        line(ax,(x,5.03),(x,4.69));mos(ax,x,4.14,True,left=(x==x2))
    for y in (5.58,4.14):
        line(ax,(x1+.55,y),(x2-.55,y)); line(ax,(x1,y-.55),(x1+.82,y-.55),(x1+.82,y))
        dot(ax,x1+.82,y);dot(ax,x1,y-.55)
    text(ax,5.62,5.84,'G1');text(ax,5.62,4.4,'G2')
    mos(ax,x1,2.83);line(ax,(x1,3.59),(x1,3.38));resistor(ax,x1,2.28,.78,'15 kΩ');ground(ax,x1,.78)
    ax.add_patch(Polygon([[.28,3.38],[.28,2.22],[1.75,2.80]],closed=True,fill=False,edgecolor=DARK));text(ax,.5,3.05,'+',9);text(ax,.5,2.54,'−',9)
    text(ax,.7,3.75,'板端 150 mV',8);line(ax,(.09,3.45),(.09,3.05),(.28,3.05))
    line(ax,(1.75,2.8),(3.15,2.8)); line(ax,(x1,2.15),(1.95,2.15),(1.95,1.82),(.05,1.82),(.05,2.52),(.28,2.52));dot(ax,x1,2.15)
    resistor(ax,x2,3.59,2.22,'17.632 kΩ');resistor(ax,x2,2.22,.78,'15 kΩ')
    line(ax,(x2,3.59),(8.15,3.59));text(ax,8.22,3.59,'VREGSET',8,ha='left')
    line(ax,(x2,2.22),(8.15,2.22));text(ax,8.22,2.22,'VSET',8,ha='left');dot(ax,x2,2.22);ground(ax,x2,.78)
    text(ax,7.55,.28,'本地 VSS',8);text(ax,3.65,.28,'板端地',8)
    ax=aa[1];ax.set_title('二　关断两路恒流管的栅极',loc='left',color=DARK)
    text(ax,.18,5.19,'伺服输出',8,ha='left');line(ax,(1.78,5.18),(2.0,5.18))
    ax.add_patch(Rectangle((2.,4.85),1.40,.66,fill=False,edgecolor=DARK));text(ax,2.7,5.18,'TG',9)
    text(ax,2.76,5.87,'EN / SLP',8);line(ax,(3.4,5.18),(4.9,5.18),(4.9,4.20),(6.0-.55,4.20))
    mos(ax,6,4.20);line(ax,(6,4.75),(6,5.93));text(ax,6,6.38,'OUT 或 VX',9)
    resistor(ax,6,3.65,1.32,'50 / 37.5 Ω');ground(ax,6,1.32)
    mos(ax,4.9,3.39);line(ax,(4.9,3.94),(4.9,4.2));dot(ax,4.9,4.2);line(ax,(4.9,2.84),(4.9,1.32));ground(ax,4.9,1.32);text(ax,3.88,3.39,'SLP',8)
    text(ax,5,.45,'基流、调制尾流各设一组。休眠同时拉低 VSET。',8)
    ax=aa[2];ax.set_title('三　每路判决电压 DAC',loc='left',color=DARK)
    x=2.2;text(ax,x,6.55,'630 mV');line(ax,(x,6.15),(x,5.95));resistor(ax,x,5.95,4.7,'1 kΩ','left');resistor(ax,x,4.7,3.45,'1 kΩ','left');[ax.add_patch(Circle((x,y),.037,facecolor=DARK)) for y in [2.86,3.04,3.22]];resistor(ax,x,2.64,1.37,'1 kΩ','left');text(ax,x,.97,'600 mV')
    for j,y in enumerate([5.95,4.7,3.45,1.37]):
        line(ax,(x,y),(3.7,y));dot(ax,x,y);ax.add_patch(Rectangle((3.7,y-.22),1.0,.44,fill=False,edgecolor=DARK));text(ax,4.2,y,'TG',7.5);line(ax,(4.7,y),(5.35,y));dot(ax,5.35,y)
    line(ax,(5.35,5.95),(5.35,1.37));line(ax,(5.35,4.7),(8.65,4.7));text(ax,8.1,5.27,'判决门槛',9);resistor(ax,7,4.7,1.37,'10 MΩ','left');ground(ax,7,1.37)
    line(ax,(8.55,4.7),(8.55,3.22));line(ax,(8.25,3.22),(8.85,3.22),color=DARK);line(ax,(8.25,3.02),(8.85,3.02),color=DARK);line(ax,(8.55,3.02),(8.55,1.37));ground(ax,8.55,1.37);text(ax,8.55,2.62,'50 fF',8,ha='left')
    text(ax,5,.44,'16 个抽头，每次选通一个 CMOS 传输门。',8)
    fig.savefig(DOC/'vcsel-schematic.png',dpi=170);plt.close(fig)

def results():
    wake=read(EV/'wake.json')
    fig,aa=plt.subplots(1,2,figsize=(9.7,3.7),layout='constrained')
    for typ,label,color in [('sleep','只拉低设定',GRAY),('clamp','隔离并拉低栅极',TEAL),('slew','隔离并加入慢设定',COPPER)]:
        w=read(OUT/f'wake-detail-{typ}.json');t=np.array(w['t_ns'])
        for ax,start,hi in [(aa[0],201,120),(aa[1],2201,3100)]:
            take=(t>=start-25)&(t<start+hi)
            ax.plot(t[take]-start,np.array(w['i_mA'])[take],label=label,color=color)
    for ax,title in zip(aa,['关断响应','重新使能后建立 3 mA 偏置']):
        ax.axvline(0,color=GRAY,ls=':',lw=1);ax.grid(alpha=.15);ax.set(title=title,xlabel='相对控制边沿（ns）',ylabel='VCSEL 导电电流（mA）');ax.spines[['top','right']].set_visible(False)
    aa[1].axhspan(2.97,3.03,color='#ede6bc',alpha=.65);aa[1].legend(fontsize=8)
    fig.savefig(DOC/'vcsel-wake.png',dpi=160);plt.close(fig)
    dc=read(EV/'dc.json');opts=[next(z for z in dc if z['corner']=='sshotlow' and z['resistor_scale']==1 and z['awake']==64 and z['feed']==fd and z['kind']==kind) for fd,kind in [('top-bottom','board'),('top-bottom','real'),('contact-0.1','clamp')]]
    fig,aa=plt.subplots(1,3,figsize=(9.5,3.45),layout='constrained')
    levels=3+4*(np.indices((8,8)).sum(axis=0)%2)
    for ax,z,title in zip(aa,opts,['板端设定 · 上下馈电','本地参考 · 上下馈电','本地参考 · 分布馈点 0.1 Ω']):
        err=(np.array(z['current_mA']).reshape(8,8)/levels-1)*100
        im=ax.imshow(np.clip(err,-5,1),vmin=-5,vmax=1,cmap='RdYlBu');ax.set(title=f"{title}\n{z['active_pass']}/64 通过",xticks=[0,3,7],yticks=[0,3,7],xlabel='列');ax.set_ylabel('行')
    fig.colorbar(im,ax=aa,label='相对目标误差（%，低于 −5% 饱和）',shrink=.78)
    fig.savefig(DOC/'vcsel-reference-map.png',dpi=165);plt.close(fig)
    rx=read(EV/'rx.json');rows=read(OUT/'receiver-SS6.4.json')
    waves=np.array(read(OUT/'center-rx-samples.json'));c=rows[27]
    fig,aa=plt.subplots(1,2,figsize=(9.5,3.5),layout='constrained')
    im=aa[0].imshow(np.array(rx['SS6.4']['training_codes']).reshape(8,8),vmin=0,vmax=15,cmap='viridis');fig.colorbar(im,ax=aa[0],label='4 位 DAC 码',shrink=.85);aa[0].set(title='训练段选出的逐路 DAC 码',xlabel='列',ylabel='行')
    aa[1].plot(*waves.T,color=BLUE);aa[1].axhline(62.5,color=GRAY,ls=':',label='原门槛');aa[1].axhline(62.5+c['actual_training_trim_uAeq'],color=COPPER,ls='--',label='实际 DAC 输出折算门槛')
    aa[1].axvspan(-.37,.37,alpha=.15,color=TEAL);aa[1].axvline(0,color=GRAY,lw=.7);aa[1].set(title='慢热 6.4 Gb/s · 中心通道',xlabel='相对冻结采样时刻（UI）',ylabel='接收输出（µAeq）');aa[1].legend(fontsize=8)
    fig.savefig(DOC/'vcsel-threshold.png',dpi=165);plt.close(fig)

if __name__=='__main__':
    DOC.mkdir(parents=True,exist_ok=True);schematics();results()

def active_waves():
    import gzip
    def columns(case,*labels):
        with gzip.open(OUT/case/'trace.dat.gz','rt') as f:
            names=f.readline().split()
            return np.loadtxt(f,usecols=[0,*[names.index(s) for s in labels]]).T
    fig,axes=plt.subplots(2,1,sharex=True,figsize=(9.5,5),layout='constrained')
    for extra,name,color in [('', '原 36 对馈点', COPPER),('-tap-1','中心附近加 1 对',BLUE),('-tap1','每一通道加 1 对',TEAL)]:
        t,current,ground=columns('tile-wake-skew80-step2-gear-finite'+extra,'v(j27)','v(n1_41)')
        axes[0].plot(t*1e6,current*1e3,color=color,label=name,lw=1.6)
        axes[1].plot(t*1e6,ground*1e3,color=color,lw=1.6)
    for ax in axes:
        ax.axvspan(.2,.765,color=GRAY,alpha=.10);ax.axvspan(1.8,2.365,color=GRAY,alpha=.10)
        ax.spines[['top','right']].set_visible(False);ax.grid(alpha=.17);ax.set_xlim(0,4.25)
    axes[0].axhspan(6.93,7.07,color=TEAL,alpha=.08)
    axes[0].set(ylabel='连续高码电流（mA）',title='63 路逐行关断与唤醒时，观察中心第 27 路');axes[0].legend(loc='upper right',fontsize=9)
    axes[1].set(ylabel='中心回流点相对板端地（mV）',xlabel='时间（µs）')
    for x,s in [(.48,'各行关断'),(2.08,'各行重启')]:
        axes[1].text(x,.96,s,transform=axes[1].get_xaxis_transform(),ha='center',va='top',color=DARK,fontsize=8)
    fig.savefig(DOC/'vcsel-tile-wake.png',dpi=170);plt.close(fig)
    fig,ax=plt.subplots(1,2,figsize=(10.5,4),layout='constrained')
    for xy,col,label in [('v(j)',TEAL,'基流 / 3 mA'),('i(v.xl.xdrv.vitail)',BLUE,'调制尾流 / 4 mA')]:
        t,i=columns('cold-start-sshotlow',xy);nom=3 if xy=='v(j)' else 4
        ax[0].plot(t*1e6-.021,i*1e3/nom*100,color=col,label=label)
    ax[0].axhspan(99,101,color=TEAL,alpha=.14)
    for when,color in [(1.049,COPPER),(4.5,TEAL)]:
        ax[0].axvline(when,color=color,ls=':',lw=1.4);ax[0].text(when,29,f'{when:g} µs',rotation=90,color=color,ha='right')
    ax[0].set(xlim=(0,5.3),ylim=(0,106),xlabel='深睡使能后的时间（µs）',ylabel='占各自目标电流（%）',title='慢热角，两个电流环的建立时间');ax[0].legend(loc='lower right',fontsize=8)
    for suf,label,color in [('', '保护间隔 1.049 µs',COPPER),('-guard4500-sync','保护间隔 4.5 µs',TEAL)]:
        r=read(EV/('trained-SS6.4-holdout'+suf+'.json'))
        ax[1].plot([a['lane'] for a in r['rows']],[a['score']['one_sided_margin_UI'] for a in r['rows']],'.-',lw=.8,ms=4,color=color,label=label)
    ax[1].axhline(.37,color=GRAY,ls='--',label='0.37 UI 判据')
    ax[1].set(xlim=(-1,64),ylim=(.29,.48),xlabel='通道号',ylabel='单侧时间余量（UI）',title='慢热 6.4 Gb/s，冻结校准后的留出帧')
    ax[1].legend(loc='upper left',fontsize=8)
    for a in ax:a.spines[['top','right']].set_visible(False);a.grid(alpha=.14)
    fig.savefig(DOC/'vcsel-deep-recovery.png',dpi=170);plt.close(fig)

if __name__=='__main__': active_waves()
