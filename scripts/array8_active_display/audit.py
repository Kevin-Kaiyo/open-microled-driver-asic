"""Recompute second-frame charge, per-lane decisions and terminal identities independently."""
import json
import re

import numpy as np

from run import EV, ROOT, PINS, expected_ports, sha


def area(time, values, lo, hi):
    left=np.maximum(time[:-1],lo)
    right=np.minimum(time[1:],hi)
    active=right>left
    t0,t1=time[:-1][active],time[1:][active]
    x0,x1=left[active],right[active]
    y0,y1=values[:-1][active],values[1:][active]
    midpoint_weight=((x0+x1)*.5-t0)/(t1-t0)
    return (x1-x0)@(y0+(y1-y0)*midpoint_weight[:,None])


def audit(variant, report):
    """Verify driver commands and terminal wiring independently of the metric reducer."""
    model=ROOT/report['model']
    assert sha(model)==report['model_sha256'] and expected_ports(model)==PINS
    samples=0
    residual=0.
    for case,row in report['cases'].items():
        directory=ROOT/row['source']
        text=(directory/'bench.spice').read_text()
        controls=dict(re.findall(r'^VCMD(\d+) d\d+ 0 (.+)$',text,re.M))
        assert len(controls)==64
        for k in range(64):
            delay=2 if case=='sync' else 2+32*(k//8)
            assert controls[str(k)]==f'PULSE(0 3.3 {delay}u 10n 10n 990n 256u)'
            assert f'VS{k} a{k} la{k} 0\nXLED{k} la{k} k{k} microled' in text
            assert f'RCMD{k} d{k} pwm{k} 10' in text
        assert sha(directory/'trace.txt.gz')==row['wave_sha256']
        a=np.loadtxt(directory/'trace.txt.gz')
        assert a[0,0]==0 and np.all(np.diff(a[:,0])>0) and abs(a[-1,0]-514e-6)<1e-13
        t=a[:,0]; cols=a[:,1:65]; sel=t>258e-6
        a0=np.array([np.interp(258e-6,t,col) for col in cols.T])
        y=np.vstack([a0,cols[sel]])
        q=np.trapezoid(y,np.r_[258e-6,t[sel]],axis=0)*1e12
        residual=max(residual,max(abs(q-row['charge_pC'])))
        err=(q/row['local_target_pC']-1)*100
        assert np.allclose(err,row['relative_pct'],rtol=0,atol=1e-7)
        assert sum(abs(err)<=2)==row['pass_2pct']
        assert sum(abs(q-100)<=2)==row['pass_absolute_100pC_2pct']
        samples+=len(t)
    assert residual<1e-7
    return dict(checked_waveform_rows=samples,checked_pulse_programs=3*64,
                integration_difference_pC=residual,physical_or_reference_model_sha256=sha(model))


if __name__=='__main__':
    ledger=EV/'qualified-pixels.json'
    frozen=json.loads(ledger.read_text())
    checks={k:audit(k,v) for k,v in frozen['variants'].items()}
    payload=dict(qualified_pixels_sha256=sha(ledger),checks=checks)
    (EV/'audit.json').write_text(json.dumps(payload,indent=2)+'\n')
    print(checks)
