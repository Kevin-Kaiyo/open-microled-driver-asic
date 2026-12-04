"""Use each simultaneous group's own settled DC reference; independently integrate every pulse."""
import json

import numpy as np

from banks import HOLD, NAMES
from run import DC_BEGIN, EVIDENCE, GAP, MODEL, PATTERNS, PLATEAU, PROBES, ROOT, START, WORK, fixture, upstream_inputs


def native(folder):
    tag=json.loads((folder/'manifest.json').read_text())
    assert tag['input_sha256']==fixture.sha(folder/'bench.spice')
    assert tag['model_sha256']==fixture.sha(MODEL)
    assert tag['wave_sha256']==fixture.sha(folder/'trace.txt.gz')
    assert tag['log_sha256']==fixture.sha(folder/'ngspice.log')
    assert tag['probes']==PROBES
    a=np.loadtxt(folder/'trace.txt.gz')
    assert a[0,0]==0 and abs(a[-1,0]-tag['end_us']*1e-6)<1e-13 and np.all(np.diff(a[:,0])>0)
    return a,tag['wave_sha256']


def window(a,lo,hi):
    t=a[:,0]*1e6
    inside=(t>lo)&(t<hi)
    edges=np.array([np.interp([lo,hi],t,ch) for ch in a.T]).T
    return np.vstack((edges[0],a[inside],edges[1]))


def charge(a,lo,hi):
    w=window(a,lo,hi)
    val=np.trapezoid(w[:,1:65],w[:,0],axis=0)*1e12
    t=a[:,0]*1e6
    ix=(t[1:]>lo)&(t[:-1]<hi)
    t0,t1=t[:-1][ix],t[1:][ix]
    u,v=np.maximum(lo,t0),np.minimum(hi,t1)
    y0,y1=a[:-1,1:65][ix],a[1:,1:65][ix]
    mid=y0+(y1-y0)*(((u+v)/2-t0)/(t1-t0))[:,None]
    check=((v-u)@mid)*1e6
    assert np.max(abs(val-check))<1e-7
    return val,w


def settle(a,end,lit):
    w=a[(a[:,0]*1e6>end-6)&(a[:,0]*1e6<end-.2)]
    assert len(w)>=10
    current=w[:,1:65]*1e6
    drift=float(np.ptp(current,axis=0).max())
    mon=w[:,1+PROBES.index('i(vledload)')]*1e6
    mean=current.mean(axis=0)
    assert drift<.025 and np.all((mon>90)&(mon<110)) and np.all((mean>50)==lit)
    return mean,drift


def score(q,dc):
    err=100*(q/dc-1)
    return dict(n=len(q),charge_pC=q.tolist(),local_target_pC=dc.tolist(),local_error_pct=err.tolist(),
                min_pC=q.min(),max_pC=q.max(),min_local_pct=err.min(),max_local_pct=err.max(),
                abs_pass=int(sum(abs(q-100)<=2)),local_pass=int(sum(abs(err)<=2)),
                worst_abs_margin_pp=2-float(max(abs(q-100))),worst_local_margin_pp=2-float(max(abs(err))))


def edge(a,start,dc):
    it=window(a,start,start+1)
    t=(it[:,0]*1e6-start)*1000
    sig=it[:,28]*1e6
    k=np.flatnonzero(sig>=.90*dc)[0]
    assert k>0
    return float(np.interp(.9*dc,sig[k-1:k+1],t[k-1:k+1]))


