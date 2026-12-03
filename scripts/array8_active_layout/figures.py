"""Chinese annotated layouts and comparison plots from archived GDS geometries and reconstructed R."""
from pathlib import Path
import json
import klayout.db as db
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import PolyCollection
from matplotlib.patches import Patch,Rectangle
import numpy as np
from build_layout import ROOT,X0,Y0,PX,PY,M3,M4,M5,V3,V4

SRC=ROOT/'layout/array8_active'
DOC=ROOT/'docs/research/array8-active'
EV=ROOT/'evidence/array8-active-layout'
COLORS={22:'#a9d7bd',30:'#b15a54',34:'#357873',36:'#b67831',M3:'#3474ad',M4:'#277368',M5:'#8a5287',
        110:'#e2af63',V3:'#e6c446',V4:'#d9a52a'}
plt.rcParams.update({'font.family':'sans-serif','font.sans-serif':['PingFang SC','Noto Sans CJK SC','DejaVu Sans'],
                     'axes.unicode_minus':False,'font.size':10,'axes.spines.top':False,'axes.spines.right':False})

def actual(ax,layout,bounds,layerlist):
    cell=layout.top_cell();dbu=layout.dbu
    region=db.Region(db.DBox(*bounds).to_itype(dbu))
    for layer in layerlist:
        idx=layout.find_layer(layer,13 if layer==110 else 0)
        if idx is None:continue
        rects=db.Region(cell.begin_shapes_rec(idx)) & region
        shapes=[[(pt.x*dbu,pt.y*dbu) for pt in polygon.each_point_hull()] for polygon in rects.each()]
        collection=PolyCollection(shapes,facecolors=COLORS[layer],edgecolors='none',alpha=1 if layer in (110,V3,V4,30) else .83)
        ax.add_collection(collection)
    x,y,xx,yy=bounds;ax.set_xlim(x,xx);ax.set_ylim(y,yy);ax.set_aspect('equal')
    ax.set_xlabel('x (µm)');ax.set_ylabel('y (µm)')

def label(ax,xy,annotation,text):
    ax.annotate(text,xy=xy,xytext=annotation,fontsize=9,ha='center',
                bbox={'facecolor':'white','alpha':.95,'edgecolor':'#b8c9c6','boxstyle':'round,pad=.25'},
                arrowprops={'arrowstyle':'->','color':'#2a4457','lw':1})

def main():
    layouts={}
    for rev in ('r1','r2','r3'):
        g=SRC/('' if rev=='r1' else rev)/'array8_layout.gds';l=db.Layout();l.read(str(g));layouts[rev]=l
    DOC.mkdir(exist_ok=True,parents=True)
    fig,axes=plt.subplots(1,2,figsize=(12.4,5.45),gridspec_kw={'width_ratios':[1.18,1]},layout='constrained')
    ax=axes[0];actual(ax,layouts['r3'],(0,-15,828,657),[22,30,34,36,M3,M4,M5])
    ax.set_title('有源阵列与共享参考的实际 GDS',loc='left',fontweight='bold')
    label(ax,(143,126),(102,174),'参考放大器');label(ax,(565,115),(551,164),'监视像素与保护')
    label(ax,(440,190),(647,181),'回流多点馈入');label(ax,(400,578),(491,613),'第 8 行')
    ax=axes[1];actual(ax,layouts['r3'],(X0-.6,Y0-15,X0+98,Y0+44),[22,30,34,36,M3,M4,V3,110])
    ax.set_title('局部放大：第 1 行第 1 个像素',loc='left',fontweight='bold')
    for xx,yy,t,offset in [(25,26,'MN_OUT',(25,41)),(40,20,'MN_PASS',(39,34)),(55,20,'MN_CLAMP',(55,41)),
                          (70,20,'MN_INV',(71,34)),(85,20,'MP_INV',(87,41)),(75,-9,'阳极取样段',(75,-12))]:
        label(ax,(X0+xx,Y0+yy),(X0+offset[0],Y0+offset[1]),t)
    fig.legend(handles=[Patch(facecolor=COLORS[n],label=s) for n,s in [(22,'有源区'),(30,'多晶硅'),(34,'M1'),(36,'M2'),(M3,'M3 行金属'),(M4,'M4 主干'),(M5,'M5 横向连线')]],
               loc='lower center',ncol=7,frameon=False,bbox_to_anchor=(.5,-.11))
    fig.savefig(DOC/'active-gds.png',dpi=180,bbox_inches='tight',pad_inches=.12);plt.close(fig)
    fig,axes=plt.subplots(1,3,figsize=(11.8,4.25),layout='constrained')
    for ax,rev,title in zip(axes,layouts,['首版 · 3×3 Via4','加宽中间版 · 7×7','修正版 · 7×7']):
        actual(ax,layouts[rev],(20.8,185.8,29.2,194.2),[M4,M5,V4]);ax.set_title(title)
        ax.set_xlabel('x (µm)')
        text='净间距 0.40 µm' if rev=='r3' else '净间距 0.34 µm'
        ax.text(.5,.98,text,va='top',ha='center',transform=ax.transAxes,fontsize=10,
            bbox={'facecolor':'white','edgecolor':'none','alpha':.93})
    fig.suptitle('同一回流主干下端的实际通孔图形　|　方孔 0.26 µm',fontweight='bold')
    fig.savefig(DOC/'active-vias.png',dpi=180,bbox_inches='tight');plt.close(fig)
    samples=[json.loads((EV/('' if v=='r1' else v)/'physical.json').read_text()) for v in ('r1','r3')]
    fig,axes=plt.subplots(1,2,figsize=(10.7,4.1),layout='constrained')
    for ax,net,title in zip(axes,['VSS','BIAS'],['VSS 端口 → 各输出 NMOS 源端','BIAS 端口 → 各像素选通管']):
        for data,caption,color in zip(samples,['首版','修正版'],['#8a6495','#257674']):
            vals=np.ravel(data['terminal_resistance'][net]['effective_ohm'])
            ax.plot(np.arange(64),vals,'.-',markersize=2.7,lw=1,color=color,label=caption)
        ax.set_xlabel('像素编号（逐行）');ax.set_ylabel('两点等效电阻 (Ω)');ax.set_title(title);ax.grid(alpha=.2);ax.legend(frameon=False)
    fig.savefig(DOC/'active-terminal-r.png',dpi=180,bbox_inches='tight');plt.close(fig)
if __name__=='__main__':
    main()
