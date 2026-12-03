"""Original drawings from the public frequency data and frozen project waveforms."""
import json
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"scripts/array8_microled"))
from analyze import raw_vectors, rx
from bench import BUILD

DOC=ROOT/"docs/research/array8-active"
EV=ROOT/"evidence/array8-active-optics"


def main():
    figfont=next(s for s in ("PingFang SC","Noto Sans CJK SC","Hiragino Sans GB","DejaVu Sans")
                 if s in {f.name for f in font_manager.fontManager.ttflist})
    plt.rcParams.update({"font.family":[figfont,"DejaVu Sans"],"axes.unicode_minus":False,
                         "axes.spines.top":False,"axes.spines.right":False,"font.size":11})
    data=json.loads((EV/"limits.json").read_text())
    d=np.loadtxt(ROOT/"evidence/microled-dynamic-20261029/yellow20-s21-selected.csv",delimiter=",",skiprows=1)
    f=d[:,0]/1e9
    fig, ax=plt.subplots(figsize=(8,4),layout="constrained")
    for index, color in [(1,"#aa6237"),(3,"#76968b"),(5,"#13566a")]:
        ax.plot(f,d[:,index],linewidth=1.1,color=color,label=f"{[25,50,60,80,100][index-1]} µA")
    ax.axhline(-3,color="grey",lw=1,ls="--")
    ax.axhline(-6,color="grey",lw=1,ls=":")
    ax.axvline(1.85,ls="--",color="#555")
    ax.text(1.80,-6.7,"净 3.2 Gb/s 的奈奎斯特频率",ha="right",fontsize=10)
    ax.set(xlabel="调制频率（GHz）",ylabel="相对 30 MHz 的 S21（dB）",xlim=(0,3),ylim=(-8,2),
           title="20 µm 黄光器件 · 作者公布的整条小信号测量链")
    ax.legend(ncol=3,loc="lower left")
    fig.savefig(DOC/"optical-bandwidth.png",dpi=180)
    plt.close(fig)

    fig,(a,b)=plt.subplots(1,2,figsize=(11,4.5),layout="constrained")
    k=np.array([r["k"] for r in data["typical"]["rows"] if r['diagonal_to_orth']==0]).reshape(8,8)*100
    image=a.imshow(k,cmap="viridis",vmin=.6,vmax=1.4)
    a.scatter([4],[1],marker="s",s=150,facecolors="none",edgecolors="white",lw=2)
    a.set(xlabel="列（0–7）",ylabel="行（0–7）",title="典型工况 · 每个正邻居耦合上限")
    fig.colorbar(image,ax=a,shrink=.75,label="功率比（%）")
    cols,meta=raw_vectors(BUILD/"slow-fault-1.6G-n64")
    t=cols["time"]
    sig=rx(t,cols["i(vsense)"])
    row=data["slow"]["rows"][0]
    phase=json.loads((ROOT/"evidence/array8-microled/slow-hot-array.json").read_text())["frozen_phase_UI"]
    tt=((4736+row["limiting_bit"]+phase)*meta["UI_s"])
    rel=(t-tt)/meta["UI_s"]
    sel=np.abs(rel)<.62
    for coupling,col in [(0,"#16566b"),(.0025,"#b06135")]:
        b.plot(rel[sel],(1+4*coupling)*sig[sel],color=col,label=f"每邻居 {100*coupling:g}%")
    b.axhline(62.5,color="black",linestyle="--",linewidth=1,label="判决门槛")
    b.axvspan(-.37,.37,color="#507e70",alpha=.12,label="要求的时间窗口")
    b.axvline(0,lw=.8,color="grey")
    b.set(xlabel="相对采样点的时间（UI）",ylabel="接收端等效电流（µAeq）",title="慢热恢复帧 · 第 2129 码元（发送 0）",xlim=(-.60,.60))
    b.legend(fontsize=8)
    fig.savefig(DOC/"optical-crosstalk.png",dpi=170)
    plt.close(fig)


if __name__=="__main__":
    main()