def groups(step):
    a,source=native(WORK/f'step-{step}ns')
    runs={}
    for i,(name,rows) in enumerate(PATTERNS.items()):
        lit=np.isin(np.arange(64)//8,rows)
        dc,drift=settle(a,DC_BEGIN+(i+1)*PLATEAU,lit)
        start=START+i*GAP; q,w=charge(a,start,start+GAP)
        b=1+PROBES.index('v(bias)')
        runs[name]=dict(active_pixels=np.flatnonzero(lit).tolist(),rows=list(rows),
                        **score(q[lit],dc[lit]),center27_q_pC=q[27],center27_dc_uA=dc[27],
                        center27_rise90_ns=edge(a,start,dc[27]),
                        array_peak_mA=float(np.max(w[:,1:65].sum(axis=1))*1e3),
                        bias_min_V=float(w[:,b].min()),bias_max_V=float(w[:,b].max()),
                        max_dc_window_drift_uA=drift)
    return runs,source


def minimum_banks(step,dc):
    folder=WORK/('banks-100ns' if step==100 else 'banks-50ns')
    a,source=native(folder)
    q,w=charge(a,258,514)
    first_frame,_=charge(a,2,258)
    b=1+PROBES.index('v(bias)')
    return dict(**score(q,dc),wave_sha256=source,
                max_first_second_difference_pC=float(np.abs(first_frame-q).max()),
                center27_rise90_ns=edge(a,258+(27//8)*32+(27%8//4)*16,dc[27]),
                array_peak_mA=float(np.max(w[:,1:65].sum(axis=1))*1e3),
                bias_pp_mV=float(np.ptp(w[:,b])*1e3))


def full_brightness_step():
    """Re-read the already measured all-off to all-on image transition."""
    folder=ROOT/'build/array8-active-display/r3-steady-grid'
    ident=json.loads((ROOT/'evidence/array8-active-display/r3-steady.json').read_text())
    assert fixture.sha(folder/'bench.spice')==ident['deck_sha256'] and ident['constant_window_us']==36
    native_trace=folder/'trace.txt.gz'
    assert fixture.sha(native_trace)==ident['wave_sha256']
    a=np.loadtxt(native_trace)
    pulse=window(a,36,71.8)
    plateau=window(a,66,71.8)
    total=pulse[:,1:65].sum(axis=1)*1e3
    settled=float(plateau[:,1:65].sum(axis=1).mean()*1e3)
    invalid=np.flatnonzero(abs(total/settled-1)>.01)
    i=invalid[-1]; since=(pulse[:,0]*1e6-36)*1e3
    assert i<len(since)-1 and total.min()>-.05 and settled>6
    return dict(trace_sha256=ident['wave_sha256'], peak_sum_led_mA=float(total.max()),
                settled_sum_led_mA=settled, last_outside_1pct_ns=since[i],next_inside_1pct_ns=since[i+1],
                current_extrema_window_us=[36,71.8], steady_window_us=[66,71.8])


def main():
    sample,s_sample=groups(100)
    fine,s_fine=groups(50)
    report=dict(group_coarse_sha256=s_sample,group_fine_sha256=s_fine,model_sha256=fixture.sha(MODEL))
    diff=max(np.max(abs(np.array(v['charge_pC'])-sample[k]['charge_pC'])) for k,v in fine.items())
    assert diff<.15
    for k in fine:
        assert (sample[k]['local_pass'],sample[k]['abs_pass'])==(fine[k]['local_pass'],fine[k]['abs_pass'])
    report.update(group_halfstep_max_change_pC=diff,groups=fine,
                  conditions=dict(process='typical',temperature_C=27,control_V=3.3,array_V=5,
                                  external_PWM_source_ohm=10,edge_ns=10,half_height_width_us=1,
                                  frame_us=256, scoring_frame_us=[258,514],single_event_window_us=GAP,
                                  measure='signed LED anode terminal current, including displacement current',
                                  local_target='same active group steady-state current times 1 us',
                                  absolute_target_pC=100,relative_limit_pct=2))
    previous=json.loads((ROOT/'evidence/array8-active-display/qualified-pixels.json').read_text())['variants']['r3']
    assert previous['model_sha256']==fixture.sha(MODEL)
    ends={}
    for k,stage_case in [('r3','stagger_fine'),('all','sync')]:
        ids=fine[k]['active_pixels']
        ends[k]=np.max(abs(np.array(fine[k]['charge_pC'])-np.array(previous['cases'][stage_case]['charge_pC'])[ids]))
    report.update(prior_second_frame_group_difference_pC=ends)
    adc,dc_source=native(WORK/'banks-steady')
    dc=np.empty(64); drifts=[]
    for ix,name in enumerate(NAMES):
        active=np.arange(64)//4==ix
        current,change=settle(adc,(ix+2)*HOLD,active)
        dc[active]=current[active]; drifts.append(change)
    two=minimum_banks(50,dc);two_coarse=minimum_banks(100,dc)
    df=np.max(abs(np.array(two['charge_pC'])-two_coarse['charge_pC']))
    assert df<.15 and two['local_pass']==two_coarse['local_pass'] and two['abs_pass']==two_coarse['abs_pass']
    report['frozen_inputs_sha256']=upstream_inputs()
    report['off_to_full']=full_brightness_step()
    report.update(bank_dc_sha256=dc_source,bank_max_dc_window_drift_uA=max(drifts),bank_result=two,
                  bank_half_step_max_difference_pC=df,bank_coarse_wave_sha256=two_coarse['wave_sha256'])
    (EVIDENCE/'pulse.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    for n,c in dict(**fine,bank=two).items():
        print(n,c['min_pC'],c['max_pC'],c['min_local_pct'],c['max_local_pct'],c['local_pass'],c['abs_pass'],c['array_peak_mA'])


if __name__=='__main__':
    main()
