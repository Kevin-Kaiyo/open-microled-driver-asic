"""Measure all constant image patterns after they settle, in one continuous transistor-level transient."""
import argparse
import gzip
import hashlib
import json
import re
import shutil
import subprocess

import numpy as np

from run import ROOT, WORK, EV, FULL, PROBES, GDS_MODEL, deck, expected_ports, offsets, sha, save

PATTERNS=[('off',0),('full',FULL)]+[(f'row{i}',255<<(8*i)) for i in range(8)]+[(f'col{i}',sum(1<<(8*j+i) for j in range(8))) for i in range(8)]


def prepare(variant,model,interval):
    directory=WORK/(variant+'-steady-grid')
    directory.mkdir(exist_ok=True)
    base=deck(directory,model,0,None,None,expected_ports(model),offsets(),True,False)
    base=base.replace('reltol=1e-5 abstol=1e-13 vntol=1e-7','reltol=1e-4 abstol=1e-13 vntol=1e-6')
    lines=[]
    for line in base.splitlines():
        if line.startswith('VCMD'):
            k=int(re.match(r'VCMD(\d+)',line)[1])
            points=['0 0']
            previous=0
            for i,(_,mask) in enumerate(PATTERNS):
                state=3.3*((mask>>k)&1)
                if previous!=state:
                    edge=i*interval
                    points.extend([f'{edge}u {previous:g}',f'{edge+.01:.4f}u {state:g}'])
                previous=state
            command='PWL('+' '.join(points)+')'
            line=f'VCMD{k} d{k} 0 '+command
        elif line=='op':
            line=f'tran 100n {len(PATTERNS)*interval}u 0 350n'
        # A fully transient measurement only needs the settled state as the DC denominator.
        # Turn off initial OP when requested in the separate saved UIC fixture below.
        lines.append(line)
    return directory,'\n'.join(lines)+'\n'


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--name',required=True)
    parser.add_argument('--model',type=lambda s:(ROOT/s).resolve(),default=GDS_MODEL)
    parser.add_argument('--interval-us',type=int,default=36)
    parser.add_argument('--uic',action='store_true')
    a=parser.parse_args()
    directory,text=prepare(a.name,a.model,a.interval_us)
    if a.uic:
        text=text.replace('0 350n\n','0 350n uic\n')
    inp=directory/'bench.spice'
    raw=directory/'run.tmp'
    packed=directory/'trace.txt.gz'
    emp=EV/(a.name+'-steady.json')
    if packed.exists() and emp.is_file():
        s=json.loads(emp.read_text())
        assert s['deck_sha256']==sha(inp)==hashlib.sha256(text.encode()).hexdigest() and s['array_model_sha256']==sha(a.model)
        assert s['wave_sha256']==sha(packed) and s['log_sha256']==sha(directory/'ngspice.log')
        return
    inp.write_text(text)
    raw.unlink(missing_ok=True)
    with (directory/'ngspice.log').open('w') as log:
        done=subprocess.run(['ngspice','-b','bench.spice'],cwd=directory,stdout=log,stderr=subprocess.STDOUT)
    log=(directory/'ngspice.log').read_text()
    assert done.returncode==0 and not re.search(r'simulation\(s\) aborted|timestep too small|fatal error|^Error:',log,re.I|re.M),directory
    data=np.loadtxt(raw,ndmin=2); t=data[:,0]
    assert data.shape[1]==len(PROBES)+1 and np.isfinite(data).all()
    assert abs(t[-1]-len(PATTERNS)*a.interval_us*1e-6)<1e-13 and np.all(np.diff(t)>0)
    cases={}
    for i,(name,mask) in enumerate(PATTERNS):
        end=(i+1)*a.interval_us*1e-6
        sel=(t>end-6e-6)&(t<end-2e-7)
        assert sel.sum()>10
        values=data[sel,1:65]*1e6
        mean=values.mean(axis=0)
        drift=float(np.ptp(values,axis=0).max())
        mon=data[sel,67]*1e6
        cases[name]=dict(current_uA=mean.tolist(),max_range_last_window_uA=drift,monitor_min_uA=float(mon.min()),monitor_max_uA=float(mon.max()),
                         min_bias_V=float(data[sel,68].min()),active_count=int(mask.bit_count()))
        assert np.array_equal(np.flatnonzero(mean>50),[k for k in range(64) if mask>>k&1]),(name,mean)
        assert drift<.025 and 90<mon.min() and mon.max()<110,(name,drift,mon.min(),mon.max())
    with raw.open('rb') as src,packed.open('wb') as dest,gzip.GzipFile(filename='',fileobj=dest,mode='wb',mtime=0,compresslevel=3) as zipped:
        shutil.copyfileobj(src,zipped)
    raw.unlink()
    save(emp,dict(cases=cases,startup='initial conditions zero (UIC)' if a.uic else 'ngspice initial DC calculation',
                  constant_window_us=a.interval_us,score_window_us_before_end=[6,.2],native_rows=len(t),
                  wave_sha256=sha(packed),deck_sha256=sha(inp),array_model_sha256=sha(a.model),log_sha256=sha(directory/'ngspice.log')))
    print(a.name,len(t),max(c['max_range_last_window_uA'] for c in cases.values()))
if __name__=='__main__':
    main()
