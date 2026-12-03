"""Independently check archive inputs, simulated operating points, sleep/BER claims, and training isolation."""
import gzip
import json
from pathlib import Path
import re
import numpy as np
from circuit import ROOT, EV, OUT, PARENT, sha, dump

def scalar(p):
    with gzip.open(p,'rt') as f:
        names=f.readline().lower().split()[1:]
        vals=np.loadtxt(f,ndmin=2)
    assert vals.shape==(1,len(names)+1)
    return dict(zip(names,vals[0,1:]))

def check_case(row):
    directory=OUT/row['case']
    assert sha(directory/'bench.spice')==row['deck'] and sha(directory/'trace.dat.gz')==row['trace']
    log=(directory/'ngspice.log').read_text().lower()
    assert 'ngspice-47 done' in log and 'aborted' not in log and 'timestep too small' not in log
    return directory

def main():
    def load(n):return json.loads((EV/n).read_text())
    dc=load('dc.json')+load('dc-ref-bus.json')+load('dc-revisions.json'); dac=load('dac.json');w=load('wake.json')
    assert len(dac)==96 and len({(x['corner'],x['Rsegment_ohm'],x['code']) for x in dac})==96
    for z in dac:
        stem=check_case(z);data=scalar(stem/'trace.dat.gz')
        assert len(re.findall(r'(?im)^X[np]\d+ ',(stem/'bench.spice').read_text()))==32
        assert abs(data['v(out)']-z['measured_V'])<1e-10 and abs((data['v(out)']-.60)/.002-z['trim_uAeq'])<1e-9
    for z in dc:
        st=check_case(z); data=scalar(st/'trace.dat.gz');deck=(st/'bench.spice').read_text()
        assert len(re.findall(r'(?m)^Xl\d+ ',deck))==64
        curr=np.array([1e3*data[f'v(j{i})'] for i in range(64)])
        np.testing.assert_allclose(curr,z['current_mA'],rtol=1e-12)
        if z['awake']==64:
            levels=(np.indices((8,8)).sum(axis=0)%2).flatten()
            assert np.sum(abs(curr/(3+4*levels)-1)<=.01)==z['active_pass']
        else:assert abs(curr[27]/7-1)<=.01
        if z['kind']!='board':
            assert len(re.findall(r'(?m)^Xmaster ',deck))==1 and 'Rkelvin set vss ' in deck
    for z in w+load('readiness.json'):
        folder=check_case(z)
        with gzip.open(folder/'trace.dat.gz','rt') as f:
            labels=f.readline().split(); data=np.loadtxt(f,usecols=(0,labels.index('v(j)')))
        assert data.shape[0]==z['points']
        if 'before_mA' in z:
            mask=(data[:,0]>=2201e-9)&(data[:,0]<=8199e-9)
            assert np.isclose(np.max(data[mask,1])*1e3,z['wake_peak_mA'])
    frames=[]
    for f in sorted(EV.glob('frame-*.json')):
        row=load(f.name); check_case(row)
        assert len(row['source_pJ_per_attempted_bit'])==10 and abs(sum(row['source_pJ_per_attempted_bit'].values())-row['source_positive_pJ'])<1e-12
        frames.append(row['case'])
    tile=[load(f.name) for f in sorted(EV.glob('tile-wake-*.json'))]
    assert len(tile)>=2
    for row in tile:
        folder=check_case(row)
        with gzip.open(folder/'trace.dat.gz','rt') as f:
            labels=f.readline().split(); data=np.loadtxt(f,usecols=(0,labels.index('v(j27)')))
        assert np.isclose(data[:,1].min()*1e3,row['min_victim_mA']) and np.isclose(data[:,1].max()*1e3,row['max_victim_mA'])
    rx=load('rx.json');actual=load('rx-actual-wake.json')
    for group,suffix in [(rx,''),(actual,'-actual-wake'),(load('rx-extended-guard.json'),'-guard4500-frozen')]:
        expected={'SS6.4','SS6.4-holdout'}
        if suffix!='-guard4500-frozen':expected.update({'TT8.8','SS8.8'})
        assert set(group)==expected
        assert group['SS6.4']['training_codes']==group['SS6.4-holdout']['training_codes']
        for name,a in group.items():
            scores=OUT/f'receiver-{name}{suffix}.json'
            assert sha(scores)==a['scores_sha']
            rows=json.loads(scores.read_text())
            assert sorted(x['lane'] for x in rows)==list(range(64))
            for col,ag in a['aggregate'].items():
                vv=[r['scores'][col] for r in rows]
                n=sum(not r['errors'] and not r['train_errors'] and r['one_sided_margin_UI']>=.37 and r['worst_signed_margin_uAeq']>=7.5 for r in vv)
                assert n==ag['passed'] and sum(r['errors'] for r in vv)==ag['payload_errors']
    for suffix in ('','-guard4500-sync'):
        train=load('trained-SS6.4'+suffix+'.json');test=load('trained-SS6.4-holdout'+suffix+'.json')
        assert train['training']==[64,511] and train['payload']==[576,4671]
        for a,b in zip(train['rows'],test['rows']):
            assert (a['lane'],a['code'],a['phase_UI'])==(b['lane'],b['code'],b['phase_UI'])
        assert sum(r['score']['pass_screen'] for r in test['rows'])==test['passed']
    long=load('frame-SS6.4-clamp-wake-guard4500-sync.json')
    short=load('frame-SS6.4-clamp-wake.json')
    fine=load('frame-SS6.4-clamp-wake-sync.json')
    assert long['score']['pass_screen'] and not short['score']['pass_screen']
    assert abs(fine['score']['one_sided_margin_UI']-short['score']['one_sided_margin_UI'])<1e-5
    assert abs(fine['source_positive_pJ']-short['source_positive_pJ'])<1e-5
    for fn in ('frame-SS6.4-clamp-wake-guard0-gear.json','frame-SS6.4-clamp-wake.json','frame-SS6.4-clamp-wake-guard4500-sync.json'):
        assert (OUT/load(fn)['case']/'trace.dat.gz').is_file()
    for z in load('guard-energy.json'):
        native=load(z['case']+'.json')
        assert native['trace']==z['native_sha256'] and abs(sum(z['guard_ports_nJ'].values())-z['guard_nJ'])<1e-10
        assert abs(native['source_positive_pJ']+z['guard_nJ']*1e3/4096-z['guard_plus_one_frame_pJ_per_attempt'])<1e-8
    a=load('tile-wake-skew80-step2-gear-finite-tap1.json');b=load('tile-wake-skew80-step1-gear-finite-tap1.json')
    assert max(abs(a[k]-b[k]) for k in ['max_victim_mA','min_victim_mA'])<1e-6
    assert not a['victim_exceeds_1pct']
    assert load('tile-wake-skew80-step2-gear-finite.json')['victim_exceeds_1pct']
    assert load('trained-SS6.4-holdout-guard4500-sync.json')['passed']==64
    baseline=PARENT/'sshotlow/DC-L0'
    parent=json.loads((baseline/'manifest.json').read_text())['source_sha256']
    assert all(sha(baseline/k)==v for k,v in parent.items())
    fails=[]
    for log in sorted(OUT.glob('*/ngspice.log')):
        raw=log.read_bytes().decode(errors='replace').splitlines()
        err=next((s.strip() for s in raw if s.startswith('doAnalyses:') and 'timestep too small' in s.lower()),None)
        if err:
            fails.append({'case':log.parent.name,'log_sha256':sha(log),'solver_message':err,'used_for_science':False})
    dump(EV/'validation.json',dict(verified_source_files=parent,verified_8x8_dc=len(dc),verified_DAC_op=len(dac),verified_single_wake=len(w),
        native_frames=frames,tile_transient=[z['case'] for z in tile],frozen_codes_verified_on_holdout=True,
        original_and_actual_64x4_receiver_cases_checked=True,failed_solver_cases=fails,
        script_sha256={p.name:sha(p) for p in sorted(Path(__file__).parent.iterdir()) if p.suffix in ('.py','.c')}))
    print(len(dc),'64-lane OP,',len(dac),'DAC operating points,',len(frames),'native NRZ frames,',len(tile),'tile switching cases verified.')

if __name__=='__main__':main()
