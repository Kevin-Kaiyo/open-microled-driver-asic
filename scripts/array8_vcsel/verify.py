"""Independent result/file checks and an annotated map of the simulated DC supply."""
from pathlib import Path
import hashlib
import json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
EV=ROOT/'evidence/array8-vcsel'
OUT=ROOT/'build/array8-vcsel'

def read(path):
    return json.loads(path.read_text())

def hashfile(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def verify():
    data=read(EV/'summary.json')
    raw=read(OUT/'all-lanes-2pct.json')
    assert hashfile(OUT/'all-lanes-2pct.json')==data['raw_sha256']
    assert len(raw)==680
    for label,group in data['cases'].items():
        s=group['source']
        isolated=s['isolated_lane']
        central=group['center']
        assert len(central)==64
        assert all(r['errors']==isolated['errors'] and r['train_errors']==isolated['train_errors']
                   and abs(r['one_sided_margin_UI']-isolated['one_sided_margin_UI'])<1e-12
                   for r in central if r['leak_fraction']==0)
        for row in group['array_at_2pct']:
            sub=[r for r in raw if r['case']==label and r['activity']==row['activity'] and r['mode']==row['mode']]
            assert len(sub)==row['evaluated_active_lanes']==row['activity']
            assert sum(r['pass_screen'] for r in sub)==row['passed_lanes']
            assert min(r['one_sided_margin_UI'] for r in sub)==row['minimum_time_UI']
            assert sum(r['errors'] for r in sub)==row['total_payload_errors']
        for row in group['power']:
            n=row['active']
            expected_W=(64-n)*s['isolated_parked_source_W']+n*s['net_Gbps']*s['isolated_energy_pJ_per_bit']['positive']*.001
            assert abs(expected_W-row['powered_tile_positive_source_W'])<1e-12
        comp=[r for r in raw if r['case']==label and 'midpoint_compensated' in r]
        assert len(comp)==128
        for row in group['midpoint_compensated_64_at_2pct']:
            sub=[r['midpoint_compensated'] for r in comp if r['mode']==row['mode']]
            assert row['pass_lanes']==sum(r['pass_screen'] for r in sub)
            assert row['min_margin_UI']==min(r['one_sided_margin_UI'] for r in sub)
        for factor, row in group.get('midpoint_trim_scale_sensitivity',{}).items():
            sub=[r['trim_gain_error'][factor] for r in comp if 'trim_gain_error' in r]
            assert len(sub)==64 and sum(r['pass_screen'] for r in sub)==row['passed_lanes']
            assert min(r['one_sided_margin_UI'] for r in sub)==row['minimum_time_UI']
    solved=read(EV/'dc-mesh.json')
    assert len(solved['results'])==9
    for row in solved['results']:
        path=ROOT/row['directory']
        assert hashfile(path/'array.spice')==row['deck_sha256']
        assert hashfile(path/'operating-point.dat')==row['output_sha256']
        assert hashfile(path/'ngspice.log')==row['log_sha256']
        with (path/'operating-point.dat').open() as f:
            cols=f.readline().split()[1:]; x=np.fromstring(f.readline(),sep=' ')[1:]
        signals=dict(zip(cols,x))
        side=row['side']; actual=np.array([signals[f'v(j{r}_{c})'] for r,c in np.ndindex(side,side)]).reshape(side,side)*1e3
        expected=3+4*(np.indices((side,side)).sum(axis=0)%2) if row['pattern']=='checker' else (3 if row['pattern']=='low' else 7)
        assert np.array_equal(actual,row['array_current_mA'])
        assert (abs(actual/expected-1)<=.01).sum()==row['cells_within_1pct']
        rails=np.array(row['external_VLASER_V'])
        assert np.isclose((3.135-rails.min())*1000,row['max_rail_drop_mV'])
        # With symmetric checker excitation and symmetric contact positions, x and y must interchange.
        assert np.max(abs(rails-rails.T))<1e-8
        if row['segment_ohm']:
            # Current entering the mesh from contact nodes equals source current minus local loads there.
            # Interior node in/out balance gives the drawn VLASER branch current at every non-contact cell.
            contacts={(0,0)} if row['feed']=='one' else {(0,0),(0,7),(7,0),(7,7)}
            loads=[]
            for r,c in np.ndindex(8,8):
                if (r,c) in contacts:
                    continue
                loads.append(sum((rails[rr,cc]-rails[r,c])/row['segment_ohm'] for rr,cc in
                                 [(r-1,c),(r+1,c),(r,c-1),(r,c+1)] if 0<=rr<8 and 0<=cc<8))
            assert min(loads)>0 and sum(loads)<row['VLASER_source_A']
    gr=read(EV/'dc-gds.json')['rows']
    assert len(gr)>=3
    for row in gr:
        folder=ROOT/row['directory']
        for fname,field in [('array.spice','deck_sha256'),('operating-point.dat','dc_output_sha256'),('ngspice.log','log_sha256')]:
            assert hashfile(folder/fname)==row[field]
        n=row['trunks_per_rail']
        if n:
            assert hashfile(ROOT/f'layout/array8_first/array8_pdn_{n}.gds')==row['gds_sha256']
        with (folder/'operating-point.dat').open() as f:
            cols=f.readline().lower().split()[1:]
            x=np.fromstring(f.readline(),sep=' ')[1:]
        currents=x[:64].reshape(8,8)*1000
        assert np.array_equal(currents,row['currents_mA'])
        targets=3+4*(np.indices((8,8)).sum(axis=0)%2)
        assert np.sum(abs(currents/targets-1)<=.01)==row['pass_1pct']
        assert abs(sum(v for k,v in zip(cols,x) if k.startswith('i(')))<1e-6
    return solved

def plot_dc(dc):
    rows=[r for r in dc['results'] if r['pattern']=='checker' and r['segment_ohm']==.5]
    assert len(rows)==2
    fig,axes=plt.subplots(1,2,figsize=(7.4,3.5),layout='constrained',sharey=True)
    for ax,row in zip(axes,rows):
        v=(3.135-np.array(row['external_VLASER_V']))*1000
        img=ax.imshow(v,cmap='viridis',vmin=0,vmax=330,origin='lower')
        ax.set(title=f"{row['feed'].capitalize()}-corner feed  ·  {row['cells_within_1pct']}/64 in ±1%",xlabel='Column',
               xticks=[0,3,7],yticks=[0,3,7])
        for r,c in np.ndindex(8,8):
            if v[r,c]<1e-6:
                ax.plot(c,r,'s',markerfacecolor='none',markeredgecolor='white',markersize=9)
    axes[0].set_ylabel('Row')
    fig.colorbar(img,ax=axes,label='DC laser-supply drop (mV)',shrink=.87)
    fig.savefig(ROOT/'docs/research/array8-first/vcsel-dc-mesh.png',dpi=170)
    plt.close(fig)

def plot_gds():
    data=read(EV/'dc-gds.json')['rows']
    fig,axes=plt.subplots(1,2,figsize=(8,3.35),layout='constrained')
    for ax,code,target in zip(axes,[0,1],[3.,7.]):
        mask=np.indices((8,8)).sum(axis=0)%2==code
        for ref,colour,label in [('board','#466a81','Board reference'),('track-set','#b5834a','Local current setpoint'),('track-both','#187c71','Both setpoints local')]:
            row=next(r for r in data if r['trunks_per_rail']==4 and r['feed']=='top-bottom' and r['reference']==ref)
            ax.scatter(1000*np.array(row['return_V'])[mask],np.array(row['currents_mA'])[mask],c=colour,
                       s=14,alpha=.8,label=label)
        ax.axhline(target,lw=1,ls=':',color='.3')
        ax.set(title=f'{target:g} mA states',xlabel='Local ground rise (mV)',ylabel='Emitter DC current (mA)')
        ax.grid(alpha=.2)
        ax.spines[['top','right']].set_visible(False)
    axes[0].legend(fontsize=8)
    fig.savefig(ROOT/'docs/research/array8-first/vcsel-gds-reference.png',dpi=165)
    plt.close(fig)

if __name__=='__main__':
    dc=verify()
    plot_dc(dc)
    plot_gds()
    receipt=dict(source_sha256={str(p.relative_to(ROOT)):hashfile(p) for p in
                 [EV/'summary.json',EV/'dc-mesh.json',EV/'dc-gds.json',OUT/'all-lanes-2pct.json',OUT/'ss-center-wave.json',
                  *sorted((ROOT/'scripts/array8_vcsel').glob('*.py'))]},
                 full_frame_baselines=4,center_scenarios=256,original_threshold_lane_scores=680,
                 midpoint_threshold_controls=512,trim_error_additional_scores=256,
                 sensitivity_mesh_dc_solves=len(dc['results']),sensitivity_mesh_dc_8x8_solves=7,
                 gds_protocol_dc_solves=len(read(EV/'dc-gds.json')['rows']),
                 empirical_BER_measured=False,array_coupled_transient_solved=False)
    (EV/'validation.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print('Four waveform baselines, 256 centre scenarios, 680 lane rows, 512 threshold controls, 256 trim errors and both sensitivity/GDS SPICE DC benches checked.')
