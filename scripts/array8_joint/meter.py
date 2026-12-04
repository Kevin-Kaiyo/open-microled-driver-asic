"""Check how closely the single accessible VARRAY source tracks integrated LED branch current."""

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from workpaths import EV, RAW, ROOT

sys.path.insert(0, str(ROOT / "scripts/array8_active_display"))
from audit import area
from run import PROBES


def observe(tag, path, groupsize, frame):
    a = np.loadtxt(path)
    assert (
        a.shape[1] == len(PROBES) + 1
        and PROBES[64] == "i(varr)"
        and groupsize in (4, 8)
    )
    start = frame * 256 + 2
    assert a[0, 0] == 0 and a[-1, 0] >= ((start + 256) * 1e-6) - 1e-13
    rows = []
    groups = 64 // groupsize
    full_by_branch = (
        area(a[:, 0], a[:, 1:65], start * 1e-6, (start + 256) * 1e-6) * 1e12
    )
    for g in range(groups):
        t0 = (start + g * (256 // groups)) * 1e-6
        t1 = (start + (g + 1) * (256 // groups)) * 1e-6
        lo, hi = g * groupsize, (g + 1) * groupsize
        q = area(a[:, 0], a[:, 1:66], t0, t1) * 1e12
        board = -q[-1]
        rows.append(
            {
                "path": tag,
                "group": g,
                "simultaneous": groupsize,
                "board_pC": board,
                "all_branch_pC": float(q[:64].sum()),
                "active_branch_pC": float(q[lo:hi].sum()),
                "frame_charge_of_group_pC": float(full_by_branch[lo:hi].sum()),
                "board_minus_all_pC": float(board - q[:64].sum()),
                "mean_meter_error_per_pixel_pC": float(
                    (board - full_by_branch[lo:hi].sum()) / groupsize
                ),
            }
        )
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--quad",
        type=Path,
        help="Fine-step R3 four-pixel native trace with the original probe order and frame start 2 us",
    )
    opt = p.parse_args()
    stages = [
        (
            "R3-row8",
            ROOT / "build/array8-active-display/r3/stagger_fine/trace.txt.gz",
            8,
        )
    ]
    if opt.quad:
        stages.append(("R3-group4", opt.quad.resolve(strict=True), 4))
    rows = []
    hashes = {}
    for tag, path, g in stages:
        rows += observe(tag, path, g, 1)
        with path.open("rb") as f:
            hashes[str(path.relative_to(ROOT))] = hashlib.file_digest(
                f, "sha256"
            ).hexdigest()
    RAW.mkdir(parents=True, exist_ok=True)
    EV.mkdir(parents=True, exist_ok=True)
    out = RAW / "board-current-charge.csv"
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys(), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    inferences = {}
    for tag, *_ in stages:
        vals = [r for r in rows if r["path"] == tag]
        inferences[tag] = {
            "groups": len(vals),
            "max_abs_mean_error_pC": max(
                abs(v["mean_meter_error_per_pixel_pC"]) for v in vals
            ),
            "max_abs_KCL_storage_pC": max(abs(v["board_minus_all_pC"]) for v in vals),
            "all_rail_pC": sum(v["board_pC"] for v in vals),
            "all_LED_pC": sum(v["all_branch_pC"] for v in vals),
        }
    (EV / "board-current.json").write_text(
        json.dumps({"waves": hashes, "results": inferences, "groups": rows}, indent=2)
        + "\n"
    )
    print(inferences)


if __name__ == "__main__":
    main()
