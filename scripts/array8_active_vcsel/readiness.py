"""Deep-sleep DC initial conditions and analog base/tail readiness with continuous code zero."""
import numpy as np
from circuit import CORNERS,cell,master,follower,OUT,EV,simulate,dump

def deep(c):
    v=CORNERS[c][0];folder=OUT/('cold-start-'+c);hdr,body=cell(c,folder,'clamp')
    lines=[*hdr,*master(),*follower(),*body,*[f'V{x} {x} 0 {v}' for x in ('laser','vdd','ref','phy')],'Vset set 0 .15','Vreg reg 0 .3263157894736842',
           'Ven en 0 PWL(0 0 20n 0 21n 3.3)','Vslp slp 0 PWL(0 3.3 20n 3.3 21n 0)','Vdb db 0 3.3',
           'Xmaster gm1 gm2 ref set 0 master','Xl laser vdd ref phy set reg 0 db j 0 en slp gm1 gm2 lane']
    cols=['v(j)','i(v.xl.xdrv.vitail)','v(xl.xdrv.bctrl)','v(xl.xdrv.tctrl)','v(xl.vl)','v(xl.vset)']
    t,y,m=simulate(folder,lines,['tran .5n 12u 0 .5n'],cols,transient=True)
    q=1e3*y['v(j)'];tail=1e3*y['i(v.xl.xdrv.vitail)']
    passed=(abs(q/3-1)<=.01)&(abs(tail/4-1)<=.01)
    assert passed[-1]
    guard=float(t[np.flatnonzero(~passed)[-1]+1]*1e9-21)
    print(c,guard,min(q),max(q),'final tail',tail[-1],flush=True)
    return dict(**m,corner=c,guard_ns_when_both_1pct=guard,at_1049ns_mA=[float(np.interp(1070e-9,t,x)) for x in (q,tail)],at_4500ns_mA=[float(np.interp(4521e-9,t,x)) for x in (q,tail)])

if __name__=='__main__':
    dump(EV/'readiness.json',[deep(c) for c in CORNERS])
