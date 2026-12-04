"""Nominal 64-way pulse control: perturb only charge storage at the shared BIAS port."""
import argparse
import json

import numpy as np

from run import EVIDENCE, MODEL, PROBES, WORK, fixture, solve_transient

PULSE_US=32
END_US=48


def solve(hold_bias):
    folder=WORK/('bias-10nF' if hold_bias else 'bias-control')
    folder.mkdir(parents=True,exist_ok=True)
    ports=fixture.expected_ports(MODEL)
    deck=fixture.deck(folder,MODEL,fixture.FULL,'sync',50,ports,[0]*64,True,False)
    assert deck.count('PULSE(0 3.3 2u ')==64
    deck=deck.replace('PULSE(0 3.3 2u ',f'PULSE(0 3.3 {PULSE_US}u ')
    deck=deck.replace('tran 100n 514u 0 50n',f'tran 100n {END_US}u 0 50n')
    if hold_bias:
        deck=deck.replace('.control\n','C_DIAGNOSTIC bias 0 10n\n.control\n')
    solve_transient(folder,deck,50,END_US)


def compare():
    from analyze import charge, edge, native, window
    control=(WORK/'bias-control/bench.spice').read_text()
    changed=(WORK/'bias-10nF/bench.spice').read_text()
    device='C_DIAGNOSTIC bias 0 10n\n'
    assert changed.count(device)==1 and changed.replace(device,'')==control
    old=fixture.ROOT/'evidence/array8-active-display/qualified-pixels.json'
    ref=json.loads(old.read_text())['variants']['r3']
    dc=np.asarray(ref['full_dc']['current_uA'])
    assert dc.shape==(64,) and np.min(dc)>95
    out={}
    for label in ('bias-control','bias-10nF'):
        a,sha=native(WORK/label)
        w=window(a,PULSE_US,PULSE_US+1)
        ix=1+PROBES.index('v(bias)')
        before=w[0,ix]
        q,_=charge(a,PULSE_US,END_US)
        off,_=charge(a,16,32)
        out[label]=dict(wave_sha256=sha, pre_BIAS_V=before,
                        BIAS_droop_while_high_mV=float((before-w[:,ix].min())*1e3),
                        center27_rise90_ns=edge(a,PULSE_US,dc[27]), center27_charge_pC=q[27],
                        center27_peak_uA=float(w[:,28].max()*1e6),
                        charge_range_pC=[q.min(),q.max()], all_off_max_abs_charge_pC=float(abs(off).max()),
                        pre_monitor_uA=float(w[0,1+PROBES.index('i(vledload)')]*1e6))
    assert abs(out['bias-control']['pre_BIAS_V']-out['bias-10nF']['pre_BIAS_V'])<.001
    (EVIDENCE/'bias.json').write_text(json.dumps(dict(model_sha256=fixture.sha(MODEL),data=out,
                          only_changed_device=device.strip(),
                          pulse_us=PULSE_US,end_us=END_US,capacitor_nF=10,scope='Ideal shunt capacitance at external BIAS port; single pulse, nominal point.'),indent=2)+'\n')
    print(json.dumps(out,indent=1))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('case',choices=['control','hold','analyze'])
    mode=parser.parse_args().case
    if mode=='analyze':
        compare()
    else:
        solve(mode=='hold')
