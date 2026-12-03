"""Compare invariant LED-area measurements against independently measured per-pattern DC levels."""
import json
from pathlib import Path

import numpy as np

from audit import area
from run import ROOT, WORK, EV, PINS, PROBES, expected_ports, sha, save
from steady_grid import PATTERNS

NAMES = ('sync','stagger','stagger_fine')


def native(directory):
    manifest=json.loads((directory/'manifest.json').read_text())
    assert manifest['wave_sha256']==sha(directory/'trace.txt.gz')
    assert manifest['log_sha256']==sha(directory/'ngspice.log')
    assert manifest['input_sha256']==sha(directory/'bench.spice')
    a=np.loadtxt(directory/'trace.txt.gz',ndmin=2)
    assert np.isfinite(a).all() and a.shape[1]==len(PROBES)+1
    return a,manifest


def constant_cases(dc_path,grid,model):
    results={}
    if grid:
        meta=json.loads((EV/(dc_path.name+'-steady.json')).read_text())
        folder=WORK/(dc_path.name+'-steady-grid')
        a=np.loadtxt(folder/'trace.txt.gz')
        assert meta['wave_sha256']==sha(folder/'trace.txt.gz') and meta['array_model_sha256']==sha(model)
        assert meta['deck_sha256']==sha(folder/'bench.spice') and meta['log_sha256']==sha(folder/'ngspice.log')
    residual=0.
    for i,(name,mask) in enumerate(PATTERNS):
        if grid:
            end=(i+1)*meta['constant_window_us']*1e-6
            f=(a[:,0]>end-6e-6)&(a[:,0]<end-2e-7)
            assert np.count_nonzero(f)>10
            rows=a[f]
            expected=meta['cases'][name]['current_uA']
        else:
            a,record=native(dc_path/name)
            assert record['array_model_sha256']==sha(model) and record['mask_hex']==f'{mask:016x}'
            rows=a[-1:]
            if 'constant_drive_end_us' in record['metrics']:
                assert a[0,0]==0 and abs(a[-1,0]-100e-6)<1e-13 and np.all(np.diff(a[:,0])>0)
                tail=a[a[:,0]>=80e-6]
                tail_drift=np.max(np.ptp(tail[:,1:65],axis=0))*1e6
                assert tail_drift<.01 and np.ptp(tail[:,67])*1e6<.01
            expected=record['metrics']['pixel_current_uA']
        m=rows.mean(axis=0)
        current=m[1:65]*1e6
        assert np.array_equal(np.flatnonzero(current>50),[k for k in range(64) if mask>>k&1]),name
        assert 90<m[67]*1e6<110,(name,m[67])
        assert np.allclose(current,expected,atol=1e-8,rtol=0)
        mismatch=(rows[:,1:65].sum(axis=1)+rows[:,65])*1e6
        residual=max(residual,float(np.abs(mismatch).max()))
        results[name]=dict(current_uA=current.tolist(),return_mA=float(m[66]*1e3),supply_mA=float(-m[65]*1e3),
                           monitor_uA=float(m[67]*1e6),bias_V=float(m[68]),window_drift_uA=float(np.ptp(rows[:,1:65],axis=0).max()*1e6))
        assert results[name]['window_drift_uA']<.025,name
    assert residual<.003,(dc_path,residual)
    return results,residual


