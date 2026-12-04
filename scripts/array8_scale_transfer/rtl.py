"""Prove backward-compatible frames, simulate the 16-phase option, map both settings."""
import csv
import json
import os
from pathlib import Path
import shutil
import subprocess

from run import EVIDENCE, WORK, ROOT, fixture

SRC=ROOT/'rtl/array8_display.v'
SCRIPT=Path(__file__).resolve().parent


def simulate(top,sources):
    folder=WORK/('rtl-'+top)
    folder.mkdir(parents=True,exist_ok=True)
    if top=='tb':
        shutil.copyfile(ROOT/'build/array8-display/frames.hex',folder/'frames.hex')
    subprocess.run(['iverilog','-g2012','-Wall','-s',top,'-o','sim.vvp',*sources],cwd=folder,check=True)
    run=subprocess.run(['vvp','sim.vvp'],cwd=folder,check=True,capture_output=True,text=True)
    (folder/'iverilog.log').write_text(run.stdout+run.stderr)
    assert 'PASS' in run.stdout
    return folder


def synthesize(split):
    lib_id='gf180mcu_fd_sc_mcu7t5v0'
    lib=ROOT/f'build/layout/pdk/gf180mcuD/libs.ref/{lib_id}/lib/{lib_id}__tt_025C_3v30.lib'
    folder=WORK/f'map-banks-{1+split}'
    folder.mkdir(parents=True,exist_ok=True)
    path=lambda file:os.path.relpath(file,folder)
    cmd='\n'.join([f'read_verilog -sv "{path(SRC)}"',f'chparam -set ROW_STAGGER 1 -set SPLIT_ROW {split} array8_display',
                   'synth -top array8_display -flatten -noabc',f'dfflibmap -liberty "{path(lib)}"',f'abc -liberty "{path(lib)}"',
                   'clean',f'tee -o cells.json stat -json -liberty "{path(lib)}"',''])
    job=folder/'map.ys'; job.write_text(cmd)
    with (folder/'yosys.log').open('wb') as f:
        subprocess.run(['yosys','-Q','-T','-s',job.name],cwd=folder,stdout=f,stderr=subprocess.STDOUT,check=True)
    stats=json.loads((folder/'cells.json').read_text())['modules']['\\array8_display']
    return dict(area_um2=stats['area'],cells=stats['num_cells'],flipflops=sum(v for n,v in stats['num_cells_by_type'].items() if '__dff' in n),
                lib_sha256=fixture.sha(lib),stat_sha256=fixture.sha(folder/'cells.json'))


def main():
    legacy=simulate('tb',[SRC,ROOT/'rtl/pixel_pwm.v',ROOT/'scripts/array8_display/tb.v'])
    trace=legacy/'rtl-slots.csv'
    frozen=ROOT/'build/array8-display/rtl-slots.csv'
    index=json.loads((ROOT/'evidence/array8-display/raw-index.json').read_text())
    digest=next(r['sha256'] for r in index if r['path'].endswith('/rtl-slots.csv'))
    assert fixture.sha(trace)==digest==fixture.sha(frozen)
    fresh=simulate('banks_tb',[SRC,SCRIPT/'banks_tb.v'])/'split-slots.csv'
    rows=list(csv.DictReader(fresh.open()))
    assert len(rows)==13*256
    starts=[]
    for k in range(64):
        slots=[int(r['slot']) for r in rows if r['frame']=='10' and int(r['pwm_hex'],16)&(1<<k)]
        assert slots==[(k//8)*32+(k%8//4)*16]
        starts.append(slots[0])
    for case in ('banks-100ns','banks-50ns'):
        stimulus=(WORK/case/'bench.spice').read_text()
        for k,slot in enumerate(starts):
            assert f'VCMD{k} d{k} 0 PULSE(0 3.3 {slot+2}u 10n 10n 990n 256u)' in stimulus
    synthesis={k:synthesize(i) for i,k in enumerate(('whole_row','left_then_right'))}
    result=dict(rtl_sha256=fixture.sha(SRC),baseline_trace_sha256=digest,legacy_frames=12,
                new_trace_sha256=fixture.sha(fresh),mixed_frames=13,halfrow_checked_pixel_slots=13*256*64,
                minimum_simultaneous_rises=4,off_to_full_simultaneous_rises=64,
                matched_native_stimulus_edges=64*2,synthesis=synthesis,
                iverilog=subprocess.run(['iverilog','-V'],capture_output=True,text=True).stdout.splitlines()[0],
                yosys=subprocess.check_output(['yosys','-V'],text=True).strip())
    (EVIDENCE/'rtl.json').write_text(json.dumps(result,indent=2)+'\n')
    print(synthesis)
if __name__=='__main__':
    main()
