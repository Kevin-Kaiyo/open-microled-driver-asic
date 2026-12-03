"""Collapse every extracted wire resistor, verify the schematic again, and compare all C node pairs."""
from collections import defaultdict
import json,math,os,re,subprocess
from build_layout import EV,RUN,TOP,SRC,TECH,BIN,PDK,EXPECTED,sha
from assemble_rc import logical


def main():
    src=(RUN/'flat'/f'{TOP}.ext').read_text()
    netlist=RUN/'sim/array8_active_rc.spice'
    rc=logical(netlist.read_text())
    canonical={n.rstrip('#'):n for n in re.findall(r'^(?:node|substrate) "(.*?)"',src,re.M)}
    def net(s):
        return canonical[re.sub(r'\.(?:n|t)\d+$','',s)]
    groups={}
    def find(s):
        groups.setdefault(s,s)
        while groups[s]!=s:
            groups[s]=groups[groups[s]]
            s=groups[s]
        return s
    for l in rc:
        if l.startswith('R'):
            _,a,b,_=l.split()
            assert net(a)==net(b)
            groups[find(a)]=find(b)
    nodes=defaultdict(set)
    collapsed=[];devices=0
    for l in rc:
        if l.startswith('X'):
            t=l.split()
            i=t.index('rm3') if 'rm3' in t else 5
            for p in t[1:i]:
                nodes[net(p)].add(find(p))
            collapsed.append(' '.join([t[0],*[net(n) for n in t[1:i]],*t[i:]]))
            devices+=1
    for p in EXPECTED:nodes[p].add(find(p))
    assert all(len(g)==1 for g in nodes.values()) and devices==424
    test=RUN/'rc-check'; test.mkdir(exist_ok=True)
    (test/'collapsed.spice').write_text('\n'.join(['.subckt '+TOP+' '+' '.join(EXPECTED),*collapsed,'.ends '+TOP,'']))
    process=subprocess.run([BIN/'netgen','-batch','lvs','collapsed.spice '+TOP,f'{SRC}/schematic.spice {TOP}',TECH/'netgen/gf180mcuD_setup.tcl',test/'collapsed-lvs.log'],cwd=test,env=os.environ|{'PDK_ROOT':str(PDK)},capture_output=True,text=True,check=True)
    (test/'collapsed-lvs-stdout.log').write_text(process.stdout+process.stderr)
    lvs=(test/'collapsed-lvs.log').read_text()
    assert re.findall(r'^Final result:\s*(.+)$',lvs,re.M)==['Circuits match uniquely.']
    body={}
    for l in src.splitlines():
        if l.startswith('device rsubckt rm3'):
            _,b,a,c=re.findall(r'"(.*?)"',l)
            body[b]=(a,c)
    original=defaultdict(float);out=defaultdict(float);unmapped=defaultdict(float)
    def add(a,b,v):
        unmapped[tuple(sorted([a,b]))]+=v
        sides=[body.get(n,(n,)) for n in (a,b)]
        for u in sides[0]:
            for w in sides[1]:
                if u!=w:
                    original[tuple(sorted((u,w)))]+=v/(len(sides[0])*len(sides[1]))
    for n,cap in re.findall(r'^node "(.*?)" \S+ (\S+)',src,re.M):
        if float(cap)>0:add(n,'VSS',float(cap)*1e-18)
    for a,b,cap in re.findall(r'^cap "(.*?)" "(.*?)" (\S+)',src,re.M):
        if float(cap)>0:add(a,b,float(cap)*1e-18)
    for line in rc:
        if re.match(r'^C\d+ ',line):
            _,a,b,value=line.split()
            if net(a)!=net(b):
                out[tuple(sorted((net(a),net(b))))]+=float(value)
    assert out.keys()==original.keys()
    err=max(abs(out[k]-v) for k,v in original.items())
    assert err<1e-25,err
    # Native capacitance-only writer prints rounded decimal fF and pF. For certain
    # two-terminal resistor-body nodes it suppresses the ground term. Quantify it.
    native=defaultdict(float)
    for l in logical((RUN/'flat/flat-c.spice').read_text()):
        if re.match(r'^C\d+ ',l):
            _,a,b,s=l.split()[:4]
            value=float(s[:-1])*{'p':1e-12,'f':1e-15}[s[-1]] if s[-1] in 'fp' else float(s)
            if value>0:native[tuple(sorted((a,b)))]+=value
    native_projected=defaultdict(float)
    for (a,b),v in native.items():
        sa,sb=body.get(a,(a,)),body.get(b,(b,))
        for u in sa:
            for w in sb:
                if u!=w:native_projected[tuple(sorted((u,w)))]+=v/(len(sa)*len(sb))
    observed=max(abs(native_projected[k]-original[k]) for k in set(native_projected)|set(original))
    assert observed<.01e-15,(observed*1e15)
    allpairs=set(unmapped)|set(native)
    native_err={k:native[k]-unmapped[k] for k in allpairs}
    missing={k:v for k,v in native_err.items() if abs(v)>5e-20 + abs(unmapped[k])*5e-5}
    details=dict(science_netlist_sha256=sha(netlist),schematic_sha256=sha(SRC/'schematic.spice'),
        collapsed_rc_netgen='Circuits match uniquely.',collapsed_log_sha256=sha(test/'collapsed-lvs.log'),
        electrical_net_components=len(nodes),MOS_count=359,tagged_sheet_devices=len(body),connected_wire_resistors=sum(bool(re.match(r'^R\d+ ',line)) for line in rc),
        compared_projected_capacitance_pairs=len(out),worst_projected_error_fF=err*1e15,
        independent_native_flatC_worst_terminal_pair_difference_fF=observed*1e15,
        native_flatC_total_fF=sum(native.values())*1e15,raw_ext_total_fF=sum(unmapped.values())*1e15,
        native_flatC_material_delta_fF={','.join(k):v*1e15 for k,v in sorted(missing.items())},
        native_flatC_rounding_or_omissions_fF=(sum(native.values())-sum(unmapped.values()))*1e15)
    (EV/'rc-check.json').write_text(json.dumps(details,indent=2)+'\n')
    print({k:v for k,v in details.items() if k!='native_flatC_material_delta_fF'},len(missing))
if __name__=='__main__':
    main()
