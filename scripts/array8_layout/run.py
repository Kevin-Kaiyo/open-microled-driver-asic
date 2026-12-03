"""Route and read back 8x8 power-distribution coupons. All lengths in micrometres."""
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

import klayout.db as db
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
GDS = ROOT / "layout/array8_first"
RUN = ROOT / "build/array8-layout"
EVIDENCE = ROOT / "evidence/array8-layout"
REPORT = ROOT / "docs/research/array8-first"
LAYERS = {"M2": 36, "V2": 38, "M3": 42}
PITCH = 50
XS = np.arange(30, 381, PITCH)
YS = np.arange(25, 376, PITCH)
OFFSETS = (-4, 4)
TRUNKS = ((4, 406, 116, 256), (14, 396, 126, 266))
DBU = .001
SHEET = "https://gf180mcu-pdk.readthedocs.io/en/latest/analog/spice/elec_specs/elec_specs_5_1.html"
VIA = "https://gf180mcu-pdk.readthedocs.io/en/latest/analog/spice/elec_specs/elec_specs_5_2.html"
PDK = ROOT / "build/layout/pdk"
MAGIC = ROOT / "build/layout/tools/install/bin/magic"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def draw(sides, defect=None):
    layout = db.Layout()
    layout.dbu = DBU
    top = layout.create_cell("array8_pdn_" + str(sides))
    indices = {name: layout.layer(number, 0) for name, number in LAYERS.items()}

    def box(layer, *coords):
        top.shapes(indices[layer]).insert(db.DBox(*map(float, coords)).to_itype(DBU))

    for rail, offset in enumerate(OFFSETS):
        trunks = TRUNKS[rail][:sides]
        for x in trunks:
            box("M3", x-4, -4, x+4, YS[-1]+offset+4)
            for y in YS + offset:
                if defect == "open" and rail == 0 and y == YS[-1]+offset:
                    continue
                for dx in (-.32, .32):
                    for dy in (-.32, .32):
                        box("V2", x+dx-.13, y+dy-.13, x+dx+.13, y+dy+.13)
        for y in YS + offset:
            right = max(trunks) if sides > 1 else XS[-1]
            box("M2", trunks[0]-2, y-2, right+2, y+2)
    if defect == "short":
        box("M2", XS[0]-2, YS[0]-4, XS[0]+2, YS[0]+4)
    output = (RUN if defect else GDS) / (top.name + ("_"+defect if defect else "") + ".gds")
    opts = db.SaveLayoutOptions()
    opts.gds2_write_timestamps = False
    layout.write(str(output), opts)
    return output


def readback(path):
    layout = db.Layout()
    layout.read(str(path))
    top = layout.top_cell()
    l2n = db.LayoutToNetlist(db.RecursiveShapeIterator(layout, top, []))
    layers = {name: l2n.make_polygon_layer(layout.layer(number, 0), name)
              for name, number in LAYERS.items()}
    for layer in layers.values():
        l2n.connect(layer)
    for metal in ("M2", "M3"):
        l2n.connect(layers[metal], layers["V2"])
    l2n.extract_netlist()

    def probe(name, x, y):
        net = l2n.probe_net(layers[name], db.DPoint(float(x), float(y)))
        return None if net is None else net.cluster_id

    ports = [probe("M3", TRUNKS[k][0], 0) for k in range(2)]
    checked = [probe("M2", x, y+offset) == ports[k] for k, offset in enumerate(OFFSETS)
               for y in YS for x in XS]
    net_count = len(list(l2n.netlist().top_circuit().each_net()))
    bounds = {name: [s.box.to_dtype(layout.dbu) for s in top.shapes(layout.layer(v, 0)).each()]
              for name, v in LAYERS.items()}
    return dict(nets=net_count, distinct_feeds=None not in ports and len(set(ports))==2,
                matched_taps=sum(checked), total_taps=len(checked)), bounds


def grid_edges(geometry, rail, sheet, cut_res):
    """Read M2/M3 strip centre lines and count actual contacting Via2 squares in the GDS."""
    row_lines = sorted(geometry["M2"], key=lambda b: b.center().y)[rail::2]
    columns = [b for b in geometry["M3"] if any(abs(b.center().x-x)<1e-6 for x in TRUNKS[rail])]
    edges, taps, feeds = [], [], set()
    for j, line in enumerate(row_lines):
        y = line.center().y
        taps.extend([("row", j, float(x)) for x in XS])
        xs = sorted([*XS, *(bar.center().x for bar in columns)])
        for x0, x1 in zip(xs, xs[1:]):
            edges.append((("row", j, x0), ("row", j, x1), sheet*(x1-x0)/line.height()))
        for bar in columns:
            x = bar.center().x
            cuts = sum(1 for b in geometry["V2"] if line.contains(b.center()) and bar.contains(b.center()))
            assert cuts == 4
            edges.append((("row", j, x), ("trunk", x, y), cut_res/cuts))
    for bar in columns:
        x = bar.center().x
        ys = [0, *(line.center().y for line in row_lines)]
        feeds.add(("trunk", x, 0))
        for y0, y1 in zip(ys, ys[1:]):
            edges.append((("trunk", x, y0), ("trunk", x, y1), sheet*(y1-y0)/bar.width()))
    return edges, taps, feeds


