"""Assemble and solve 64 actual GF180 VCSEL drive cells on an assumed laser-supply resistance mesh."""
from pathlib import Path
import hashlib
import json
import os
import re
import subprocess
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
ORIGIN=ROOT/'build/driver-pvt-20261117/vcsel/cmd-r330/sshotlow'
OUT=ROOT/'build/array8-vcsel/dc'
EV=ROOT/'evidence/array8-vcsel'
INDEX=ROOT/'evidence/driver-pvt-20261117/vcsel/summary.json'

def digest(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def read(p):
    return json.loads(p.read_text())

def assemble(folder, side, pattern, edge_R, feed):
    src=ORIGIN/'DC-L0'
    src_lines=(src/'testbench.spice').read_text().splitlines()
    options=next(s for s in src_lines if s.startswith('.options '))
    hi=src_lines.index('.temp 85')+1
    # Preserve the subcircuit instances, package, local rail networks and sensing nodes.
    # Global precision, command and power sources move to the tile boundary.
    body=[s for s in src_lines[hi:src_lines.index(options)] if not s.startswith('V')]
    header=src_lines[1:hi]
    header=[re.sub(r'"([^"]+)"',lambda m:'"'+os.path.relpath(src/m.group(1),folder)+'"',s) for s in header]
    net=['GF180 array8 VCSEL DC',*header,'.subckt lane laser_src vdd_src ref_src phy_src set_src regset_src d_cmd db_cmd jmon',
         *body,'.ends lane', options,'Vlaser supply 0 3.135','VDD vdd 0 3.135','Vref ref 0 3.135',
         'Vphy phy 0 3.135','Vset set 0 .15','Vreg reg 0 .3263157894736842',
         'Vone one 0 3.3']
    levels=[];lasers=[]
    for r,c in np.ndindex(side,side):
        level={'low':0,'high':1,'checker':(r+c)%2}[pattern]
        levels.append(level)
        supply=f'n{r}_{c}' if edge_R else 'supply'
        lasers.append(supply)
        cmd='one 0' if level else '0 one'
        net.append(f'X{r}_{c} {supply} vdd ref phy set reg {cmd} j{r}_{c} lane')
        if not edge_R:
            continue
        for rr,cc in [(r+1,c),(r,c+1)]:
            if rr<side and cc<side:
                net.append(f'Rm{r}_{c}_{rr}_{cc} {supply} n{rr}_{cc} {edge_R}')
        contacts={(0,0)} if feed=='one' else {(0,0),(side-1,0),(0,side-1),(side-1,side-1)}
        if (r,c) in contacts:
            net.append(f'Vtap{r}_{c} supply {supply} 0')
    currents=[f'v(j{r}_{c})' for r,c in np.ndindex(side,side)]
    pins=[f'v({n})' for n in sorted(set(lasers))]
    ports=['i(vlaser)','i(vdd)','i(vref)','i(vphy)','i(vset)','i(vreg)','i(vone)']
    expr=currents+pins+ports
    net+=['.control','set numdgt=12','set wr_singlescale','set wr_vecnames','option klu','op',
          'wrdata operating-point.dat '+' '.join(expr),'quit','.endc','.end']
    (folder/'array.spice').write_text('\n'.join(net)+'\n')
    return expr,lasers,levels

def run(side,pattern,edge_R,feed):
    folder=OUT/f'{side}-{pattern}-{edge_R:g}ohm-{feed}'
    folder.mkdir(parents=True,exist_ok=True)
    expr,pins,level=assemble(folder,side,pattern,edge_R,feed)
    with (folder/'ngspice.log').open('w') as f:
        subprocess.run(['ngspice','-b','array.spice'],cwd=folder,stdout=f,stderr=subprocess.STDOUT,check=True,timeout=360)
    log=(folder/'ngspice.log').read_text()
    assert 'No. of Data Rows : 1' in log and 'singular matrix' not in log.lower().split('dynamic gmin stepping completed')[-1] and 'Error:' not in log
    with (folder/'operating-point.dat').open() as f:
        header=f.readline().split()[1:]
    assert [x.lower() for x in header] == expr
    result=dict(zip(expr,np.loadtxt(folder/'operating-point.dat',skiprows=1)[1:]))
    currents=np.array([result[f'v(j{r}_{c})']*1e3 for r,c in np.ndindex(side,side)])
    rails=np.array([result[f'v({p})'] for p in pins])
    target=3+4*np.array(level)
    power=-sum(result[f'i(v{port})']*v for port,v in [('laser',3.135),('dd',3.135),('ref',3.135),('phy',3.135),('set',.15),('reg',.3263157894736842),('one',3.3)])
    q=dict(side=side,pattern=pattern,segment_ohm=edge_R,feed=feed,
           min_external_VLASER_V=float(rails.min()),max_rail_drop_mV=float((3.135-rails.min())*1000),
           min_current_mA=float(currents.min()),max_current_mA=float(currents.max()),max_abs_error_pct=float(abs(currents/target-1).max()*100),
           cells_within_1pct=int(np.sum(abs(currents/target-1)<=.01)), net_ports_W=power,
           VLASER_source_A=-result['i(vlaser)'],array_current_mA=currents.reshape(side,side).tolist(),
           external_VLASER_V=rails.reshape(side,side).tolist(),deck_sha256=digest(folder/'array.spice'),
           output_sha256=digest(folder/'operating-point.dat'),log_sha256=digest(folder/'ngspice.log'),directory=str(folder.relative_to(ROOT)))
    print(folder.name,'drop_mV',round(q['max_rail_drop_mV'],3),'current worst %',round(q['max_abs_error_pct'],5),'pass',q['cells_within_1pct'],flush=True)
    return q

def main():
    parent={p['case']:p for p in read(INDEX)['rows']}
    sources={}
    for level in (0,1):
        f=ORIGIN/f'DC-L{level}'
        listed=parent[str(f.relative_to(ROOT))]
        m=read(f/'manifest.json');r=read(f/'result.json')
        assert digest(f/'manifest.json')==listed['manifest_sha256'] and digest(f/'result.json')==listed['result_sha256']
        assert digest(f/'testbench.spice')==r['deck_sha256']
        for k,h in m['source_sha256'].items():
            assert digest(f/k)==h
        sources[f'DC-L{level}']=dict(deck_sha256=r['deck_sha256'],source_sha256=m['source_sha256'],current_mA=r['current_mA'])
    rows=[]
    for p in ('low','high'):
        val=run(1,p,0.,'ideal'); rows.append(val)
        ref=sources[f'DC-L{int(p=="high")}']['current_mA']
        assert abs(val['min_current_mA']-ref)<1e-5
    for e,f,p in [(0.,'ideal','checker'),(.1,'one','checker'),(.5,'one','checker'),(1.,'one','checker'),
                  (.5,'four','checker'),(.5,'one','low'),(.5,'one','high')]:
        rows.append(run(8,p,e,f))
    fit=next(r for r in rows if r['side']==8 and not r['segment_ohm'])
    levels=np.indices((8,8)).sum(axis=0)%2
    expected=np.where(levels,sources['DC-L1']['current_mA'],sources['DC-L0']['current_mA'])
    assert np.max(abs(np.array(fit['array_current_mA'])-expected))<1e-5
    ideal_power=(rows[0]['net_ports_W']+rows[1]['net_ports_W'])*32
    assert abs(fit['net_ports_W']-ideal_power)<1e-5
    obj=dict(kind='64 explicit MOS driver/VCSEL macro replicas with shared hypothetical laser supply mesh, DC only; ideal common return and all other upstream supplies',sources=sources,
             simulator=subprocess.check_output(['ngspice','--version'],text=True).splitlines()[1:3],
             script_sha256=digest(Path(__file__)), results=rows)
    (EV/'dc-mesh.json').write_text(json.dumps(obj,indent=2,allow_nan=False)+'\n')
if __name__=='__main__':
    main()
