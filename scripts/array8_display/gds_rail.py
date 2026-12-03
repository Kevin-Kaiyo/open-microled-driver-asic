"""Couple the registered display to resistor networks read from the shared GDS demonstrator."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys

import numpy as np
import run as display

sys.path.insert(0,str(display.ROOT/'scripts/array8_layout'))
from rail_netlist import geom, netlist


def with_geometry(text,trunks,feed,metal):
    lines,positive,negative=netlist(trunks,feed,metal,supply='supply',ground='0')
    retained=[line for line in text.splitlines() if not line.startswith(('RV_PAD','RG_PAD','Rv','Rg'))]
    assert len(positive)==len(negative)==64
    # The mesh is a named subcircuit of resistors connected directly to the display rail tap nodes.
    links=[f'Vtap_{letter}{k} {letter}{k} {pin} 0' for letter,taps in [('v',positive),('g',negative)] for k,pin in enumerate(taps)]
    position=retained.index('.option klu')
    return '\n'.join(retained[:position]+lines+links+retained[position:])+'\n'


def main():
    _,offsets=display.rtl()
    prefix=display.macro()
    specs={}
    scenarios=[('single',1,'bottom','typ'),('four',4,'top-bottom','typ'),('four_high',4,'top-bottom','high')]
    for name,trunks,feed,metal in scenarios:
        conditions=[('full64',2**64-1,False,100)]
        if name=='four':
            conditions += [('synchronous',2**64-1,True,100),('phased',2**64-1,True,100),('phased_fine',2**64-1,True,50)]
            conditions += [(f'row{k}',255<<(8*k),False,100) for k in range(8)]
        for pattern,mask,pulsed,step in conditions:
            phase=offsets['min64'] if pattern.startswith('phased') else None
            original=display.make_deck(prefix,mask,display.CORNERS,1,pulsed,step,phase)
            key=f'gds_{name}_{pattern}'
            specs[key]=(mask,pulsed,with_geometry(original,trunks,feed,metal))
    results={}
    with ThreadPoolExecutor(3) as pool:
        for name,raw in pool.map(display.solve,[(n,v[2]) for n,v in sorted(specs.items(),key=lambda item:not item[1][1])]):
            mask,pulsed,_=specs[name]
            results[name]=display.summarize_pulse(raw) if pulsed else display.summarize_dc(raw,mask)
            if pulsed: continue
            a=raw[0]
            case=results[name]
            case['positive_rail_V']=a[69:133].tolist()
            case['local_ground_V']=a[133:197].tolist()
            valid=np.asarray(case['current_uA'])[[k for k in range(64) if (mask>>k)&1]]
            case['on_pass_5pct']=int((np.abs(valid-100)<=5).sum())
    for key in ['synchronous','phased','phased_fine']:
        row=results['gds_four_'+key]
        denom=np.array(results['gds_four_full64']['current_uA'] if key=='synchronous' else
                       [results[f'gds_four_row{k//8}']['current_uA'][k] for k in range(64)])
        err=(np.array(row['charge_pC'])/denom-1)*100
        row.update(min_relative_error_pct=float(err.min()),max_relative_error_pct=float(err.max()),pass_2pct=int((np.abs(err)<=2).sum()))
    step=np.max(np.abs(np.array(results['gds_four_phased']['charge_pC'])-results['gds_four_phased_fine']['charge_pC']))
    assert step<.2
    inputs=[Path(__file__),geom.GDS/'array8_pdn_1.gds',geom.GDS/'array8_pdn_4.gds',
            display.ROOT/'scripts/array8_layout/rail_netlist.py',display.ROOT/'scripts/array8_layout/run.py']
    display.save(display.EV/'gds-coupled.json',
                 dict(conditions='read GDS shapes of supply and return only; PDK sheet/via values, ideal injection; BIAS unchanged 1 ohm/segment',
                      halfstep_pC=float(step),sources={str(k.relative_to(display.ROOT)):display.digest(k) for k in inputs},cases=results))
    files=[display.WORK/n/k for n in specs for k in ['testbench.spice','ngspice.log','data.txt.gz']]
    display.save(display.EV/'gds-raw-index.json',
                 [{'path':str(p.relative_to(display.ROOT)),'bytes':p.stat().st_size,'sha256':display.digest(p)} for p in files])


if __name__=='__main__':
    main()
