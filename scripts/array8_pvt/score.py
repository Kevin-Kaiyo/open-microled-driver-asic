"""Reopen solver waveforms and compare integrated pixel charge with matched constant-pattern currents."""
from pathlib import Path
import argparse
import json
import re
import numpy as np
from importlib.util import module_from_spec, spec_from_file_location
spec=spec_from_file_location('array8_corner_bench',Path(__file__).with_name('run.py'))
bench=module_from_spec(spec)
spec.loader.exec_module(bench)
EV,MODEL,OUT,ROOT,parent=bench.EV,bench.MODEL,bench.OUT,bench.ROOT,bench.parent

def integrate(time, x, start, end):
    time=np.asarray(time)*1e6
    inside=(time>start)&(time<end)
    boundaries=np.array([[np.interp(k,time,c) for c in x.T] for k in (start,end)])
    y=np.vstack((boundaries[0],x[inside],boundaries[1]))
    return np.trapezoid(y,np.r_[start,time[inside],end],axis=0)*1e6

def assess(vals,target=None):
    v=np.asarray(vals); dev=v if target is None else 100*(v/np.asarray(target)-1)
    return dict(min=float(dev.min()),max=float(dev.max()),worst_pixel=int(np.argmax(abs(dev if target is not None else dev-100))),
                passed=int(np.count_nonzero(abs(dev)<=2 if target is not None else abs(v-100)<=2)))

