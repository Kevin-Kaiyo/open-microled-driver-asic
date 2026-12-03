"""Construct one 215-port simulation view from whole-GDS extraction, counting each capacitance once.

Magic's original resistance network is retained for all connected layout terminals.
Original .ext coupling and substrate terms replace the writer's duplicate capacitance.
"""
from collections import Counter,defaultdict
import json,math,re
from build_layout import RUN,SRC,EV,TOP,EXPECTED,sha

def logical(text):
    return re.sub(r'\n\+\s*',' ',text).splitlines()

def wrap(path,lines):
    ports=next(t.split()[2:] for t in lines if t.startswith('.subckt '))
    assert set(ports)==set(EXPECTED) and len(ports)==len(EXPECTED)==215
    # Reordering the declaration alone gives callers the frozen parent-plus-pixels contract.
    lines=[('.subckt array8_active '+' '.join(EXPECTED)) if l.startswith('.subckt ') else
           ('.ends array8_active' if l.startswith('.ends') else l) for l in lines]
    path.write_text('\n'.join(lines)+'\n')

def produce():
    folder=RUN/'sim';folder.mkdir(exist_ok=True)
    files=[RUN/'flat/flat-c.spice',RUN/'flat'/f'{TOP}.ext',RUN/'resistance/flat-rc.spice',RUN/'resistance'/f'{TOP}.res.ext']
    native,source,writer,distributed=[f.read_text() for f in files]
    portline=next(l for l in logical(writer) if l.startswith('.subckt '))
    wrap(folder/'array8_active_c.spice',[portline,*logical(native),'.ends'])
    caps={n:float(v) for n,v in re.findall(r'^node "(.*?)" \S+ (\S+)',source,re.M)}
    gnd=re.findall(r'^substrate "(.*?)" \S+ (\S+)',source,re.M)
    assert gnd==[('VSS','0')]
    couplings=[(a,b,float(v)) for a,b,v in re.findall(r'^cap "(.*?)" "(.*?)" (\S+)',source,re.M)]
    native_dev=[s for s in logical(writer) if s.startswith('X')]
    native_r=[s for s in logical(writer) if re.match('^R[0-9]+ ',s)]
    assert len(native_dev)==424 and len(native_r)>4000
    prefix=lambda n:re.sub(r'\.(?:n|t)\d+$','',n).rstrip('#')
    all_nets=list(caps)+['VSS']
    names={prefix(n):n for n in all_nets}
    assert len(names)==len(all_nets)
    # Magic gives each tagged conductor a private geometric body node. PDK sheet
    # resistor models have two terminals. Allocate its overlap C equally to the ends.
    def marks(text):
        result={}
        for l in text.splitlines():
            if l.startswith('device rsubckt rm3'):
                nodes=re.findall(r'"([^"]+)"',l)
                assert len(nodes)==4 and nodes[0]=='None'
                result[tuple(l.split()[3:5])]=nodes[1:]
        return result
    body,split=marks(source),marks(distributed)
    assert len(body)==len(split)==65 and body.keys()==split.keys()
    body_endpoints={b:tuple(split[k][1:]) for k,(b,_,_) in body.items()}
    skipped=[]; remaining=[]
    for l in native_r:
        _,a,b,_=l.split()
        if names[prefix(a)] in body_endpoints:
            assert names[prefix(a)]==names[prefix(b)]; skipped.append(l)
        else:
            remaining.append(l)
    assert len(skipped)==65
    weights=defaultdict(dict)
    for n,v in re.findall(r'^rnode "(.*?)" \S+ (\S+)',distributed,re.M):
        weights[names[prefix(n)]][n]=float(v)
    electrical=set()
    for l in remaining:electrical.update(l.split()[1:3])
    for l in native_dev:
        t=l.split();electrical.update(t[1:3] if 'rm3' in t else t[1:5])
    def representatives(net,ground=False):
        if net in body_endpoints:
            return [(v,.5) for v in body_endpoints[net]]
        if ground and net in weights:
            valid={n:v for n,v in weights[net].items() if n in electrical and v>0}
            total=sum(valid.values())
            if total:
                return [(n,v/total) for n,v in valid.items()]
        if net in electrical:return [(net,1)]
        aliases=sorted(n for n in weights[net] if n in electrical)
        assert aliases,net
        return [(aliases[0],1)]
    result=defaultdict(float)
    def distribute(net1, net2, cap,ground=False):
        assert cap>=0
        if not cap:return
        for a,wa in representatives(net1,ground):
            for b,wb in representatives(net2):
                if a!=b:result[tuple(sorted((a,b)))]+=cap*wa*wb
                else:
                    # A fringe between a tagged patch and one of its electrical
                    # terminals collapses onto the same equipotential node.
                    self_c[0]+=cap*wa*wb
    self_c=[0.]
    for n,v in caps.items(): distribute(n,'VSS',v,True)
    for a,b,v in couplings:distribute(a,b,v)
    total=sum(caps.values())+sum(v for a,b,v in couplings)
    assert math.isclose(sum(result.values())+self_c[0],total,rel_tol=2e-14)
    c_lines=[f'C{i} {a} {b} {v*1e-18:.14g}' for i,((a,b),v) in enumerate(sorted(result.items()))]
    portline=next(l for l in logical(writer) if l.startswith('.subckt '))
    wrap(folder/'array8_active_rc.spice',['* Whole-GDS extracted MOS, tagged metal R, distributed wire R and conserved C.',
        portline,*native_dev,*remaining,*c_lines,'.ends'])
    counts=Counter({'MOS':sum('fet_' in l for l in native_dev),'tagged_metal_resistors':sum(' rm3 ' in l for l in native_dev),
                    'connected_parasitic_resistors':len(remaining),'effective_capacitors':len(result)})
    audit=dict(gds_sha256=sha(SRC/(TOP+'.gds')),native={str(p.relative_to(RUN)):sha(p) for p in files},
               exports={p.name:sha(p) for p in folder.glob('*.spice')},counts=counts,external_pins=len(EXPECTED),
               full_flat_ext_nodes=len(all_nets),native_wire_resistors=len(native_r),isolated_marker_only_mesh_resistors_excluded=len(skipped),
               raw_substrate_fF=sum(caps.values())*.001,raw_mutual_fF=sum(v for a,b,v in couplings)*.001,
               mapped_self_fF=self_c[0]*.001,connected_mapped_fF=sum(result.values())*.001,absolute_ledger_error_fF=abs(sum(result.values())+self_c[0]-total)*.001,
               extracted_all='Nets extracted: 416 (1.000000)' in (RUN/'resistance/magic.log').read_text(),
               coupled_nodes='Mutual capacitance at original named nodes; distributed substrate capacitance by retained area weights. Tagged metal-body C is split equally over its two real terminals.')
    assert audit['extracted_all'] and counts['MOS']==359
    (EV/'pex.json').write_text(json.dumps(audit,indent=2)+'\n')
    print(audit,flush=True)
if __name__=='__main__':
    produce()
