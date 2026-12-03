"""Bounded deskew and DAC calibration from preamble symbols only, then frozen evaluation including holdout."""
from pathlib import Path
import json
import numpy as np
from circuit import OUT,EV,dump
from threshold import old
from joint_rx import native

def thresholds(c):
    adc=json.loads((EV/'dac.json').read_text())
    return np.array([z['trim_uAeq'] for z in adc if z['corner']==c and z['Rsegment_ohm']==1000])

def select(t,y,bits,ui,nominal,dac):
    ids=np.arange(64,512)
    phase=nominal+np.arange(-12,13)/32
    ts=t/ui
    # Crop this computation to the training region plus enough guard for crossings.
    left=np.searchsorted(ts,ids[0]+phase[0]-1.15)
    right=np.searchsorted(ts,ids[-1]+phase[-1]+1.15)
    ts=ts[left:right]; signal=y[left:right];u=ids[:,None]+phase
    samp=np.interp(u,ts,signal);polarity=(bits[ids]*2-1)[:,None]
    best=None
    for code,offset in enumerate(dac):
        thresh=old.orig.THRESHOLD+offset
        margin=(samp-thresh)*polarity
        wrong=(margin<0).sum(axis=0);amp=margin.min(axis=0)
        changes=np.flatnonzero((signal[:-1]>=thresh)!=(signal[1:]>=thresh))
        crossings=ts[changes]+(thresh-signal[changes])/(signal[changes+1]-signal[changes])*(ts[changes+1]-ts[changes])
        ext=np.r_[-np.inf,crossings,np.inf];j=np.searchsorted(ext,u)
        h=np.minimum(np.minimum(u-ext[j-1],ext[j]-u),1.).min(axis=0)
        for k,ph in enumerate(phase):
            # Maximize worst observed training time after meeting error and amplitude criteria.
            metric=(-int(wrong[k]),int(amp[k]>=7.5),float(h[k]),float(amp[k]),-abs(ph-nominal))
            if best is None or metric>best[0]:
                best=(metric,dict(phase_UI=float(ph),code=code,min_training_time_UI=float(h[k]),min_training_amplitude_uAeq=float(amp[k]),training_errors=int(wrong[k])))
    return best[1]

def run(name,suffix='',settings=None):
    src,t,bits,wave,ui=native(name,suffix)
    dp=src['frozen_delay_UI'];base=src['optical_normalization_zero_power_uAeq'];offs=old.phase_map()
    pw=np.pad(wave,32*old.S,mode='edge');pb=np.pad(bits,32,mode='edge')
    arr={a:old.shifted(pw,len(wave),o,old.S) for a,o in offs.items()}
    codebook=thresholds('sshotlow' if name.startswith('SS') else 'tt25')
    rows=[]
    for i,xy in enumerate(old.COORDS):
        labels=old.shifted(pb,len(bits),offs[xy]);sig=arr[xy].copy()
        for other,one in arr.items():
            w=old.neighbor_weight(xy,other)
            if w:sig+=.02*w*(one-base)
        opt=select(t,sig,labels,ui,dp,codebook) if settings is None else settings[i]
        actual=old.score(t,sig-codebook[opt['code']],labels,opt['phase_UI'],ui,t[-1])
        rows.append(dict(lane=i,**opt,score=actual))
    assert len(rows)==64
    r=dict(source_sha256=src['waveform']['sha256'],case=name,suffix=suffix,settings_origin='own training' if settings is None else 'unmodified previous training',
           ui_ps=ui*1e12,phase_step_UI=1/32,search_from_nominal_UI=[-.375,.375],training=[64,511],payload=[576,4671],
           passed=sum(z['score']['pass_screen'] for z in rows),min_time_UI=min(z['score']['one_sided_margin_UI'] for z in rows),
           min_amp_uAeq=min(z['score']['worst_signed_margin_uAeq'] for z in rows),errors=sum(z['score']['errors'] for z in rows),
           rows=rows)
    dump(EV/('trained-'+name+suffix+'.json'),r)
    print(name,suffix,r['passed'],r['min_time_UI'],r['min_amp_uAeq'],r['errors'],flush=True)
    return [dict(phase_UI=z['phase_UI'],code=z['code']) for z in rows]

def main():
    for suffix in ('','-guard4500-sync'):
        settings=run('SS6.4',suffix)
        run('SS6.4-holdout',suffix,settings)
    run('TT8.8'); run('SS8.8')

if __name__=='__main__':main()
