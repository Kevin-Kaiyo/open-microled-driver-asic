"""Build and execute compact GF180 MicroLED-B link and common-supply experiments."""

import argparse
import concurrent.futures
import gzip
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "build/driver-ab-20261118/b_final/unit6-r260-n4ff36"
BASE = SOURCE / "tt-normal1-s40"
BUILD = ROOT / "build/array8-microled"
EV = ROOT / "evidence/array8-microled"
ETA = 4096 / 4736
TR = 20e-12
PORTS = ["vin", "vdd", "vref", "vled", "vdisable", "vd0", "vd1"]
VOLTS = [
    "vin_src",
    "vdd_src",
    "vref_src",
    "led_src",
    "disable_src",
    "data0_src",
    "data1_src",
]
SHARED = {
    "rvin",
    "lvin",
    "rcvin",
    "cvin",
    "rvdd",
    "lvdd",
    "rcvdd",
    "cvdd",
    "rref",
    "rledsrc",
}


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


def pulse(bits, ui, hi):
    points = [(0.0, int(bits[0]) * hi)]
    for k in np.flatnonzero(np.diff(bits)) + 1:
        t = k * ui
        points.extend([(t, int(bits[k - 1]) * hi), (t + TR, int(bits[k]) * hi)])
    return " PWL(" + " ".join(f"{t:.16g} {v:.9g}" for t, v in points) + ")"


def bench(rate, count, full):
    """Exact symmetry reduction when every powered lane has the same waveform.

    One replica retains all local LED, MOS and package elements. Shared linear
    feed impedances become N*Z in its transformed circuit; array source current
    is N times the current in this replica. Disconnected lanes are omitted.
    """
    name = f"{'frame' if full else 'sync'}-{rate:g}G-n{count}"
    folder = BUILD / name
    folder.mkdir(parents=True, exist_ok=True)
    if not (folder / "inputs").exists():
        (folder / "inputs").symlink_to(
            os.path.relpath(SOURCE / "inputs", folder), target_is_directory=True
        )
    src = (BASE / "testbench.spice").read_text().split(".save ")[0]
    meta = json.loads((BASE / "manifest.json").read_text())
    assert sha(BASE / "testbench.spice") == meta["deck_sha256"]
    for key in [
        "common.spice",
        "led.spice",
        "route_b.spice",
        "pdk/design.ngspice",
        "pdk/sm141064.ngspice",
    ]:
        assert sha(SOURCE / "inputs" / key) == meta["inputs"][key]
    stim = json.loads((BASE / "stimulus.json").read_text())
    n = len(stim["bits"]) if full else 448
    bits = np.array(stim["bits"][:n], dtype=int)
    ui = ETA / (rate * 1e9)
    lines = []
    for line in src.splitlines():
        a = line.split()
        if not a:
            continue
        first = a[0].lower()
        if first == "vd0":
            line = "VD0 data0_src 0" + pulse(bits, ui, 3.3)
        elif first in SHARED:
            val = float(a[-1]) * (1 / count if first.startswith("c") else count)
            line = " ".join(a[:-1] + [f"{val:.16g}"])
        lines.append(line.replace("../inputs/", "inputs/"))
    vectors = ["i(vsense)", "v(vdd)", "v(vin)", "v(led_feed)", "v(out)"]
    for v, port in zip(VOLTS, PORTS):
        vectors.extend([f"v({v})", f"i({port})"])
    stop = n * ui
    step = ui / 40
    lines += [
        ".save " + " ".join(vectors),
        ".control",
        "set filetype=binary",
        f"tran {step:.16g} {stop:.16g} 0 {step:.16g}",
        "write wave.raw " + " ".join(vectors),
        "quit",
        ".endc",
        ".end",
    ]
    deck = folder / "bench.spice"
    deck.write_text("\n".join(lines) + "\n")
    raw = folder / "wave.raw"
    previous = folder / "run.json"
    if previous.exists():
        old = json.loads(previous.read_text())
        if (
            old["deck_sha256"] == sha(deck)
            and (folder / "wave.raw.gz").is_file()
            and old["waveform_sha256"] == sha(folder / "wave.raw.gz")
        ):
            return name
    log = folder / "ngspice.log"
    with log.open("w") as stream:
        subprocess.run(
            ["ngspice", "-b", deck.name],
            cwd=folder,
            stdout=stream,
            stderr=subprocess.STDOUT,
            check=True,
        )
    assert raw.is_file() and "simulation(s) aborted" not in log.read_text()
    with raw.open("rb") as inp, (folder / "wave.raw.gz").open("wb") as target:
        with gzip.GzipFile(
            fileobj=target, mode="wb", compresslevel=3, mtime=0, filename=""
        ) as out:
            shutil.copyfileobj(inp, out)
    raw.unlink()
    write_json(
        previous,
        dict(
            case=name,
            corner="TT, 27 C, nominal",
            net_Gbps=rate,
            UI_s=ui,
            symbols=n,
            synchronous_lanes=count,
            deck_sha256=sha(deck),
            parent_deck_sha256=meta["deck_sha256"],
            source_inputs=meta["inputs"],
            stimulus_sha256=sha(BASE / "stimulus.json"),
            waveform_sha256=sha(folder / "wave.raw.gz"),
            ngspice_log_sha256=sha(log),
            ngspice_version=subprocess.check_output(
                ["ngspice", "-v"], text=True
            ).splitlines()[1],
        ),
    )
    print("completed", name, flush=True)
    return name


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("--part", choices=["all", "frame", "sync"], default="all")
    args = p.parse_args()
    cases = [(3.2, 1, True)] if args.part in ["all", "frame"] else []
    if args.part in ["all", "sync"]:
        cases += [(r, n, False) for r in [1.6, 3.2] for n in [1, 4, 16, 64]]
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
        list(pool.map(lambda c: bench(*c), cases))
