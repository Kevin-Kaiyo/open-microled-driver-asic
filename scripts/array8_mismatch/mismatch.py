"""Seeded local FET mismatch on the unchanged 8x8 R3 extracted display array."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/array8_active_display"))
import run as base

RAW = ROOT / "build/array8-mismatch"
EV = ROOT / "evidence/array8-mismatch"
MODEL = ROOT / "build/array8-active-layout/r3/sim/array8_active_rc.spice"
PORTS = base.expected_ports(MODEL)
PHASE = base.offsets()
OUTPUT = {}
for line in MODEL.read_text().splitlines():
    m = re.match(r"^(X\d+) \S+ G(\d+)\.t\d+ K(\d+)\.t\d+ .* nfet_06v0 ", line)
    if m:
        assert m[2] == m[3]
        OUTPUT[int(m[2])] = m[1].lower()
assert len(OUTPUT) == 64
SEEDS = range(7101, 7117)


def write(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


def points(cmd):
    return "PWL(" + " ".join(f"{t:.9f}u {v:g}" for t, v in cmd) + ")"


def bench(
    dir,
    seed,
    kind,
    enabled,
    temp,
    width,
    step,
    model=MODEL,
    process="typical",
    rail=100,
    half=False,
    vset_mV=500,
):
    orig = base.deck(dir, model, base.FULL, "stagger", 100, PORTS, PHASE, True, False)
    orig = orig.replace(
        "sw_stat_mismatch=0", f"sw_stat_mismatch={int(enabled)}"
    ).replace(".temp 27", f".temp {temp}")
    if (process, temp, rail) != ("typical", 27, 100):
        led = base.INPUTS / "microled.spice"
        definition = led.read_text().replace(
            "DLED anode cathode LED_SYNTHETIC\n",
            "DLED anode cathode LED_SYNTHETIC temp=27\n",
        )
        assert definition.count("temp=27") == 1
        orig = orig.replace(
            f'.include "{os.path.relpath(led, dir)}"', definition
        ).replace('ngspice" typical\n', f'ngspice" {process}\n')
        for source in ("VREFRAIL", "VSAFE", "VBUF", "VLED", "VRAW", "VPERMIT", "VARR"):
            orig, n = re.subn(
                rf"(?m)^({source} \S+ 0 )([0-9.]+)$",
                lambda m: m[1] + f"{float(m[2]) * rail / 100:.9g}",
                orig,
            )
            assert n == 1
    if vset_mV != 500:
        assert orig.count("VSET vset 0 .5\n") == 1
        orig = orig.replace("VSET vset 0 .5\n", f"VSET vset 0 {vset_mV / 1000:.9f}\n")
    high = 3.3 * rail / 100
    head = []
    end = 42 if kind == "dc" else 514 if kind == "frame" else (398 if half else 326)
    for line in orig.splitlines():
        if line == ".control":
            break
        if line.startswith("VCMD"):
            k = int(re.match(r"VCMD(\d+)", line)[1])
            r = k // 8
            if kind == "dc":
                stim = f"{high:.9g}"
            elif kind == "rows" and half:
                start = 3 + 24 * (2 * r + int(k % 8 >= 4))
                stim = points(
                    [
                        (0, 0),
                        (start, 0),
                        (start + 0.01, high),
                        (start + 24, high),
                        (start + 24.01, 0),
                    ]
                )
            elif kind == "rows":
                stim = points(
                    [
                        (0, 0),
                        (3 + 40 * r, 0),
                        (3.01 + 40 * r, high),
                        (43 + 40 * r, high),
                        (43.01 + 40 * r, 0),
                    ]
                )
            else:
                stim = f"PULSE(0 {high:.9g} {2 + PHASE[k] + 16 * int(half and k % 8 >= 4)}u 10n 10n {990 + int(width[k])}n 256u)"
            line = f"VCMD{k} d{k} 0 {stim}"
        head.append(line)
    names = base.CURRENTS + ["i(vledload)", "v(bias)"]
    head += [
        ".control",
        "set numdgt=15",
        "set wr_singlescale",
        f"setseed {seed}",
        "reset",
        "option klu",
        "save " + " ".join(names),
        f"tran 50n {end}u 0 {step}n",
        "wrdata data.tmp " + " ".join(names),
    ]
    for idx in range(64):
        x = OUTPUT[idx]
        head.extend(
            [
                f"let dv=@m.xarr.{x}.m0[delvto]",
                f"let mu=@m.xarr.{x}.m0[mulu0]",
                f"echo {idx} $&dv $&mu >> draws.txt",
            ]
        )
    return "\n".join([*head, "quit", ".endc", ".end", ""])


def run(
    seed,
    kind,
    enabled=True,
    temp=27,
    width=None,
    step=None,
    suffix="",
    model=MODEL,
    process="typical",
    rail=100,
    half=False,
    vset_mV=500,
):
    if width is None:
        width = np.zeros(64, int)
    if step is None:
        step = {"dc": 350, "rows": 500, "frame": 100}[kind]
    tag = f"{kind}-s{seed}-m{int(enabled)}-t{temp}-h{step}" + suffix
    if (process, rail) != ("typical", 100):
        tag += f"-{process}-v{rail}"
    if half:
        tag += "-quad"
    if vset_mV != 500:
        tag += f"-vset{vset_mV}"
    directory = RAW / tag
    directory.mkdir(exist_ok=True, parents=True)
    path = directory / "bench.spice"
    trace = directory / "trace.gz"
    out = directory / "result.json"
    text = bench(
        directory,
        seed,
        kind,
        enabled,
        temp,
        width,
        step,
        model,
        process,
        rail,
        half,
        vset_mV,
    )
    if out.exists():
        d = json.loads(out.read_text())
        assert d["deck"] == hashlib.sha256(text.encode()).hexdigest() and d[
            "wave"
        ] == base.sha(trace)
        return d
    path.write_text(text)
    for f in ("draws.txt", "data.tmp"):
        (directory / f).unlink(missing_ok=True)
    with (directory / "ngspice.log").open("w") as f:
        subprocess.run(
            ["ngspice", "-b", path.name],
            cwd=directory,
            stdout=f,
            stderr=subprocess.STDOUT,
            check=True,
            timeout=3600,
        )
    log = (directory / "ngspice.log").read_text()
    if re.search(
        r"^Error:|timestep too small|simulation\(s\) aborted", log, re.M | re.I
    ):
        raise RuntimeError(tag + " " + log[-800:])
    arr = np.loadtxt(directory / "data.tmp")
    t = arr[:, 0] * 1e6
    assert np.isfinite(arr).all() and (np.diff(t) > 0).all() and t[0] == 0
    draws = np.loadtxt(directory / "draws.txt")
    assert draws.shape == (64, 3) and np.array_equal(draws[:, 0], np.arange(64))
    if enabled:
        assert len(np.unique(draws[:, 1])) >= 60
    else:
        assert (draws[:, 1] == 0).all() and (draws[:, 2] == 1).all()
    curr = arr[:, 1:65] * 1e6
    d = dict(
        case=tag,
        seed=seed,
        mode=kind,
        local=enabled,
        process=process,
        pixels_per_group=4 if half else 8,
        rails_percent=rail,
        temp_C=temp,
        vset_mV=vset_mV,
        maxstep_ns=step,
        deck=base.sha(path),
        model=base.sha(model),
        threshold_offsets_mV=(draws[:, 1] * 1000).tolist(),
        mobility_scales=draws[:, 2].tolist(),
        history_checked_samples=len(t),
        width_ns=(1000 + width).tolist(),
    )
    if kind == "frame":
        assert abs(t[-1] - 514) < 1e-6
        mask = (t > 258) & (t < 514)
        val = np.vstack(([np.interp(258, t, a) for a in curr.T], curr[mask], curr[-1]))
        d["q_pC"] = np.trapezoid(val, np.r_[258, t[mask], 514], axis=0).tolist()
    else:
        assert abs(t[-1] - (42 if kind == "dc" else (398 if half else 326))) < 1e-6
        starts = np.full(64, 36) if kind == "dc" else 37 + 40 * (np.arange(64) // 8)
        if half and kind == "rows":
            starts = 21 + 24 * (np.arange(64) // 4)
        current = []
        drift = []
        for i in range(64):
            samples = curr[(t >= starts[i]) & (t <= starts[i] + 5), i]
            assert len(samples) >= 8
            current.append(float(samples.mean()))
            drift.append(float(np.ptp(samples)))
        d["current_uA"] = current
        d["max_tail_drift_uA"] = max(drift)
        d["monitor_uA"] = float(arr[-1, 65] * 1e6)
        assert d["max_tail_drift_uA"] < 0.05 and np.all(np.array(current) > 70), d
    with (
        (directory / "data.tmp").open("rb") as a,
        trace.open("wb") as b,
        gzip.GzipFile(fileobj=b, filename="", mtime=0, mode="wb", compresslevel=1) as z,
    ):
        shutil.copyfileobj(a, z)
    (directory / "data.tmp").unlink()
    d.update(
        wave=base.sha(trace),
        draws=base.sha(directory / "draws.txt"),
        log=base.sha(directory / "ngspice.log"),
    )
    write(out, d)
    print(
        tag,
        "range",
        min(d.get("current_uA", d.get("q_pC"))),
        max(d.get("current_uA", d.get("q_pC"))),
        flush=True,
    )
    return d


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["dc", "rows", "frame", "screen"])
    parser.add_argument("--seed", type=int, default=7101)
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--null", action="store_true")
    parser.add_argument("--temp", type=int, default=27)
    parser.add_argument("--step", type=int)
    parser.add_argument("--suffix", default="")
    a = parser.parse_args()
    if a.mode == "screen":
        cases = [(s, True, "") for s in SEEDS] + [
            (7101, True, "-repeat"),
            (7101, False, ""),
            (7116, False, ""),
        ]
        with ThreadPoolExecutor(max_workers=a.jobs) as pool:
            parsed = list(
                pool.map(
                    lambda spec: run(spec[0], "dc", spec[1], suffix=spec[2]), cases
                )
            )
        write(EV / "dc-screen.json", parsed)
    else:
        run(a.seed, a.mode, not a.null, a.temp, step=a.step, suffix=a.suffix)
