"""Compute DC supply/return transfer on the extracted R3 mesh for the six PWM masks."""
import json
import re
import numpy as np

from run import EVIDENCE, MODEL, PATTERNS, ROOT, WORK, fixture


def base(net):
    return re.sub(r'\.[nt]\d+$','',net)


def transfer(edges,ground,taps):
    nodes=sorted({p for a,b,_ in edges for p in (a,b)}-{ground})
    index={n:i for i,n in enumerate(nodes)}
    g=np.zeros((len(nodes),len(nodes)))
    for a,b,ohm in edges:
        assert ohm>0
        for n,m in ((a,b),(b,a)):
            if n!=ground:
                g[index[n],index[n]]+=1/ohm
                if m!=ground:
                    g[index[n],index[m]]-=1/ohm
    drive=np.zeros((len(nodes),64)); ix=[index[t] for t in taps]
    drive[ix,np.arange(64)]=1.
    solution=np.linalg.solve(g,drive)
    residual=np.max(abs(g@solution-drive))
    z=solution[ix]
    assert residual<1e-7 and np.max(abs(z-z.T))<1e-9 and np.min(z)>-1e-9
    return z


def extract():
    attrs=json.loads((ROOT/'evidence/array8-active-layout/r3/pex.json').read_text())
    assert fixture.sha(MODEL)==attrs['exports'][MODEL.name]
    tokens=[s.split() for s in MODEL.read_text().splitlines() if s.startswith(('R','X'))]
    resist=[(t[1],t[2],float(t[3])) for t in tokens if t[0].startswith('R')]
    models=ROOT/'build/pwm-reference-v2/20261024/inputs/sm141064.ngspice'
    model=models.read_text()
    typical=re.search(r'^\.LIB res_typical\s*$(.*?)^\.ENDL',model,re.M|re.S|re.I)[1]
    sh=float(re.search(r'^\+rsh_rm3=([\d.]+)\s*$',typical,re.M)[1])
    rm3=re.search(r'^\.subckt rm3 .*?^\.ends rm3',model,re.I|re.S|re.M)[0]
    coeff=float(re.search(r'\br_tc1=([\d.eE+-]+)',rm3)[1])
    tnom=float(re.search(r'\br_tnom=([\d.eE+-]+)',rm3)[1])
    for k in ('r_dl','r_dw','r_vc1','r_vc2','r_tc2'):
        assert f'{k}=0\n' in rm3
    tagged=[t for t in tokens if 'rm3' in t]
    assert len(tagged)==65
    for t in tagged:
        dim=dict(v.split('=') for v in t[4:])
        l,w=[float(dim['r_'+d].removesuffix('u')) for d in ('length','width')]
        resist.append((t[1],t[2],l/w*sh*(1+coeff*(27-tnom))))
    high={'VARRAY',*[f'A{i}' for i in range(64)]}
    pos=[e for e in resist if base(e[0]) in high and base(e[1]) in high]
    neg=[e for e in resist if base(e[0]) in {'VSS','AGND'} and base(e[1]) in {'VSS','AGND'}]
    neg.append(('VSS','AGND',1.))  # Board-side package ground is 1 ohm to board common at DC.
    taps=[]
    for i in range(64):
        ds=[t for t in tokens if 'nfet_06v0' in t and {base(k) for k in t[1:5]}=={'VSS',f'G{i}',f'K{i}'}]
        assert len(ds)==1
        taps.append(next(n for n in (ds[0][1],ds[0][3]) if base(n)=='VSS'))
    return transfer(pos,'VARRAY',[f'A{i}' for i in range(64)]),transfer(neg,'AGND',taps),{
        'gds_sha256':attrs['gds_sha256'],'pex_sha256':fixture.sha(MODEL),'res_model_sha256':fixture.sha(models),
        'resistors_in_supply_and_return': [len(pos),len(neg)], 'return_package_ohm':1.,'supply_V':5.}


def main():
    pos,neg,source=extract()
    directory=ROOT/'build/array8-active-display/r3-steady-grid'
    source_trace=directory/'trace.txt.gz'
    ledger=json.loads((ROOT/'evidence/array8-active-display/r3-steady.json').read_text())
    assert fixture.sha(source_trace)==ledger['wave_sha256']
    data=np.loadtxt(source_trace)
    assert data.shape[1]==len(fixture.PROBES)+1 and fixture.PROBES[-1]=='v(a27)'
    delta=[]
    for i,name in enumerate(['off','full']+[f'row{r}' for r in range(8)]+[f'col{c}' for c in range(8)]):
        end=(i+1)*ledger['constant_window_us']*1e-6
        tail=data[(data[:,0]>end-6e-6)&(data[:,0]<end-.2e-6)]
        assert len(tail)>5
        predicted=tail[:,1:65]@pos[27]
        actual=5-tail[:,-1]
        delta.append((name,float(np.max(abs(predicted-actual))*1e6)))
    assert max(v for _,v in delta)<.01,delta
    source['transistor_reference_trace_sha256']=ledger['wave_sha256']
    res={}
    pixels=np.arange(64)
    masks={name:np.isin(pixels//8,rows) for name,rows in PATTERNS.items()}
    masks['half_row3_left']=(pixels//8==3)&(pixels%8<4)
    for group,active in masks.items():
        current=100e-6*active
        hp,lp=pos@current*1e3,neg@current*1e3
        res[group]=dict(center27_supply_drop_mV=float(hp[27]),center27_source_lift_mV=float(lp[27]),
                        worst_lit_headroom_loss_mV=float((hp+lp)[active].max()))
    WORK.mkdir(exist_ok=True,parents=True);EVIDENCE.mkdir(exist_ok=True,parents=True)
    for name,z in [('supply',pos),('return',neg)]:
        np.savetxt(WORK/f'{name}-transfer-ohm.csv',z,delimiter=',',fmt='%.12g')
    out=dict(source=source,nominal_injected_uA=100,groups=res,
             independent_A27_max_abs_residual_uV=dict(delta),
             scope='Resistive test with prescribed LED currents; excludes MOS feedback, non-LED currents and transient L/C.')
    (EVIDENCE/'rails.json').write_text(json.dumps(out,indent=2)+'\n')
    print(json.dumps(out['groups'],indent=1),max(v for _,v in delta))


if __name__=='__main__':
    main()
