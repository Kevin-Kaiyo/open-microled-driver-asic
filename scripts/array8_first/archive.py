"""Freeze new array experiments only; upstream GF180 models and frozen waveforms are restored separately."""
import argparse
import json
import os
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scripts/backup'))
import release_bundle as bundle

TAG='array8-first-20261203'
LANES=('display','layout','microled','vcsel')
EV=ROOT/'evidence/array8-first'
OUT=ROOT/'build/array8-publishing/release'
PARENT_INPUTS='build/driver-ab-20261118/b_final/unit6-r260-n4ff36/inputs'


def emit(path,data):
    content=json.dumps(data,indent=2,ensure_ascii=False)+'\n'
    if path.is_file() and path.read_text()!=content:
        raise ValueError(f'Previously frozen manifest differs: {path}')
    path.write_text(content)


def collect(lane):
    paths,links=[],{}
    if lane=='display':
        indexdir=ROOT/'evidence/array8-display'
        keep={r['path'] for file in ('raw-index.json','gds-raw-index.json') for r in json.loads((indexdir/file).read_text())}
        root=ROOT/'build/array8-display'
        diagnostics=[p for d in ('diagnostic-inactive-reference','diagnostic-return-issue') for p in (root/d).rglob('*') if p.is_file()]
        keep.update(str(p.relative_to(ROOT)) for p in [*diagnostics,*root.glob('run-*.log')])
        assert all((ROOT/k).is_file() and not (ROOT/k).is_symlink() for k in keep)
        return dict(name=lane,paths=sorted(keep)),links
    for f in sorted((ROOT/'build'/('array8-'+lane)).rglob('*')):
        name=str(f.relative_to(ROOT))
        if f.is_symlink():
            target=str(f.resolve(strict=True).relative_to(ROOT))
            if target!=PARENT_INPUTS:
                raise ValueError(f'Unexpected symlink: {name} to {target}')
            links[name]=target
        elif f.is_file() and f.name not in ('.DS_Store','array.vvp','partial.json') and f.suffix not in ('.pyc','.vvp'):
            if f.suffix=='.ngspice' or 'pdk' in f.parts or '.tmp.' in f.name:
                raise ValueError(f'Unexpected temporary or PDK file: {name}')
            paths.append(name)
    assert paths
    return dict(name=lane,paths=paths),links


def pack(lane):
    group,links=collect(lane)
    assets=OUT/'assets'
    assets.mkdir(parents=True,exist_ok=True)
    local=OUT/(lane+'.json')
    if local.exists():
        manifest=bundle.verify(local,assets)
        records={f['path']:f for a in manifest['assets'] for f in a['files']}
        assert set(group['paths'])==records.keys()
        assert all(bundle.digest_file(ROOT/p)==r['sha256'] for p,r in records.items())
    else:
        bundle.pack({'groups':[group]},TAG,assets,local,ROOT,target_bytes=64*1024**2)
        bundle.verify(local,assets)
    emit(OUT/(lane+'-links.json'),links)


def combine():
    assets=[]; links={}
    for lane in LANES:
        raw=bundle.read_manifest(OUT/(lane+'.json'))['assets']
        assets.extend(raw)
        links.update(json.loads((OUT/(lane+'-links.json')).read_text()))
    emit(EV/'raw-manifest.json',dict(schema_version=1,tag=TAG,assets=assets))
    emit(EV/'raw-links.json',links)
    complete=bundle.verify(EV/'raw-manifest.json',OUT/'assets')
    print(len(complete['assets']),'volumes,',sum(len(a['files']) for a in assets),'files')


def restore_links():
    for key,value in json.loads((EV/'raw-links.json').read_text()).items():
        rel=Path(key)
        if not rel.parts[:2]==('build','array8-microled') or rel.name!='inputs' or '..' in rel.parts or value!=PARENT_INPUTS:
            raise ValueError(f'Invalid link manifest: {key}')
        p=ROOT/rel
        p.parent.resolve(strict=True).relative_to((ROOT/'build/array8-microled').resolve(strict=True))
        dst=(ROOT/value).resolve(strict=True)
        if p.is_symlink():
            assert p.resolve(strict=True)==dst
        else:
            p.symlink_to(os.path.relpath(dst,p.parent),target_is_directory=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    subs=parser.add_subparsers(dest='action',required=True)
    subs.add_parser('pack').add_argument('lane',choices=LANES)
    subs.add_parser('combine')
    subs.add_parser('restore-links')
    args=parser.parse_args()
    if args.action=='pack':
        pack(args.lane)
    elif args.action=='combine':
        combine()
    else:
        restore_links()
