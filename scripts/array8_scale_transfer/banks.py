"""Recheck code 1 for 64 R3 pixels with four columns per phase, and matched DC groups."""
import argparse
import re

from run import MODEL, WORK, fixture, solve_transient

NAMES=[f'r{r}_b{b}' for r in range(8) for b in range(2)]
HOLD=36


def case(mode):
    folders={'coarse':'banks-100ns','fine':'banks-50ns','dc':'banks-steady'}
    folder=WORK/folders[mode]
    folder.mkdir(parents=True,exist_ok=True)
    timing=mode!='dc'
    step={'coarse':100,'fine':50,'dc':350}[mode]
    offsets=[(k//8)*32 + (k%8//4)*16 for k in range(64)]
    ports=fixture.expected_ports(MODEL)
    text=fixture.deck(folder,MODEL,fixture.FULL,'stagger',step,ports,offsets,True,False)
    if timing:
        end=514
    else:
        end=HOLD*17
        lines=[]
        for line in text.splitlines():
            m=re.match(r'^VCMD(\d+) ',line)
            if m:
                k=int(m[1]); ix=k//8*2+k%8//4
                t0=(ix+1)*HOLD; t1=t0+HOLD-.01
                points=f'0 0 {t0}u 0 {t0+.01:.2f}u 3.3 {t1:.2f}u 3.3 {t1+.01:.2f}u 0'
                line=f'VCMD{k} d{k} 0 PWL({points})'
            if line.startswith('tran '): line=f'tran 100n {end}u 0 {step}n'
            lines.append(line)
        text='\n'.join(lines)+'\n'
    solve_transient(folder, text, step, end)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=['dc','coarse','fine'])
    case(p.parse_args().mode)
