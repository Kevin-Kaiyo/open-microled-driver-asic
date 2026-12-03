"""Switch 63 real drivers on the common master and GDS rails while a continuous high victim stays enabled."""
import argparse
import numpy as np
from circuit import OUT,EV,cell,master,follower,supplies,row_network,simulate,dump

def run(skew, step=2., integration='trap', distributed=False, tile_contact=0, compensation_pF=5.):
    corner='sshotlow';folder=OUT/(f'tile-wake-skew{skew}-step{step:g}'+('-gear' if integration=='gear' else '')+('-finite' if distributed else '')+(f'-tap{tile_contact}' if tile_contact else '')+(f'-cc{compensation_pF:g}p' if compensation_pF!=5 else ''))
    hdr,body=cell(corner,folder,'clamp')
    if compensation_pF!=5:
        body=[line.replace(' CC=5e-12 ',f' CC={compensation_pF:g}p ') for line in body]
        assert any(f'CC={compensation_pF:g}p ' in line for line in body)
    rails,hi,lo=row_network(.1)
    deck=[*hdr,*master(),*follower(),*body,*supplies(corner),
          'Xmaster gm1 gm2 ref set 0 master',*rails]
    if tile_contact:
        for i in range(64):
            if (tile_contact==-1 and i==27) or (tile_contact>0 and i//8%tile_contact==0 and i%8%tile_contact==0):
                deck.extend([f'Rtaph{i} laser {hi[i]} .2',f'Rtapl{i} return {lo[i]} .2'])
    ports=['laser','vdd','ref','phy','set','reg','logic']
    voltages=[3.135]*4+[.15,.3263157894736842,3.3]
    rise=5 if distributed else 1
    for r in range(8):
        t0=200+skew*r;t1=1800+skew*r
        for name,v0 in [('en',3.3),('slp',0.)]:
            v1=3.3-v0
            port=f'{name}{r}'
            deck.append(f'V{port} {port} 0 PWL(0 {v0} {t0}n {v0} {t0+rise}n {v1} {t1}n {v1} {t1+rise}n {v0})')
            ports.append(port);voltages.append(port)
    for i in range(64):
        cmd='one 0' if i==27 or (i//8+i%8)%2 else '0 one'
        sen='one 0' if i==27 else f'en{i//8} slp{i//8}'
        if distributed:
            for pin,board in zip(('e','s'),sen.split()):
                deck.extend([f'Rg{pin}{i} {board} {pin}loc{i} 150', f'Cg{pin}{i} {pin}loc{i} {lo[i]} .25p'])
            sen=f'eloc{i} sloc{i}'
        deck.append(f'Xl{i} {hi[i]} vdd ref phy set reg {cmd} j{i} {lo[i]} {sen} gm1 gm2 lane')
    if integration=='gear':deck+=['.options method=gear maxord=2']
    if distributed:deck+=['.options reltol=1e-4 vntol=1e-6 abstol=1e-10 chgtol=1e-15']
    end=3800+skew*7
    cols=['v(xl27.vset)','v(xl27.vregset)','v(xl27.vl)','v(xl27.xdrv.sbase)','v(xl27.xdrv.stail)','v(gm1)','v(gm2)']+[f'v(j{i})' for i in range(64)]+[f'v({k})' for k in dict.fromkeys([hi[27],lo[27],*[v for v in voltages if isinstance(v,str)]])]+[f'i(v{s})' for s in ports]
    t,y,m=simulate(folder,deck,[f'tran {step:g}n {end}n 0 {step:g}n'],cols,transient=True)
    ns=t*1e9
    assert abs(ns[-1]-end)<.0001
    curr=np.array([y[f'v(j{i})']*1000 for i in range(64)])
    p=sum(np.maximum(-y[f'i(v{s})']*(y[f'v({v})'] if isinstance(v,str) else v),0) for s,v in zip(ports,voltages))*1000
    before=ns<190;sleep=(ns>1650)&(ns<1799);rising=ns>(1801+skew*7);final=ns>end-80
    c=curr[27];peers=np.delete(curr,27,axis=0)
    med=lambda z,mask:float(np.median(z[mask]))
    result=dict(**m,skew_per_row_ns=skew,step_ns=step,distributed_control_RC=distributed,extra_point_feed_spacing=tile_contact,servo_compensation_pF=compensation_pF,edge_ns=rise,contact_ohm=.1,continuously_enabled_index=27,
                before_mA=med(c,before),slept_mA=med(c,sleep),min_victim_mA=float(c.min()),max_victim_mA=float(c.max()),
                stable_tile_mW=med(p,before),idle63_tile_mW=med(p,sleep),max_peak_driver_mA=float(curr.max()),
                peer_max_absolute_idle_uA=float(np.abs(peers[:,sleep]).max()*1000),
                final_victim_mA=med(c,final),total_J=float(np.trapezoid(p*.001,t)),
                victim_exceeds_1pct=bool(np.any(abs(c/7.-1)>.01)),
                final_max_peer_current_error_pct=float(100*np.max(abs(np.median(curr[:,final],axis=1)/(3+4*((np.indices((8,8)).sum(axis=0)%2).flatten()|(np.arange(64)==27)))-1))))
    dump(EV/(folder.name+'.json'),result)
    print(result,flush=True)
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--skew-ns',type=int,default=0);p.add_argument('--step-ns',type=float,default=2.)
    p.add_argument('--integration',choices=['trap','gear'],default='trap')
    p.add_argument('--distributed',action='store_true')
    p.add_argument('--tile-contact',type=int,choices=[-1,0,1,2],default=0)
    p.add_argument('--servo-cc-pf',type=float,default=5.)
    a=p.parse_args();run(a.skew_ns,a.step_ns,a.integration,a.distributed,a.tile_contact,a.servo_cc_pf)
