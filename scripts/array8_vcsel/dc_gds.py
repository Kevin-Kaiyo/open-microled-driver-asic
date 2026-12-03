"""Couple 64 complete slow/hot/low VCSEL DC lanes to the measured GDS coupon geometry."""
import json
from pathlib import Path
import subprocess
import sys
import numpy as np

import dc
ROOT=dc.ROOT
sys.path.insert(0,str(ROOT/'scripts/array8_layout'))
from rail_netlist import netlist

def run(trunks,feed,reference='board'):
    clip=ROOT/f'layout/array8_first/array8_pdn_{trunks}.gds'
    folder=dc.OUT.parent/'dc-gds'/(f'{trunks}-{feed}' + (f'-{reference}' if reference!='board' else ''))
    folder.mkdir(parents=True,exist_ok=True)
    dc.assemble(folder,8,'checker',0.,'ideal')
    bench=folder/'array.spice'
    lines=bench.read_text().splitlines()
    start=next(i for i,s in enumerate(lines) if s.startswith('.subckt lane '))
    end=lines.index('.ends lane')
    lines[start]+=' local_vss'
    for i in range(start+1,end):
        fields=lines[i].split()
        if fields[0][0]=='X':
            fields=['local_vss' if value=='0' else value for value in fields]
        elif fields[0][0] in 'RLC':
            fields[1:3]=['local_vss' if value=='0' else value for value in fields[1:3]]
        lines[i]=' '.join(fields)
    lane_index=next(i for i,s in enumerate(lines) if s.startswith('X0_0 '))
    head=lines[:lane_index]+['Vreturn return 0 0']
    if trunks:
        resistors,high,low=netlist(trunks,feed,'typ',supply='supply',ground='return')
    else:
        resistors,high,low=[],['supply']*64,['return']*64
    cols=[]
    for (r,c),h,l in zip(np.ndindex(8,8),high,low):
        cmd='0 one' if (r+c)%2==0 else 'one 0'
        setpoint,regulator='set','reg'
        if reference in ('track-set','track-both'):
            setpoint=f'set{r}_{c}'
            head.append(f'Eset{r}_{c} {setpoint} {l} set 0 1')
        if reference=='track-both':
            regulator=f'reg{r}_{c}'
            head.append(f'Ereg{r}_{c} {regulator} {l} reg 0 1')
        head.append(f'X{r}_{c} {h} vdd ref phy {setpoint} {regulator} {cmd} j{r}_{c} {l} lane')
        cols.append(f'v(j{r}_{c})')
    head+=resistors
    head+=['.control','set numdgt=12','set wr_singlescale','set wr_vecnames','option klu','op']
    rail_names=sorted(set(high+low))
    cols.extend(f'v({n})' for n in rail_names)
    ports=['laser','dd','ref','phy','set','reg','one','return']
    cols.extend(f'i(v{port})' for port in ports)
    output=folder/'operating-point.dat'; temporary=folder/'fresh-output.dat'
    temporary.unlink(missing_ok=True)
    head+=['wrdata '+temporary.name+' '+' '.join(cols),'quit','.endc','.end']
    bench.write_text('\n'.join(head)+'\n')
    with (folder/'ngspice.log').open('w') as log:
        subprocess.run(['ngspice','-b',bench.name],cwd=folder,stdout=log,stderr=subprocess.STDOUT,timeout=360,check=True)
    log=(folder/'ngspice.log').read_text()
    assert 'No. of Data Rows : 1' in log and 'error:' not in log.lower() and temporary.is_file()
    with temporary.open() as f:
        assert [s.lower() for s in f.readline().split()[1:]]==cols
        x=np.fromstring(f.readline(),sep=' ')[1:]
    assert len(x)==len(cols) and np.isfinite(x).all()
    temporary.replace(output)
    signals=dict(zip(cols,x))
    actual=x[:64]*1e3; targets=(3+4*(np.indices((8,8)).sum(axis=0)%2)).flatten()
    supply=np.array([signals[f'v({n})'] for n in high])
    gnd=np.array([signals[f'v({n})'] for n in low])
    port_I={p:signals[f'i(v{p})'] for p in ports}
    # Logic-0 is bonded to ideal board ground; insulated command gates draw negligible DC.
    kcl_residual=sum(port_I.values())
    assert abs(kcl_residual)<1e-6, kcl_residual
    if not trunks:
        old=dc.read(dc.EV/'dc-mesh.json')
        ref=next(r for r in old['results'] if r['side']==8 and r['segment_ohm']==0)
        assert np.max(abs(actual-np.array(ref['array_current_mA']).flatten()))<1e-5
    result=dict(trunks_per_rail=trunks,feed=feed,reference=reference,case='SS 85C supply -5%, VCSEL static IV held at 25C; checkerboard 3/7mA',
           directory=str(folder.relative_to(ROOT)),gds_sha256=dc.digest(clip) if trunks else None,
           deck_sha256=dc.digest(bench),log_sha256=dc.digest(folder/'ngspice.log'),dc_output_sha256=dc.digest(output),
           max_high_rail_loss_mV=float((3.135-supply).max()*1e3),max_ground_rise_mV=float(gnd.max()*1e3),
           max_local_pair_loss_mV=float((3.135-supply+gnd).max()*1e3),KCL_residual_A=kcl_residual,
           pass_1pct=int((abs(actual/targets-1)<=.01).sum()),max_abs_error_pct=float(abs(actual/targets-1).max()*100),
           min_low_mA=float(actual[targets==3].min()),max_low_mA=float(actual[targets==3].max()),
           min_high_mA=float(actual[targets==7].min()),max_high_mA=float(actual[targets==7].max()),
           currents_mA=actual.reshape(8,8).tolist(), high_V=supply.reshape(8,8).tolist(), return_V=gnd.reshape(8,8).tolist(),
           signed_port_current_A=port_I)
    print('GDS',trunks,feed,'pass',result['pass_1pct'],'supply loss/ground rise mV',
          round(result['max_high_rail_loss_mV'],4),round(result['max_ground_rise_mV'],4),flush=True)
    return result

def main():
    runs=[run(trunks,feed,ref) for trunks,feed,ref in
          [(0,'ideal','board'),(1,'bottom','board'),(4,'top-bottom','board'),(4,'top-bottom','track-set'),
           (4,'top-bottom','track-both'),(4,'row-taps','track-both')]]
    dc_sources=dc.read(dc.EV/'dc-mesh.json')['sources']
    (dc.EV/'dc-gds.json').write_text(json.dumps(dict(
        schema='vcsel-array8-gds-geometry-rails-DC-v1', nominal_sources=dc_sources,
        scripts_sha256={p.name:dc.digest(p) for p in [Path(__file__), Path(dc.__file__),ROOT/'scripts/array8_layout/rail_netlist.py',ROOT/'scripts/array8_layout/run.py']},
        rows=runs),indent=2,allow_nan=False)+'\n')

if __name__=='__main__':
    main()
