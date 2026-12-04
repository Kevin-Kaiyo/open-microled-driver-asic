"""Reconstruct a specific published experiment using its parameter record."""
import argparse
from pathlib import Path
import sys
import json
from importlib.util import module_from_spec, spec_from_file_location

spec=spec_from_file_location('array8_corner_bench',Path(__file__).with_name('run.py'))
bench=module_from_spec(spec)
spec.loader.exec_module(bench)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('key',nargs='?')
    args=ap.parse_args()
    records=json.loads((bench.EV/'pvt.json').read_text())['records']
    if not args.key:
        print('\n'.join(r['key'] for r in records))
        return
    record=next((r for r in records if r['key']==args.key),None)
    if record is None:
        sys.exit(f'Unknown run: {args.key}')
    result=bench.simulate(
        tuple(record['corner']), mode=record['mode'], width=record['extra_ns'],
        set_mv=record['set_mV'], step=record['maxstep_ns'], subphase=record['column_group_offset_ns'],
        uic='_uic' in record['key'], nodeset=record['key'].endswith('_nodeset'),
        from_nominal=record.get('from_nominal',False),extra_wait_us=record.get('extra_wait_us',0),start_rail_pct=record.get('start_rail_pct',100))
    assert result['deck_sha256']==record['deck_sha256']
    for field in ('full_uA','row_uA','pulse_pC','charge_pC','relative_pct'):
        if field not in result:
            continue
        # 'frame' obtains its matched DC denominator during the independent audit.
        delta=max(abs(a-b) for a,b in zip(record[field],result[field]))
        if delta>=.01:
            raise ValueError(f'{field} maximum difference {delta}')
        print(f'{field}: maximum difference {delta:.7g}')
    print(result['key'],result['deck_sha256'])


if __name__=='__main__':
    main()