def resistance_grid(geometry, rail, sheet, cut_res):
    edges, taps, feeds = grid_edges(geometry, rail, sheet, cut_res)
    nodes = sorted({key for a,b,r in edges for key in (a,b)} - feeds)
    lookup = {name:i for i,name in enumerate(nodes)}
    matrix = np.zeros((len(nodes), len(nodes)))
    for a,b,r in edges:
        for u,v in ((a,b),(b,a)):
            if u in lookup:
                i=lookup[u]
                matrix[i,i] += 1/r
                if v in lookup:
                    matrix[i,lookup[v]] -= 1/r
    select = [lookup[t] for t in taps]
    # Each column is the nodal voltage due to 1 A at one tap (all external feed points ideal).
    response = np.linalg.solve(matrix, np.eye(len(nodes))[:,select])
    assert np.max(abs(matrix @ response-np.eye(len(nodes))[:,select])) < 1e-10
    return response[select,:]


def drc(path):
    directory = RUN / path.stem
    directory.mkdir(exist_ok=True)
    script = directory / "drc.tcl"
    script.write_text(f"gds read {{{path}}}\nload {path.stem}\nselect top cell\ndrc on\ndrc check\ndrc catchup\nputs \"COUNT [drc list count total]\"\nquit -noprompt\n")
    technology = PDK / "gf180mcuD/libs.tech/magic"
    rc = technology / "gf180mcuD.magicrc"
    done = subprocess.run([MAGIC,"-dnull","-noconsole","-rcfile",rc,script], cwd=directory,
                          env=os.environ|{"PDK_ROOT":str(PDK)}, capture_output=True, text=True, check=True)
    log = done.stdout+done.stderr
    (directory/"magic.log").write_text(log)
    count = re.findall(r"^COUNT (\d+)$", log, re.M)
    assert len(count)==1 and path.stem in log, log[-1500:]
    return dict(count=int(count[0]),tech_sha256=sha(technology/"gf180mcuD.tech"),log_sha256=sha(directory/"magic.log"))


def main():
    for d in (GDS,RUN,EVIDENCE,REPORT):
        d.mkdir(parents=True,exist_ok=True)
    results, maps = {}, []
    coords = np.indices((8,8))
    active = {f"center_{n*n}":np.zeros((8,8)) for n in (1,2,4,8)}
    for n in (1,2,4,8):
        lo=(8-n)//2
        active[f"center_{n*n}"][lo:lo+n,lo:lo+n]=1
    active["checkerboard"]=(coords.sum(axis=0)%2 == 0)
    for sides in (1,2,4):
        path = draw(sides)
        connections, shapes = readback(path)
        assert connections == dict(nets=2,distinct_feeds=True,matched_taps=128,total_taps=128)
        checks = drc(path)
        assert checks["count"] == 0, checks
        cases=[]
        for label,sheet,contact in (("typ",.090,4.5),("high",.104,15.0)):
            transfer = sum(resistance_grid(shapes,rail,sheet,contact) for rail in range(2))
            assert np.allclose(transfer,transfer.T)
            for mask,enabled in active.items():
                for current_uA in (100,2500,7000):
                    drop = (transfer @ enabled.flatten()) * current_uA / 1000
                    cases.append(dict(mask=mask, active=int(enabled.sum()), uA_per_active=current_uA,
                                      max_loss_mV=float(drop.max()), min_loss_mV=float(drop.min()),
                                      center_r3c3_mV=float(drop[27]), metal_case=label))
                    if label=="typ" and mask=="center_64" and current_uA==100:
                        maps.append((shapes,drop.reshape(8,8)))
                        np.savetxt(RUN/f"drop-{sides}.csv",drop.reshape(8,8),fmt="%.10f",delimiter=",")
        results[str(sides)] = dict(gds=str(path.relative_to(ROOT)),sha256=sha(path),connectivity=connections,
                                magic_drc=checks,via_cuts=len(shapes["V2"]),cases=cases)
    for defect in ("open","short"):
        result,_=readback(draw(1,defect))
        assert result["nets"]!=2 and (not result["distinct_feeds"] or result["matched_taps"]!=128)
        results[defect]=result
    (EVIDENCE/"summary.json").write_text(json.dumps(dict(pitch_um=PITCH, sheet_source=SHEET,
             via_source=VIA, klayout=db.__version__,models=results),indent=2)+"\n")
    fig, axes = plt.subplots(2,3,figsize=(12,6.6),layout="constrained")
    for i,(shapes,drop) in enumerate(maps):
        ax=axes[0,i]
        for layer,color in (("M2","#256381"),("M3","#9c613d"),("V2","#151515")):
            for b in shapes[layer]:
                ax.add_patch(Rectangle((b.left,b.bottom),b.width(),b.height(),color=color,lw=0))
        ax.scatter(np.tile(XS,8),np.repeat(YS,8),s=3,c="#183a45")
        ax.set(xlim=(-5,418),ylim=(-10,390),aspect="equal",title=("Left-side feed","Left + right feeds","Four feed trunks / rail")[i],
               xlabel="x (µm)",ylabel="y (µm)")
        ax=axes[1,i]
        im=ax.imshow(drop,origin="lower",vmin=0,vmax=max(m.max() for _,m in maps),cmap="viridis")
        ax.set(title=f"Maximum  {drop.max():.2f} mV",xlabel="Column",ylabel="Row")
    fig.colorbar(im,ax=list(axes[1]),label="Supply + return loss (mV)",shrink=.89)
    fig.savefig(REPORT/"rails.png",dpi=175)
    for sides in ("1","2","4"):
        print(sides, [round(x["max_loss_mV"],4) for x in results[sides]["cases"]
                      if x["metal_case"]=="typ" and x["mask"]=="center_64"])


if __name__=="__main__":
    main()
