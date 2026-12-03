"""Drive the routed 8×8 macro through its real pixel terminals, with the frozen display fixture."""
import argparse
import csv
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
from importlib.util import spec_from_file_location, module_from_spec
spec = spec_from_file_location('frozen_array8_display', ROOT/'scripts/array8_display/run.py')
prior = module_from_spec(spec)
spec.loader.exec_module(prior)
WORK = ROOT/'build/array8-active-display'
EV = ROOT/'evidence/array8-active-display'
OUT = ROOT/'docs/research/array8-active'
GDS_MODEL = ROOT/'build/array8-active-layout/sim/array8_active_rc.spice'
INPUTS = prior.BASE/'inputs'
ORIGINAL_PINS = 'VSS VREF VSAFE VBUF LED_A RAW_PWM FAULT PERMIT VSET SENSE PB N2 CTRL FAULT_HB LED_K REFOUT BIAS GATE PWM_B SAFE_OUT PWM_DRIVE'.split()
ORIGINAL_NODES = 'diegnd refrail saferail bufrail rail raw_pwm fault permit vset sense pb n2 ctrl fault_hb led_k refout bias gate pwm_b safe_out pwm_drive'.split()
PINS = ORIGINAL_PINS + ['VARRAY','AGND'] + [p+str(i) for i in range(64) for p in ('PWM','K','A')]
NODES = ORIGINAL_NODES + ['varray','array_return'] + [p+str(i) for i in range(64) for p in ('pwm','k','a')]
CURRENTS = [f'i(vs{i})' for i in range(64)]
PROBES = CURRENTS + ['i(varr)','i(vagnd)','i(vledload)','v(bias)','v(diegnd)','v(bufrail)','v(pwm27)','v(k27)','v(a27)']
FULL = (1<<64)-1


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def save(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False)+'\n')


def expected_ports(path):
    joined = re.sub(r'\n\s*\+\s*', ' ', path.read_text()).splitlines()
    boundary = [x.split()[2:] for x in joined if x.lower().startswith('.subckt array8_active ')]
    if len(boundary) != 1:
        raise ValueError(f'Expected exactly one array8_active wrapper in {path}')
    upper = [p.upper() for p in boundary[0]]
    assert len(upper) == len(set(upper)) and set(upper) == set(PINS), f'Wrong port boundary: {set(upper)^set(PINS)}'
    return upper


