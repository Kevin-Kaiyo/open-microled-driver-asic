"""Generate transistor-level reference, sleep, and trim benches against the frozen GF180 VCSEL transmitter."""
from __future__ import annotations
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
PARENT = ROOT/'build/driver-pvt-20261117/vcsel/cmd-r330'
OUT = ROOT/'build/array8-active-vcsel'
EV = ROOT/'evidence/array8-active-vcsel'
DOC = ROOT/'docs/research/array8-active'
sys.path.insert(0, str(ROOT/'scripts/array8_layout'))
from rail_netlist import netlist, geom

CORNERS = {'sshotlow': (3.135,85,'ss'), 'tt25': (3.3,25,'typical'), 'ffcoldhigh': (3.465,-40,'ff')}

def sha(p):
    with Path(p).open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def dump(p, obj):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(obj,indent=2,ensure_ascii=False,allow_nan=False)+'\n')

def fet(label, drain, gate, source, bulk, kind, w, l):
    return (f'X{label} {drain} {gate} {source} {bulk} {kind}mos_3p3 w={w}u l={l}u '
            f'ad={w*.44:.9g}p as={w*.44:.9g}p pd={2*(w+.44):.9g}u ps={2*(w+.44):.9g}u')

def master():
    # The frozen PMOS-input two-stage servo regulates the NMOS source to 150 mV.
    lines=(PARENT/'sshotlow/DC-L0/driver.spice').read_text().splitlines()
    copy=[s for s in lines if re.match(r'^(XAB_|RABIAS |XBT_|XBP[12]_|XBN[12]_|XBNS_|XBPL_|CBMILLER )',s)]
    copy=[s.replace('{CC}','5p') for s in copy]
    return ['.subckt master g1 g2 vref vset vss',*copy,
            fet('p1','g1','g1','vref','vref','p',32,4),
            fet('p2','g2','g2','g1','vref','p',32,4),
            fet('sink','g2','bctrl','sbase','vss','n',10,1),
            'Rgain sbase vss 15k','.ends master']

def follower(rfactor=1.):
    return ['.subckt refcell vref g1 g2 reg set vss',
            fet('p1','middle','g1','vref','vref','p',32,4),
            fet('p2','reg','g2','middle','vref','p',32,4),
            f'Rupper reg set {17631.57894736842*rfactor:.12g}',
            f'Rkelvin set vss {15000*rfactor:.12g}','.ends refcell']

def head(corner, folder):
    src=PARENT/corner/'DC-L0'
    lines=(src/'testbench.spice').read_text().splitlines()
    hdr=lines[1:next(i for i,s in enumerate(lines) if s.startswith('.temp '))+1]
    hdr=[re.sub(r'"([^"]+)"',lambda m:'"'+os.path.relpath((src/m.group(1)).resolve(strict=True),folder)+'"',s) for s in hdr]
    options=next(s for s in lines if s.startswith('.options '))
    start=next(i for i,s in enumerate(lines) if s.startswith('VLASER '))
    body=[s.split() for s in lines[start:lines.index(options)] if not s.startswith('V') and not s.startswith('*')]
    for fields in body:
        end=next((i for i,k in enumerate(fields[1:],1) if k.startswith('nmos_') or k.startswith('pmos_') or k in ('vcsel_servo','vcsel_research')),len(fields))
        if fields[0][0] in 'RLC':
            fields[1:3]=['vss' if n=='0' else n for n in fields[1:3]]
        else:
            fields[1:end]=['vss' if n=='0' else n for n in fields[1:end]]
    return ['VCSEL array local reference and sleep',*hdr,options],[' '.join(s) for s in body]

def cell(corner,folder,kind,soft=False):
    hdr,body=head(corner,folder)
    pins='laser_src vdd_src ref_src phy_src set_src regset_src d_cmd db_cmd jmon vss en slp gm1 gm2'
    if kind in ('real','sleep','clamp','slew'):
        body+=['Xlocal ref_src gm1 gm2 reglocal setlocal vss refcell']
        body=[s.replace('RREGSETSRC regset_src','RREGSETSRC reglocal').replace('RSETSRC set_src','RSETSRC setlocal') for s in body]
    if kind in ('sleep','clamp','slew'):
        # Gate the setpoint of both feedback servos. The load/dummy regulators remain enabled.
        body=[s.replace('RSETSRC setlocal vset 100','RSETSRC setlocal tsw 100') for s in body]
        body+= [fet('select','pre','en','tsw','vss','n',4,.28),
                fet('clear','pre','slp','vss','vss','n',3,.28),
                'Rshape pre vset '+('20k' if kind=='slew' else '5'),
                'Cshape vset vss '+('10p' if kind=='slew' else '10f')]
        if kind in ('clamp','slew'):
            # Move only the 4 output gates onto switched nodes inside the driver in a derived definition.
            drv=(PARENT/corner/'DC-L0/driver.spice').read_text().splitlines()
            drv=[s.replace('.subckt vcsel_servo ','.subckt vcsel_sleep ').replace(' VL VSS params:', ' VL VSS EN SLP params:')
                 if s.startswith('.subckt ') else s for s in drv]
            for i,s in enumerate(drv):
                if s.startswith(('XBASE0 ','XBASE1 ')): drv[i]=s.replace(' BCTRL ',' Bgate ')
                if s.startswith(('XTAIL0 ','XTAIL1 ')): drv[i]=s.replace(' TCTRL ',' Tgate ')
            end=next(i for i,s in enumerate(drv) if s.lower().startswith('.ends'))
            switches=[]
            for name in ('B','T'):
                switches.extend([fet('passn'+name,name+'gate','en',name+'ctrl','vss','n',8,.28),
                                 fet('passp'+name,name+'gate','slp',name+'ctrl','vref','p',16,.28),
                                 fet('off'+name,name+'gate','slp','vss','vss','n',4,.28)])
            drv[end:end+1]=[*switches,'.ends vcsel_sleep']
            hdr+=drv
            body=[s.replace(' vss vcsel_servo ', ' vss en slp vcsel_sleep ') for s in body]
    return hdr,['.subckt lane '+pins,*body,'.ends lane']

