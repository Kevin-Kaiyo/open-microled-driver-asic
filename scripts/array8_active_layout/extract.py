"""Read the released GDS in Magic, compare against the independent gold netlist and extract all nets."""
import json
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from build_layout import BIN,CON,EV,EXPECTED,PDK,ROOT,RUN,SRC,TECH,TOP,magic,sha


def read(fault=False):
    folder=RUN/('negative' if fault else 'flat')
    gds=RUN/'short-control.gds' if fault else SRC/(TOP+'.gds')
    script=f"""gds read {{{gds}}}
load {TOP}
select top cell
drc style drc(full)
drc check
drc catchup
puts "DRC_COUNT [drc list count total]"
puts "DRC_ERRORS [drc listall why]"
save {TOP}
extract style ngspice()
extract do capacitance
extract do coupling
extract all
ext2spice lvs
ext2spice -o flat-lvs.spice
ext2spice hierarchy off
ext2spice cthresh 0
ext2spice rthresh 0
ext2spice extresist off
ext2spice -o flat-c.spice
quit -noprompt
"""
    log=magic(folder,script)
    count=re.findall(r'^DRC_COUNT (\d+)$',log,re.M)
    assert len(count)==1
    lvs=folder/'lvs.log'
    proc=subprocess.run([BIN/'netgen','-batch','lvs',f'flat-lvs.spice {TOP}',f'{SRC}/schematic.spice {TOP}',TECH/'netgen/gf180mcuD_setup.tcl',lvs],cwd=folder,env=os.environ|{'PDK_ROOT':str(PDK)},capture_output=True,text=True,check=True)
    (folder/'lvs-stdout.log').write_text(proc.stdout+proc.stderr)
    results=re.findall(r'^Final result:\s*(.+)$',lvs.read_text(),re.M)
    print(folder.name,int(count[0]),results,flush=True)
    return int(count[0]),results


def resist():
    folder=RUN/'flat'
    original=(folder/(TOP+'.ext')).read_text()
    dest=RUN/'resistance';dest.mkdir(exist_ok=True)
    import shutil
    shutil.copyfile(folder/(TOP+'.mag'),dest/(TOP+'.mag'))
    annotated=[]
    for line in original.splitlines():
        annotated.append(line)
        m=re.match(r'^node "(.*?)" \S+ \S+ (\S+) (\S+) (\S+)',line)
        if m:
            n,x,y,layer=m.groups()
            annotated.append(f'attr "{n}" {x} {y} {int(x)+1} {int(y)+1} {layer} "res:drive"')
    (dest/(TOP+'.ext')).write_text('\n'.join(annotated)+'\n')
    magic(dest,f"""load {TOP}
select top cell
extract style ngspice()
extresist threshold 0
extresist minres 0
extresist mindelay 0
extresist all
ext2spice lvs
ext2spice cthresh 0
ext2spice rthresh 0
ext2spice extresist on
ext2spice -o flat-rc.spice
quit -noprompt
""")

if __name__=='__main__':
    with ThreadPoolExecutor(max_workers=2) as pool:
        pos,neg=pool.map(read,[False,True])
    assert pos==(0,['Circuits match uniquely.']), pos
    assert neg[1]!=pos[1],neg
    resist()
