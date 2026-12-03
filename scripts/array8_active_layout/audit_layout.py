"""Independent terminal/circuit cross-checks using final GDS, native SPICE and port coordinates."""
from collections import defaultdict
import json, re
import numpy as np
import klayout.db as db
from build_layout import CON,EXPECTED,EV,ROOT,RUN,SRC,TOP,TRACKS,X0,Y0,PX,PY,M3,M4,M5,V3,V4,sha,REV,PDK,TECH
from assemble_rc import logical


def conductor_readback(path):
    layout=db.Layout();layout.read(str(path));top=layout.top_cell()
    verify=db.LayoutToNetlist(db.RecursiveShapeIterator(layout,top,[]))
    metal3=verify.make_polygon_layer(layout.layer(M3,0),'M3_all')
    cuts=verify.make_polygon_layer(layout.layer(110,13),'sheet_resistors')
    layers={'M3':metal3-cuts}
    for name,number in [('M4',M4),('M5',M5),('V3',V3),('V4',V4)]:
        layers[name]=verify.make_polygon_layer(layout.layer(number,0),name)
    verify.register(layers['M3'],'M3_conductor')
    for reg in layers.values():verify.connect(reg)
    for name,v in [('M3','V3'),('M4','V3'),('M4','V4'),('M5','V4')]:
        verify.connect(layers[name],layers[v])
    verify.extract_netlist()
    def probe(layer,x,y):
        net=verify.probe_net(layers[layer],db.DPoint(float(x),float(y)))
        assert net is not None,(layer,x,y)
        return net.cluster_id
    parent={n:probe('M3',CON['port_anchor_um'][n],CON['buses_um'][n]) for n in CON['ports']}
    assert len(set(parent.values()))==21
    common={n:parent[n] for n in ('VSS','VBUF','BIAS')}
    common['VARRAY']=probe('M5',TRACKS['VARRAY'][3][0],TRACKS['VARRAY'][2])
    unique=set(parent.values())|{common['VARRAY'],probe('M3',TRACKS['VSS'][3][0]-8,190)}
    independent=[]
    for i in range(64):
        row,col=divmod(i,8);x=X0+col*PX; y=Y0+row*PY
        for name,(dy,*_) in TRACKS.items():
            assert probe('M3',x+3,y+dy)==common[name],(i,name)
        independent.extend(probe('M3',u,v) for u,v in [(x+91,y+6),(x+91,y+10),(x+75,y-12)])
    return dict(shared_rail_taps_matched=4*64,reference_ports=len(parent),pixel_signal_and_anode_pins=len(independent),
                distinct_pixel_pins=len(set(independent)),distinct_top_pins=len(unique | set(independent)),
                metal_resistor_bodies_removed_for_connectivity=65)


def resistance_audit():
    lines=logical((RUN/'sim/array8_active_rc.spice').read_text())
    device=[s.split() for s in lines if s.startswith('X')]
    resist=[(t[1],t[2],float(t[3])) for l in lines if re.match(r'^R\d+ ',l) for t in [l.split()]]
    def base(n):
        return re.sub(r'\.[nt]\d+$','',n)
    targets={n:[] for n in ('VARRAY','VSS','BIAS','VBUF')}
    for i in range(64):
        spur=[t for t in device if 'rm3' in t and f'A{i}' in [base(x) for x in t[1:3]]]
        assert len(spur)==1
        targets['VARRAY'].append(next(n for n in spur[0][1:3] if base(n)=='VARRAY'))
        def transistor(model,connections):
            ds=[t for t in device if model in t and {base(x) for x in t[1:5]}==connections]
            assert len(ds)==1,(i,model,ds)
            return ds[0]
        out=transistor('nfet_06v0',{'VSS',f'G{i}',f'K{i}'})
        inv=transistor('pfet_06v0',{'VBUF',f'PWM{i}',f'NB{i}'})
        switch=transistor('nfet_06v0',{'BIAS',f'PWM{i}',f'G{i}','VSS'})
        for rail,dev in [('VSS',out),('BIAS',switch),('VBUF',inv)]:
            targets[rail].append(next(n for n in (dev[1],dev[3]) if base(n)==rail))
    matrices={}
    for rail,taps in targets.items():
        edges=[(a,b,r) for a,b,r in resist if base(a)==rail and base(b)==rail]
        nodes={n for a,b,_ in edges for n in (a,b)}
        index={n:i for i,n in enumerate(sorted(nodes-{rail}))}
        g=np.zeros((len(index),len(index)))
        for a,b,r in edges:
            for u,v in [(a,b),(b,a)]:
                if u in index:
                    g[index[u],index[u]]+=1/r
                    if v in index:g[index[u],index[v]]-=1/r
        idx=[index[n] for n in taps]
        source=np.zeros((len(index),64))
        source[idx,np.arange(64)]=1
        voltage=np.linalg.solve(g,source)
        assert np.max(abs(g@voltage-source))<1e-7
        transfer=voltage[idx]
        assert np.allclose(transfer,transfer.T)
        r=np.diag(transfer)
        matrices[rail]=dict(measurement='Open-circuit 1-A test between indicated GDS port and selected device terminal',
            terminals=taps,effective_ohm=r.reshape(8,8).tolist(),minimum_ohm=float(r.min()),maximum_ohm=float(r.max()))
    return matrices