def simulate(folder, lines, commands, columns, *, transient=False, variable_step=None):
    folder.mkdir(parents=True,exist_ok=True)
    raw=folder/'new.dat'
    raw.unlink(missing_ok=True)
    bench=folder/'bench.spice'
    bench.write_text('\n'.join([*lines,'.control','set numdgt=12','set wr_singlescale','set wr_vecnames','option klu',
                                'save '+' '.join(columns),*commands,'wrdata new.dat '+' '.join(columns),'quit','.endc','.end'])+'\n')
    command=['ngspice','-b',bench.name]
    if variable_step:
        tool=ROOT/'build/array8-active-vcsel-tools/step-control'
        if not tool.is_file():
            raise FileNotFoundError('Build step-control with scripts/array8_active_vcsel/recovered.py first')
        command=[str(tool),*(f'{x:.17g}' for x in variable_step)]
    with (folder/'ngspice.log').open('w') as f:
        subprocess.run(command,cwd=folder,stdout=f,stderr=subprocess.STDOUT,timeout=1800,check=True)
    log=(folder/'ngspice.log').read_text()
    if not raw.is_file() or not re.search(r'No\. of Data Rows : [1-9]',log) or any(x in log.lower() for x in ('error:','simulation(s) aborted','timestep too small')):
        raise RuntimeError(str(folder)+': '+log[-1400:])
    with raw.open() as f:
        assert [s.lower() for s in f.readline().split()[1:]]==[s.lower() for s in columns]
        a=np.loadtxt(f, ndmin=2)
    assert np.isfinite(a).all()
    gz=folder/'trace.dat.gz'
    with raw.open('rb') as src, gz.open('wb') as dest, gzip.GzipFile(filename='',mode='wb',fileobj=dest,mtime=0,compresslevel=5) as z:
        import shutil
        shutil.copyfileobj(src,z)
    raw.unlink()
    return a[:,0],dict(zip(columns,a[:,1:].T)),dict(case=str(folder.relative_to(OUT)),deck=sha(bench),trace=sha(gz),points=len(a))

def supplies(corner):
    v=CORNERS[corner][0]
    return [f'V{x} {x} 0 {v}' for x in ('laser','vdd','ref','phy')]+['Vset set 0 .15','Vreg reg 0 .3263157894736842','Vlogic one 0 3.3','Vreturn return 0 0']

def row_network(contact):
    """Keep distinct M3 contact nodes and solve finite feed resistance from both supplies."""
    ok,shapes=geom.readback(geom.GDS/'array8_pdn_4.gds')
    assert ok['matched_taps']==128
    lines=[]; both=[]
    for rail,board in [(0,'laser'),(1,'return')]:
        edges,terms,_=geom.grid_edges(shapes,rail,.09,4.5)
        nodes=sorted({n for edge in edges for n in edge[:2]})
        names={n:f'n{rail}_{i}' for i,n in enumerate(nodes)}
        for i,(a,b,r) in enumerate(edges):
            lines.append(f'Rgrid{rail}_{i} {names[a]} {names[b]} {r:.15g}')
        contacts=[n for n in nodes if n[0]=='trunk']
        assert len(contacts)==36
        for i,n in enumerate(contacts):
            lines.append(f'Rlanding{rail}_{i} {board} {names[n]} {contact:g}')
        both.append([names[n] for n in terms])
    return lines,*both

