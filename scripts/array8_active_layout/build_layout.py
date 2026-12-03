"""Assemble the 359-MOS active display test block from public GF180MCU geometry."""
from pathlib import Path
import json
import hashlib
import os
import re
import subprocess

import klayout.db as db

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT/'layout/array8_active'
RUN = ROOT/'build/array8-active-layout'
EV = ROOT/'evidence/array8-active-layout'
REV=os.environ.get('ARRAY8_LAYOUT_REV','r1')
if REV not in ('r1','r2','r3'):
    raise ValueError('ARRAY8_LAYOUT_REV should be r1, r2 or r3')
if REV!='r1':
    SRC, RUN, EV = SRC/REV, RUN/REV, EV/REV
WIDE = REV!='r1'
PDK = ROOT/'build/layout/pdk'
TECH = PDK/'gf180mcuD/libs.tech'
BIN = ROOT/'build/layout/tools/install/bin'
REF = ROOT/'evidence/layout-v3/r5/startup_test_macro.gds'
CON = json.loads((ROOT/'layout/startup_v3/contract.json').read_text())
EXPECTED = CON['ports'] + ['VARRAY','AGND'] + [f'{pin}{p}' for p in range(64) for pin in ('PWM','K','A')]
TOP = 'array8_layout'
M3,M4,M5,V3,V4 = 42,46,81,40,41
X0,Y0,PX,PY = 18.,240.,100.,48.
TRACKS = {
    'VSS': (0.,1.6,190.,[25,245,465,810]),
    'BIAS': (2.,.8,200.,[40,270,485,800]),
    'VBUF': (12.,1.6,210.,[53,280,510,785]),
    'VARRAY': (-5.,3.2,220.,[65,310,540,772])
}

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def magic(folder, script):
    folder.mkdir(parents=True,exist_ok=True)
    (folder/'run.tcl').write_text(script)
    env=os.environ|{'PDK_ROOT':str(PDK)}
    with (folder/'magic.log').open('w') as out:
        subprocess.run([BIN/'magic','-dnull','-noconsole','-rcfile',TECH/'magic/gf180mcuD.magicrc',folder/'run.tcl'],cwd=folder,env=env,stdout=out,stderr=subprocess.STDOUT,check=True)
    return (folder/'magic.log').read_text()

def pixel():
    raw=(ROOT/'scripts/layout/generate_pixel.tcl').read_text()
    source=re.sub(r'^    \{MREF [^\n]*\}\n','',raw,flags=re.M).replace('pixel_driver_layout','array_pixel')
    assert 'MREF nfet' not in source
    log=magic(RUN/'pixel',source)
    assert 'PIXEL_DRC_COUNT 0' in log, log[-1000:]
    return RUN/'pixel/array_pixel.gds'

