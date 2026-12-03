"""Integrate measured positive port energy from wake command to the first NRZ bit."""
import gzip
import json
import numpy as np
from circuit import EV,OUT,CORNERS,dump

def calculate(case):
    meta=json.loads((EV/(case+'.json')).read_text())
    first=(21+meta['gate_guard_ns'])*1e-9
    with gzip.open(OUT/case/'trace.dat.gz','rt') as f:
        names=f.readline().split()
        data=np.loadtxt(f)
    t=data[:,0]
    def trace(n):return data[:,names.index(n)]
    one=CORNERS[meta['corner']][0]
    volts=[one,one,one,one,.15,.3263157894736842,trace('v(d_cmd)'),trace('v(db_cmd)'),trace('v(en)'),trace('v(slp)')]
    totals={}
    t0=20e-9
    mask=(t>t0)&(t<first)
    partt=np.r_[t0,t[mask],first]
    for port,voltage in zip(('laser','vdd','ref','phy','set','reg','d','db','en','slp'),volts):
        p=np.maximum(0,-trace(f'i(v{port})')*voltage)
        totals[port]=float(np.trapezoid(np.r_[np.interp(t0,t,p),p[mask],np.interp(first,t,p)],partt)*1e9)
    nj=sum(totals.values())
    dur_ns=(t[-1]-first)*1e9
    return dict(case=case,native_sha256=meta['trace'],guard_ns=meta['gate_guard_ns'],from_ns=20,first_bit_ns=first*1e9,frame_duration_ns=dur_ns,guard_ports_nJ=totals,guard_nJ=nj,frame_pJ_per_attempt=meta['source_positive_pJ'],guard_plus_one_frame_pJ_per_attempt=nj*1e3/4096+meta['source_positive_pJ'],one_frame_payload_rate_including_guard_Gbps=4096/(dur_ns+first*1e9-20))

if __name__=='__main__':
    rows=[calculate(n) for n in ('frame-SS6.4-clamp-wake','frame-SS6.4-clamp-wake-guard4500-sync','frame-SS6.4-holdout-clamp-wake-guard4500-sync')]
    dump(EV/'guard-energy.json',rows)
    for r in rows:print(r['case'],r['guard_nJ'],r['guard_plus_one_frame_pJ_per_attempt'],r['one_frame_payload_rate_including_guard_Gbps'])
