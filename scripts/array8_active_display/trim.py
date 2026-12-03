"""Compare small, clock-quantized changes to the minimum-code pulse at the final R3 pins."""
import argparse
import gzip
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import numpy as np
import run as display

MODEL=display.ROOT/'build/array8-active-layout/r3/sim/array8_active_rc.spice'
EV=display.EV
RAW=display.WORK/'trim'


def pulse_sequence(row):
    # Same local off interval for each sentinel. Short inter-row spacing is for screening only.
    return [(16+16*j+8*(row==7),extra) for j,extra in enumerate((0,20,40,60))] if row in (0,7) else []


def solve(extra=None, step=100):
    screener=extra is None
    tag=('screen' if step==100 else f'screen-step{step}') if screener else f'frame-{extra}ns-step{step}'
    folder=RAW/tag
    folder.mkdir(parents=True,exist_ok=True)
    ports=display.expected_ports(MODEL)
    phase=display.offsets()
    original=display.deck(folder,MODEL,display.FULL,'stagger',step,ports,phase,True,False)
    end=80 if screener else 514
    text=original.replace('tran 100n 514u 0 ',f'tran 100n {end}u 0 ')
    for lane in range(64):
        if screener:
            pulses=pulse_sequence(lane//8)
            cmd='0' if not pulses else 'PWL(0 0 '+' '.join(f'{start*1000+t}n {v}' for start,ticks in pulses for t,v in ((0,0),(10,3.3),(1000+ticks,3.3),(1010+ticks,0)))+')'
        else:
            cmd=f'PULSE(0 3.3 {2+phase[lane]}u 10n 10n {990+extra}n 256u)'
        text,n=re.subn(rf'^VCMD{lane} d{lane} 0 .+$',f'VCMD{lane} d{lane} 0 {cmd}',text,flags=re.M)
        assert n==1
    path=folder/'bench.spice'
    log=folder/'ngspice.log'
    data=folder/'run.tmp'
    raw=folder/'trace.txt.gz'
    evidence=EV/f'trim-{tag}.json'
    if evidence.exists():
        record=json.loads(evidence.read_text())
        if (path.is_file() and path.read_text()==text and raw.is_file()
                and record['model_sha256']==display.sha(MODEL)
                and record['deck_sha256']==display.sha(path)
                and record['trace_sha256']==display.sha(raw)):
            print(f'{tag}: verified saved result',flush=True)
            return
        raise RuntimeError(f'{tag}: archived inputs or output have changed. Keep this case and select a new variant.')
    path.write_text(text)
    with log.open('wb') as f:
        subprocess.run(['ngspice','-b','bench.spice'],cwd=folder,stdout=f,stderr=subprocess.STDOUT,check=True)
    assert not re.search(r'timestep too small|simulation\(s\) aborted|^Error:',log.read_text(),re.I|re.M)
    arr=np.loadtxt(data)
    t=arr[:,0]*1e6
    assert len(arr)>2 and t[0]==0 and abs(t[-1]-end)<1e-7 and np.all(np.diff(t)>0)
    assert arr.shape[1]==len(display.PROBES)+1 and np.isfinite(arr).all()
    def integrate(lo,hi):
        a=arr[:,1:65]
        inside=(t>lo)&(t<hi)
        y=np.vstack(([np.interp(lo,t,col) for col in a.T],a[inside],[np.interp(hi,t,col) for col in a.T]))
        return np.trapezoid(y,np.r_[lo,t[inside],hi],axis=0)*1e6
    results=[]
    if screener:
        for row in (0,7):
            for start,ticks in pulse_sequence(row):
                q=integrate(start-.1,start+6)[row*8:row*8+8]
                results.append(dict(row=row,width_extension_ns=ticks,min_pC=q.min(),max_pC=q.max(),pC=q.tolist()))
    else:
        q=integrate(258,514)
        results=dict(pC=q.tolist(),min_pC=q.min(),max_pC=q.max(),absolute_100pC_within_2pct=int((abs(q-100)<=2).sum()))
    with data.open('rb') as source,raw.open('wb') as dest,gzip.GzipFile(fileobj=dest,mode='wb',filename='',mtime=0,compresslevel=3) as out:
        shutil.copyfileobj(source,out)
    data.unlink()
    report=dict(name=tag,model_sha256=display.sha(MODEL),deck_sha256=display.sha(path),trace_sha256=display.sha(raw),
                log_sha256=display.sha(log),sample_rows=len(t),end_us=end,step_ns=step,results=results)
    display.save(EV/(f'trim-{tag}.json'),report)
    print(tag,[(v['row'],v['width_extension_ns'],round(v['min_pC'],3),round(v['max_pC'],3)) for v in results] if screener else (results['min_pC'],results['max_pC']),flush=True)


def score_screen():
    screen=json.loads((EV/'trim-screen.json').read_text())
    steady=json.loads((EV/'r3-steady.json').read_text())
    assert steady['array_model_sha256']==screen['model_sha256']==display.sha(MODEL)
    assert screen['trace_sha256']==display.sha(RAW/'screen/trace.txt.gz')
    values=np.loadtxt(RAW/'screen/trace.txt.gz')
    t=values[:,0]
    rows=[]
    for raw in screen['results']:
        row,ticks=raw['row'],raw['width_extension_ns']
        start=next(start for start,extra in pulse_sequence(row) if extra==ticks)*1e-6
        lo,hi=start-.1e-6,start+6e-6
        curr=values[:,1+8*row:1+8*(row+1)]
        bounds=np.array([np.interp([lo,hi],t,ch) for ch in curr.T]).T
        inside=(t>lo)&(t<hi)
        q=np.trapezoid(np.vstack([bounds[0],curr[inside],bounds[1]]),np.r_[lo,t[inside],hi],axis=0)*1e12
        assert max(abs(q-raw['pC']))<1e-7
        dc=np.asarray(steady['cases'][f'row{row}']['current_uA'][row*8:row*8+8])
        local=(q-dc)/dc*100.
        pre=(t>start-1e-6)&(t<lo)
        tail=(t>start+5e-6)&(t<hi)
        rows.append(dict(row=row, extra_ns=ticks, local_min_pct=local.min(), local_max_pct=local.max(),
                         within_local=int(np.sum(abs(local)<=2)),within_absolute=int(np.sum(abs(q-100)<=2)),
                         max_abs_pre_nA=np.abs(curr[pre]).max()*1e9,max_abs_tail_nA=np.abs(curr[tail]).max()*1e9))
    display.save(EV/'trim-screen-check.json',dict(steady_wave_sha256=steady['wave_sha256'],
                 screen_wave_sha256=screen['trace_sha256'],conditions='local DC times nominal 1 us',rows=rows))
    print('Verified',len(rows)*8,'charge integrals and corresponding local targets.',flush=True)


def check_baseline():
    model=display.sha(MODEL)
    steady=json.loads((EV/'r3-steady.json').read_text())
    assert steady['array_model_sha256']==model
    dc=np.array([steady['cases'][f'row{k//8}']['current_uA'][k] for k in range(64)])
    rows={}
    values=[]
    for name in ('stagger','stagger_fine'):
        folder=display.WORK/'r3'/name
        m=json.loads((folder/'manifest.json').read_text())
        assert m['array_model_sha256']==model and m['timing']=='stagger'
        assert m['wave_sha256']==display.sha(folder/'trace.txt.gz')
        a=np.loadtxt(folder/'trace.txt.gz')
        t=a[:,0]*1e6
        assert abs(t[-1]-514)<1e-8
        # Integrate the 256 us second frame directly in microseconds to cross-check run.py.
        window=(t>258)&(t<514)
        edge=np.array([np.interp([258,514],t,i) for i in a[:,1:65].T]).T
        q=np.trapezoid(np.vstack([edge[0],a[window,1:65],edge[1]]),np.r_[258,t[window],514],axis=0)*1e6
        assert np.max(abs(q-m['metrics']['charge_pC']))<1e-7
        values.append(q)
        err=(q-dc)/dc*100
        rows[name] = dict(step_ns=m['maxstep_ns'],min_pC=q.min(),max_pC=q.max(),
                          min_relative_pct=err.min(),max_relative_pct=err.max(),
                          simultaneous_pass_count=int(np.sum((abs(q-100)<=2)&(abs(err)<=2))),
                          trace_sha256=m['wave_sha256'])
    diff=np.max(abs(values[0]-values[1]))
    assert diff<.2
    passes=all(case['simultaneous_pass_count']==64 for case in rows.values())
    display.save(EV/'trim-baseline-decision.json',dict(gds_rc_sha256=model,steady_sha256=steady['wave_sha256'],
            untrimmed=rows, step_difference_max_pC=diff,requires_full_trim_trial=not passes,
            rule='Retain the original when both step sizes met absolute 100 pC and same-row DC times nominal 1 us within 2% on every pixel.'))
    print(rows,'maximum step change pC',diff,'untrimmed passed',passes,flush=True)


def score_frame(extra):
    if extra is None:
        raise ValueError('Supply --extra-ns with --score-frame.')
    steady = json.loads((EV/'r3-steady.json').read_text())
    assert steady['array_model_sha256']==display.sha(MODEL)
    reference = np.array([steady['cases'][f'row{k//8}']['current_uA'][k] for k in range(64)])
    estimates = {}
    for step in (100, 50):
        record = json.loads((EV/f'trim-frame-{extra}ns-step{step}.json').read_text())
        assert record['model_sha256']==steady['array_model_sha256']
        assert record['trace_sha256']==display.sha(RAW/record['name']/'trace.txt.gz')
        # Use SI seconds and coulombs to cross-check the simulation recorder's microsecond-domain integral.
        arr = np.loadtxt(RAW/record['name']/'trace.txt.gz')
        t, i = arr[:,0], arr[:,1:65]
        lo, hi = 258e-6,514e-6
        edges = np.array([np.interp([lo,hi],t,a) for a in i.T]).T
        mask = (t>lo)&(t<hi)
        q = np.trapezoid(np.vstack((edges[0],i[mask],edges[1])),np.r_[lo,t[mask],hi],axis=0)*1e12
        assert np.max(abs(q-np.array(record['results']['pC'])))<1e-7
        error = (q-reference)/reference*100.
        estimates[str(step)] = dict(charge_pC=q.tolist(), min_pC=q.min(), max_pC=q.max(),
                                     relative_to_nominal_local_uA_pct=error.tolist(),
                                     min_local_pct=error.min(), max_local_pct=error.max(),
                                     pass_absolute=int(np.sum(np.abs(q-100.)<=2.)),
                                     pass_local=int(np.sum(abs(error)<=2.)),
                                     pass_both=int(np.sum((abs(error)<=2.)&(abs(q-100.)<=2.))))
    difference=np.max(np.abs(np.array(estimates['100']['charge_pC'])-estimates['50']['charge_pC']))
    display.save(EV/f'trim-frame-{extra}ns-check.json',dict(step_comparison_max_pC=difference,
                 row_current_uA=reference.tolist(),steady_sha256=steady['wave_sha256'],cases=estimates))
    print('fine step',estimates['50']['min_pC'],estimates['50']['max_pC'],estimates['50']['pass_both'],
          'maximum change in pC',difference,flush=True)


def check_rtl():
    files = [display.ROOT/'rtl/array8_display.v',
             Path(__file__).resolve().with_name('array8_display_trim.v'),
             Path(__file__).resolve().with_name('trim_tb.v')]
    folder = display.WORK/'trim-rtl'
    folder.mkdir(parents=True, exist_ok=True)
    records = {}
    expected = {'trim_tb': 3*12800*4*64, 'compat_tb': (16*256+2)*2*64}
    for top, count in expected.items():
        raw = folder / (top + '-verified.vvp')
        subprocess.run(['iverilog', '-g2012', '-s', top, '-o', str(raw.relative_to(display.ROOT)),
                        *(str(f.relative_to(display.ROOT)) for f in files)], cwd=display.ROOT, check=True)
        result = subprocess.run(['vvp', str(raw.relative_to(display.ROOT))], cwd=display.ROOT,
                                text=True, capture_output=True, check=True)
        log = folder / (top + '-verified.log')
        log.write_text(result.stdout + result.stderr)
        assert re.search(rf'^PASS {count} ', result.stdout, re.M), result.stdout
        records[top] = dict(pixel_clock_comparisons=count, verdict=result.stdout.splitlines()[0],
                            log_sha256=display.sha(log))
        print(records[top]['verdict'], flush=True)
    display.save(EV/'trim-rtl.json', dict(top='array8_display_trim',
        source_sha256={str(f.relative_to(display.ROOT)):display.sha(f) for f in files},
        tool=subprocess.run(['iverilog','-V'],capture_output=True,text=True).stdout.splitlines()[0],
        tests=records))


def synthesize():
    # Identical library and map settings isolate the cost of the optional finer clock.
    cell = 'gf180mcu_fd_sc_mcu7t5v0'
    lib = display.ROOT/f'build/layout/pdk/gf180mcuD/libs.ref/{cell}/lib/{cell}__tt_025C_3v30.lib'
    base = display.ROOT/'rtl/array8_display.v'
    option = Path(__file__).resolve().with_name('array8_display_trim.v')
    folder = display.WORK/'trim-rtl'
    rows = []
    for label, source, ticks in [('baseline', base, 0), *[(f'fine-{n}', option, n) for n in range(4)]]:
        work = folder/f'synth-{label}'
        work.mkdir(parents=True, exist_ok=True)
        top = source.stem
        local = lambda p: os.path.relpath(p, work)
        parameters = '-set ROW_STAGGER 1'
        if source == option:
            parameters += f' -set TICKS_PER_SLOT 50 -set MIN_EXTRA_TICKS {ticks}'
        script = work/'map.ys'
        script.write_text('\n'.join([f'read_verilog -sv "{local(source)}"',
            f'chparam {parameters} {top}', f'synth -top {top} -flatten -noabc',
            f'dfflibmap -liberty "{local(lib)}"', f'abc -liberty "{local(lib)}"',
            'clean', f'tee -o cells.json stat -json -liberty "{local(lib)}"', '']))
        run = subprocess.run(['yosys','-Q','-T','-s',script.name], cwd=work,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=True)
        (work/'yosys.log').write_bytes(run.stdout)
        data = json.loads((work/'cells.json').read_text())['design']
        assert data['area']>0 and data['num_cells']>0
        assert all(t.startswith(cell+'__') for t in data['num_cells_by_type']), data['num_cells_by_type']
        rows.append(dict(case=label, area_um2=data['area'], cells=data['num_cells'],
                         mapped_flops=sum(n for t,n in data['num_cells_by_type'].items() if '__dff' in t),
                         stat_sha256=display.sha(work/'cells.json'), script_sha256=display.sha(script)))
        print(label,rows[-1],flush=True)
    display.save(EV/'trim-synth.json',dict(liberty=str(lib.relative_to(display.ROOT)),
        library_sha256=display.sha(lib),tool=subprocess.check_output(['yosys','-V'],text=True).strip(),
        source_sha256={str(f.relative_to(display.ROOT)):display.sha(f) for f in (base,option)},
        estimate='TT 25 C 3.30 V standard-cell area sum, no placement, CTS, wire loads or power analysis',cases=rows))


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--extra-ns',type=int,choices=(0,20,40,60),default=None)
    ap.add_argument('--step-ns',type=int,choices=(50,100),default=100)
    ap.add_argument('--rtl', action='store_true', help='Test optional fine edges and default equivalence against the unchanged RTL.')
    ap.add_argument('--synth', action='store_true', help='Map the baseline and four fine-clock settings with the same GF180 Liberty.')
    ap.add_argument('--score-frame', action='store_true', help='Compare both full-frame steps against absolute and nominal local targets.')
    ap.add_argument('--score-screen', action='store_true', help='Check the two-row charge and compare both acceptance metrics.')
    ap.add_argument('--baseline', action='store_true', help='Reintegrate both original R3 frames before deciding on a full correction frame.')
    args=ap.parse_args()
    if args.rtl:
        check_rtl()
    elif args.synth:
        synthesize()
    elif args.score_frame:
        score_frame(args.extra_ns)
    elif args.score_screen:
        score_screen()
    elif args.baseline:
        check_baseline()
    else:
        solve(args.extra_ns,args.step_ns)