def score():
    records=[]
    for f in sorted(OUT.glob('*/score.json')):
        d=json.loads(f.read_text());base=f.parent
        for key,name in [('deck_sha256','bench.spice'),('trace_sha256','trace.txt.gz'),('log_sha256','ngspice.log')]:
            assert d[key]==parent.sha(base/name),(base,key)
        text=(base/'bench.spice').read_text()
        assert parent.sha(MODEL)==d['model_sha256'] and 'DLED anode cathode LED_SYNTHETIC temp=27' in text and len(re.findall(r'^VCMD\d+ ',text,re.M))==64
        syntax=re.search(r'^tran 100n ([0-9.]+)u 0 ([0-9.]+)n( uic)?$',text,re.M)
        assert syntax and float(syntax.group(2))==d['maxstep_ns'] and bool(syntax.group(3))==('_uic' in d['key'])
        assert '.options reltol=1e-4 abstol=1e-13 vntol=1e-6 method=gear maxord=2' in text
        assert f'.temp {d["corner"][1]}\n' in text and f'ngspice" {d["corner"][0]}\n' in text
        rail=d['corner'][2]/100
        drives={
            name:(port,float(value)) for name,port,value in re.findall(r'^([A-Z][A-Z0-9_]+) (\S+) 0 ([-.0-9]+)$',text,re.M)}
        for name,port,rating in [('VREFRAIL','refrail_board',3.3),('VSAFE','saferail_board',3.3),
                                ('VBUF','bufrail_board',3.3),('VLED','rail_board',5.),('VARR','varray',5.),
                                ('VRAW','raw_pwm_driver',3.3),('VPERMIT','permit_driver',3.3)]:
            if d.get('from_nominal'):
                initial=rating*d.get('start_rail_pct',100)/100
                assert f'{name} {port} 0 PWL(0 {initial:g} .1u {initial:g} .4u {rating*rail:.9g})' in text
            else:
                node,value=drives[name];assert node==port and abs(value-rating*rail)<1e-10
        assert abs(drives['VSET'][1]*1000-d['set_mV'])<1e-9
        assert 'RSET sense 0 5000' in text and 'res_typical' in text
        # Check the physical pixel/VS/data pin mapping and the first minimum-code pulse independently.
        for k in range(64):
            assert f'VS{k} a{k} la{k} 0\nXLED{k} la{k} k{k} microled' in text
            assert f'RCMD{k} d{k} pwm{k} 10\n' in text
            if d['mode'] in ('grid','frame'):
                pwl=re.search(rf'^VCMD{k} d{k} 0 PWL\(([^)]+)\)',text,re.M)[1].split()
                pairs=[(float(t.rstrip('u')),float(v)) for t,v in zip(pwl[::2],pwl[1::2])]
                delay=(16 if d['mode']=='grid' else 2)+32*(k//8)+(d['column_group_offset_ns']/1000 if k%8>=4 else 0)
                for at,v in [(delay,0),(delay+.010,3.3*rail),(delay+1+d['extra_ns']*.001,3.3*rail),(delay+1.010+d['extra_ns']*.001,0)]:
                    assert any(abs(t-at)<1e-9 and abs(w-v)<1e-10 for t,w in pairs)
        a=np.loadtxt(base/'trace.txt.gz');t=a[:,0];y=a[:,1:65]
        assert np.isfinite(a).all() and len(t)==d['rows'] and np.all(np.diff(t)>0) and abs(t[-1]-float(syntax.group(1))*1e-6)<1e-12
        assert re.search(r'ngspice-[.0-9]+ done', (base/'ngspice.log').read_text())
        times_us=np.array([float(t[0])*1e6,1.,8.,15.,15.+d.get('extra_wait_us',0),min(257.,t[-1]*1e6)])
        d['reference_startup']={'at_us':times_us.tolist(),'monitor_uA':(1e6*np.interp(times_us,t*1e6,a[:,67])).tolist(),
                                'BIAS_V':np.interp(times_us,t*1e6,a[:,68]).tolist()}
        if d['mode']=='screen':
            g=d['column_group_offset_ns'];off=np.asarray(d['off_uA']);wait=d.get('extra_wait_us',0)
            if g:
                q=np.concatenate([integrate(t,y,15+16*h+wait,31+16*h+wait)[56+4*h:60+4*h]+off[56+4*h:60+4*h]*240 for h in (0,1)])
            else:q=integrate(t,y,15+wait,39+wait)[56:]+off[56:]*232
            assert max(abs(q-d['pulse_pC']))<1e-7
            d['absolute']=assess(q);d['relative']=assess(q,d['row7_uA'])
            first_pulse=16+wait
            before=(t>=0)&(t<=(first_pulse-.001)*1e-6)
            guard=(t>=(first_pulse-.5)*1e-6)&(t<(first_pulse-.01)*1e-6)
            d['before_first_code_monitor_uA']=float(np.interp(first_pulse-.01,t*1e6,a[:,67])*1e6)
            d['last_half_us_monitor_pp_uA']=float(np.ptp(a[guard,67])*1e6) if np.count_nonzero(guard)>=2 else None
            if d['corner']==['ss',-40,95] and d['set_mV']==500 and not g:
                # Late all-pixels-off port for this same bench: quiet period between the
                # dynamic pulse and the matched DC study. 1% here is a readiness diagnostic.
                check=(t>(37+wait)*1e-6)&(t<(39+wait)*1e-6)
                target=float(np.median(a[check,67])*1e6)
                bad=np.where(before&(abs(a[:,67]*1e6-target)>.01*target))[0]
                entered=int(bad[-1])+1 if len(bad) else int(np.flatnonzero(before)[0])
                d['startup_monitor_settled_within_1pct_us']=float(t[entered]*1e6) if before[entered] else None
                d['off_state_monitor_reference_uA']=target
            for field in ('absolute','relative'):d[field]['worst_pixel']+=56
        if d['mode']=='grid':
            q=integrate(t,y,16,272)
            assert max(abs(q-d['charge_pC']))<1e-7 and abs(t[-1]-(560 if d['column_group_offset_ns'] else 432)*1e-6)<1e-12
            d['absolute']=assess(q);d['relative']=assess(q,d['row_uA'])
            d['bias_peak_to_peak_mV']=float(np.ptp(a[(t>=16e-6)&(t<272e-6),68])*1000)
        if d['mode']=='frame':
            d['bias_peak_to_peak_mV']=float(np.ptp(a[(t>=258e-6)&(t<514e-6),68])*1000)
        if d['mode']=='frame':
            assert abs(t[-1]-514e-6)<1e-12
            q=integrate(t,y,258,514)
            assert max(abs(q-d['charge_pC']))<1e-7
            start=482.+.005
            on_charge=integrate(t,y[:,56:57],start,start+1.+d['extra_ns']*.001)[0]
            early_charge=integrate(t,y[:,56:57],start,start+.1)[0]
            around=(t>481.95e-6)&(t<483.4e-6)
            d['edge_decomposition_pixel56']=dict(leading_100ns_pC=float(early_charge),on_command_pC=float(on_charge),
                outside_command_pC=float(q[56]-on_charge),bias_pp_mV=float(np.ptp(a[around,68])*1000))
        if d['mode'] in ('screen','dc','grid'):
            vals=np.asarray(d['full_uA'])
            d['full_5pct']=dict(min=float(vals.min()),max=float(vals.max()),passed=int((abs(vals-100)<=5).sum()))
            assert np.isfinite(d['max_drift_uA'])
            d['stable_dc_windows']=d['max_drift_uA']<.025
        if d['mode'] in ('grid','frame'):
            lo=16 if d['mode']=='grid' else 258
            measured_array=integrate(t,a[:,65:66],lo,lo+256)[0]
            d['q_source_minus_pixels_pC']=float(-measured_array-sum(d['charge_pC']))
        d['raw']=str(base.relative_to(ROOT));records.append(d)
    for d in records:
        if d['mode']!='frame': continue
        matches=[r for r in records if r['mode']=='dc' and all(d[k]==r[k] for k in ('corner','set_mV','column_group_offset_ns'))]
        if len(matches)!=1:continue
        ref=matches[0];q=d['charge_pC']
        d['denominator']=ref['key'];d['full_5pct']=ref['full_5pct'];d['absolute']=assess(q);d['relative']=assess(q,ref['row_uA'])
        d['relative_pct']=(100*(np.asarray(q)/ref['row_uA']-1)).tolist()
        d['stable_dc_windows']=ref['stable_dc_windows']
    refinements=[]
    for fine in records:
        if fine['mode']!='frame' or fine['maxstep_ns']!=50 or 'relative' not in fine:continue
        for coarse in records:
            if coarse['mode'] not in ('grid','frame') or 'relative' not in coarse or coarse['maxstep_ns']<=50:continue
            if any(fine[k]!=coarse[k] for k in ('corner','column_group_offset_ns','set_mV','extra_ns')):continue
            q0=np.asarray(coarse['charge_pC']);q1=np.asarray(fine['charge_pC'])
            r0=np.asarray(coarse['relative_pct']);r1=np.asarray(fine['relative_pct'])
            good0=(abs(q0-100)<=2)&(abs(r0)<=2);good1=(abs(q1-100)<=2)&(abs(r1)<=2)
            refinements.append(dict(fine=fine['key'],comparison=coarse['key'],
                    max_delta_pC=float(max(abs(q0-q1))),max_delta_pp=float(max(abs(r0-r1))),
                    mismatched_decisions=int(np.count_nonzero(good0!=good1))))
    # Exactly one decision per physical corner; a missing denominator or run stays open.
    coverage=[]
    expected=bench.PVT+[(p,t,v) for p in ('sf','fs') for t,v in ((85,95),(-40,105))]
    for corner in expected:
        options=[d for d in records if tuple(d['corner'])==corner and d['set_mV']==497
                 and d['column_group_offset_ns']==16000 and d['mode'] in ('grid','frame') and 'relative' in d]
        options.sort(key=lambda d:(d['mode']!='frame',d['maxstep_ns']))
        entry={'corner':list(corner),'review':'pending','source':None}
        if options:
            d=options[0];ok=d['stable_dc_windows'] and all(d[f]['passed']==64 for f in ('absolute','relative','full_5pct'))
            entry.update(review='passed' if ok else 'failed',source=d['key'],scope='second complete frame' if d['mode']=='frame' else 'first complete frame',
                         absolute_pC=d['absolute'],relative_pct=d['relative'],full_uA=d['full_5pct'],
                         stable_dc_windows=d['stable_dc_windows'])
        coverage.append(entry)
    EV.mkdir(exist_ok=True,parents=True)
    failed=[]
    for log in sorted(OUT.glob('*/ngspice.log')):
        contents=log.read_text();base=log.parent
        if (base/'score.json').exists() or not re.search(r'tran simulation\(s\) aborted|timestep too small|fatal error',contents,re.I):
            continue
        statements=[s.strip() for s in contents.splitlines() if re.search(r'^Error:|^doAnalyses:',s,re.I)]
        trace=base/'failed-wave.txt'
        failed.append(dict(key=base.name,reason=statements[:6],deck_sha256=parent.sha(base/'bench.spice'),
                           log_sha256=parent.sha(log),trace_sha256=parent.sha(trace) if trace.is_file() else None))
    baseline=[]
    for corner in expected:
        tested=[d for d in records if tuple(d['corner'])==corner and d['mode']=='screen'
                and d['set_mV']==500 and not d['column_group_offset_ns'] and not d.get('extra_wait_us',0)]
        direct=next((d for d in tested if d['key'].endswith('_d0')),None)
        chosen=direct or next((d for d in tested if d.get('from_nominal')),None)
        original=f'{corner[0]}_{corner[1]}_{corner[2]}_screen_w0_v500_s300_d0'
        baseline.append(dict(corner=list(corner),direct_start='completed' if direct else
                             ('solver failed' if any(r['key']==original for r in failed) else 'pending'),
                             screen_source=chosen['key'] if chosen else None,
                             absolute_pC=chosen['absolute'] if chosen else None,relative_pct=chosen['relative'] if chosen else None,
                             scope='screened last row only; matched on-state DC and full-on DC are separate'))
    parent.save(EV/'coverage.json',dict(set_mV=497,simultaneous=4,expected=len(expected),corners=coverage,
                                       refinements=refinements,baseline_last_row=baseline,solver_failures=failed))
    footprint={'R_wire':0,'C_wire':0,'MOS':0,'metal_model_resistors':0}
    for line in MODEL.read_text().splitlines():
        if line.startswith('R'):footprint['R_wire']+=1
        if line.startswith('C'):footprint['C_wire']+=1
        if line.startswith('X'):
            footprint['metal_model_resistors' if ' rm3 ' in line else 'MOS']+=1
    assert footprint=={'R_wire':6931,'C_wire':4482,'MOS':359,'metal_model_resistors':65}
    models={name:parent.sha(parent.INPUTS/name) for name in ('design.ngspice','sm141064.ngspice','microled.spice')}
    parent.save(EV/'pvt.json',dict(frozen_R3=parent.sha(MODEL),native_components=footprint,
        frozen_synthetic_LED=models['microled.spice'],model_input_sha256=models,
        acceptance={'full_on_uA':[95,105],'charge_pC':[98,102],'matching_group_deviation_pct':[-2,2],
                    'static_window_max_peak_to_peak_uA':.025},
        receiver_or_brightness='Electrical display charge only',records=records))
    return records

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--require-complete',action='store_true',help='require all 31 physical operating conditions, paired controls and qualified pulses')
    args=ap.parse_args()
    data=score()
    if args.require_complete:
        ledger=json.loads((EV/'coverage.json').read_text())
        assert ledger['expected']==len(ledger['corners'])==31
        assert all(row['review'] in ('passed','failed') and row['source'] for row in ledger['corners'])
        assert len({tuple(row['corner']) for row in ledger['corners']})==31
        assert all(row['screen_source'] for row in ledger['baseline_last_row'])
        for corner in (['ss',85,95],['ff',-40,105]):
            fine=[d for d in data if d['corner']==corner and d['mode']=='frame' and d['set_mV']==497 and d['maxstep_ns']==50]
            assert len(fine)==1 and any(row['fine']==fine[0]['key'] and '_frame_' in row['comparison'] for row in ledger['refinements'])
        paired=[d for d in data if d['corner']==['ss',-40,95] and d['mode']=='screen' and '_uic' in d['key']]
        assert {d.get('extra_wait_us',0) for d in paired}=={0,16}
        assert not list(OUT.rglob('*.tmp')) and not list(OUT.rglob('*.partial'))
    for d in data:
        if 'absolute' in d:
            print(d['key'],d['absolute'],d['relative'])
