"""Attach the frozen complete B transmitter at each metal-rail tap. DC research benches."""
import gzip
import json
import os
import re
from pathlib import Path
import subprocess

import numpy as np

import run as layout
from rail_netlist import netlist

PARENT = layout.ROOT / "build/driver-ab-20261118/b_final/unit6-r260-n4ff36"


def lane(parent):
    """Replace only the VLED source and physical ground pins. Drive commands retain external ground."""
    lines = parent.read_text().splitlines()
    directives = [s for s in lines if s.startswith((".include", ".lib", ".param", ".temp", ".options"))]
    def redirect(match):
        path=(parent.parent/match.group(1)).resolve(strict=True)
        path.relative_to((PARENT/"inputs").resolve())
        return '"' + os.path.relpath(path, layout.RUN/"coupled") + '"'
    directives = [re.sub(r'"([^"]+)"', redirect, s) for s in directives]
    body = []
    for line in lines[lines.index(next(s for s in lines if s.startswith("VIN "))):lines.index(next(s for s in lines if s.startswith(".options")))]:
        if line.startswith("VLED "):
            continue
        parts=line.split()
        if parts[0]=="RLEDSRC":
            assert parts[1]=="led_src"
            parts[1]="tap_hi"
        if parts[0][0]=="X":
            parts=["tap_lo" if p=="0" else p for p in parts]
        if parts[0][0] in ("C","R"):
            parts[1:3]=["tap_lo" if p=="0" else p for p in parts[1:3]]
        if parts[0]=="VD0":
            parts[-1]="{level}"
        if parts[0]=="VD1":
            parts[-1]="{logic_hi-level}"
        body.append(" ".join(parts))
    return directives, [".subckt tx tap_hi tap_lo params: level=0",*body,".ends tx"]


def solve(pvt, sides, mask, feeds, metal_case, trim=0, source=None):
    directory=layout.RUN/"coupled"
    directory.mkdir(exist_ok=True)
    source=source or PARENT/(pvt+"-DC-L1")/"testbench.spice"
    ref=source.read_text().splitlines()
    vled=next(float(x.split()[-1]) for x in ref if x.startswith("VLED "))
    logic=next(float(x.split()[-1]) for x in ref if x.startswith("VDD "))
    directives, sub=lane(source)
    desc=f"{pvt}-{sides}-{mask}-{feeds}-{metal_case}"
    if trim:
        desc += f"-rset{trim:+d}permil"
        assert sum("RSET=" in line for line in sub) == 1
        sub=[re.sub(r"RSET=([^ ]+)",lambda m:f"RSET={float(m.group(1))*(1+trim/1000):.12f}",s) for s in sub]
    deck=[desc,*directives,f".param logic_hi={logic}",*sub,f"VARRAY bulk 0 {vled}"]
    taps=[[],[]]
    if sides:
        resistors, high, low=netlist(sides,feeds,metal_case)
        deck.extend(resistors)
        taps=[high,low]
    else:
        taps=[["bulk"]*64,["0"]*64]
    levels=[]
    for i,(hi,lo) in enumerate(zip(*taps)):
        bit=int(mask=="H" or (mask=="checker" and (i//8+i%8)%2==0))
        levels.append(bit)
        deck.append(f"XLANE{i} {hi} {lo} tx level={logic*bit:.12g}")
    vals = [f"i(v.xlane{i}.vsense)" for i in range(64)]
    # 0 is ideal global ground and not an ngspice output vector.
    if sides:
        vals.extend(f"v({n})" for rail in taps for n in rail)
    bench=directory/(desc+".spice")
    raw=directory/(desc+".dat")
    # Writes go to a fresh temporary result; keep the previous verified data on failure.
    fresh=directory/(desc+".tmp.dat")
    fresh.unlink(missing_ok=True)
    bench.write_text("\n".join([*deck,".control","set numdgt=14","set wr_singlescale","op",
                               "wrdata "+fresh.name+" "+" ".join(vals),"quit",".endc",".end",""]))
    done=subprocess.run(["ngspice","-b",bench.name],cwd=directory,text=True,capture_output=True,timeout=180)
    (directory/(desc+".log")).write_text(done.stdout+done.stderr)
    assert done.returncode==0 and fresh.is_file() and "error:" not in (done.stdout+done.stderr).lower() and re.search(r"No. of Data Rows\s*:\s*1\b",done.stdout+done.stderr) and "simulation(s) aborted" not in (done.stdout+done.stderr).lower(),desc
    vector=np.loadtxt(fresh,ndmin=1)
    assert vector.size==(193 if sides else 65) and np.isfinite(vector).all()
    fresh.replace(raw)
    currents=vector[1:65]*1e6
    targets=np.where(levels,100.,25.)
    loss=vled-vector[65:129]+vector[129:] if sides else np.zeros(64)
    row=dict(pvt=pvt, layout=sides, rset_permil=trim, injection=feeds,pattern=mask, metal=metal_case,
             current_min_uA=float(currents.min()),current_max_uA=float(currents.max()),
             pass_1pct=int(np.sum(np.abs(currents-targets)<=.01*targets)), worst_pair_loss_mV=float(loss.max()*1000),
             worst_vss_mV=(float(vector[129:].max()*1000) if sides else 0.),current_map_uA=currents.reshape(8,8).tolist(),
             circuit_sha256=layout.sha(bench),wave_sha256=layout.sha(raw),input_sha256=layout.sha(source))
    if not sides:
        for level in set(levels):
            path=PARENT/(pvt+"-DC-L"+str(level))/"waveform.dat.gz"
            with gzip.open(path,"rt") as stream:
                columns=stream.readline().split()
                native=float(stream.readline().split()[columns.index("i(VSENSE)")])*1e6
            assert np.allclose(currents[np.array(levels)==level],native,atol=.002,rtol=0),(desc,native,currents[0])
    print(desc,row["pass_1pct"],round(row["current_min_uA"],4),round(row["current_max_uA"],4),
          round(row["worst_pair_loss_mV"],2),flush=True)
    return row


def main():
    rows=[]
    for pvt in ("tt","ss_hot_low","ff_cold_high"):
        for sides,feeds,metal in [(0,"ideal","typ"),(1,"bottom","typ"),(2,"bottom","typ"),(2,"top-bottom","typ"),(2,"top-bottom","high")]:
            for mask in ("H","L","checker"):
                rows.append(solve(pvt,sides,mask,feeds,metal))
    for pvt in ("tt","ss_hot_low","ff_cold_high"):
        for feeds,metal,trim in [("top-bottom","typ",0),("top-bottom","high",0),("top-bottom","high",1),("row-taps","high",1),("row-taps","high",-1)]:
            for mask in ("H","L","checker"):
                rows.append(solve(pvt,4,mask,feeds,metal,trim))
    inputs = PARENT/"inputs"
    (layout.EVIDENCE/"coupled-b.json").write_text(json.dumps(dict(
         upstream="driver-ab-20261118", instance_MOS=46, count=64, included_fets=64*46,
         frozen_inputs={str(f.relative_to(inputs)):layout.sha(f) for f in
                        [inputs/"route_b.spice",inputs/"led.spice",inputs/"common.spice",
                        inputs/"pdk/design.ngspice",inputs/"pdk/sm141064.ngspice"]},
         rows=rows),indent=2)+"\n")


if __name__=="__main__":
    main()
