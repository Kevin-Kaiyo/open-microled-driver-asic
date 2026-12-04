"""Verify, publish and independently read back the 8×8 research archives.

Run archive.py pack/combine before committing the scientific milestone. Supply that
published commit here. --pack also checks/rebuilds local volumes from restored
experiments. Re-running uses validated downloads and never overwrites remote assets.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import time

import archive
import importlib.util

ROOT, TAG, WORK = archive.ROOT, archive.TAG, archive.OUT
REPO = 'Kevin-Kaiyo/open-microled-driver-asic'
TITLE = '8×8 发光阵列驱动实验 · 2026-12-03'
REPORT = ROOT/'docs/research/array8-first'
MANIFEST = archive.EV/'raw-manifest.json'
RECEIPT = archive.EV/'delivery.json'
SOURCE_FILES = (MANIFEST, archive.EV/'raw-links.json',
                ROOT/'docs/research/array8-first/index.html',
                ROOT/'docs/research/array8-first/reproduce.html',
                ROOT/'docs/research/array8-first/technical-report.pdf')


class Conflict(ValueError):
    """Immutable evidence or release identity differs. Retrying cannot repair it."""


def cmd(args, *, timeout=120):
    return subprocess.run(args, cwd=ROOT, check=True, capture_output=True, timeout=timeout).stdout


def api(location):
    return json.loads(cmd(['gh','api',f'repos/{REPO}/{location}']))


def paged(location):
    pages = json.loads(cmd(['gh','api','--paginate','--slurp',f'repos/{REPO}/{location}?per_page=100']))
    return [item for page in pages for item in page]


def retry(action, attempts, label):
    for i in range(attempts):
        try:
            return action()
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, TimeoutError) as error:
            if i+1==attempts:
                if isinstance(error,subprocess.CalledProcessError):
                    detail=(error.stderr or b'').decode(errors='replace')[-500:]
                    raise RuntimeError(f'{label}: {detail}') from error
                raise
            print(f'Retrying {label} ({i+1}/{attempts})',flush=True)
            time.sleep(min(15,2**i))


def expected_identity(check, message):
    if not check:
        raise Conflict(message)


def find_release():
    rows=[r for r in paged('releases') if r['tag_name']==TAG]
    expected_identity(len(rows)<=1,'Ambiguous release tag')
    return rows[0] if rows else None


def preexisting_tag(commit):
    # An existing tag takes precedence over the draft target at GitHub publication.
    tagref='refs/tags/'+TAG
    lines=cmd(['git','ls-remote','https://github.com/'+REPO+'.git',tagref,tagref+'^{}']).decode().splitlines()
    refs={ref:sha for sha,ref in (line.split() for line in lines)}
    if refs:
        expected_identity(refs.get(tagref+'^{}',refs.get(tagref))==commit,'Existing Git tag belongs to another commit')


def read_public_tag(commit):
    ref=api('git/ref/tags/'+TAG)['object']
    if ref['type']=='tag':
        ref=api('git/tags/'+ref['sha'])['object']
    expected_identity(ref['type']=='commit' and ref['sha']==commit,
                      f'Public tag differs from scientific commit {commit}')


def check_release(release, commit):
    expected_identity(release['tag_name']==TAG,'Unexpected release tag')
    if release['draft']:
        expected_identity(release['target_commitish']==commit,'Draft targets a different revision')
    else:
        read_public_tag(commit)
    return release


def obtain_release(commit):
    item=find_release()
    if item is None:
        notes=(f'{TITLE}。科学提交 {commit}。'
               f' 下载 raw-manifest.json 和全部 tar.gz 后，使用对应提交中的 scripts/backup/release_bundle.py verify 校验归档。'
               f' [复现说明](https://github.com/{REPO}/blob/{commit}/{REPORT.relative_to(ROOT)}/reproduce.md)')
        preexisting_tag(commit)
        cmd(['gh','release','create',TAG,'--repo',REPO,'--draft','--target',commit,
             '--title',TITLE,'--notes',notes])
        item=find_release()
    if item is None:
        raise TimeoutError('Created draft not yet visible')
    return check_release(item,commit)


def verified_asset(remote,size,sha):
    if remote['state']!='uploaded':
        raise TimeoutError(f"Asset still pending: {remote['name']}")
    expected_identity(remote['size']==size and remote.get('digest')=='sha256:'+sha,
                      f"Remote asset conflicts with local size/hash: {remote['name']}")
    return remote


def public_hash(url,expected,timeout):
    with TemporaryDirectory(dir=WORK) as tmp:
        target=Path(tmp)/'public-download'
        cmd(['curl','--disable','--fail','--silent','--show-error','--location','--proto','=https',
             '--proto-redir','=https','--max-time',str(timeout),'--output',str(target),url],timeout=timeout+15)
        result=archive.bundle.digest_file(target)
        if result!=expected:
            raise Conflict(f'Independent public download hash differs: {url}')
        return result


def git_source_checks(commit,attempts,timeout):
    # A published receipt commit may already have advanced main after the scientific commit.
    comparison=retry(lambda: api(f'compare/{commit}...main'),attempts,'remote science ancestry')
    expected_identity(comparison['merge_base_commit']['sha']==commit,'Scientific commit is not on remote main')
    results=[]
    for path in SOURCE_FILES:
        relative=path.relative_to(ROOT).as_posix()
        sha=hashlib.sha256(cmd(['git','show',commit+':'+relative])).hexdigest()
        expected_identity(sha==archive.bundle.digest_file(path),f'Worktree differs from scientific commit: {relative}')
        retry(lambda:public_hash(f'https://raw.githubusercontent.com/{REPO}/{commit}/{relative}',sha,timeout),
              attempts,'public source '+relative)
        results.append({'path':relative,'sha256':sha})
    return results


def inventory(release_id):
    rows=paged(f'releases/{release_id}/assets')
    by_name={r['name']:r for r in rows}
    expected_identity(len(by_name)==len(rows),'Duplicate remote asset names')
    return by_name


def fetch(asset,size,sha,readback,timeout):
    """Each cache entry belongs to this release and this exact GitHub asset ID."""
    dest=readback/asset['name']
    record=readback/(asset['name']+'.receipt.json')
    identity={'id':asset['id'],'name':asset['name'],'sha256':sha,'bytes':size}
    if record.exists():
        expected_identity(json.loads(record.read_bytes())==identity,'Previous readback ID or identity differs')
    if dest.exists():
        expected_identity(not dest.is_symlink() and dest.stat().st_size==size and archive.bundle.digest_file(dest)==sha,
                          f'Existing readback differs: {dest.name}')
        if record.exists():
            return identity
    with TemporaryDirectory(dir=readback) as tmp:
        download=Path(tmp)/asset['name']
        with download.open('wb') as stream:
            subprocess.run(['gh','api','-H','Accept: application/octet-stream',
                            f"repos/{REPO}/releases/assets/{asset['id']}?readback={time.time_ns()}"],
                           cwd=ROOT,check=True,stdout=stream,stderr=subprocess.PIPE,timeout=timeout)
        expected_identity(download.stat().st_size==size and archive.bundle.digest_file(download)==sha,
                          f'Independent download differs: {asset["name"]}')
        if not dest.exists():
            os.link(download,dest)
        if not record.exists():
            proof=Path(tmp)/'proof.json'
            proof.write_text(json.dumps(identity,sort_keys=True)+'\n')
            os.link(proof,record)
    return identity


def main(args):
    commit=args.science_commit
    expected_identity(re.fullmatch('[a-f0-9]{40}',commit) is not None,'Use the full Git commit SHA')
    if args.pack:
        for lane in archive.LANES:
            archive.pack(lane)
        archive.combine()
    local=archive.bundle.verify(MANIFEST,WORK/'assets')
    expected_identity(local['tag']==TAG,'Unexpected canonical manifest tag')
    mhash=archive.bundle.digest_file(MANIFEST)
    items={a['name']:(WORK/'assets'/a['name'],a['size'],a['sha256']) for a in local['assets']}
    items[MANIFEST.name]=(MANIFEST,MANIFEST.stat().st_size,mhash)
    print(f"Local data verified, {len(local['assets'])} volumes",flush=True)
    sources=git_source_checks(commit,args.attempts,args.timeout)
    release=retry(lambda:obtain_release(commit),args.attempts,'draft discovery')
    rid=release['id']
    readback=WORK/'readback'/str(rid)
    readback.mkdir(parents=True,exist_ok=True)

    def restricted_inventory():
        found=inventory(rid)
        expected_identity(not (set(found)-items.keys()),'Draft contains assets outside the manifest')
        return found
    initial=retry(restricted_inventory,args.attempts,'initial inventory')
    for name,row in initial.items():
        if row['state']=='uploaded':
            verified_asset(row,*items[name][1:])
    if not release['draft']:
        expected_identity(set(items)==set(initial),'Published release is missing expected assets')

    def deliver(name):
        source,size,sha=items[name]
        def transfer():
            row=restricted_inventory().get(name)
            if row is None:
                expected_identity(check_release(api(f'releases/{rid}'),commit)['draft'],
                                  f'Asset missing from already published release: {name}')
                cmd(['gh','release','upload',TAG,str(source),'--repo',REPO],timeout=args.timeout)
                row=restricted_inventory().get(name)
            if row is None:
                raise TimeoutError('Waiting for uploaded asset')
            return fetch(verified_asset(row,size,sha),size,sha,readback,args.timeout)
        identity=retry(transfer,args.attempts,name)
        print('READBACK VERIFIED '+name,flush=True)
        return identity

    with ThreadPoolExecutor(args.jobs) as pool:
        physical=sorted(pool.map(deliver,items),key=lambda x:x['name'])
    restored=archive.bundle.verify(readback/MANIFEST.name,readback)
    members=sum(len(a['files']) for a in restored['assets'])
    print(f'All {members} archive members verified from independent downloads',flush=True)

    def publish():
        remote=check_release(api(f'releases/{rid}'),commit)
        found=restricted_inventory()
        expected_identity(set(found)==set(items),'Asset list changed before publication')
        for name,row in found.items():
            verified_asset(row,*items[name][1:])
        if remote['draft']:
            preexisting_tag(commit)
            cmd(['gh','release','edit',TAG,'--repo',REPO,'--draft=false','--target',commit])
        remote=api(f'releases/{rid}')
        if remote['draft']:
            raise TimeoutError('Publication pending')
        check_release(remote,commit)
        return remote
    public=retry(publish,args.attempts,'publish and verify tag')
    found=retry(restricted_inventory,args.attempts,'published assets')
    expected_identity(set(found)==set(items),'Published inventory differs')
    for item in physical:
        current=verified_asset(found[item['name']],item['bytes'],item['sha256'])
        expected_identity(current['id']==item['id'],'Remote asset identity changed after readback')
    retry(lambda:public_hash(found[MANIFEST.name]['browser_download_url'],mhash,args.timeout),
          args.attempts,'public release manifest')
    receipt={'source_commit':commit,'release_url':public['html_url'],'release_id':rid,'release_published':True,
             'archives':len(local['assets']),'members':members,'archive_bytes':sum(a['size'] for a in local['assets']),
             'assets':physical,'manifest_sha256':mhash,'all_downloaded_members_verified':True,
             'public_manifest_readback_verified':True,'public_source_readback':sources,'tag_commit':commit,
             'local_originals_removed':False}
    if RECEIPT.exists():
        original=json.loads(RECEIPT.read_bytes())
        original.pop('verified_at_utc',None)
        expected_identity(original==receipt,'Existing final receipt differs; preserved')
    else:
        receipt['verified_at_utc']=datetime.now(timezone.utc).isoformat()
        with TemporaryDirectory(dir=RECEIPT.parent) as tmp:
            written=Path(tmp)/'delivery.json'
            written.write_text(json.dumps(receipt,indent=2)+'\n')
            os.link(written,RECEIPT)
    print('PUBLIC RELEASE VERIFIED',public['html_url'],flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--science-commit',required=True)
    parser.add_argument('--stage',choices=('array8-first','array8-active','array8-corners','array8-reference'),default='array8-first')
    parser.add_argument('--pack',action='store_true',help='Run the four local pack/verify operations before delivery')
    parser.add_argument('--jobs',type=int,choices=range(1,9),default=3)
    parser.add_argument('--attempts',type=int,default=6)
    parser.add_argument('--timeout',type=int,default=1800)
    options=parser.parse_args()
    if options.attempts<1 or options.timeout<10:
        parser.error('A positive attempt count and timeout of at least ten seconds are required')
    if options.stage in ('array8-active','array8-corners','array8-reference'):
        spec=importlib.util.spec_from_file_location('active_archive',ROOT/'scripts/array8_active_report/archive.py')
        archive=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(archive)
        archive.select_stage(options.stage)
        TAG, WORK, TITLE=archive.TAG, archive.OUT, archive.TITLE
        REPORT=ROOT/'docs/research'/options.stage
        MANIFEST=archive.EV/'raw-manifest.json'
        RECEIPT=archive.EV/'delivery.json'
        SOURCE_FILES=(MANIFEST, archive.EV/'raw-links.json', REPORT/'index.html', REPORT/'reproduce.html',
                      REPORT/'technical-report.pdf', ROOT/'layout/array8_active/r3/array8_layout.gds',
                      REPORT/'display-charge.html', REPORT/'display-layout.html', REPORT/'microled.html', REPORT/'vcsel.html')
        if options.stage=='array8-corners':
            SOURCE_FILES=(MANIFEST,archive.EV/'raw-links.json',REPORT/'index.html',REPORT/'technical-report.pdf',
                          REPORT/'reproduce.html',REPORT/'pvt.html',REPORT/'mismatch.html',REPORT/'scale.html',REPORT/'joint.html')
        if options.stage=='array8-reference':
            SOURCE_FILES=(MANIFEST,archive.EV/'raw-links.json',REPORT/'index.html',REPORT/'technical-report.pdf',
                          REPORT/'reproduce.html',REPORT/'budget.html',REPORT/'noise.html',REPORT/'startup.html',REPORT/'control.html')
    main(options)
