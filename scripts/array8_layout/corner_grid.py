"""Cross 45 frozen PVT points with two RSET tolerance endpoints and two DC patterns."""
from concurrent.futures import ThreadPoolExecutor
from itertools import product
import json

from coupled_b import PARENT, solve
import run as layout

FROZEN = PARENT.parents[1]/"b-final-grid/unit6-n4ff36"


def point(args):
    section,temp,rail,offset,level=args
    name=f"{section}_{temp}C_{rail}pct_{offset:+d}bp"
    source=FROZEN/(name+"_L1")/"testbench.spice"
    row=solve(name,4,level,"top-bottom","high",trim=-1,source=source)
    return dict(model=section,temp_C=temp,supply_percent=rail,setting_tolerance_bp=offset,**row)


def main():
    inputs=product(("typical","ff","ss","fs","sf"),(-40,27,85),(95,100,105),(-10,10),("H","L"))
    with ThreadPoolExecutor(max_workers=3) as workers:
        runs=list(workers.map(point,inputs))
    summary=dict(runs=len(runs),passed=sum(r["pass_1pct"]==64 for r in runs),
                 in_spec=sum(r["pass_1pct"] for r in runs),total_pixels_scored=64*len(runs))
    for mask in ("H","L"):
        vals=[r for r in runs if r["pattern"]==mask]
        summary[mask]=[min(r["current_min_uA"] for r in vals),max(r["current_max_uA"] for r in vals)]
    (layout.EVIDENCE/"b-array-corners.json").write_text(json.dumps(dict(
        nominal_rset_ohm=19975.58642846889*.999,summary=summary,rows=runs),indent=2)+"\n")
    print(summary,flush=True)


if __name__=="__main__":
    main()
