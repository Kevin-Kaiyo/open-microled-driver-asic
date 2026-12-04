"""Prove that the emitter's DC fixture is held at 27 C while the driver ambient changes."""
from pathlib import Path
import json
import subprocess
from importlib.util import spec_from_file_location,module_from_spec
import numpy as np

spec=spec_from_file_location('array8_corner_bench',Path(__file__).with_name('run.py'))
bench=module_from_spec(spec);spec.loader.exec_module(bench)
def run():
    model=bench.parent.INPUTS/'microled.spice'
    source=model.read_text()
    locked=source.replace('DLED anode cathode LED_SYNTHETIC\n','DLED anode cathode LED_SYNTHETIC temp=27\n')
    rows=[]
    for temperature in (-40,27,85):
        for lock in (False, True):
            folder=bench.OUT/'load-check'/f'{temperature}-{int(lock)}'
            folder.mkdir(parents=True,exist_ok=True)
            deck=folder/'load.spice'
            text='\n'.join(['Synthetic electrical emitter at 100 uA',f'.temp {temperature}',
                    '.param LED_IS=2.2725351141552272e-20',locked if lock else source,
                    'Idrive 0 a DC 100u','XLED a 0 microled','.control','set numdgt=16','op','wrdata vf.txt v(a)','quit','.endc','.end',''])
            deck.write_text(text)
            with (folder/'ngspice.log').open('w') as f: subprocess.run(['ngspice','-b',deck.name],cwd=folder,stdout=f,stderr=subprocess.STDOUT,check=True)
            data=float(np.loadtxt(folder/'vf.txt').ravel()[-1])
            rows.append(dict(ambient_C=temperature,emitter_fixed_27C=lock,Vf_V=data,
                             deck_sha256=bench.parent.sha(deck),result_sha256=bench.parent.sha(folder/'vf.txt')))
    values=[r['Vf_V'] for r in rows if r['emitter_fixed_27C']]
    assert np.ptp(values)<1e-8 and np.ptp([r['Vf_V'] for r in rows if not r['emitter_fixed_27C']])>.01
    bench.parent.save(bench.EV/'led-temperature-control.json',dict(rows=rows,source_sha256=bench.parent.sha(model)))
    print(rows)
if __name__=='__main__':run()
