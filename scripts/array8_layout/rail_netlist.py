"""SPICE resistors from the coordinate-checked M2/M3 GDS, preserving the return network."""
from pathlib import Path
import sys
from importlib.util import module_from_spec, spec_from_file_location

# Load by absolute module path: caller may also have a local run.py.
spec=spec_from_file_location("array8_gds",Path(__file__).with_name("run.py"))
geom=module_from_spec(spec)
spec.loader.exec_module(geom)


def netlist(trunks, injection, metal_case, supply="bulk", ground="0"):
    checks, shapes=geom.readback(geom.GDS/f"array8_pdn_{trunks}.gds")
    assert checks == dict(nets=2, distinct_feeds=True, matched_taps=128, total_taps=128)
    sheet,via={"typ":(.09,4.5),"high":(.104,15.)}[metal_case]
    assert injection in ("top-bottom","bottom","row-taps")
    lines, taps=[],[]
    for rail,feed in enumerate((supply,ground)):
        edges, terminals, pins=geom.grid_edges(shapes,rail,sheet,via)
        nodes=sorted({n for a,b,r in edges for n in (a,b)})
        if injection=="row-taps":
            pins=pins|{n for n in nodes if n[0]=="trunk"}
        if injection=="top-bottom":
            pins=pins|{n for n in nodes if n[0]=="trunk" and n[2]==geom.YS[-1]+geom.OFFSETS[rail]}
        names={n:(feed if n in pins else f"n{rail}_{idx}") for idx,n in enumerate(nodes)}
        for i,(a,b,r) in enumerate(edges):
            if names[a]!=names[b]:
                lines.append(f"Rgrid{rail}_{i} {names[a]} {names[b]} {r:.15g}")
        taps.append([names[n] for n in terminals])
    return lines,taps[0],taps[1]
