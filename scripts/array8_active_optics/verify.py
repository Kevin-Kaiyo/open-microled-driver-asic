"""Cross-check the continuous per-neighbour limits against the preceding release's discrete experiments."""
import csv
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
EV=ROOT/"evidence/array8-active-optics"
PARENT=ROOT/"evidence/array8-microled"


def read(p):
    return json.loads(p.read_bytes())


def main():
    data=read(EV/"limits.json")
    source=read(ROOT/"evidence/microled-dynamic-20261029/extraction-checks.json")
    workbook=next(entry for entry in source['source_workbooks'] if entry['archive_member']=='yellow20_s21_bandwidths.xlsx')
    assert data['frequency']['xlsx_sha256']==workbook['sha256']
    expected=next(c for c in read(PARENT/'summary.json')['cases'] if c['case']=='array-1.6G-n64-independent')
    traces={r['case']:r for r in read(PARENT/'validation.json')['records']}
    assert data['typical']['wave_sha256']==traces[expected['case']]['gzip_sha256']
    assert data['slow']['wave_sha256']==traces['slow-fault-1.6G-n64']['gzip_sha256']
    rows=[r for r in data['typical']['rows'] if r['diagonal_to_orth']==0]
    assert len(rows)==64 and {r['lane'] for r in rows}==set(range(64))
    for coupl in expected['center_scores']:
        k=coupl['coupling_per_neighbor']
        assert sum(r['k']>=k for r in rows)==coupl['passing_lanes']
        for predicted,lane in zip(rows,coupl['lanes_id_timing_ps_margin_uAeq_errors']):
            lane_id,timing_ps,margin,errors=lane
            assert lane_id==predicted['lane']
            assert (predicted['k']>=k)==(timing_ps>=200 and margin>=7.5 and errors==0)
    slower=read(PARENT/'slow-hot-array.json')['rows']
    assert all((data['slow']['rows'][0]['k']>=r['direct_relative_coupling_each'])==r['pass_screen'] for r in slower)
    table=list(csv.DictReader((ROOT/'evidence/microled-dynamic-20261029/yellow20-bandwidth.csv').open()))
    for row in data['frequency']['rows']:
        prior=next(r for r in table if abs(float(r['current_A'])*1e6-row['bias_uA'])<1e-8)
        assert abs(float(prior['source_BW_minus3dB_MHz'])/1000-row['minus3_GHz'])<1e-10
        assert abs(float(prior['source_BW_minus6dB_MHz'])/1000-row['minus6_GHz'])<1e-10
    proof=dict(per_lane_discrete_verdicts=64*len(expected['center_scores']), slow_discrete_verdicts=len(slower),
               continuous_per_lane_cases=len(data['typical']['rows']), source_bias_curves=len(data['frequency']['rows']),
               limits_sha256=hashlib.sha256((EV/'limits.json').read_bytes()).hexdigest())
    (EV/'validation.json').write_text(json.dumps(proof,indent=2)+'\n')
    print(proof)


if __name__=='__main__':
    main()
