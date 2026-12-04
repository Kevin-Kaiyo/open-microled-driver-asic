"""Build or recheck the canonical raw-evidence release from the four completed experiments."""
import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"scripts/backup"))
import release_bundle as bundle

TAG="array8-active-20261204"
TITLE="8×8 有源显示阵列、器件频响与 VCSEL 驱动验证 · 2026-12-04"
EV=ROOT/"evidence/array8-active"
OUT=ROOT/"build/array8-active-publication"
LANES=("layout","display","optics","vcsel")
PREFIX="array8-active-"


def select_stage(stage):
    """Set every path and release identity together before collecting raw files."""
    global TAG,TITLE,EV,OUT,LANES,PREFIX
    if stage=="array8-corners":
        TAG="array8-corners-20261204"
        TITLE="8×8 显示阵列最低灰阶的工艺角、局部失配与修正验证"
        EV=ROOT/"evidence/array8-corners"
        OUT=ROOT/"build/array8-corners-publication"
        LANES=("pvt","mismatch","scale","joint")
        PREFIX="array8-"
    elif stage=="array8-reference":
        TAG="array8-reference-20261204"
        TITLE="8×8 显示阵列参考误差预算与冷启动首帧验证"
        EV=ROOT/"evidence/array8-reference"
        OUT=ROOT/"build/array8-reference-publication"
        LANES=("budget","noise","start","control")
        PREFIX="array8-ref-"



def inputs(lane):
    source=ROOT/"build"/(PREFIX+lane)
    files=[]
    links={}
    for p in sorted(source.rglob("*")):
        key=str(p.relative_to(ROOT))
        if p.is_symlink():
            links[key]=str(p.resolve(strict=True).relative_to(ROOT))
        elif p.is_file():
            if p.name==".DS_Store" or p.match("preview-*.png") or "__pycache__" in p.parts or p.suffix in {".pyc",".vvp"}:
                continue
            if p.suffix in {".drc",".ngspice"} or "pdk" in p.parts:
                continue  # External rule/model material is resolved from its upstream lock.
            if p.suffix in {".tmp",".partial"}:
                # Diagnostic decks call wrdata directly and leave this filename after ngspice exits.
                log=p.parent/"ngspice.log"
                finished=(p.name=="run.tmp" and any(k.startswith("diagnostic-") for k in p.parts)
                          and log.is_file() and log.read_bytes().rstrip().endswith(b"ngspice-47 done"))
                if not finished:
                    raise ValueError(f"Unfinished solver file: {p}")
            files.append(key)
    assert files
    return files,links


def write_frozen(path, data):
    encoded=(json.dumps(data,ensure_ascii=False,indent=2)+"\n").encode()
    if path.exists() and encoded!=path.read_bytes():
        raise ValueError(f"Frozen manifest differs from current experiment: {path}")
    path.write_bytes(encoded)


def pack(lane):
    files,links=inputs(lane)
    assets=OUT/"assets"
    assets.mkdir(exist_ok=True,parents=True)
    local=OUT/(lane+".json")
    if local.exists():
        manifest=bundle.verify(local,assets)
        prior={f["path"]:f["sha256"] for a in manifest["assets"] for f in a["files"]}
        assert set(files)==set(prior)
        assert all(bundle.digest_file(ROOT/k)==v for k,v in prior.items())
    else:
        bundle.pack(dict(groups=[dict(name=lane,paths=files)]),TAG,assets,local,ROOT,target_bytes=64*1024**2)
        bundle.verify(local,assets)
    write_frozen(OUT/(lane+"-links.json"),links)


def combine():
    assets=[]
    links={}
    for lane in LANES:
        assets.extend(bundle.read_manifest(OUT/(lane+".json"))["assets"])
        links.update(json.loads((OUT/(lane+"-links.json")).read_text()))
    write_frozen(EV/"raw-manifest.json",dict(schema_version=1,tag=TAG,assets=assets))
    write_frozen(EV/"raw-links.json",links)
    bundle.verify(EV/"raw-manifest.json",OUT/"assets")
    print(f"{len(assets)} archives, {sum(len(a['files']) for a in assets)} members")


def rehearse_restore():
    receipt=json.loads((EV/"delivery.json").read_text())
    readback=OUT/"readback"/str(receipt["release_id"])
    manifest=readback/"raw-manifest.json"
    if bundle.digest_file(manifest)!=receipt["manifest_sha256"]:
        raise ValueError("Downloaded manifest differs from the delivery receipt")
    inventory=bundle.read_manifest(manifest)
    members=[item for asset in inventory["assets"] for item in asset["files"]]
    with TemporaryDirectory(dir=OUT) as dirname:
        dest=Path(dirname)
        bundle.restore(manifest,readback,dest)
        restored={str(p.relative_to(dest)) for p in dest.rglob("*") if p.is_file()}
        if restored!={m["path"] for m in members}:
            raise ValueError("Unexpected restored file inventory")
        for item in members:
            file=dest/item["path"]
            if file.stat().st_size!=item["size"] or bundle.digest_file(file)!=item["sha256"]:
                raise ValueError(f"Restored file differs: {file}")
    write_frozen(EV/"restore-check.json",dict(
        source_commit=receipt["source_commit"],release_id=receipt["release_id"],
        downloaded_manifest_sha256=receipt["manifest_sha256"],
        destination="empty temporary directory on the development host",
        restored_members=len(members),restored_bytes=sum(m["size"] for m in members),
        post_restore_sha256_matches=len(members),upstream_dependencies_reinstalled=False))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage",choices=["array8-active","array8-corners","array8-reference"],default="array8-active")
    parser.add_argument("group")
    args=parser.parse_args()
    select_stage(args.stage)
    if args.group not in (*LANES,"combine","restore-check"):
        parser.error("Choose a group in this stage, combine, or restore-check.")
    if args.group=="combine":
        combine()
    elif args.group=="restore-check":
        rehearse_restore()
    else:
        pack(args.group)
