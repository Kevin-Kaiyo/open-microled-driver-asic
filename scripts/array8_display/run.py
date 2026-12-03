"""Evaluate a shared PWM counter and a display block with one reference and 64 switching cells."""
import csv
import gzip
import hashlib
import json
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT/'build/array8-display'
EV = ROOT/'evidence/array8-display'
SOURCE = Path(__file__).resolve().parent
BASE = ROOT/'build/pwm-reference-v2/20261024'
OLD_EV = ROOT/'evidence/pwm-reference-v2/20261024'
PINS = range(64)
CORNERS = (0, 7, 56, 63)
VECTORS = [f'i(Vsense{k})' for k in PINS]
FRAME_NAMES = ('off','center1','center4','center16','full64','checker','inverse_checker',
               'min64','min_checker','ramp','clamp_disable','repeat_min')


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def save(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False)+'\n')


def frame_data():
    out = []
    for f, name in enumerate(FRAME_NAMES):
        codes, enabled = [], []
        for k in PINS:
            y, x = divmod(k, 8)
            lit = {'off':False,'center1':k==27,'center4':3<=x<=4 and 3<=y<=4,
                   'center16':2<=x<=5 and 2<=y<=5,'checker':(x+y)%2==0,
                   'inverse_checker':(x+y)%2==1,'min_checker':(x+y)%2==0}.get(name,True)
            if name.startswith('min') or name=='repeat_min':
                code = 1
            elif name=='ramp':
                code = (k*37+f*5)%257
            elif name=='clamp_disable':
                code = 511
                lit = k%3==0
            else:
                code = 256
            codes.append(code)
            enabled.append(lit)
        out.append((codes,enabled))
    return out


