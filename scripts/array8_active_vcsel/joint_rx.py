"""Score native post-wake TX frames with the same coupled optics and previously chosen DAC codes."""
import argparse
import gzip
import json
import numpy as np
from circuit import OUT, EV, PARENT, dump
from threshold import old, optics

def native(name, suffix=''):
    folder=OUT/f'frame-{name}-clamp-wake{suffix}'
    meta=json.loads((EV/(folder.name+'.json')).read_text())
    source=PARENT/old.CASES[name]
    manifest=json.loads((source/'manifest.json').read_text());bits=np.array(json.loads((source/'stimulus.json').read_text())['bits'])
    with gzip.open(folder/'trace.dat.gz','rt') as f:
        cols=f.readline().split();a=np.loadtxt(f,usecols=(0,cols.index('v(j)')))
    duration=manifest['end_s'];ui=duration/len(bits)
    times=np.linspace(0,duration,len(bits)*old.S+1)
    current=np.interp(times+(meta['gate_guard_ns']+21)*1e-9,*a.T)
    p0,p1=old.emitter.static_power([.003,.007])
    y=old.orig.one_pole(times,25+75*(old.emitter.optical_power(times,current)-p0)/(p1-p0),5e9)
    src={'frozen_delay_UI':meta['frozen_delay_UI'],'optical_normalization_zero_power_uAeq':25.-75.*p0/(p1-p0),'waveform':{'sha256':meta['trace']}}
    return src,times,bits,y,ui

def main():
    dacs=json.loads((EV/'dac.json').read_text());prior=json.loads((EV/'rx.json').read_text())
    results={}
    for name,corner in [('SS6.4','sshotlow'),('SS6.4-holdout','sshotlow'),('TT8.8','tt25'),('SS8.8','sshotlow')]:
        dac=[r for r in dacs if r['corner']==corner and r['Rsegment_ohm']==1000]
        codes=prior['SS6.4' if 'holdout' in name else name]['training_codes']
        results[name]=optics(name,dac,codes,from_native=native(name),suffix='-actual-wake')
        dump(EV/'rx-actual-wake.json',results)
    extended={}
    for name in ('SS6.4','SS6.4-holdout'):
        dac=[r for r in dacs if r['corner']=='sshotlow' and r['Rsegment_ohm']==1000]
        extended[name]=optics(name,dac,prior['SS6.4']['training_codes'],from_native=native(name,'-guard4500-sync'),suffix='-guard4500-frozen')
    dump(EV/'rx-extended-guard.json',extended)

if __name__=='__main__':main()
