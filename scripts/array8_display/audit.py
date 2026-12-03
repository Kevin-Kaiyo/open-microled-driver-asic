"""Independent readback of the stored deck identities, source currents, grid and pulse areas."""
import csv
import hashlib
import json
from pathlib import Path

import numpy as np

ROOT=Path(__file__).resolve().parents[2]
WORK=ROOT/'build/array8-display'
EV=ROOT/'evidence/array8-display'


def line_integral(time, column, lo, hi):
    # Clip each native segment to the requested interval, then integrate its linear interpolation.
    t0,t1=time[:-1],time[1:]
    left=np.maximum(t0,lo)
    right=np.minimum(t1,hi)
    keep=right>left
    left,right,t0,t1=left[keep],right[keep],t0[keep],t1[keep]
    y0,y1=column[:-1][keep],column[1:][keep]
    slope=(y1-y0)/(t1-t0)
    return np.sum((right-left)*(y0+slope*((left+right)/2-t0)))


def main():
    summary=json.loads((EV/'summary.json').read_text())
    inventory=json.loads((EV/'raw-index.json').read_text())
    geometry=json.loads((EV/'gds-coupled.json').read_text())
    for filename,expected in geometry['sources'].items():
        with (ROOT/filename).open('rb') as stream:
            assert hashlib.file_digest(stream,'sha256').hexdigest()==expected,filename
    inventory+=json.loads((EV/'gds-raw-index.json').read_text())
    for item in inventory:
        path=ROOT/item['path']
        with path.open('rb') as stream:
            assert path.stat().st_size==item['bytes'] and hashlib.file_digest(stream,'sha256').hexdigest()==item['sha256']
    max_q_disagreement=0.
    max_kcl_A=0.
    static=transient=0
    for name,case in (summary['cases']|geometry['cases']).items():
        deck=(WORK/name/'testbench.spice').read_text()
        a=np.loadtxt(WORK/name/'data.txt.gz',ndmin=2)
        if name=='parent_dc':
            assert abs(a[0,1]*1e6-case['archived_uA'])<1e-4
            continue
        assert deck.count('\nXpx')==64 and deck.count('\nXl')==64
        assert deck.count('\nVcmd')==64
        assert '.subckt local_pixel cathode pwm vlogic vss_local bias' in deck
        # Every horizontal or vertical connection is present once in each grid.
        for grid in (['b'] if name.startswith('gds_') else ['v','g','b']):
            count=sum(line.startswith('R'+grid) and '_' in line for line in deck.splitlines())
            assert count==112,(grid,count,name)
        max_kcl_A=max(max_kcl_A,float(np.max(abs(a[:,1:65].sum(axis=1)+a[:,65]))))
        if 'charge_pC' in case:
            transient+=1
            recomputed=[line_integral(a[:,0],a[:,k+1],258e-6,514e-6)*1e12 for k in range(64)]
            max_q_disagreement=max(max_q_disagreement,float(np.max(abs(np.asarray(case['charge_pC'])-recomputed))))
        else:
            static+=1
            m=a[0]
            if name.startswith('gds_'):
                assert np.allclose(m[69:133],case['positive_rail_V'],rtol=0,atol=1e-12)
                assert np.allclose(m[133:197],case['local_ground_V'],rtol=0,atol=1e-12)
                assert m[133:197].max()>1e-6
                assert deck.count('Vtap_v')==64 and deck.count('Vtap_g')==64
                continue
            contacts=(0,7,56,63) if 'corners_' in name else (0,)
            feed=sum((5-m[69+k])/.1 for k in contacts)
            ground=sum(m[133+k]/.1 for k in contacts)
            assert abs(feed+m[65])<1e-9 and abs(ground+m[65])<1e-6, name
    assert max_kcl_A<1e-9 and max_q_disagreement<1e-7
    with (WORK/'rtl-slots.csv').open() as stream:
        rows=list(csv.DictReader(stream))
    for frame in range(12):
        cut=rows[256*frame:256*(frame+1)]
        for k in range(64):
            sums=[sum((int(row[field],16)>>k)&1 for row in cut) for field in ['pwm_hex','phase_hex']]
            assert sums[0]==sums[1], (frame,k)
    checks={'reference_dc_replayed':True,'static_array_cases':static,'transient_array_cases':transient,
            'native_kcl_max_abs_A':max_kcl_A,'min_code_charge_independent_difference_pC':max_q_disagreement,
            'verified_raw_files':len(inventory),'rtl_sync_phase_per_frame_slot_counts_match':True,
            'square_mesh_positive_and_ground_contact_current_checked_each_dc':True,'gds_input_hashes_and_taps_checked':True}
    (EV/'validation.json').write_text(json.dumps(checks,indent=2)+'\n')
    print(checks)


if __name__=='__main__':
    main()
