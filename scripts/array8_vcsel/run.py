"""Replay original 850 nm SPICE currents through the frozen optical response and a proposed optical coupling matrix."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import gzip
import hashlib
import json
import sys
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts/highspeed_workbench_20261110'))
import vcsel_x10_analyze as orig
sys.path.insert(0, str(ROOT / 'scripts/three_gbps_experiment'))
import vcsel_model as emitter
import vcsel_driver_receiver_v3 as rx

EV = ROOT / 'evidence/array8-vcsel'
OUT = ROOT / 'build/array8-vcsel'
DOC = ROOT / 'docs/research/array8-first'
PVT = ROOT / 'build/driver-pvt-20261117/vcsel/cmd-r330'
PUBLISHED = ROOT / 'evidence/driver-pvt-20261117/vcsel/summary.json'
CASES = {'TT8.8': 'tt25/full-net8.8-s40', 'SS6.4': 'sshotlow/full-net6.4-s40',
         'SS8.8': 'sshotlow/full-net8.8-s40', 'SS6.4-holdout': 'sshotlow/holdout-full-net6.4-s40'}
S = 128
CENTER = (3, 3)
LEAKS = (0., .005, .01, .02, .03, .05, .08, .10)
MODES = ('aligned', 'distinct_prbs_phases')
COORDS = tuple(np.ndindex(8, 8))


def read(path):
    return json.loads(path.read_text())


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + '\n')


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def masks(n):
    side = {1: 1, 4: 2, 16: 4, 64: 8}[n]
    first = (8 - side) // 2
    return tuple((i, j) for i in range(first, first+side) for j in range(first, first+side))


def neighbor_weight(a, b):
    delta = tuple(sorted(abs(x-y) for x,y in zip(a,b)))
    return {(0,1): 1., (1,1): .25}.get(delta, 0.)


def phase_map():
    offsets = np.arange(-32, 32)
    offsets = np.random.default_rng(824).permutation(offsets[offsets != 0])
    ids = {c: int(n) for c,n in zip([c for c in COORDS if c != CENTER], offsets)}
    ids[CENTER] = 0
    return ids


def load_origin(name, published):
    folder = PVT / CASES[name]
    data = read(folder / 'analysis.json')
    m = read(folder / 'manifest.json')
    ref = published[str(folder.relative_to(ROOT))]
    for file, key in [('analysis.json','analysis_sha256'),('manifest.json','manifest_sha256'),('result.json','result_sha256')]:
        assert sha(folder/file) == ref[key]
    path = folder/'waveform.dat.gz'
    assert sha(path) == data['waveform']['sha256']
    assert sha(folder/'stimulus.json') == m['stimulus_sha256'] == data['stimulus_sha256']
    with gzip.open(path, 'rb') as f:
        assert hashlib.file_digest(f,'sha256').hexdigest() == data['waveform']['raw_sha256']
    i = m['expressions'].index('v(jmon)')+1
    with gzip.open(path, 'rb') as f:
        native = np.loadtxt(f, skiprows=1, usecols=(0, i))
    bits = np.array(read(folder/'stimulus.json')['bits'])
    t = np.linspace(0., m['end_s'], len(bits)*S+1)
    current = np.interp(t, *native.T)
    p0, p1 = emitter.static_power([.003, .007])
    # Normalize only once after optical power summation; remove the affine offset before summing neighbors.
    zero_eq = 25. - 75.*p0/(p1-p0)
    eq = 25. + 75.*(emitter.optical_power(t, current)-p0)/(p1-p0)
    wave = orig.one_pole(t, eq, 5e9)
    old = data['pathways']['actual_graph_5GHzRX']
    ui = m['end_s']/len(bits)
    frozen_delay = old['delay_UI']
    base = score(t, wave, bits, frozen_delay, ui, m['end_s'])
    for key in ('errors','train_errors','one_sided_margin_UI','worst_signed_margin_uAeq'):
        assert abs(base[key]-old[key]) < 1e-8, (name,key,base[key],old[key])
    dc_folder = folder.parent/'DC-L0'
    dc = read(dc_folder/'result.json')
    assert sha(dc_folder/'result.json') == published[str(dc_folder.relative_to(ROOT))]['result_sha256']
    dc_l0_eq = 75.*float(emitter.static_power(dc['current_mA']*.001))/(p1-p0)
    energy = data['source_energy_pJ_per_attempted_net_bit']
    ports = dc['source_power_W'].values()
    static_W = sum(max(0., v) for v in ports)
    sources = dict(case=str(folder.relative_to(ROOT)), waveform=data['waveform'], analysis_sha256=ref['analysis_sha256'],
                   manifest_sha256=ref['manifest_sha256'], stimulus_sha256=data['stimulus_sha256'],
                   DC_L0_result_sha256=sha(dc_folder/'result.json'), actual_DC_L0_mA=dc['current_mA'],
                   optical_normalization_zero_power_uAeq=zero_eq, parked_optical_equivalent_above_zero_uAeq=dc_l0_eq,
                   isolated_lane=base, frozen_delay_UI=frozen_delay, isolated_energy_pJ_per_bit=energy,
                   isolated_parked_source_W=static_W, net_Gbps=data['net_Gbps'], UI_ps=ui*1e12)
    return sources, t, bits, wave, ui


def score(t, voltage, bits, delay, ui, end):
    # Identical threshold, 448 scored training symbols, payload window and crossing interpolation to original.
    train = np.arange(64,512)
    valid = np.arange(576,4672)
    phase = (valid+delay)*ui
    samples = np.interp(phase,t,voltage)
    expected = bits[valid]
    threshold = orig.THRESHOLD
    amplitude = float(np.min((2*expected-1)*(samples-threshold)))
    training_errors = int(np.sum((np.interp((train+delay)*ui,t,voltage)>=threshold) != bits[train]))
    errors = int(np.sum((samples>=threshold) != expected))
    time = rx._horizontal(t,voltage,phase,samples,expected,np.array([threshold]),0.,end,ui,ui)
    margin = time['min_symbol_UI']
    return dict(train_errors=training_errors,errors=errors,one_sided_margin_UI=margin,
                worst_signed_margin_uAeq=amplitude,
                pass_screen=bool(not (training_errors or errors) and amplitude>=orig.AMPLITUDE_MARGIN and margin>=orig.TIME_MARGIN_UI))


def shifted(padded, size, offset, step=1):
    start = (32+offset)*step
    return padded[start:start+size]


def run_case(name, published):
    source,t,bits,wave,ui = load_origin(name,published)
    end = float(t[-1])
    dp = source['frozen_delay_UI']
    offsets = phase_map()
    padded = np.pad(wave,32*S,mode='edge')
    padded_bits = np.pad(bits,32,mode='edge')
    signal0 = source['optical_normalization_zero_power_uAeq']
    q0 = source['parked_optical_equivalent_above_zero_uAeq']
    def compose(victim,active,mode):
        off = 0 if mode=='aligned' else offsets[victim]
        self_wave = shifted(padded,len(wave),off,S)
        self_bits = shifted(padded_bits,len(bits),off)
        leak = np.zeros_like(wave)
        for other in COORDS:
            k = neighbor_weight(victim,other)
            if not k:
                continue
            if other in active:
                off_aggr = 0 if mode=='aligned' else offsets[other]
                leak += k*(shifted(padded,len(wave),off_aggr,S)-signal0)
            else:
                leak += k*q0
        return self_wave,self_bits,leak
    def evaluate(victim,active,mode,leaks):
        ys, labels, interference = compose(victim,active,mode)
        return [dict(victim=list(victim), activity=len(active), mode=mode, leak_fraction=g,
                     **score(t,ys+g*interference,labels,dp,ui,end)) for g in leaks]

    center_rows, lane_rows, power_rows = [],[],[]
    for n in (1,4,16,64):
        active=masks(n)
        for mode in MODES:
            center_rows += evaluate(CENTER,active,mode,LEAKS)
            # Full, per-lane coverage at a preselected coupling scenario, not inferred from center.
            for lane in active:
                single=evaluate(lane,active,mode,[.02])[0]
                if n == 64:
                    # Experimental RX alternative: estimate the optical midpoint contribution
                    # from known device levels and the assumed coupling geometry, without labels.
                    weight=sum(neighbor_weight(lane, c) for c in COORDS)
                    adjustment=.02 * weight * (orig.THRESHOLD-signal0)
                    ys, labels, interference = compose(lane,active,mode)
                    single['midpoint_offset_uAeq']=adjustment
                    single['midpoint_compensated']=score(t,ys+.02*interference-adjustment,labels,dp,ui,end)
                    if mode=='distinct_prbs_phases' and name.startswith('SS6.4'):
                        single['trim_gain_error']={str(factor):score(t,ys+.02*interference-factor*adjustment,labels,dp,ui,end)
                                                   for factor in (.75,1.25)}
                lane_rows.append(single)
        run_W=source['isolated_energy_pJ_per_bit']['positive']*source['net_Gbps']*.001
        park_W=source['isolated_parked_source_W']
        total=n*run_W+(64-n)*park_W
        power_rows.append(dict(active=n, active_tx_replica_W=n*run_W, idle_tx_DC_W=(64-n)*park_W,
                   powered_tile_positive_source_W=total,
                   positive_pJ_per_attempted_active_bit=total*1000/(n*source['net_Gbps']),
                   max_K_per_W_for_10K_if_all_source_power_heats_same_node=10./total,
                   attempted_aggregate_Gbps=n*source['net_Gbps']))
    if name=='SS6.4':
        # Show a real payload interval at the limiting baseline sampling phase.
        clean,labels,spill=compose(CENTER,masks(64),'distinct_prbs_phases')
        leaking=clean+.02*spill
        testbits=np.arange(576,4672)
        phase=(testbits+dp)*ui
        distances=rx._horizontal(t,leaking,phase,np.interp(phase,t,leaking),labels[testbits],
                                 np.array([orig.THRESHOLD]),0.,end,ui,ui)
        target=int(testbits[distances['worst_symbol_offset']])
        window=(t>=(target+dp-1.6)*ui)&(t<=(target+dp+1.6)*ui)
        excerpt=dict(target_bit=target,expected=int(labels[target]),time_relative_to_sample_UI=(t[window]/ui-target-dp).tolist(),
                     no_coupling_uAeq=clean[window].tolist(),with_coupling_uAeq=leaking[window].tolist(),
                     original_threshold_uAeq=orig.THRESHOLD,compensated_threshold_uAeq=orig.THRESHOLD+.10*(orig.THRESHOLD-signal0))
        write(OUT/'ss-center-wave.json',excerpt)
    return dict(source=source, center=center_rows, lanes_at_2pct=lane_rows, power=power_rows)


def figures(all_cases):
    import matplotlib
    matplotlib.use('Agg')
    from matplotlib import pyplot as plt, font_manager
    if any(f.name=='PingFang SC' for f in font_manager.fontManager.ttflist):
        plt.rcParams['font.family']='PingFang SC'
    fig,axes=plt.subplots(1,2,figsize=(10.4,4.0),layout='constrained')
    for key,label in [('TT8.8','TT 8.8'),('SS6.4','SS 6.4'),('SS8.8','SS 8.8')]:
        c=all_cases[key]
        rows=[x for x in c['center'] if x['activity']==64 and x['mode']=='distinct_prbs_phases']
        axes[0].plot([100*x['leak_fraction'] for x in rows],[x['one_sided_margin_UI'] for x in rows],
                     marker='o',label=label+' Gb/s')
    axes[0].axhline(.37,ls='--',color='.33',label='0.37 UI')
    axes[0].set(xlabel='Optical leakage per nearest neighbour (%)',ylabel='Worst centre-lane timing margin (UI)',ylim=(-.02,.49))
    axes[0].legend(fontsize=8)
    p=all_cases['SS6.4']['power']
    x=np.arange(len(p))
    axes[1].bar(x,[r['active_tx_replica_W'] for r in p],color='#087c79',label='Modulating lanes')
    axes[1].bar(x,[r['idle_tx_DC_W'] for r in p],bottom=[r['active_tx_replica_W'] for r in p],
                color='#a4bec3',label='Parked at 3 mA')
    axes[1].set(xticks=x,xticklabels=[str(r['active']) for r in p],xlabel='Active lanes (64 powered)',ylabel='TX positive-source power budget (W)')
    axes[1].legend(fontsize=8)
    for ax in axes:
        ax.grid(axis='y',alpha=.18); ax.spines[['top','right']].set_visible(False)
    fig.savefig(DOC/'vcsel-current-and-crosstalk.png',dpi=160)
    plt.close(fig)
    w=read(OUT/'ss-center-wave.json')
    fig,ax=plt.subplots(figsize=(7,3.2),layout='constrained')
    ax.plot(w['time_relative_to_sample_UI'],w['no_coupling_uAeq'],label='Single emitter',color='#456173')
    ax.plot(w['time_relative_to_sample_UI'],w['with_coupling_uAeq'],label='64 active, 2% per nearest neighbour',color='#a66a30')
    ax.axhline(w['original_threshold_uAeq'],ls=':',color='#456173',label='Original threshold')
    ax.axhline(w['compensated_threshold_uAeq'],ls='--',color='#095e60',label='Adjusted threshold')
    ax.axvspan(-.37,.37,color='#d7e7e3',alpha=.42)
    ax.axvline(0,ls=':',color='.35')
    ax.set(xlabel='Time from frozen decision instant (line UI)',ylabel='Receiver output (µAeq)',
           title=f"SS · 6.4 Gb/s · central channel · line bit {w['target_bit']} (expected {w['expected']})")
    ax.legend(fontsize=8,ncol=2); ax.spines[['top','right']].set_visible(False)
    fig.savefig(DOC/'vcsel-eye-wave.png',dpi=165)
    plt.close(fig)



def main():
    EV.mkdir(parents=True,exist_ok=True); OUT.mkdir(parents=True,exist_ok=True); DOC.mkdir(parents=True,exist_ok=True)
    published = {r['case']: r for r in read(PUBLISHED)['rows']}
    with ThreadPoolExecutor(max_workers=2) as pool:
        data=dict(zip(CASES,pool.map(lambda name:run_case(name,published),CASES)))
    rows=[dict(case=case,**row) for case,c in data.items() for row in c['lanes_at_2pct']]
    write(OUT/'all-lanes-2pct.json',rows)
    for c in data.values():
        matrix=[]
        for n in (1,4,16,64):
            for mode in MODES:
                sub=[v for v in c['lanes_at_2pct'] if v['activity']==n and v['mode']==mode]
                worst=min(sub,key=lambda v:v['one_sided_margin_UI'])
                matrix.append(dict(activity=n, mode=mode, evaluated_active_lanes=len(sub),
                          passed_lanes=sum(v['pass_screen'] for v in sub), worst_lane_by_time=worst['victim'],
                          minimum_time_UI=worst['one_sided_margin_UI'],
                          minimum_amplitude_uAeq=min(v['worst_signed_margin_uAeq'] for v in sub),
                          max_lane_payload_errors=max(v['errors'] for v in sub),
                          total_payload_errors=sum(v['errors'] for v in sub)))
        c['array_at_2pct']=matrix
        c['midpoint_compensated_64_at_2pct']=[]
        for mode in MODES:
            sub=[r for r in c['lanes_at_2pct'] if r['activity']==64 and r['mode']==mode]
            v=[r['midpoint_compensated'] for r in sub]
            c['midpoint_compensated_64_at_2pct'].append(dict(mode=mode,pass_lanes=sum(r['pass_screen'] for r in v),
                    min_margin_UI=min(r['one_sided_margin_UI'] for r in v),
                    min_amplitude_uAeq=min(r['worst_signed_margin_uAeq'] for r in v),
                    total_payload_errors=sum(r['errors'] for r in v),
                    adjustment_center_uAeq=next(r['midpoint_offset_uAeq'] for r in sub if tuple(r['victim'])==CENTER)))
        sensitivity=[r for r in c['lanes_at_2pct'] if 'trim_gain_error' in r]
        if sensitivity:
            c['midpoint_trim_scale_sensitivity']={}
            for factor in ('0.75','1.25'):
                scores=[r['trim_gain_error'][factor] for r in sensitivity]
                c['midpoint_trim_scale_sensitivity'][factor]=dict(passed_lanes=sum(r['pass_screen'] for r in scores),
                     minimum_time_UI=min(r['one_sided_margin_UI'] for r in scores),
                     minimum_amplitude_uAeq=min(r['worst_signed_margin_uAeq'] for r in scores))
        del c['lanes_at_2pct']
    q=dict(schema='VCSEL-8x8-optical-replay-v1', raw_sha256=sha(OUT/'all-lanes-2pct.json'),
           origin_published_summary_sha256=sha(PUBLISHED), samples_per_UI=S,
           offsets_UI=[[phase_map()[(r,c)] for c in range(8)] for r in range(8)], cases=data)
    write(EV/'summary.json',q)
    figures(data)
    print('Verified frozen single-lane baseline for all',len(data),'cases; scored',len(rows),'lane rows and',sum(len(c['center']) for c in data.values()),'centre scenarios.')


if __name__=='__main__':
    main()
