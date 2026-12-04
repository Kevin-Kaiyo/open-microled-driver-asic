"""Replay monitored PEX windows through the synthesizable 64-way PWM startup supervisor."""

import argparse
import csv
import hashlib
import json
import math
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "build/array8-ref-control/rtl"
EV = ROOT / "evidence/array8-ref-control"
RTL = [ROOT / "rtl/array8_display.v", ROOT / "rtl/array8_display_startup.v"]
TB = Path(__file__).with_name("gate_tb.v")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def windows(controls):
    # A physical sample at edge n reaches qualification logic at n+2.
    synced = [0, 0]
    good = 0
    ready = False
    slot = None
    rows = []
    for edge, reset, ok in controls:
        first = 0
        if reset:
            synced = [0, 0]
            good = 0
            ready = False
            slot = None
        else:
            if ready:
                first = int(slot is None)
                slot = 0 if first else (slot + 1) % 256
            good = good + 1 if synced[0] else 0
            ready = ready or good >= 4
            synced = [synced[1], ok]
        mask = 15 << (4 * (slot // 16)) if slot is not None and slot % 16 == 0 else 0
        rows.append((int(ready), first, mask))
    return rows


def replay(binary, name, controls, from_spice=None):
    assert len(controls) > 0 and controls[0][1] == 1
    assert all(c[0] == controls[0][0] + k for k, c in enumerate(controls))
    d = RAW / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "window.txt").write_text(
        "".join(f"{edge} {rst} {ok}\n" for edge, rst, ok in controls)
    )
    subprocess.run(
        ["vvp", str(binary), "+input=window.txt", "+output=pwm.csv"],
        cwd=d,
        capture_output=True,
        check=True,
    )
    with (d / "pwm.csv").open() as f:
        rtl = list(csv.DictReader(f))
    predicted = windows(controls)
    assert len(rtl) == len(controls)
    first_edges = []
    for row, (edge, _, _), expected in zip(rtl, controls, predicted, strict=True):
        ready, first, mask = expected
        assert (int(row["edge_us"]), int(row["ready"]), int(row["pwm_hex"], 16)) == (
            edge,
            ready,
            mask,
        ), (name, edge, row, expected)
        if first:
            first_edges.append(edge)
    if from_spice is not None:
        assert all(
            (r[0], r[1]) == reference
            for r, reference in zip(predicted, from_spice, strict=True)
        ), name
    return {
        "case": name,
        "edges": len(rtl),
        "first_edges_us": first_edges,
        "checked_pixel_slots": len(rtl) * 64,
        "stimulus_sha256": sha(d / "window.txt"),
        "pwm_sha256": sha(d / "pwm.csv"),
    }


def synthesize():
    libid = "gf180mcu_fd_sc_mcu7t5v0"
    lib = (
        ROOT
        / f"build/layout/pdk/gf180mcuD/libs.ref/{libid}/lib/{libid}__tt_025C_3v30.lib"
    )
    p = lambda path: os.path.relpath(path, RAW)
    lines = [f'read_verilog -sv "{p(src)}"' for src in RTL]
    lines += [
        "synth -top array8_display_startup -flatten -noabc",
        f'dfflibmap -liberty "{p(lib)}"',
        f'abc -liberty "{p(lib)}"',
        "clean",
        f'tee -o cells.json stat -json -liberty "{p(lib)}"',
    ]
    job = RAW / "synth.ys"
    job.write_text("\n".join(lines) + "\n")
    with (RAW / "synth.log").open("wb") as f:
        subprocess.run(
            ["yosys", "-Q", "-T", "-s", job.name],
            cwd=RAW,
            stdout=f,
            stderr=subprocess.STDOUT,
            check=True,
        )
    stats = json.loads((RAW / "cells.json").read_text())["modules"][
        "\\array8_display_startup"
    ]
    old = json.loads((ROOT / "evidence/array8-scale/rtl.json").read_text())[
        "synthesis"
    ]["left_then_right"]
    assert sha(lib) == old["lib_sha256"]
    return {
        "lib_sha256": sha(lib),
        "cells": stats["num_cells"],
        "area_um2": stats["area"],
        "baseline_um2": old["area_um2"],
        "flipflops": sum(
            n for t, n in stats["num_cells_by_type"].items() if "__dff" in t
        ),
        "baseline_flops": old["flipflops"],
    }


def check_frame_commands(folder, first_edge, rtl_edges):
    """Compare each analog stimulus with the actual RTL result over its first complete frame."""
    net = (folder / "bench.spice").read_text()
    points = {
        int(k): v
        for k, v in re.findall(
            r"^VCMD(\d+) d\d+ 0 PWL\(([^)]+)\)$", net, flags=re.MULTILINE
        )
    }
    assert len(points) == 64, folder
    with rtl_edges.open() as stream:
        words = {
            int(r["edge_us"]): int(r["pwm_hex"], 16) for r in csv.DictReader(stream)
        }
    for k, program in points.items():
        tokens = program.split()
        times = [float(v.removesuffix("u")) for v in tokens[::2]]
        levels = list(map(float, tokens[1::2]))
        rise = first_edge + 16 * (k // 4)
        expected_times = (0, rise, rise + 0.01, rise + 1, rise + 1.01)
        assert (
            len(times) == len(expected_times)
            and all(
                math.isclose(t, e, rel_tol=0, abs_tol=1e-9)
                for t, e in zip(times, expected_times, strict=True)
            )
            and levels
            == [
                0,
                0,
                3.135,
                3.135,
                0,
            ]
        ), (k, program)
        highs = [n for n in range(first_edge, first_edge + 256) if (words[n] >> k) & 1]
        assert highs == [rise], (k, highs, rise)
    return 64


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--native", action="store_true")
    a = p.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    EV.mkdir(parents=True, exist_ok=True)
    binary = RAW / "gate.vvp"
    subprocess.run(
        ["iverilog", "-g2012", "-Wall", "-s", "gate_tb", "-o", str(binary), *RTL, TB],
        check=True,
    )
    synthetic = {
        "valid": [(k, int(k < 2), int(k >= 5)) for k in range(530)],
        "miss-and-retry": [
            (k, int(k in (0, 275)), int((1 <= k <= 3) or (10 <= k < 21) or (280 <= k)))
            for k in range(558)
        ],
        "never-ready": [(k, int(k < 2), int(k % 4 != 0)) for k in range(300)],
    }
    runs = [replay(binary, n, c) for n, c in synthetic.items()]
    assert [r["first_edges_us"] for r in runs] == [[11], [16, 286], []]
    if a.native:
        paths = sorted((ROOT / "build/array8-ref-start").glob("*/edges.csv"))
        assert paths, "Native cold-start window traces missing"
        for path in paths:
            with path.open() as f:
                rows = list(csv.DictReader(f))
            controls = [
                tuple(int(r[k]) for k in ("edge_us", "rst", "window_ok")) for r in rows
            ]
            expected = [
                tuple(int(r[k]) for k in ("ready", "frame_start")) for r in rows
            ]
            run = replay(binary, path.parent.name, controls, expected)
            run.update(source=str(path.relative_to(ROOT)), source_sha256=sha(path))
            meta = json.loads(
                (
                    ROOT / "evidence/array8-ref-start" / (path.parent.name + ".json")
                ).read_text()
            )
            if meta["mode"] == "frame":
                native = meta["frame_start_us"]
                run["stimulus_first_us"] = native
                if run["first_edges_us"] == [native]:
                    run["matched_pwm_commands"] = check_frame_commands(
                        path.parent, native, RAW / path.parent.name / "pwm.csv"
                    )
                else:
                    run["fixed_time_bypass"] = True
            runs.append(run)
    prior = synthesize()
    (EV / "gate.json").write_text(
        json.dumps(
            {
                "sources": {str(f.relative_to(ROOT)): sha(f) for f in [*RTL, TB]},
                "synthesis": prior,
                "replays": runs,
            },
            indent=2,
        )
        + "\n"
    )
    print(
        len(runs),
        "replays;",
        sum(r["checked_pixel_slots"] for r in runs),
        "pixel slots;",
        prior,
    )


if __name__ == "__main__":
    main()
