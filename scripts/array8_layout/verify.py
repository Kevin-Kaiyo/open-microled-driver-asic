"""Independently recompute the native per-pixel DC pass counts and inspect power geometry."""
import json
import re

import numpy as np
import run as geo

EV=geo.EVIDENCE
OUT=geo.RUN/'coupled'


def main():
    geometries=json.loads((EV/'summary.json').read_text())['models']
    for n in ('1','2','4'):
        model=geometries[n]
        f=geo.ROOT/model['gds']
        assert geo.sha(f)==model['sha256']
        nets,shapes=geo.readback(f)
        assert nets['matched_taps']==128 and nets['nets']==2 and nets['distinct_feeds']
        assert len(shapes['M3'])==2*int(n) and len(shapes['M2'])==16 and len(shapes['V2'])==64*int(n)
        log=geo.RUN/f.stem/'magic.log'
        assert geo.sha(log)==model['magic_drc']['log_sha256'] and re.findall(r'^COUNT (\d+)$',log.read_text(),re.M)==['0']
    for fault in ('open', 'short'):
        actual, _ = geo.readback(geo.RUN / f'array8_pdn_1_{fault}.gds')
        assert actual == geometries[fault]
        if fault == 'open':
            assert actual['nets'] == 3 and actual['matched_taps'] == 120
        else:
            assert actual['nets'] == 1 and not actual['distinct_feeds']

    def check(rows):
        passes=0
        for row in rows:
            pvt,sides,mask,feeding,metal=[row[k] for k in ('pvt','layout','pattern','injection','metal')]
            offset=row['rset_permil']
            stem=f'{pvt}-{sides}-{mask}-{feeding}-{metal}'+(f'-rset{offset:+d}permil' if offset else '')
            file=OUT/(stem+'.dat')
            deck=OUT/(stem+'.spice')
            assert geo.sha(file)==row['wave_sha256'] and geo.sha(deck)==row['circuit_sha256']
            lines=deck.read_text()
            assert len(re.findall('^XLANE[0-9]+ ',lines,re.M))==64
            resistor_count = len(re.findall(r'^Rgrid', lines, re.M))
            if sides:
                assert resistor_count > 100
            else:
                assert resistor_count == 0
            rset=float(re.search(r' RSET=([^ ]+)',lines)[1])
            if 'pct' in pvt:
                corner=re.search(r'(.*)_(-?[0-9]+)C_([0-9]+)pct_([+-][0-9]+)bp',pvt)
                assert corner
                expected=19975.58642846889*(1+int(corner[4])/10000)*.999
                assert abs(rset-expected)<1e-7
                assert re.search(r'^\.temp '+corner[2]+r'$',lines,re.M)
                assert re.search(r'^\.lib .* '+corner[1]+r'$',lines,re.M)
                for port,nom in [('VARRAY',5),('VDD',3.3),('VIN',3.3)]:
                    actual=float(re.search('^'+port+r' .* 0 (\S+)$',lines,re.M)[1])
                    assert np.isclose(actual,nom*int(corner[3])/100)
            point=np.loadtxt(file)
            currents=point[1:65].reshape(8,8)*1e6
            targets=np.full((8,8),25.)
            if mask=='H': targets[:]=100.
            if mask=='checker': targets[np.indices((8,8)).sum(axis=0)%2==0]=100.
            good=int(np.sum(abs(currents-targets)<=targets*.01))
            assert good==row['pass_1pct'] and np.array_equal(currents,row['current_map_uA'])
            if sides:
                supply=float(re.search(r'^VARRAY bulk 0 (\S+)$',lines,re.M)[1])
                assert abs((supply-point[65:129]+point[129:]).max()*1000-row['worst_pair_loss_mV'])<1e-9
            passes+=good
        return passes
    before=json.loads((EV/'coupled-b.json').read_text())['rows']
    sweep=json.loads((EV/'b-array-corners.json').read_text())
    count=check(before)
    good=check(sweep['rows'])
    assert len(before)==90 and len(sweep['rows'])==180 and good==sweep['summary']['in_spec']
    assert len({(r['model'],r['temp_C'],r['supply_percent'],r['setting_tolerance_bp'],r['pattern'])
                for r in sweep['rows']})==180
    proof=dict(gds_files=3, negative_controls=2, diagnostic_op_decks=len(before),diagnostic_passed_lanes=count,
               final_op_decks=len(sweep['rows']),final_passed_lanes=good,final_lane_observations=64*180)
    (EV/'validation.json').write_text(json.dumps(proof,indent=2)+'\n')
    print(proof)


if __name__=='__main__':
    main()