def offsets():
    archive_index=json.loads((prior.EV/'raw-index.json').read_text())
    path=prior.WORK/'rtl-slots.csv'
    assert sha(path)==next(r['sha256'] for r in archive_index if r['path'].endswith('/rtl-slots.csv'))
    with path.open() as stream:
        rows=[r for r in csv.DictReader(stream) if int(r['frame'])==prior.FRAME_NAMES.index('min64')]
    assert len(rows)==256
    result=[]
    for i in range(64):
        same=[int(r['slot']) for r in rows if int(r['pwm_hex'],16)>>i&1]
        stagger=[int(r['slot']) for r in rows if int(r['phase_hex'],16)>>i&1]
        assert same==[0] and stagger==[32*(i//8)]
        result.append(stagger[0])
    return result


def ideal_model():
    """Controlled baseline: same supply terminals and original extracted monitor, ideal new metal."""
    directory = WORK/'ideal-model'
    directory.mkdir(exist_ok=True)
    lines=['* 1 milliohm rail-end regularization, no distributed array wiring; the 39-MOS reference uses its original extraction.',
           prior.local_cell(),'.subckt array8_active '+' '.join(PINS),
           'XREF '+' '.join(ORIGINAL_PINS)+' startup_test_macro','RRETURN VSS AGND 1m']
    for k in range(64):
        lines.extend([f'RA{k} VARRAY A{k} 1m', f'XP{k} K{k} PWM{k} VBUF AGND BIAS local_pixel'])
    lines.append('.ends array8_active')
    path=directory/'ideal.spice'
    path.write_text('\n'.join(lines)+'\n')
    return path


def deck(folder, path, mask, timing, maxstep, ports, phased, linear_resistors, settle_dc):
    def include(p):
        return os.path.relpath(p,folder)
    prefix=prior.macro()
    lines=[]
    for line in prefix.splitlines():
        if line.startswith('XDUT '):
            continue
        if ('/dut.spice"' in line) and path.parent.name!='ideal-model':
            continue
        line=line.replace(str(INPUTS),include(INPUTS))
        lines.append(line)
    if linear_resistors:
        lines.append(f'.lib "{include(INPUTS)}/sm141064.ngspice" res_typical')
    lines+= [f'.include "{include(path)}"',
             'XARR '+' '.join(dict(zip(PINS,NODES))[p] for p in ports)+' array8_active',
             'VARR varray 0 5', 'VAGND array_return 0 0']
    if not timing and path.parent.name!='ideal-model':
        lines=[s.replace('reltol=1e-7 abstol=1e-14 vntol=1e-9','reltol=1e-5 abstol=1e-13 vntol=1e-7') for s in lines]
    if timing:
        lines=[s.replace('reltol=1e-7 abstol=1e-14 vntol=1e-9','reltol=1e-4 abstol=1e-13 vntol=1e-6') for s in lines]
    for i in range(64):
        if timing:
            delay = 2+(phased[i] if timing=='stagger' else 0)
            command=f'PULSE(0 3.3 {delay}u 10n 10n 990n 256u)'
        else:
            command='3.3' if mask>>i&1 else '0'
        lines.extend([f'VCMD{i} d{i} 0 {command}',f'RCMD{i} d{i} pwm{i} 10',
                      f'VS{i} a{i} la{i} 0',f'XLED{i} la{i} k{i} microled'])
    lines.extend(['.option klu','.control','set numdgt=15','set wr_singlescale',
                  'save '+' '.join(PROBES),f'tran 100n 514u 0 {maxstep}n' if timing else ('tran 100n 100u 0 200n' if settle_dc else 'op'),
                  'wrdata run.tmp '+ ' '.join(PROBES),'quit','.endc','.end'])
    return 'Active display array: reference plus 64 individually driven pixels\n'+'\n'.join(lines)+'\n'


def solve(arguments):
    variant,path,ports,phase,mask,timing,maxstep,name,metal,settle=arguments
    work=WORK/variant/name
    work.mkdir(parents=True,exist_ok=True)
    text=deck(work,path,mask,timing,maxstep,ports,phase,metal,settle)
    inp=work/'bench.spice'
    result=work/'trace.txt.gz'
    stamp=work/'manifest.json'
    source_key=dict(input_sha256=hashlib.sha256(text.encode()).hexdigest(),array_model_sha256=sha(path))
    if stamp.is_file():
        record=json.loads(stamp.read_text())
        if (all(record.get(k)==v for k,v in source_key.items()) and inp.is_file() and sha(inp)==source_key['input_sha256']
                and result.is_file() and sha(result)==record['wave_sha256'] and sha(work/'ngspice.log')==record['log_sha256']):
            return name,record['metrics']
        raise ValueError(f'Existing case with changed inputs: {work}. Select another variant directory.')
    inp.write_text(text)
    raw=work/'run.tmp'
    raw.unlink(missing_ok=True)
    with (work/'ngspice.log').open('w') as log:
        ret=subprocess.run(['ngspice','-b','bench.spice'],cwd=work,stdout=log,stderr=subprocess.STDOUT)
    logger=(work/'ngspice.log').read_text()
    if ret.returncode or not raw.is_file() or re.search(r'simulation\(s\) aborted|timestep too small|fatal error|^Error:',logger,re.I|re.M):
        raise RuntimeError(f'{name} did not solve; see {work}/ngspice.log')
    a=np.loadtxt(raw, ndmin=2)
    assert a.shape[1]==len(PROBES)+1 and np.isfinite(a).all(),(name,a.shape)
    if timing:
        t=a[:,0]
        assert t[0]==0 and abs(t[-1]-514e-6)<1e-13 and np.all(np.diff(t)>0),name
        lo,hi=258e-6,514e-6
        use=(t>lo)&(t<hi)
        times=np.r_[lo,t[use],hi]
        currents=a[:,1:65]
        edge=np.asarray([[np.interp(s,t,lane) for lane in currents.T] for s in (lo,hi)])
        values=np.vstack([edge[0],currents[use],edge[1]])
        q=np.trapezoid(values,times,axis=0)*1e12
        metrics=dict(charge_pC=q.tolist(),minimum_pC=float(q.min()),maximum_pC=float(q.max()),
                     second_frame_peak_mA=float(values.sum(axis=1).max()*1e3),
                     native_rows=len(t),second_frame_total_LED_charge_pC=float(q.sum()),
                     board_bias_min_second_frame_V=float(a[use,68].min()),board_bias_max_second_frame_V=float(a[use,68].max()))
    else:
        if settle:
            assert a[0,0]==0 and abs(a[-1,0]-100e-6)<1e-13
            late=a[a[:,0]>=80e-6,1:65]*1e6
            drift=float(np.ptp(late,axis=0).max())
            assert drift<.01, (name,drift)
        else:
            assert len(a)==1
        row=a[-1]
        dc=row[1:65]*1e6
        metrics=dict(pixel_current_uA=dc.tolist(),peak_uA=float(dc.max()),monitor_uA=float(row[67]*1e6),
                     shared_bias_V=float(row[68]),supply_mA=float(-row[65]*1e3),array_return_mA=float(row[66]*1e3))
        if settle:
            metrics.update(steady_last_20us_max_drift_uA=drift,constant_drive_end_us=100,native_rows=len(a))
    with raw.open('rb') as src, result.open('wb') as dst, gzip.GzipFile(filename='',fileobj=dst,mode='wb',mtime=0,compresslevel=3) as compressed:
        shutil.copyfileobj(src,compressed)
    raw.unlink()
    record=dict(**source_key,wave_sha256=sha(result),log_sha256=sha(work/'ngspice.log'),metrics=metrics,mask_hex=f'{mask:016x}',
                timing=timing,maxstep_ns=maxstep,temperature_C=27)
    save(stamp,record)
    print(variant,name,'finished',len(a),flush=True)
    return name,metrics


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--variant',choices=['ideal','pex'],required=True)
    parser.add_argument('--pex',type=Path,default=GDS_MODEL)
    parser.add_argument('--name',help='Unique directory name for a distinct physical design or extraction')
    parser.add_argument('--jobs',type=int,default=3)
    parser.add_argument('--resistor-model',action='store_true')
    parser.add_argument('--settle-dc',action='store_true',help='Measure the constant-code steady state after 100 us')
    parser.add_argument('--selected',nargs='+',help='Run a subset by case name; omit for the full verification')
    args=parser.parse_args()
    WORK.mkdir(exist_ok=True,parents=True)
    EV.mkdir(exist_ok=True,parents=True)
    OUT.mkdir(exist_ok=True,parents=True)
    model=ideal_model() if args.variant=='ideal' else args.pex.resolve(strict=True)
    variant=args.name or args.variant
    phase=offsets()
    ports=expected_ports(model)
    cases=[('sync',FULL,'sync',100),('stagger',FULL,'stagger',100),('stagger_fine',FULL,'stagger',50),
           ('full',FULL,None,None),('off',0,None,None)]
    cases += [(f'row{i}',255<<(8*i),None,None) for i in range(8)]
    cases += [(f'col{i}',sum(1<<(8*j+i) for j in range(8)),None,None) for i in range(8)]
    if args.selected:
        assert set(args.selected)<=set(c[0] for c in cases)
        cases=[c for c in cases if c[0] in args.selected]
    runs=[(variant,model,ports,phase,mask,timing,maxstep,name,args.resistor_model,args.settle_dc or model.name.endswith('_c.spice')) for name,mask,timing,maxstep in cases]
    with ThreadPoolExecutor(args.jobs) as pool:
        results=dict(pool.map(solve,runs))
    if args.selected:
        return
    for timing in ('sync','stagger','stagger_fine'):
        base=results['full']['pixel_current_uA'] if timing=='sync' else [results[f'row{k//8}']['pixel_current_uA'][k] for k in range(64)]
        err=(np.array(results[timing]['charge_pC'])/base-1)*100
        q_abs=np.asarray(results[timing]['charge_pC'])
        results[timing].update(pass_absolute_100pC_2pct=int(np.sum(np.abs(q_abs-100)<=2)))
        results[timing].update(percent_error=err.tolist(),pass_2pct=int((np.abs(err)<=2).sum()),min_error_pct=float(err.min()),max_error_pct=float(err.max()))
    addressing=0
    for k in range(64):
        for i in range(8):
            row_on=results[f'row{i}']['pixel_current_uA'][k]>50
            col_on=results[f'col{i}']['pixel_current_uA'][k]>50
            addressing+=int(row_on==(k//8==i))+int(col_on==(k%8==i))
    fine=float(np.max(abs(np.asarray(results['stagger']['charge_pC'])-results['stagger_fine']['charge_pC'])))
    assert fine<.2 and addressing==1024,(fine,addressing)
    hashes={str(p.relative_to(ROOT)):sha(p) for p in (model,Path(__file__), prior.BASE/'c15_dc/testbench.spice',
                                                    prior.WORK/'rtl-slots.csv',*(INPUTS/k for k in ('microled.spice','dut.spice','sm141064.ngspice','design.ngspice')))}
    save(EV/(variant+'.json'),dict(array_model=str(model.relative_to(ROOT)),variant=variant,sources=hashes,
                                 native_cases=len(results),row_col_DC_bits_matched=addressing,
                                 second_frame_us=[258,514],denominator='same array DC over 1 us and same active set',
                                 half_step_difference_pC=fine,models=results))


if __name__=='__main__':
    main()
