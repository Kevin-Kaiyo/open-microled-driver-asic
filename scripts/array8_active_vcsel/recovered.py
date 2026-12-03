"""Bind the native ngspice-47 max-time-step callback and test a fixed 4.5 us post-sleep guard."""
from concurrent.futures import ThreadPoolExecutor
import shlex
import subprocess
from circuit import ROOT
from frame import frame

def build():
    binary=ROOT/'build/array8-active-vcsel-tools/step-control'
    binary.parent.mkdir(parents=True,exist_ok=True)
    flags=shlex.split(subprocess.check_output(['pkg-config','--cflags','--libs','ngspice'],text=True))
    source=ROOT/'scripts/array8_active_vcsel/step_control.c'
    subprocess.run(['cc','-O2','-Wall','-Wextra',str(source),*flags,'-o',str(binary)],check=True)

if __name__=='__main__':
    build()
    with ThreadPoolExecutor(max_workers=3) as p:
        list(p.map(lambda a:frame(a[0],True,'clamp',guard_ns=a[1],sync_guard=True),
                   [('SS6.4',4500),('SS6.4-holdout',4500),('SS6.4',1049)]))
