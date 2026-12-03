"""Physically load a 4-bit MOS-selected resistor-string threshold and assess each frozen received stream."""
from concurrent.futures import ThreadPoolExecutor
from itertools import product
import sys
import numpy as np
from circuit import ROOT, OUT, EV, CORNERS, sha, dump, fet, head, simulate
from importlib.util import spec_from_file_location, module_from_spec
spec=spec_from_file_location('frozen_vcsel_array',ROOT/'scripts/array8_vcsel/run.py')
old=module_from_spec(spec);spec.loader.exec_module(old)

# Voltage calibration fixture; 1 µAeq on the previous normalized axis maps to 2 mV.
VPED=.600
SLOPE=.002

def ladder(corner, ohms, code):
    folder=OUT/f'dac-{corner}-r{ohms}-c{code}'
    hdr,_=head(corner,folder)
    v=CORNERS[corner][0]
    lines=[*hdr,f'Vlo lo 0 {VPED}',f'Vhi hi 0 {VPED+.030}',f'Vgate gate 0 {v}', 'Rload out 0 10Meg','Cload out 0 50f']
    taps=['lo',*[f't{k}' for k in range(1,15)],'hi']
    lines.extend(f'R{k} {a} {b} {ohms}' for k,(a,b) in enumerate(zip(taps,taps[1:])))
    for k,tap in enumerate(taps):
        on,off=('gate','0') if k==code else ('0','gate')
        lines.extend((fet(f'n{k}','out',on,tap,'0','n',1.2,.28),fet(f'p{k}','out',off,tap,'gate','p',2.4,.28)))
    _,mt,r=simulate(folder,lines,['op'],['v(out)','i(vhi)','i(vlo)','i(vgate)'])
    y={k:a[0] for k,a in mt.items()}
    supply=[-voltage*y[p] for voltage,p in [(v,'i(vgate)'),(VPED+.03,'i(vhi)'),(VPED,'i(vlo)')]]
    return dict(**r,corner=corner,Rsegment_ohm=ohms,code=code,measured_V=y['v(out)'],trim_uAeq=(y['v(out)']-VPED)/SLOPE,
                positive_rail_uW=1e6*sum(max(0.,p) for p in supply),net_rail_uW=1e6*sum(supply))

def optics(name, dac, train_codes=None, *, from_native=None, suffix=''):
    published={r['case']:r for r in old.read(old.PUBLISHED)['rows']}
    src,t,bits,wave,ui=old.load_origin(name,published) if from_native is None else from_native
    dp=src['frozen_delay_UI']; span=len(t); offsets=old.phase_map()
    pw=np.pad(wave,32*old.S,mode='edge'); pb=np.pad(bits,32,mode='edge')
    base=src['optical_normalization_zero_power_uAeq']
    train=np.arange(64,512);read=(train+dp)*ui
    arr={a:old.shifted(pw,span,o,old.S) for a,o in offsets.items()}
    scores=[]; saved=[]
    for i,xy in enumerate(old.COORDS):
        labels=old.shifted(pb,len(bits),offsets[xy]); signal=arr[xy].copy()
        for other,x in arr.items():
            w=old.neighbor_weight(xy,other)
            if w: signal+=.02*w*(x-base)
        samples=np.interp(read,t,signal)
        # Estimate both class means using known TRAINING labels only. No payload or holdout labels tune the DAC.
        desired=(samples[labels[train]==1].mean()+samples[labels[train]==0].mean())*.5-old.orig.THRESHOLD
        ideal=.02*sum(old.neighbor_weight(xy,other) for other in arr)*(old.orig.THRESHOLD-base)
        measured=[v['trim_uAeq'] for v in dac]
        if train_codes is None:
            c1=int(np.argmin(abs(np.array(measured)-desired)))
        else: c1=train_codes[i]
        geom=int(np.argmin(abs(np.array(measured)-ideal)))
        cases={'fixed':0.,'coupling_cal':measured[geom],'trained':measured[c1]}
        if name.startswith('SS6.4'):
            cases.update({'trained_offset_-2mV':measured[c1]-1.,'trained_offset_+2mV':measured[c1]+1.})
        row={k:old.score(t,signal-th,labels,dp,ui,t[-1]) for k,th in cases.items()}
        scores.append(dict(lane=i,desired_from_training_uAeq=float(desired),ideal_from_geometry_uAeq=ideal,
                           geometry_code=geom,training_code=c1,actual_training_trim_uAeq=measured[c1],scores=row))
        if xy==old.CENTER and name=='SS6.4':
            center=2694; mask=abs(t/ui-center-dp)<1.8
            saved=list(zip((t[mask]/ui-center-dp).tolist(),signal[mask].tolist()))
    data={}
    for method in scores[0]['scores']:
        vals=[r['scores'][method] for r in scores]
        data[method]=dict(passed=sum(r['pass_screen'] for r in vals),min_time_UI=min(r['one_sided_margin_UI'] for r in vals),
                          min_amplitude_uAeq=min(r['worst_signed_margin_uAeq'] for r in vals),payload_errors=sum(r['errors'] for r in vals))
    dest=OUT/f'receiver-{name}{suffix}.json'
    dump(dest,scores)
    if saved:dump(OUT/('center-rx-samples'+suffix+'.json'),saved)
    print(name,data,flush=True)
    return dict(source=src['waveform']['sha256'],scores_sha=sha(dest),aggregate=data,
                training_codes=[r['training_code'] for r in scores],center=scores[27])

def main():
    with ThreadPoolExecutor(max_workers=3) as p:
        rows=list(p.map(lambda a:ladder(*a),product(CORNERS,[1000,10000],range(16))))
    dump(EV/'dac.json',rows)
    scenarios={}
    for name,corner in [('SS6.4','sshotlow'),('SS6.4-holdout','sshotlow'),('SS8.8','sshotlow'),('TT8.8','tt25')]:
        selected=[r for r in rows if r['corner']==corner and r['Rsegment_ohm']==1000]
        codes=scenarios['SS6.4']['training_codes'] if 'holdout' in name else None
        scenarios[name]=optics(name,selected,codes)
        dump(EV/'rx.json',scenarios)

if __name__=='__main__':
    main()
