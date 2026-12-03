"""Independent full-device DRC from the pinned GF180-D main rule deck in the frozen container."""
import json, os, subprocess, xml.etree.ElementTree as ET
from build_layout import ROOT,RUN,SRC,TOP,PDK,REV,sha

def main():
    guest=ROOT
    mapping=ROOT/'build/physical-flow/storage-mount.json'
    if mapping.is_file():
        data=json.loads(mapping.read_text())
        assert data['host_root']==str(ROOT)
        from pathlib import Path
        guest=Path(data['guest_root'])
    image='ghcr.io/librelane/librelane@sha256:f91b21d75f79871f9ccf37451020b5d2f7b3236881a997ff709c561e8280a30f'
    pdk=PDK/'gf180mcuD/libs.tech/klayout/tech/drc'
    gds=SRC/(TOP+'.gds')
    args=['limactl','shell','--workdir',str(guest),'asic','nerdctl','run','--rm','-v',f'{guest}:{ROOT}','-w',str(RUN),'-e','QT_QPA_PLATFORM=offscreen','-e',f'PYTHONPATH={ROOT}/build/physical-flow/linux-python','-e',f'PDK_ROOT={PDK}',image,'python3',str(pdk/'run_drc.py'),f'--path={gds}','--variant=D',f'--topcell={TOP}','--mp=1','--thr=4',f'--run_dir={RUN}/klayout']
    env=os.environ|{'LIMA_HOME':str(ROOT/'build/physical-flow/lima')}
    with (RUN/'klayout.log').open('w') as out:
        status=subprocess.run(args,env=env,stdout=out,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL).returncode
    xml=RUN/'klayout'/(TOP+'_main.lyrdb')
    items=ET.parse(xml).findall('.//item')
    counts={}
    for item in items:
        name=item.findtext('category')
        counts[name]=counts.get(name,0)+1
    r=dict(process_status=status,count=len(items),categories=counts,container=image,rule_sha256=sha(pdk/'gf180mcu.drc'),gds_sha256=sha(gds),report_sha256=sha(xml))
    print(r,flush=True)
    (RUN/'klayout-result.json').write_text(json.dumps(r,indent=2)+'\n')
    if REV=='r2':
        assert items and set(counts)=={"'V4.2b'","'V3.2b'"}
    else:
        assert not items and status==0

if __name__=='__main__':
    main()
