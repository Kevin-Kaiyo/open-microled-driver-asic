"""Toggle both current servos, then measure idle power and the return to the prior parked operating point."""
from concurrent.futures import ThreadPoolExecutor
from itertools import product
import numpy as np
from circuit import OUT, EV, ROOT, CORNERS, head, cell, master, follower, simulate, dump

def wake(corner, kind, *, tightened=False, quiet_data=False):
    folder=OUT/(f'wake-{corner}-{kind}'+('-fine' if tightened else '')+('-quiet-data' if quiet_data else ''))
    hdr,body=cell(corner,folder,kind)
    v=CORNERS[corner][0]
    lines=[*hdr,*master(),*follower(),*body,*[f'V{x} {x} 0 {v}' for x in ('laser','vdd','ref','phy')],
           'Vset set 0 .15','Vreg reg 0 .3263157894736842',('Vd d 0 PWL(0 0 205n 0 206n 3.3 2190n 3.3 2191n 0)' if quiet_data else 'Vd d 0 0'),'Vdb db 0 3.3',
           'Ven en 0 PWL(0 3.3 200n 3.3 201n 0 2200n 0 2201n 3.3)',
           'Vslp slp 0 PWL(0 0 200n 0 201n 3.3 2200n 3.3 2201n 0)',
           'Xmaster gm1 gm2 ref set 0 master','Xl laser vdd ref phy set reg d db j 0 en slp gm1 gm2 lane']
    cols=['v(j)','v(xl.vset)','v(xl.vl)','v(xl.out)','v(xl.xdrv.bctrl)','v(xl.xdrv.tctrl)','v(en)','v(slp)','v(d)']
    ports=['laser','vdd','ref','phy','set','reg','d','db','en','slp']
    cols.extend(f'i(v{s})' for s in ports)
    t,y,r=simulate(folder,lines,['tran '+('0.1n 8.2u 0 .1n' if tightened else '.5n 8.2u 0 .5n')],cols,transient=True)
    ts=t*1e9; current=y['v(j)']*1e3
    assert ts[-1]>8199
    def seg(a,b):return (ts>=a)&(ts<=b)
    voltages=[v,v,v,v,.15,.3263157894736842,y['v(d)'],3.3,y['v(en)'],y['v(slp)']]
    powers=[-y[f'i(v{s})']*vv for s,vv in zip(ports,voltages)]
    p=np.sum([np.maximum(z,0.) for z in powers],axis=0)
    def avg(x,a,b):
        mask=seg(a,b)
        return float(np.trapezoid(x[mask],t[mask])/(t[mask][-1]-t[mask][0]))
    def remain(x, start,end, predicate):
        mask=np.flatnonzero(seg(start,end))
        bad=mask[~predicate(x[mask])]
        if len(bad)==len(mask) or (len(bad) and bad[-1]==mask[-1]):return None
        return float(ts[bad[-1]+1]-start if len(bad) else 0.)
    i0=avg(current,50,185)
    before=avg(p,50,185)*1e3; standby=avg(p,2000,2180)*1e3
    meta=dict(**r,corner=corner,mode=kind,quiet_data=quiet_data,before_mA=i0,before_mW=before,idle_mW=standby,
              steady_idle_uA=avg(current,2000,2180)*1000,turnoff_below_1uA_ns=remain(current,201,2199,lambda x:abs(x)<=.001),
              wake_within_1pct_of_3mA_ns=remain(current,2201,8199,lambda x:abs(x/3.-1)<=.01),
              wake_peak_mA=float(current[seg(2201,8199)].max()),wake_min_mA=float(current[seg(2201,8199)].min()),
              wake_min_VL_V=float(y['v(xl.vl)'][seg(2201,8199)].min()),end_mA=float(current[-1]),
              source_energy_full_nJ=float(np.trapezoid(p,t)*1e9),port_idle_mW={port:avg(z,2000,2180)*1000 for port,z in zip(ports,powers)})
    if corner=='sshotlow' and not tightened and not quiet_data:
        new=np.unique(np.r_[np.arange(0,8201,5),np.arange(197,222,.05),np.arange(2197,2300,.1)])
        dump(OUT/f'wake-detail-{kind}.json',dict(t_ns=new.tolist(),i_mA=np.interp(new,ts,current).tolist(),p_mW=np.interp(new,ts,p*1e3).tolist(),vset_V=np.interp(new,ts,y['v(xl.vset)']).tolist()))
    print(folder.name,i0,meta['steady_idle_uA'],meta['turnoff_below_1uA_ns'],meta['wake_within_1pct_of_3mA_ns'],meta['wake_peak_mA'],before,standby,flush=True)
    return meta

def main():
    with ThreadPoolExecutor(max_workers=3) as pool:
        rows=list(pool.map(lambda x:wake(*x),product(CORNERS,['sleep','clamp','slew'])))
    for kind in ('clamp','slew'):
        rows.append(wake('sshotlow',kind,tightened=True))
    rows.extend(wake(c,'clamp',quiet_data=True) for c in CORNERS)
    dump(EV/'wake.json',rows)

if __name__=='__main__':
    main()
