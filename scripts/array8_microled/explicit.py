"""Explicit GF180 active-lane instances feeding a common four-rail supply model."""

import argparse
import gzip
import json
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from bench import BASE, BUILD, ETA, SOURCE, pulse, sha, write_json

# Central 2x2 and 4x4 are embedded in an 8x8 coordinate system (zero-based).
VICTIM = 27
N_SYMBOLS = 128


def ids(n):
    side = int(np.sqrt(n))
    origin = (8 - side) // 2
    return (
        [
            8 * r + c
            for r in range(origin, origin + side)
            for c in range(origin, origin + side)
        ]
        if n > 1
        else [VICTIM]
    )


def patterns(active, mode):
    victim = np.array(
        json.loads((BASE / "stimulus.json").read_text())["bits"][:N_SYMBOLS], dtype=int
    )
    return {
        k: victim
        if k == VICTIM or mode == "sync"
        else np.random.default_rng(2026120300 + k).integers(0, 2, N_SYMBOLS)
        for k in active
    }


def make(n, rate, mode):
    case = f"array-{rate:g}G-n{n}-{mode}"
    folder = BUILD / case
    folder.mkdir(parents=True, exist_ok=True)
    if not (folder / "inputs").exists():
        (folder / "inputs").symlink_to(
            os.path.relpath(SOURCE / "inputs", folder), target_is_directory=True
        )
    text = (BASE / "testbench.spice").read_text().split(".save ")[0]
    head, cell = text.split("XEN_N ", 1)
    head = head.replace("../inputs/", "inputs/")
    cell = "XEN_N " + cell
    options = cell[cell.index(".options ") :].strip()
    handoff = {"VD0", "VD1", "VDISABLE", "RDISABLE", "RD0", "RD1"}
    body = [
        l
        for l in cell.splitlines()
        if l and l.split()[0] not in handoff and not l.startswith(".options")
    ]
    # Move sources and their local series impedances to top level for energy metering.
    lines = (
        [head, ".subckt b_pixel d0 d1 disable vin vdd vref led_feed"]
        + body
        + [".ends b_pixel"]
    )
    # The parent program keeps D1 and DISABLE at 0 V in every normal-data run.
    lines += ["VD1_OFF d1_src 0 0", "VDIS_OFF dis_src 0 0"]
    ui = ETA / (rate * 1e9)
    active = ids(n)
    bits = patterns(active, mode)
    vec = ["v(vdd)", "v(vin)", "v(led_feed)", "v(vref)"] + [
        f"i({v})" for v in ["vin", "vdd", "vref", "vled"]
    ]
    for k in active:
        lines.extend(
            [
                f"VCMD{k} cmd{k} 0" + pulse(bits[k], ui, 3.3),
                f"RCMD{k} cmd{k} d0_{k} 100",
                f"RD1_{k} d1_src d1_{k} 100",
                f"RDIS_{k} dis_src dis_{k} 100",
                f"X{k} d0_{k} d1_{k} dis_{k} vin vdd vref led_feed b_pixel",
            ]
        )
        vec.extend([f"i(v.x{k}.vsense)", f"v(cmd{k})", f"i(vcmd{k})"])
    vec.append(f"v(x{VICTIM}.out)")
    gap = ui / 40
    lines.extend(
        [
            options,
            ".save " + " ".join(vec),
            ".control",
            "set filetype=binary",
            f"tran {gap:.16g} {N_SYMBOLS * ui:.16g} 0 {gap:.16g}",
            "write wave.raw " + " ".join(vec),
            "quit",
            ".endc",
            ".end",
        ]
    )
    path = folder / "bench.spice"
    path.write_text("\n".join(lines) + "\n")
    dest = folder / "run.json"
    if dest.exists():
        old = json.loads(dest.read_text())
        if old["deck_sha256"] == sha(path) and old["waveform_sha256"] == sha(
            folder / "wave.raw.gz"
        ):
            return
    with (folder / "ngspice.log").open("w") as out:
        subprocess.run(
            ["ngspice", "-b", path.name],
            cwd=folder,
            stdout=out,
            stderr=subprocess.STDOUT,
            check=True,
        )
    assert "simulation(s) aborted" not in (folder / "ngspice.log").read_text()
    raw = folder / "wave.raw"
    assert raw.is_file(), (folder / "ngspice.log").read_text()[-2000:]
    with raw.open("rb") as inp, (folder / "wave.raw.gz").open("wb") as target:
        with gzip.GzipFile(
            fileobj=target, mode="wb", compresslevel=3, mtime=0, filename=""
        ) as out:
            shutil.copyfileobj(inp, out)
    raw.unlink()
    write_json(
        dest,
        dict(
            case=case,
            rate_Gbps=rate,
            UI_s=ui,
            mode=mode,
            active_ids=active,
            codewords={k: bits[k].tolist() for k in active},
            symbols=N_SYMBOLS,
            victim=VICTIM,
            waveform_sha256=sha(folder / "wave.raw.gz"),
            deck_sha256=sha(path),
            parent_deck_sha256=sha(BASE / "testbench.spice"),
            log_sha256=sha(folder / "ngspice.log"),
        ),
    )
    print("completed", case, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("--cases", nargs="+", help="examples: 1.6,64,independent")
    args = p.parse_args()
    cases = (
        [(int(n), float(r), mode) for r, n, mode in [s.split(",") for s in args.cases]]
        if args.cases
        else [
            (64, 1.6, "independent"),
            (64, 3.2, "independent"),
            (4, 1.6, "sync"),
            (16, 1.6, "independent"),
            (16, 3.2, "independent"),
            (4, 3.2, "independent"),
            (4, 1.6, "independent"),
            (1, 1.6, "sync"),
            (1, 3.2, "sync"),
        ]
    )
    with ThreadPoolExecutor(max_workers=args.jobs) as workers:
        list(workers.map(lambda row: make(*row), cases))