def dc(corner='sshotlow',feed='top-bottom',kind='real',res=1.,n_active=64,quiet_R=0.,extra_feeds=False,quiet_data=False):
    folder=OUT/(f'dc-{corner}-{feed}-{kind}-{res:g}-n{n_active}'+(f'-refbus{quiet_R:g}' if quiet_R else '')+('-twoends' if extra_feeds else '')+('-quiet-data' if quiet_data else ''))
    hdr,body=cell(corner,folder,kind)
    lines=[*hdr,*master(),*follower(res),*body,*supplies(corner)]
    if kind!='board': lines+=['Xmaster gm1 gm2 ref set 0 master']
    g1,g2=('0','0') if kind=='board' else ('gm1','gm2')
    if feed=='ideal': rail,hi,lo=[],['laser']*64,['return']*64
    elif feed.startswith('contact-'): rail,hi,lo=row_network(float(feed.split('-')[1]))
    else: rail,hi,lo=netlist(4,feed,'typ',supply='laser',ground='return')
    lines+=rail
    inds=np.arange(64)
    awake=np.ones(64,dtype=bool) if n_active==64 else inds==27
    levels=(inds//8+inds%8)%2
    if n_active!=64: levels[27]=1;levels[~awake]=0
    for i,(h,l) in enumerate(zip(hi,lo)):
        command='one 0' if levels[i] else '0 one'
        enable='one 0' if awake[i] else '0 one'
        if quiet_data and not awake[i]:command='one one'
        local_ref, rg1, rg2='ref',g1,g2
        if quiet_R:
            for base in ('ref',g1,g2):
                start=base if i%8==0 else f'{base}r{i-1}'
                lines.append(f'Rline{base}{i} {start} {base}r{i} {quiet_R:g}')
                if extra_feeds and i%8==7:
                    lines.append(f'Rfar{base}{i} {base}r{i} {base} {quiet_R:g}')
            local_ref,rg1,rg2=[f'{base}r{i}' for base in ('ref',g1,g2)]
        lines.append(f'Xl{i} {h} vdd {local_ref} phy set reg {command} j{i} {l} {enable} {rg1} {rg2} lane')
    il=[f'v(j{i})' for i in inds]
    gnd=[f'v({s})' for s in lo]
    vs=[f'v(xl{i}.vset)' for i in inds]
    vr=[f'v(xl{i}.vregset)' for i in inds]
    ports=['laser','vdd','ref','phy','set','reg','logic','return']
    cols=list(dict.fromkeys(il+gnd+vs+vr+[f'i(v{s})' for s in ports]))
    t,y,meta=simulate(folder,lines,['op'],cols)
    read=lambda keys: np.array([y[k][0] for k in keys])
    cur=1e3*read(il);gr=read(gnd)
    target=3+4*levels
    mw=[float(-y[f'i(v{s})'][0]*v*1e3) for s,v in zip(ports,[CORNERS[corner][0]]*4+[.15,.3263157894736842,3.3,0])]
    a=dict(**meta,corner=corner,feed=feed,kind=kind,resistor_scale=res,reference_bus_ohm_per_segment=quiet_R,quiet_bus_fed_both_ends=extra_feeds,quiet_data=quiet_data,awake=int(awake.sum()),active_pass=int(np.sum(np.abs(cur[awake]/target[awake]-1)<=.01)),
           current_mA=cur.tolist(),return_mV=(gr*1000).tolist(),set_mV=((read(vs)-gr)*1000).tolist(),reg_mV=((read(vr)-gr)*1000).tolist(),signed_source_power_mW=dict(zip(ports,mw)),positive_tile_mW=sum(max(x,0) for x in mw))
    print(folder.name,a['active_pass'],round(min(cur),5),round(max(cur),5),round(a['positive_tile_mW'],3),flush=True)
    return a

def main():
    from concurrent.futures import ThreadPoolExecutor
    cases=[('sshotlow','top-bottom','board',1.,64),('sshotlow','ideal','real',1.,64),
           ('sshotlow','top-bottom','real',1.,64),('sshotlow','row-taps','real',1.,64)]
    for c in CORNERS:
        for r in (1.,.995,1.005):
            cases.append((c,'contact-0.1','clamp',r,64))
    for r in (.99,1.01):
        cases.append(('sshotlow','contact-0.1','clamp',r,64))
    for addr in ('contact-0.1','contact-1','contact-5'):
        if addr!='contact-0.1':cases.append(('sshotlow',addr,'clamp',1.,64))
        cases.append(('sshotlow',addr,'clamp',1.,1))
    cases.append(('sshotlow','contact-0.1','real',1.,1))
    with ThreadPoolExecutor(max_workers=2) as pool:
        rows=list(pool.map(lambda opt:dc(*opt),cases))
    dump(EV/'dc.json',rows)
    bus_sweep()
    distribution_fixes()

def bus_sweep():
    rows=[dc('sshotlow','contact-0.1','clamp',1.,64,r) for r in (.25,1.,5.)]
    dump(EV/'dc-ref-bus.json',rows)

def distribution_fixes():
    rows=[dc('sshotlow','contact-0.1','clamp',1.,64,r,True) for r in (1.,5.)]
    rows.append(dc('sshotlow','contact-0.1','clamp',1.,1,.25,True,True))
    rows.append(dc('sshotlow','contact-0.1','clamp',1.,1,.25,True,False))
    dump(EV/'dc-revisions.json',rows)

if __name__=='__main__':
    main()
