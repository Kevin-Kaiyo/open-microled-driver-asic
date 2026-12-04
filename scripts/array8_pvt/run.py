"""Deterministic PVT experiments at all 215 physical R3 test terminals."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from importlib.util import module_from_spec, spec_from_file_location
import argparse
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
_reference_dir=ROOT/'scripts/array8_active_display'
_parent_spec=spec_from_file_location('frozen_array8_active_display',_reference_dir/'run.py')
parent=module_from_spec(_parent_spec)
_parent_spec.loader.exec_module(parent)
# The frozen audit is also runnable as a standalone script and imports 'run' locally.
_audit_spec=spec_from_file_location('frozen_array8_active_audit',_reference_dir/'audit.py')
_audit=module_from_spec(_audit_spec)
_old_run=sys.modules.get('run')
try:
    sys.modules['run']=parent
    _audit_spec.loader.exec_module(_audit)
finally:
    if _old_run is None:
        del sys.modules['run']
    else:
        sys.modules['run']=_old_run
area=_audit.area

OUT=ROOT/'build/array8-pvt'
EV=ROOT/'evidence/array8-pvt'
MODEL=ROOT/'build/array8-active-layout/r3/sim/array8_active_rc.spice'
PVT=[(p,t,v) for p in ('ss','typical','ff') for t in (-40,27,85) for v in (95,100,105)]
PVT=[('ss',85,95),('ff',-40,105),('typical',27,100)]+[x for x in PVT if x not in [('ss',85,95),('ff',-40,105),('typical',27,100)]]
def pwl(times, high):
    points=['0 0']
    for start,stop in times:
        points.extend((f'{start:.7f}u 0',f'{start+.01:.7f}u {high:g}',f'{stop:.7f}u {high:g}',f'{stop+.01:.7f}u 0'))
    return 'PWL('+' '.join(points)+')' if times else '0'
def grid_points(k,voltage,width,subphase):
    size=4 if subphase else 8
    group=k//size
    start=16+32*(k//8)+(k%8>=4)*subphase*.001
    static_start=304+16*group
    points=[(0,0),(start,0),(start+.01,voltage),(start+1+width*.001,voltage),(start+1.01+width*.001,0),
            (272,0),(273,voltage),(296,voltage),(297,0),(static_start,0),
            (static_start+1,voltage),(static_start+14,voltage),(static_start+15,0)]
    return 'PWL('+' '.join(f'{t:.7f}u {v:.9g}' for t,v in points)+')'

def profile(k,mode,width,subphase):
    row=k//8
    if mode=='screen' and subphase:
        half=int(k%8>=4)
        d=subphase*.001*half
        return ([(16+d,17+d+width*.001),(48+32*half,72+32*half)] if row==7 else [])+[(112,140)]
    if mode=='screen':
        return ([(16,17+width*.001),(40,64)] if row==7 else [])+[(72,100)]
    if mode=='frame':
        return [(2+256*frame+row*32+(k%8>=4)*subphase*.001,3+256*frame+row*32+(k%8>=4)*subphase*.001+width*.001) for frame in (0,1)]
    if mode=='dc':
        group=2*row+(k%8>=4) if subphase else row
        return [(8,36),(44+32*group,72+32*group)]
    raise ValueError(mode)
def simulate(c,mode='screen',width=0,set_mv=500,step=300,subphase=0,uic=False,nodeset=False,from_nominal=False,timeout=3600,adopt_finished=False,extra_wait_us=0,start_rail_pct=100):
    proc,temp,rail=c
    key=f'{proc}_{temp}_{rail}_{mode}_w{width}_v{set_mv}_s{step}_d{subphase}'
    if uic:key+='_uic'
    if nodeset:key+='_nodeset'
    if from_nominal:key+=('_ramp' if start_rail_pct==100 else f'_start{start_rail_pct}')
    if not from_nominal and start_rail_pct!=100:raise ValueError('Alternate rail used only for supply preconditioning')
    if extra_wait_us:
        if mode!='screen' or extra_wait_us<0:raise ValueError('Extra startup wait requires a screening bench')
        key+=f'_wait{extra_wait_us}'
    path=OUT/key
    path.mkdir(exist_ok=True,parents=True);EV.mkdir(exist_ok=True,parents=True)
    sha=parent.sha
    if sha(MODEL)!='8245655dff61db72b4c8845a8c887821947576feb3b29975088c6ccbbe97d28e':raise ValueError('R3 PEX differs')
    model=parent.INPUTS/'microled.spice'
    led=model.read_text().replace('DLED anode cathode LED_SYNTHETIC\n','DLED anode cathode LED_SYNTHETIC temp=27\n')
    assert led.count('temp=27')==1
    text=parent.deck(path,MODEL,parent.FULL,'stagger',step,parent.expected_ports(MODEL),parent.offsets(),True,False)
    text=text.replace(f'.include "{os.path.relpath(model,path)}"',led)
    text=text.replace('.temp 27',f'.temp {temp}').replace('ngspice" typical\n',f'ngspice" {proc}\n')
    for source in ('VREFRAIL','VSAFE','VBUF','VLED','VRAW','VPERMIT','VARR'):
        pattern=rf'(?m)^({source} \S+ 0 )([0-9.]+)$'
        def voltage(match):
            v=float(match[2]); target=v*rail/100; initial=v*start_rail_pct/100
            profile=f'PWL(0 {initial:g} .1u {initial:g} .4u {target:.9g})' if from_nominal else f'{target:.9g}'
            return match[1]+profile
        text,n=re.subn(pattern,voltage,text)
        assert n==1
    text=text.replace('VSET vset 0 .5',f'VSET vset 0 {set_mv/1000:.8g}')
    for k in range(64):
        if mode=='grid':
            command=grid_points(k,3.3*rail/100,width,subphase)
        else:
            times=[(lo+extra_wait_us,hi+extra_wait_us) for lo,hi in profile(k,mode,width,subphase)]
            command=pwl(times,3.3*rail/100)
        text,n=re.subn(rf'(?m)^VCMD{k} d{k} 0 .*$',f'VCMD{k} d{k} 0 '+command,text)
        assert n==1
    end={'screen':144 if subphase else 104,'dc':560 if subphase else 304,'frame':514,'grid':304+16*(16 if subphase else 8)}[mode]+extra_wait_us
    text,n=re.subn(r'(?m)^tran .*$',f'tran 100n {end}u 0 {step}n'+(' uic' if uic else ''),text);assert n==1
    if nodeset:
        assert not uic
        # Initial Newton guesses from the independent SS/-40C/nominal-rail settled waveform.
        guesses='.nodeset v(sense)=0.499 v(pb)=1.647 v(refout)=1.619 v(n2)=1.203 v(ctrl)=1.216 v(bias)=1.494'
        text=text.replace('.option klu', guesses+'\n.option klu')
    record=path/'score.json';bench=path/'bench.spice';raw=path/'run.tmp';trace=path/'trace.txt.gz';log=path/'ngspice.log'
    if record.is_file():
        data=json.loads(record.read_text());assert bench.read_text()==text and sha(trace)==data['trace_sha256'];return data
    if adopt_finished:
        assert bench.read_text()==text and raw.is_file() and 'ngspice-47 done' in log.read_text()[-350:]
        returncode=0
    else:
        bench.write_text(text)
        with log.open('w') as f:
            result=subprocess.run(['ngspice','-b','bench.spice'],cwd=path,stdout=f,stderr=subprocess.STDOUT,timeout=timeout)
        returncode=result.returncode
    if returncode or not raw.is_file() or re.search(r'simulation\(s\) aborted|timestep too small|fatal error|^Error:',log.read_text(),re.I|re.M):
        raise RuntimeError(key+' '+log.read_text()[-290:])
    a=np.loadtxt(raw);t=a[:,0];y=a[:,1:65];assert abs(t[-1]-end*1e-6)<1e-12 and np.all(np.diff(t)>0) and np.isfinite(a).all()
    def dc(lo,hi):
        lo+=extra_wait_us;hi+=extra_wait_us
        sel=(t>lo*1e-6)&(t<hi*1e-6)
        assert sum(sel)>=3
        vals=y[sel]*1e6
        return vals.mean(axis=0),float(np.ptp(vals,axis=0).max())
    d=dict(key=key,corner=c,mode=mode,extra_ns=width,set_mV=set_mv,maxstep_ns=step,column_group_offset_ns=subphase,initial_conditions='zero initial charge/flux; nominal source values applied at t=0' if uic else ('operating point with nodeset guesses' if nodeset else 'operating point'),from_nominal=from_nominal,start_rail_pct=start_rail_pct,extra_wait_us=extra_wait_us,rows=len(a))
    if mode=='screen':
        if subphase:
            assert subphase==16000
            full,fd=dc(135,139.9); off,od=dc(10,15)
            row=np.zeros(64);q=np.zeros(64);rd=0.
            for half in range(2):
                idx=slice(56+4*half,60+4*half)
                values,drift=dc(67+32*half,71.9+32*half);rd=max(rd,drift);row[idx]=values[idx]
                lo=15+16*half+extra_wait_us
                q[idx]=area(t,y,lo*1e-6,(lo+16)*1e-6)[idx]*1e12+off[idx]*(256-16)
        else:
            full,fd=dc(95,99.9);row,rd=dc(59,63.9);off,od=dc(10,15)
            q=area(t,y,(15+extra_wait_us)*1e-6,(39+extra_wait_us)*1e-6)*1e12 + off*(256-24)
        ratio=(q[56:]/row[56:]-1)*100
        d.update(full_uA=full.tolist(),row7_uA=row[56:].tolist(),off_uA=off.tolist(),pulse_pC=q[56:].tolist(),relative_pct=ratio.tolist(),max_drift_uA=max(fd,rd,od))
    elif mode=='grid':
        full,fd=dc(292,295.9);targets=[];drifts=[fd]
        size=4 if subphase else 8
        for group in range(64//size):
            lo=304+group*16; v,dri=dc(lo+10,lo+13.9)
            targets.extend(v[group*size:group*size+size].tolist());drifts.append(dri)
        q=area(t,y,16e-6,272e-6)*1e12
        relative=100*(q/targets-1)
        d.update(full_uA=full.tolist(),row_uA=targets,max_drift_uA=max(drifts),charge_pC=q.tolist(),relative_pct=relative.tolist())
    elif mode=='dc':
        full,fd=dc(31,35.9);targets=[];drifts=[fd]
        size=4 if subphase else 8
        for group in range(64//size):
            v,dri=dc(67+group*32,71.9+group*32);targets.extend(v[group*size:group*size+size].tolist());drifts.append(dri)
        d.update(full_uA=full.tolist(),row_uA=targets,max_drift_uA=max(drifts))
    else:
        first=area(t,y,2e-6,258e-6)*1e12;q=area(t,y,258e-6,514e-6)*1e12
        d.update(first_charge_pC=first.tolist(),charge_pC=q.tolist(),peak_mA=float(y[(t>=258e-6)&(t<=514e-6)].sum(axis=1).max()*1000))
    d.update(monitor_final_uA=float(a[-1,67]*1e6),final_bias_V=float(a[-1,68]),deck_sha256=sha(bench),log_sha256=sha(log),model_sha256=sha(MODEL))
    with raw.open('rb') as fi,trace.open('wb') as fo,gzip.GzipFile(filename='',fileobj=fo,mode='wb',mtime=0,compresslevel=2) as z:shutil.copyfileobj(fi,z)
    raw.unlink();d['trace_sha256']=sha(trace);record.write_text(json.dumps(d,indent=2)+'\n')
    center=d.get('pulse_pC',d.get('charge_pC',d.get('full_uA')))
    print(key, np.round([min(center),max(center)],4),d.get('max_drift_uA'),flush=True)
    return d
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--jobs',type=int,default=3);ap.add_argument('--corner',action='append');ap.add_argument('--mode',choices=['screen','frame','dc','grid'],default='screen')
    ap.add_argument('--width',type=int,default=0);ap.add_argument('--set-mv',type=int,default=500);ap.add_argument('--step',type=int,default=300);ap.add_argument('--subphase',type=int,default=0)
    ap.add_argument('--uic',action='store_true');ap.add_argument('--nodeset',action='store_true');ap.add_argument('--from-nominal',action='store_true')
    ap.add_argument('--adopt-finished',action='store_true',help='audit an already completed solver output with its original deck and log')
    ap.add_argument('--timeout',type=int,default=3600,help='wall-clock timeout in seconds per native solver process')
    ap.add_argument('--extra-wait-us',type=int,default=0,help='extra initial blanking, with identical subsequent screen windows')
    ap.add_argument('--start-rail-pct',type=int,choices=[95,100,105],default=100,help='supply precondition level for --from-nominal')
    a=ap.parse_args();cases=PVT if not a.corner else [(q[0],int(q[1]),int(q[2])) for q in [x.split(':') for x in a.corner]]
    def execute(c):
        try:
            simulate(c,a.mode,a.width,a.set_mv,a.step,a.subphase,a.uic,a.nodeset,a.from_nominal,a.timeout,a.adopt_finished,a.extra_wait_us,a.start_rail_pct)
        except (RuntimeError,subprocess.TimeoutExpired,AssertionError) as error:
            print(f'{c} {a.mode}: {error}',file=sys.stderr,flush=True)
            return c
        return None
    with ThreadPoolExecutor(max_workers=a.jobs) as pool:
        failures=[c for c in pool.map(execute,cases) if c is not None]
    if failures:
        raise SystemExit(f'No usable result for {len(failures)} case(s): {failures}')
if __name__=='__main__':main()