def design(pixel_path, fault=False):
    ly=db.Layout()
    ly.dbu=.001
    top=ly.create_cell(TOP)
    def import_shapes(path):
        other=db.Layout(); other.read(str(path)); origin=other.top_cell()
        shapes=[]
        for i in other.layer_indexes():
            reg=db.Region(origin.begin_shapes_rec(i))
            if not reg.is_empty():
                info=other.get_info(i)
                shapes.append((ly.layer(info.layer,info.datatype),db.Region([polygon.dup() for polygon in reg.each()])))
        return shapes
    def add(shapes,x,y):
        t=db.Trans(round(x/ly.dbu),round(y/ly.dbu))
        for layer,reg in shapes:
            top.shapes(layer).insert(reg.transformed(t))
    def rectangle(layer,x1,y1,x2,y2,purpose=0):
        top.shapes(ly.layer(layer,purpose)).insert(db.DBox(x1,y1,x2,y2).to_itype(ly.dbu))
    def label(layer,x,y,name,external=True):
        top.shapes(ly.layer(layer,10 if external else 0)).insert(db.Text(name,db.Trans(round(x/ly.dbu),round(y/ly.dbu))))
    def vias(layer,x,y,nx=1,ny=1):
        for i in range(nx):
            for j in range(ny):
                pitch=.66 if REV=='r3' and min(nx,ny)>=4 else .60
                u,v=x+pitch*(i-(nx-1)/2),y+pitch*(j-(ny-1)/2)
                rectangle(layer,u-.13,v-.13,u+.13,v+.13)
    def metal_r3(x1,y1,x2,y2):
        for purpose in (5,13):
            rectangle(110,x1,y1,x2,y2,purpose)
    add(import_shapes(REF),0,0)
    for name,y in CON['buses_um'].items():
        x=CON['port_anchor_um'].get(name,CON['bus_spans_um'][name][0]+.3)
        label(M3,x,y,name,name in CON['ports'])
    cell=import_shapes(pixel_path)
    for row in range(8):
        y=Y0+row*PY
        for col in range(8):
            i=8*row+col; x=X0+col*PX
            add(cell,x,y)
            for offset,name in [(4,f'G{i}'),(6,f'PWM{i}'),(8,f'NB{i}'),(10,f'K{i}')]:
                label(M3,x+91,y+offset,name,offset in (6,10))
            anode_x=x+75
            rectangle(M3,anode_x-.5,y-13,anode_x+.5,y-5)
            metal_r3(anode_x-.5,y-10,anode_x+.5,y-8)
            rectangle(M3,anode_x-1.5,y-14,anode_x+1.5,y-11)
            label(M3,anode_x,y-12,'A'+str(i))
        for name,(off,width,feed,xs) in TRACKS.items():
            if WIDE and name=='VSS':width=2.0
            rectangle(M3,X0,y+off-width/2,X0+7*PX+95,y+off+width/2)
            for x in xs:
                vias(V3,x,y+off,5 if WIDE else 2,3 if WIDE and name=='VSS' else 1)
    for j,(name,(off,width,feed,xs)) in enumerate(TRACKS.items()):
        upper=Y0+7*PY+34+10*j
        half=4.0 if WIDE else 1.8
        tie_half=3.0 if WIDE else 2.
        for x in xs:
            rectangle(M4,x-half,feed-half,x+half,upper+half)
            nv=7 if WIDE else 3
            vias(V4,x,feed,nv,nv); vias(V4,x,upper,nv,nv)
        anchor=CON['port_anchor_um'].get(name, xs[0])
        for yy in (feed,upper):
            rectangle(M5,min(*xs,anchor)-tie_half,yy-tie_half,max(*xs,anchor)+tie_half,yy+tie_half)
        if name!='VARRAY':
            refy=CON['buses_um'][name]
            rectangle(M4,anchor-.6,refy-.3,anchor+.6,feed+1.8)
            vias(V3,anchor,refy)
            vias(V4,anchor,feed)
        else:
            label(M5,xs[0],feed,name)
    # The external return pad joins VSS through a one-square tagged metal neck.
    gx=TRACKS['VSS'][3][0]
    return_half=3.2 if WIDE else .8
    end_x=TRACKS['VSS'][3][-1]+4 if WIDE else gx+1
    rectangle(M3,gx-10,190-return_half,end_x,190+return_half)
    metal_r3(gx-6,190-return_half,gx-4.4,190+return_half)
    for x in (TRACKS['VSS'][3] if WIDE else [gx]):
        vias(V3,x,190,7 if WIDE else 2,7 if WIDE else 1)
    label(M3,gx-8,190,'AGND')
    if fault:
        # This physical bridge between independent controls is never used in the DUT.
        rectangle(M3,X0+94,Y0+5.8,X0+PX+1,Y0+6.2)
    out=(RUN/'short-control.gds') if fault else SRC/(TOP+'.gds')
    opts=db.SaveLayoutOptions();opts.gds2_write_timestamps=False
    ly.write(str(out),opts)
    return out

def gold():
    ref=(ROOT/'layout/startup_v3/startup_test_macro.spice').read_text()
    buf=(ROOT/'layout/startup_v3/official_buf_2.spice').read_text()
    prefix=buf+'\n'+ref.replace('.include official_buf_2.spice','')
    lines=[prefix,'.subckt '+TOP+' '+' '.join(EXPECTED),'XREF '+' '.join(CON['ports'])+' startup_test_macro',
           'Xreturn AGND VSS rm3 r_width='+('6.4u' if WIDE else '1.6u')+' r_length=1.6u']
    cells=(ROOT/'analog/driver/pixel_driver.spice').read_text().splitlines()
    for i in range(64):
        trans={'led_k':f'K{i}','gate':f'G{i}','pwm':f'PWM{i}','pwm_b':f'NB{i}','vlogic':'VBUF','bias':'BIAS','0':'VSS','nmos_6p0':'nfet_06v0','pmos_6p0':'pfet_06v0'}
        for line in cells:
            if line.startswith('X') and not line.startswith('XREF'):
                name,*terms=line.split()
                lines.append(' '.join([name+str(i)]+[trans.get(t,t) for t in terms]))
        lines.append(f'Xspur{i} VARRAY A{i} rm3 r_length=2u r_width=1u')
    lines.append('.ends '+TOP)
    (SRC/'schematic.spice').write_text('\n'.join(lines)+'\n')

def main():
    for p in (SRC,RUN,EV): p.mkdir(exist_ok=True,parents=True)
    p=pixel(); design(p); design(p,True); gold()
    print(TOP,sha(SRC/(TOP+'.gds')))

if __name__=='__main__':
    main()
