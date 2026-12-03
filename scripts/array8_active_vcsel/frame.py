"""Re-solve complete native NRZ frames with the proposed physical setpoint receiver and sleep transistors."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import re
import numpy as np
from circuit import PARENT, OUT, EV, CORNERS, cell, master, follower, simulate, dump, sha
from threshold import old

def shifted_command(name, corner, masterdir, shift):
    src=(PARENT/corner/masterdir/'testbench.spice').read_text()
    found=re.search(r'^V'+name+r' (\w+) 0 PWL\((.*?)\)',src,flags=re.M|re.S)
    points=np.array([float(x) for x in found[2].replace('+',' ').split()]).reshape(-1,2)
    points[:,0]+=shift
    if shift>0:
        initial=0 if name=='D' else 3.3
        points=np.vstack(([0,initial],[shift-20e-12,initial],points))
    return [f'V{name} {found[1]} 0 PWL(', *['+'+' '.join(f'{s:.15g} {v:g}' for s,v in points[j:j+4]) for j in range(0,len(points),4)],'+)']

def frame(case,wake_from_dc,kind,*,maxstep_scale=1,guard_ns=1049,integration='trap',sync_guard=False):
    name=old.CASES[case]
    corner,base=name.split('/')
    data=json.loads((PARENT/name/'analysis.json').read_text())
    previous=data['pathways']['actual_graph_5GHzRX']
    desc=f'frame-{case}-{kind}-'+('wake' if wake_from_dc else 'run')+(f'-s{maxstep_scale:g}' if maxstep_scale!=1 else '')+(f'-guard{guard_ns}' if guard_ns!=1049 else '')
    if integration=='gear':desc+='-gear'
    if sync_guard:desc+='-sync'
    folder=OUT/desc
    src=PARENT/name
    header,body=cell(corner,folder,kind)
    v=CORNERS[corner][0]
    wake0=20e-9
    shift=wake0+(guard_ns+1)*1e-9 if wake_from_dc else 0.
    en=f'PWL(0 0 {wake0} 0 {wake0+1e-9} 3.3)' if wake_from_dc else '3.3'
    sl=f'PWL(0 3.3 {wake0} 3.3 {wake0+1e-9} 0)' if wake_from_dc else '0'
    lines=[*header,*master(),*follower(),*body,*[f'V{x} {x} 0 {v}' for x in ('laser','vdd','ref','phy')],
           'Vset set 0 .15','Vreg reg 0 .3263157894736842',f'Ven en 0 {en}',f'Vslp slp 0 {sl}',
           'Vmaster ref mref 0','Xmaster gm1 gm2 mref set 0 master','Xl laser vdd ref phy set reg d_cmd db_cmd j 0 en slp gm1 gm2 lane',
           *shifted_command('D',corner,base,shift),*shifted_command('DB',corner,base,shift)]
    if integration=='gear':lines+=['.options method=gear maxord=2']
    man=json.loads((src/'manifest.json').read_text())
    bits=np.array(json.loads((src/'stimulus.json').read_text())['bits'])
    duration=man['end_s'];ui=duration/len(bits);end=duration+shift;step=ui/(40*maxstep_scale)
    ports=['laser','vdd','ref','phy','set','reg','d','db','en','slp']
    ycols=['v(j)','v(d_cmd)','v(db_cmd)','v(en)','v(slp)','v(xl.vl)','v(xl.vset)','i(vmaster)']+[f'i(v{s})' for s in ports]
    # The verified shared-library callback imposes the same per-data cap as the
    # reference CLI; only the slowly varying analog-only guard has a larger allowed step.
    maxstep=step
    if sync_guard:maxstep=.5e-9
    t,y,r=simulate(folder,lines,[f'tran {step:.15g} {end:.15g} 0 {maxstep:.15g}'],ycols,transient=True,variable_step=(shift,step) if sync_guard else None)
    if sync_guard:
        assert np.max(np.diff(t[t>=shift]))<=step*(1+1e-5)
    assert abs(t[-1]-end)<1e-17
    ui_t=np.linspace(0.,duration,len(bits)*old.S+1)
    cur=np.interp(ui_t+shift,t,y['v(j)'])
    p0,p1=old.emitter.static_power([.003,.007])
    eq=25+75*(old.emitter.optical_power(ui_t,cur)-p0)/(p1-p0)
    wave=old.orig.one_pole(ui_t,eq,5e9)
    dp=previous['delay_UI']
    rec=old.score(ui_t,wave,bits,dp,ui,duration)
    valid=t>shift
    tt=np.r_[shift,t[valid]]
    def crop(x):return np.r_[np.interp(shift,t,x),x[valid]]
    vs=[v,v,v,v,.15,.3263157894736842,y['v(d_cmd)'],y['v(db_cmd)'],y['v(en)'],y['v(slp)']]
    energy={s:float(np.trapezoid(np.maximum(crop(-y[f'i(v{s})']*volts),0),tt)*1e12/4096) for s,volts in zip(ports,vs)}
    emaster=float(np.trapezoid(crop(y['i(vmaster)']*v),tt)*1e12/4096)
    result=dict(**r,parent_wave_sha=man.get('waveform_sha256') or data['waveform']['sha256'],corner=corner,rate_Gbps=data['net_Gbps'],wake=wake_from_dc,
            gate_guard_ns=(shift-wake0-1e-9)*1e9 if wake_from_dc else 0.,current_at_frame_start_mA=cur[0]*1000,
            current_start_peak_mA=float(y['v(j)'][t<=shift].max()*1000) if shift else None,frozen_delay_UI=dp,source_pJ_per_attempted_bit=energy,
            source_positive_pJ=sum(energy.values()),master_pJ=emaster,score=rec)
    dump(EV/(desc+'.json'),result)
    print(desc,rec,'pJ',result['source_positive_pJ'],'master',emaster,flush=True)
    return result

if __name__=='__main__':
    with ThreadPoolExecutor(max_workers=2) as p:
        rows=list(p.map(lambda x:frame(*x), [('SS6.4',True,'clamp'),('TT8.8',True,'clamp'),('SS6.4',False,'clamp'),('SS6.4-holdout',True,'clamp'),('SS8.8',True,'clamp')]))
    try:
        frame('SS6.4',True,'clamp',guard_ns=0)
    except RuntimeError as e:
        if 'imestep too small' not in str(e):raise
    frame('SS6.4',True,'clamp',guard_ns=0,integration='gear')