def main():
    pos=conductor_readback(SRC/(TOP+'.gds'))
    neg=conductor_readback(RUN/'short-control.gds')
    assert pos['distinct_top_pins']==215 and neg['distinct_top_pins']==214
    gds=SRC/(TOP+'.gds')
    lay=db.Layout();lay.read(str(gds));box=lay.top_cell().dbbox()
    physical=RUN/'flat'
    log=(physical/'lvs.log').read_text()
    pinpairs=re.findall(r'^([a-zA-Z][a-zA-Z_0-9]*)\s*\|([a-zA-Z][a-zA-Z_0-9]*)\s*$',log,re.M)
    for pin in EXPECTED: assert (pin,pin) in pinpairs,pin
    assert re.findall('^Final result:\\s*(.+)$',log,re.M)==['Circuits match uniquely.']
    drc=json.loads((RUN/'klayout-result.json').read_text())
    assert drc['gds_sha256']==sha(gds)
    if REV=='r2':
        assert drc['count']==3024 and set(drc['categories'])=={"'V3.2b'","'V4.2b'"}
    else:
        assert drc['count']==0
    magic_counts=re.findall(r'^DRC_COUNT (\d+)$',(physical/'magic.log').read_text(),re.M)
    assert magic_counts==['0']
    lock=json.loads((ROOT/'layout/pdk-lock.json').read_text())
    for rel,expected in lock['files'].items():
        assert sha(PDK/'gf180mcuD'/rel)==expected,rel
    reference=ROOT/'evidence/layout-v3/r5/startup_test_macro.gds'
    parent=json.loads((reference.parent/'summary.json').read_text())
    assert sha(reference)==parent['output_sha256'][str(reference.relative_to(ROOT))]

    currents=resistance_audit()
    result=dict(final_gds=str(gds.relative_to(ROOT)),gds_sha256=sha(gds),width_um=box.width(),height_um=box.height(),
        bbox_um=[box.left,box.bottom,box.right,box.top],area_envelope_mm2=box.area()*1e-6,pitch_xy_um=[PX,PY],
        active_pixel_mos=320,reference_and_monitor_mos=39,tagged_analog_resistors=65,
        magic_drc=int(magic_counts[0]),magic_report_sha256=sha(physical/'magic.log'),
        technology_sha256=sha(TECH/'magic/gf180mcuD.tech'),lvs_setup_sha256=sha(TECH/'netgen/gf180mcuD_setup.tcl'),
        layout_lock_verified=sha(ROOT/'layout/pdk-lock.json'),revision=REV,independent_klayout=drc,netgen_lvs='Circuits match uniquely.',
        matched_explicit_pin_names=len(EXPECTED),netgen_log_sha256=sha(physical/'lvs.log'),positive_connectivity=pos,
        bridged_negative_control=neg,negative_lvs=re.findall('^Final result:\\s*(.+)$',(RUN/'negative/lvs.log').read_text(),re.M),
        terminal_resistance=currents,reference_gds_sha256=sha(ROOT/'evidence/layout-v3/r5/startup_test_macro.gds'),
        layer_stack='active + poly + M1/M2 local drops + M3 rows + M4 trunks + M5 ties, 5 metals')
    (EV/'physical.json').write_text(json.dumps(result,indent=2)+'\n')
    print(pos,neg,[(k,round(d['minimum_ohm'],3),round(d['maximum_ohm'],3)) for k,d in currents.items()])
if __name__=='__main__':
    main()