def rtl():
    patterns=frame_data()
    lines=[]
    for codes, enabled in patterns:
        bits=sum(int(v)<<(9*k) for k,v in enumerate(codes))
        bits+=sum(int(v)<<(576+k) for k,v in enumerate(enabled))
        lines.append(f'{bits:0160x}')
    (WORK/'frames.hex').write_text('\n'.join(lines)+'\n')
    subprocess.run(['iverilog','-g2012','-s','tb','-o','array.vvp',str(ROOT/'rtl/array8_display.v'),
                    str(ROOT/'rtl/pixel_pwm.v'),str(SOURCE/'tb.v')],cwd=WORK,check=True)
    sim=subprocess.run(['vvp','array.vvp'],cwd=WORK,check=True,capture_output=True,text=True)
    (WORK/'rtl.log').write_text(sim.stdout+sim.stderr)
    with (WORK/'rtl-slots.csv').open() as f:
        slots = list(csv.DictReader(f))
    assert len(slots)==12*256
    masks={}
    staggered_starts={}
    for f,(codes,enabled) in enumerate(patterns):
        for n,row in enumerate(slots[f*256:(f+1)*256]):
            expected=sum(1<<k for k in PINS if enabled[k] and n<min(codes[k],256))
            rotated=sum(1<<k for k in PINS if enabled[k] and ((n-32*(k//8))%256)<min(codes[k],256))
            assert int(row['phase_hex'],16)==rotated
            assert (int(row['frame']),int(row['slot']),int(row['pwm_hex'],16))==(f,n,expected)
        masks[FRAME_NAMES[f]]=int(slots[256*f]['pwm_hex'],16)
        if FRAME_NAMES[f] in ('min64','min_checker'):
            edges=[[n for n,row in enumerate(slots[f*256:(f+1)*256]) if (int(row['phase_hex'],16)>>k)&1] for k in PINS]
            assert all(len(bits)==int(on) for bits,on in zip(edges,enabled))
            staggered_starts[FRAME_NAMES[f]]=[bits[0] if bits else 0 for bits in edges]
    return masks,staggered_starts


def macro():
    source=BASE/'c15_dc/testbench.spice'
    expected=json.loads((OLD_EV/'c15_dc.json').read_text())['deck_sha256']
    assert digest(source)==expected
    frozen=json.loads((OLD_EV/'input-manifest.json').read_text())['files']
    for name in ['design.ngspice','sm141064.ngspice','dut.spice','microled.spice']:
        assert digest(BASE/'inputs'/name)==frozen[name]['sha256']
    text=source.read_text().split('.control')[0].split('\n',1)[1]
    # Every included file must be from the SHA-checked parent directory.
    text,count=re.subn(r'"[^"\n]+/inputs/([^/"]+)"', lambda m:f'"{BASE}/inputs/{m[1]}"',text)
    assert count==4 and 'VRAW raw_pwm_driver 0 3.3' in text
    return text


def local_cell():
    # GF180 source/drain geometry from the identically named extracted cell devices.
    connect={25:'gnd gate cathode gnd',13:'bias pwm gate gnd',26:'gnd pwm_b gate gnd',
             14:'vlogic pwm pwm_b vlogic',38:'gnd pwm pwm_b gnd'}
    parent=(BASE/'inputs/dut.spice').read_text().splitlines()
    lines=['.subckt local_pixel cathode pwm vlogic vss_local bias']
    for index,nodes in connect.items():
        parts=next(s for s in parent if s.startswith(f'X{index} ')).split()
        lines.append(f"X{index} {nodes.replace('gnd','vss_local')} "+' '.join(parts[5:]))
    return '\n'.join(lines+['.ends local_pixel'])


def make_deck(prefix, mask, contacts, resistance, pulse=False, step=100, offsets=None, capacitor_pF=0, reltol='1e-4'):
    prefix=prefix.replace('reltol=1e-7 abstol=1e-14 vntol=1e-9',
                          f'reltol={reltol} abstol=1e-13 vntol=1e-6' if pulse else 'reltol=1e-7 abstol=1e-14 vntol=1e-9')
    lines=['8x8 display, 39-MOS reference plus 64 local five-MOS outputs', prefix, local_cell(),
           'VARR supply 0 5', 'VLOG logic 0 3.3', 'RBIAS_CONTACT bias b0 0.1']
    for k in contacts:
        lines.extend([f'RV_PAD{k} supply v{k} 0.1', f'RG_PAD{k} g{k} 0 0.1'])
    for k in PINS:
        y,x=divmod(k,8)
        for adj in ([k+1] if x<7 else [])+([k+8] if y<7 else []):
            for grid,res in [('v',resistance),('g',resistance),('b',1.0)]:
                lines.append(f'R{grid}{k}_{adj} {grid}{k} {grid}{adj} {res}')
        lit=bool(mask & (1<<k))
        if lit and pulse:
            # Waveform reproduces the verified 1 us RTL pulse at a 256 us period.
            delay=2+(offsets[k] if offsets else 0)
            drive=f'PULSE(0 3.3 {delay}u 10n 10n 990n 256u)'
        else:
            drive='3.3' if lit else '0'
        lines.extend([f'Vcmd{k} in{k} 0 {drive}',f'Rcmd{k} in{k} pwm{k} 10',
                      f'Vsense{k} v{k} an{k} 0',f'Xl{k} an{k} k{k} microled',
                      f'Xpx{k} k{k} pwm{k} logic g{k} b{k} local_pixel'])
    if capacitor_pF:
        lines.append(f'CBIAS bias diegnd {capacitor_pF}p')
    probes=VECTORS+['i(VARR)','v(bias)','v(b27)','v(b63)']
    if pulse:
        probes+=['v(g0)','v(g27)','v(g63)','v(v0)','v(v27)','v(v63)']
    else:
        probes += [f'v({rail}{k})' for rail in ['v','g','b'] for k in PINS]
    lines += ['.option klu','.control','set numdgt=14','set wr_singlescale','save '+' '.join(probes),
              f'tran 100n 514u 0 {step}n' if pulse else 'op','wrdata data.txt '+' '.join(probes),
              'quit','.endc','.end']
    return '\n'.join(lines)+'\n'


def solve(case):
    name,deck=case
    path=WORK/name
    path.mkdir(exist_ok=True)
    (path/'testbench.spice').write_text(deck)
    if (path/'data.txt').exists():
        (path/'data.txt').unlink()
    with (path/'ngspice.log').open('w') as log:
        subprocess.run(['ngspice','-b','testbench.spice'],cwd=path,stdout=log,stderr=subprocess.STDOUT,check=True)
    text=(path/'ngspice.log').read_text()
    if re.search(r'simulation\(s\) aborted|timestep too small|fatal error',text,re.I):
        raise RuntimeError(name+' failed; inspect ngspice.log')
    data=np.loadtxt(path/'data.txt',ndmin=2)
    assert np.isfinite(data).all(),name
    # Reproducible compression with a fixed timestamp.
    with (path/'data.txt').open('rb') as input_file, (path/'data.txt.gz').open('wb') as output:
        with gzip.GzipFile(filename='',fileobj=output,mode='wb',mtime=0) as stream:
            shutil.copyfileobj(input_file,stream)
    (path/'data.txt').unlink()
    print(name, len(data),'time samples',flush=True)
    return name,data


def summarize_dc(data,mask):
    assert data.shape==(1,261), data.shape
    row=data[0]
    currents=row[1:65]*1e6
    assert abs(currents.sum()+row[65]*1e6)<1e-4
    if mask:
        assert row[133:197].max()>1e-6, 'Array return grid must carry pixel current'
    valid=np.array([bool((mask>>k)&1) for k in PINS])
    low=float(currents[valid].min()) if valid.any() else None
    high=float(currents[valid].max()) if valid.any() else None
    return dict(total_led_mA=float(-row[65]*1000),minimum_on_uA=low,maximum_on_uA=high,
                current_span_uA=high-low if valid.any() else None,current_uA=currents.tolist(),
                max_rail_drop_mV=float((5-row[69:133].min())*1000),
                max_ground_rise_mV=float(row[133:197].max()*1000),
                bias_V=float(row[66]))


def summarize_pulse(data):
    t=data[:,0]
    a,b=258e-6,514e-6
    assert t[0]<=a and t[-1]>=b*(1-1e-10) and np.all(np.diff(t)>0)
    inside=(t>a)&(t<b)
    times=np.r_[a,t[inside],b]
    current=data[:,1:65]
    bounds=np.array([[np.interp(point,t,col) for col in current.T] for point in [a,b]])
    values=np.vstack((bounds[0],current[inside],bounds[1]))
    q=np.trapezoid(values,times,axis=0)*1e12
    kcl=np.max(np.abs(data[:,65]+current.sum(axis=1)))
    assert kcl<1e-9
    return dict(charge_pC=q.tolist(),minimum_pC=float(q.min()),maximum_pC=float(q.max()),
                score_interval_us=[258,514],peak_LED_mA=float(-data[:,65].min()*1e3),
                center_bias_peak_to_peak_mV=float(np.ptp(data[inside,67])*1000),
                current_kcl_max_nA=float(kcl*1e9),native_samples=len(data))


def main():
    WORK.mkdir(parents=True,exist_ok=True)
    EV.mkdir(parents=True,exist_ok=True)
    masks,offsets=rtl()
    prefix=macro()
    geometries={'corner_1R':([0],1.0),'corners_1R':(CORNERS,1.0),'corner_4R':([0],4.0)}
    specs={}
    for geo,(contacts,res) in geometries.items():
        for frame in ('off','center1','center4','center16','checker','full64'):
            name=geo+'_'+frame
            specs[name]=(masks[frame],make_deck(prefix,masks[frame],contacts,res))
    # The reference macro's own 100-uA branch stays on, as in its verified DC state.
    # In this explicit control the unmodified parent drives one lit LED at its original operating point.
    ancestor=prefix.replace('VRAW raw_pwm_driver 0 0','VRAW raw_pwm_driver 0 3.3')
    specs['parent_dc']=(None,'Parent DC reproduction\n'+ancestor+'\n.control\nset numdgt=15\nop\nwrdata data.txt i(VLEDLOAD)\nquit\n.endc\n.end\n')
    for geo in ('corner_1R','corners_1R'):
        for frame in ('min64','min_checker'):
            contacts,res=geometries[geo]
            name=geo+'_'+frame
            specs[name]=(masks[frame],make_deck(prefix,masks[frame],contacts,res,True))
    specs['corners_1R_min64_fine']=(masks['min64'],make_deck(prefix,masks['min64'],CORNERS,1.0,True,50))
    for pf in (47,150,470):
        specs[f'corners_min64_bias_{pf}p']=(masks['min64'],make_deck(prefix,masks['min64'],CORNERS,1,True,capacitor_pF=pf))
    for frame in ('min64','min_checker'):
        for fine in [False,True] if frame=='min64' else [False]:
            name='corners_stagger_'+frame+('_fine' if fine else '')
            specs[name]=(masks[frame],make_deck(prefix,masks[frame],CORNERS,1,True,50 if fine else 100,offsets[frame]))
    # Row-specific DC current is the denominator for an isolated row's minimum pulse.
    for pattern in ('min64','min_checker'):
        for row in range(8):
            subset=masks[pattern] & (255<<(row*8))
            specs[f'corners_row{row}_'+('all' if pattern=='min64' else 'checker')]=(subset,make_deck(prefix,subset,CORNERS,1))
    specs['corners_stagger_min64_tighter']=(masks['min64'],make_deck(prefix,masks['min64'],CORNERS,1,True,50,offsets['min64'],reltol='5e-5'))
    ledger={}
    with ThreadPoolExecutor(max_workers=3) as pool:
        for name,data in pool.map(solve,[(name,params[1]) for name,params in sorted(specs.items(), key=lambda item: 'min' not in item[0])]):
            if name=='parent_dc':
                ref=float(data[0,1]*1e6)
                prior=json.loads((OLD_EV/'c15_dc.json').read_text())['current_a']*1e6
                assert abs(ref-prior)<1e-4
                ledger[name]={'replayed_uA':ref,'archived_uA':prior}
            elif 'min' in name:
                ledger[name]=summarize_pulse(data)
            else:
                ledger[name]=summarize_dc(data,specs[name][0])
                assert 1.375 < ledger[name]['bias_V'] < 1.385, (name,ledger[name]['bias_V'])
    full=ledger['corners_1R_min64']['charge_pC']
    fine=ledger['corners_1R_min64_fine']['charge_pC']
    diff=float(np.max(np.abs(np.array(full)-np.array(fine))))
    assert diff<.2, diff
    def score(case,dc_current,mask):
        charges=np.asarray(ledger[case]['charge_pC'])
        selected=np.array([bool((mask>>k)&1) for k in PINS])
        q=charges[selected]
        err=(q/dc_current[selected]-1)*100
        ledger[case].update(on_min_charge_pC=float(q.min()),on_max_charge_pC=float(q.max()),
                          minimum_relative_error_pct=float(err.min()),maximum_relative_error_pct=float(err.max()),
                          pass_count_2pct=int(np.sum(abs(err)<=2)),on_pixel_count=int(selected.sum()))
    for name in ledger:
        if 'charge_pC' not in ledger[name]: continue
        frame='min_checker' if 'checker' in name else 'min64'
        if 'stagger' in name:
            pattern='checker' if 'checker' in name else 'all'
            dc=np.array([ledger[f'corners_row{k//8}_{pattern}']['current_uA'][k] for k in PINS])
        else:
            dc_name=('corner_1R' if name.startswith('corner_1R') else 'corners_1R')+('_checker' if 'checker' in name else '_full64')
            dc=np.asarray(ledger[dc_name]['current_uA'])
        score(name,dc,masks[frame])
    def delta(left,right):
        return float(np.max(np.abs(np.asarray(ledger[left]['charge_pC'])-np.asarray(ledger[right]['charge_pC']))))
    step_check=delta('corners_stagger_min64','corners_stagger_min64_fine')
    tol_check=delta('corners_stagger_min64_fine','corners_stagger_min64_tighter')
    assert max(step_check,tol_check)<.2,(step_check,tol_check)
    hashes={p.name:digest(p) for p in [ROOT/'rtl/array8_display.v',SOURCE/'tb.v',Path(__file__),BASE/'c15_dc/testbench.spice']}
    save(EV/'summary.json',dict(conditions={'process':'GF180 typical, 27 C, no mismatch',
         'positive_rail_V':5,'logic_V':3.3,'global_source_V':0.5,'pixel_model':'one original 39-MOS extracted macro drives shared BIAS; its original replica LED remains on using a separate supply excluded from reported array LED currents; 64 x 5 local schematic GF180 MOS',
         'interconnect':'8x8 square 4-neighbor grids on source and return, independent 0.1 ohm pad contacts per specified corner per rail; BIAS 1 ohm per segment, 0.1 ohm at corner 0. Hypothetical wiring; reference macro retains its original separate package.',
         'stimulus':'registered RTL, 256 1-us slots per frame, aggregate slot zero used as SPICE on mask, 10 ns pad rise/fall, fixed matched devices, synthetic parent LED',
         'omissions':'no local array safety switches/row receiver, bias buffering, layout extraction, thermal/mismatch/optical or autonomous startup; external commands and supplies idealized'},
         rtl={'checks':64*256*12,'frames':12,'stagger_checks':64*256*12,'ref':'64 independent original pixel_pwm compared every slot','slot_rate_Hz':1000000,'masks_hex':{k:f'{v:016x}' for k,v in masks.items()}},
         cases=ledger,halfstep_max_charge_difference_pC=diff,stagger_step_check_pC=step_check,stagger_tolerance_check_pC=tol_check,sources=hashes))
    files=[WORK/x for x in ['frames.hex','rtl.log','rtl-slots.csv']]
    for name in specs:
        files.extend(WORK/name/x for x in ['testbench.spice','ngspice.log','data.txt.gz'])
    save(EV/'raw-index.json',[{'path':str(p.relative_to(ROOT)),'bytes':p.stat().st_size,'sha256':digest(p)} for p in files])


if __name__=='__main__':
    main()