def run_variant(name,dc_case,model,grid=False):
    assert expected_ports(model)==PINS
    dcs,residual=constant_cases(WORK/dc_case,grid,model)
    result={}
    errors=[]
    for case in NAMES:
        direct=WORK/name/case
        a,record=native(direct)
        assert record['array_model_sha256']==sha(model)
        assert a[0,0]==0 and abs(a[-1,0]-514e-6)<1e-12 and np.all(np.diff(a[:,0])>0)
        first=area(a[:,0],a[:,1:65],2e-6,258e-6)*1e12
        q=area(a[:,0],a[:,1:65],258e-6,514e-6)*1e12
        disagreement=float(max(abs(q-np.asarray(record['metrics']['charge_pC']))))
        assert disagreement<1e-7,disagreement
        errors.append(disagreement)
        base=np.asarray(dcs['full']['current_uA']) if case=='sync' else np.array([dcs[f'row{k//8}']['current_uA'][k] for k in range(64)])
        err=(q-base)*100/base
        sel=(a[:,0]>=258e-6)&(a[:,0]<=514e-6)
        tedge=(258+96*(case!='sync'))*1e-6
        edge=(a[:,0]>=tedge-10e-9)&(a[:,0]<=tedge+1e-6)
        cur=a[edge,28];time=a[edge,0]
        if np.max(cur*1e6)>base[27]*.9:
            k=np.where(cur*1e6>=base[27]*.9)[0][0]; tcross=np.interp(.9*base[27]*1e-6,cur[k-1:k+1],time[k-1:k+1])
            rise=(tcross-tedge)*1e9
        else:
            rise=None
        result[case]=dict(charge_pC=q.tolist(),relative_pct=err.tolist(),local_target_pC=base.tolist(),
                        min_charge_pC=float(q.min()),max_charge_pC=float(q.max()),
                        min_local_pct=float(err.min()),max_local_pct=float(err.max()),
                        pass_2pct=int(np.sum(abs(err)<=2)),pass_absolute_100pC_2pct=int(np.sum(abs(q-100)<=2)),
                        worst_local_pixel=int(np.argmax(abs(err))),second_frame_peak_mA=float(a[sel,1:65].sum(axis=1).max()*1e3),
                        center_rise90_ns=rise,peak_to_peak_bias_at_port_mV=float(np.ptp(a[sel,68])*1000),
                        max_first_second_difference_pC=float(np.max(abs(first-q))),
                        source=str(direct.relative_to(ROOT)),wave_sha256=record['wave_sha256'])
    full=np.asarray(dcs['full']['current_uA'])
    half=float(max(abs(np.asarray(result['stagger']['charge_pC'])-result['stagger_fine']['charge_pC'])))
    assert half<.2
    compact=dict(model_sha256=sha(model),model=str(model.relative_to(ROOT)),
        dc_source=str((WORK/(dc_case+'-steady-grid') if grid else WORK/dc_case).relative_to(ROOT)),dc_mode='sustained code with independent settled-window readback' if grid else ('100 us steady level after constant-code transient' if name=='cap' else 'DC OP'),
        active_dc_min_uA=float(full.min()),active_dc_max_uA=float(full.max()),active_dc_pass_5pct=int(np.sum(abs(full-100)<=5)),
        full_dc=dcs['full'],local_reference_row_uA=[dcs[f'row{k//8}']['current_uA'][k] for k in range(64)],
        off_max_uA=max(dcs['off']['current_uA']),dc_row_col_checks=1024,dc_kcl_residual_uA=residual,
        max_cumulative_integral_disagreement_pC=max(errors),max_half_step_difference_pC=half,
        maximum_dc_scoring_window_drift_uA=max(d['window_drift_uA'] for d in dcs.values()),cases=result)
    return compact


def main():
    layout=ROOT/'build/array8-active-layout'
    variants={'ideal':('ideal',WORK/'ideal-model/ideal.spice',False), 'cap':('cap',layout/'sim/array8_active_c.spice',False),
              'pex':('dc-r1',layout/'sim/array8_active_rc.spice',False), 'r3':('r3',layout/'r3/sim/array8_active_rc.spice',True)}
    summary={name:run_variant(name,*inputs) for name,inputs in variants.items()}
    for n in ('cap','pex','r3'):
        record=json.loads((ROOT/'evidence/array8-active-layout'/('r3/pex.json' if n=='r3' else 'pex.json')).read_text())
        model=Path(summary[n]['model'])
        assert record['exports'][model.name]==summary[n]['model_sha256']
        dest=ROOT/'layout/array8_active'
        if n=='r3':
            dest=dest/'r3'
        assert sha(dest/'array8_layout.gds')==record['gds_sha256']
    proof=dict(conditions='Frozen single-pixel LED parameters evaluated at GF180 TT 27 C, no mismatch; unchanged LED, package and board fixtures; no optical model',
        source_sha256={p.name:sha(p) for p in (Path(__file__),Path(__file__).with_name('run.py'),Path(__file__).with_name('steady_grid.py'),
                       Path(__file__).with_name('audit.py'))},variants=summary)
    save(EV/'qualified-pixels.json',proof)
    for k,m in summary.items():print(k,m['cases']['stagger_fine']['pass_2pct'],m['cases']['stagger_fine']['pass_absolute_100pC_2pct'],m['cases']['stagger_fine']['min_charge_pC'],m['cases']['stagger_fine']['max_charge_pC'])

if __name__=='__main__':
    main()
