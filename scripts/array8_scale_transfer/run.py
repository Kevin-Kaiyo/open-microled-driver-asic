"""Measure how many rows may share the minimum-code rising edge in the existing R3 array."""
import argparse
import gzip
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess

import numpy as np

ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('array8_display_fixture',ROOT/'scripts/array8_active_display/run.py')
fixture=importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)

WORK=ROOT/'build/array8-scale'
EVIDENCE=ROOT/'evidence/array8-scale'
MODEL=ROOT/'build/array8-active-layout/r3/sim/array8_active_rc.spice'
PATTERNS={
    'r3': (3,),
    'r34': (3,4),
    'r37': (3,7),
    'r2345': (2,3,4,5),
    'r1357': (1,3,5,7),
    'all': tuple(range(8)),
}
GAP=32
PLATEAU=36
START=32
DC_BEGIN=START+GAP*len(PATTERNS)
END=DC_BEGIN+PLATEAU*len(PATTERNS)
PROBES=fixture.PROBES


def upstream_inputs():
    """Hash-check the R3 extraction, LED model, PDK and reference fixture against their frozen records."""
    witness=json.loads((ROOT/'evidence/array8-active-display/ideal.json').read_text())['sources']
    include={path:digest for path,digest in witness.items() if 'ideal-model' not in path}
    pex=json.loads((ROOT/'evidence/array8-active-layout/r3/pex.json').read_text())
    include[str(MODEL.relative_to(ROOT))]=pex['exports'][MODEL.name]
    for path,digest in include.items():
        assert fixture.sha(ROOT/path)==digest,f'Changed frozen input: {path}'
    return include


def wave(lane):
    points=[(0.,0.)]
    def transition(at,value):
        points.extend(((at,points[-1][1]),(at+.01,value)))
    for i,rows in enumerate(PATTERNS.values()):
        if lane//8 in rows:
            start=START+i*GAP
            transition(start,3.3)
            transition(start+1.,0.)
    for i,rows in enumerate(PATTERNS.values()):
        level=3.3 if lane//8 in rows else 0.
        if level!=points[-1][1]:
            transition(DC_BEGIN+PLATEAU*i,level)
    return 'PWL('+' '.join(f'{t:.4f}u {v:g}' for t,v in points)+')'


def solve(maxstep):
    folder=WORK/f'step-{maxstep}ns'
    folder.mkdir(exist_ok=True,parents=True)
    baseline=fixture.deck(folder,MODEL,fixture.FULL,'stagger',maxstep,
                          fixture.expected_ports(MODEL),fixture.offsets(),True,False)
    lines=[]
    for line in baseline.splitlines():
        m=re.match(r'^VCMD(\d+) ',line)
        if m:
            k=int(m[1])
            line=f'VCMD{k} d{k} 0 '+wave(k)
        if line.startswith('tran '):
            line=f'tran 100n {END}u 0 {maxstep}n'
        lines.append(line)
    solve_transient(folder, '\n'.join(lines)+'\n', maxstep, END)


def solve_transient(folder, text, maxstep, end_us):
    upstream_inputs()
    bench=folder/'bench.spice'
    log=folder/'ngspice.log'
    manifest=folder/'manifest.json'
    target=folder/'trace.txt.gz'
    raw=folder/'run.tmp'
    if manifest.exists():
        saved=json.loads(manifest.read_text())
        valid=(text==bench.read_text() and saved['input_sha256']==fixture.sha(bench)
               and saved['model_sha256']==fixture.sha(MODEL) and saved['log_sha256']==fixture.sha(log)
               and saved['wave_sha256']==fixture.sha(target) and saved['step_ns']==maxstep
               and saved['end_us']==end_us and saved['probes']==PROBES)
        if not valid:
            raise ValueError(f'Existing case has different inputs or outputs: {folder}')
        return
    bench.write_text(text)
    with log.open('wb') as out:
        subprocess.run(['ngspice','-b',bench.name],cwd=folder,stdout=out,stderr=subprocess.STDOUT,check=True)
    if re.search(r'simulation\(s\) aborted|timestep too small|fatal error|^Error:',log.read_text(),re.I|re.M):
        raise RuntimeError(f'Incomplete simulation; inspect {log}')
    a=np.loadtxt(raw)
    assert a.ndim==2 and a.shape[1]==len(PROBES)+1 and np.isfinite(a).all()
    assert a[0,0]==0 and abs(a[-1,0]-end_us*1e-6)<1e-13 and np.all(np.diff(a[:,0])>0)
    with raw.open('rb') as src,target.open('wb') as out,gzip.GzipFile(filename='',fileobj=out,mode='wb',mtime=0,compresslevel=3) as z:
        shutil.copyfileobj(src,z)
    raw.unlink()
    row=dict(probes=PROBES,step_ns=maxstep,rows=len(a),end_us=end_us,
             input_sha256=fixture.sha(bench),model_sha256=fixture.sha(MODEL),
             log_sha256=fixture.sha(log),wave_sha256=fixture.sha(target))
    manifest.write_text(json.dumps(row,indent=2)+'\n')
    print(f'{folder.name}: {len(a)} rows, end {a[-1,0]*1e6:.0f} us')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--step-ns',type=int,choices=(50,100),required=True)
    solve(p.parse_args().step_ns)
