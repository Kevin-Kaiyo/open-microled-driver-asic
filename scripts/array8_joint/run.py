"""Test process, temperature, rail and a frozen GF180 mismatch draw together on the R3 GDS extraction."""

import argparse
import gzip
import json
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from workpaths import EV, RAW, ROOT

sys.path.insert(0, str(ROOT / "scripts/array8_active_display"))
import run as parent
from audit import area

MODEL = ROOT / "build/array8-active-layout/r3/sim/array8_active_rc.spice"
CORNERS = {
    "hot": ("ss", 85, 0.95, 0.95),
    "cold": ("ff", -40, 1.05, 1.05),
    "tt": ("typical", 27, 1.0, 1.0),
    "hotLEDhigh": ("ss", 85, 0.95, 1.05),
    "coldLEDlow": ("ff", -40, 1.05, 0.95),
}
PORTS = parent.expected_ports(MODEL)
DRIVERS = {}
for line in MODEL.read_text().splitlines():
    match = re.match(r"^(X\d+) VSS\.\S+ G(\d+)\.\S+ K(\d+)\.\S+ \S+ nfet_06v0 ", line)
    if match:
        assert match[2] == match[3]
        DRIVERS[int(match[2])] = match[1].lower()
assert (
    len(DRIVERS) == 64
    and parent.sha(MODEL)
    == "8245655dff61db72b4c8845a8c887821947576feb3b29975088c6ccbbe97d28e"
)


def stimulus(k, mode, group, width):
    g = k // group
    ngroup = 64 // group
    if mode == "screen":
        # Edge rows only, separated by dark time. Extrapolate measured dark current separately.
        groups = list(range(8 // group)) + list(range(ngroup - 8 // group, ngroup))
        spans = [
            (16 + 12 * j, 17 + 12 * j + width * 0.001)
            for j, test in enumerate(groups)
            if g == test
        ]
        t0 = 16 + 12 * len(groups)
        spans += [
            (t0 + 26 * j, t0 + 26 * j + 22)
            for j, test in enumerate(groups)
            if g == test
        ]
        full = t0 + 26 * len(groups)
        return spans + [(full + 3, full + 30)], full + 32
    if mode == "frame":
        slot = 256 // ngroup
        return [
            (2 + 256 * j + g * slot, 3 + 256 * j + g * slot + width * 0.001)
            for j in range(2)
        ], 514
    if mode == "dc":
        return [(8, 36), (44 + 32 * g, 72 + 32 * g)], 48 + 32 * ngroup
    raise ValueError(mode)


def run(case):
    corner, seed, group, mode, step, set_mv, width = case
    proc, temp, rail, led_rail = CORNERS[corner]
    key = f"{corner}-s{seed}-g{group}-{mode}-h{step}-v{set_mv}-w{width}"
    d = RAW / key
    d.mkdir(parents=True, exist_ok=True)
    EV.mkdir(parents=True, exist_ok=True)
    input_path = d / "bench.spice"
    log_path = d / "ngspice.log"
    trace_path = d / "trace.gz"
    meta = EV / (key + ".json")
    base = parent.deck(
        d, MODEL, parent.FULL, "stagger", step, PORTS, parent.offsets(), True, False
    )
    led = parent.INPUTS / "microled.spice"
    model = led.read_text().replace(
        "DLED anode cathode LED_SYNTHETIC\n",
        "DLED anode cathode LED_SYNTHETIC temp=27\n",
    )
    assert model != led.read_text()
    lines = []
    for line in base.splitlines():
        if line == ".control":
            break
        if line.endswith('/microled.spice"'):
            line = model.rstrip()
        if line.endswith('" typical'):
            line = line[:-7] + proc
        if line.startswith(".temp "):
            line = f".temp {temp}"
        if line.startswith(".param sw_stat"):
            line = line.replace("sw_stat_mismatch=0", "sw_stat_mismatch=1")
        if line.startswith("VSET "):
            line = f"VSET vset 0 {set_mv / 1000:g}"
        if line.startswith(
            ("VREFRAIL ", "VSAFE ", "VBUF ", "VLED ", "VARR ", "VRAW ", "VPERMIT ")
        ):
            bits = line.split()
            factor = led_rail if bits[0] in ("VARR", "VLED") else rail
            bits[-1] = f"{float(bits[-1]) * factor:g}"
            line = " ".join(bits)
        m = re.match(r"VCMD(\d+) ", line)
        if m:
            k = int(m[1])
            spans, end = stimulus(k, mode, group, width)
            pwl = ["0 0"]
            for start, stop in spans:
                pwl.extend(
                    (
                        f"{start:.6f}u 0",
                        f"{start + 0.01:.6f}u {3.3 * rail:g}",
                        f"{stop:.6f}u {3.3 * rail:g}",
                        f"{stop + 0.01:.6f}u 0",
                    )
                )
            line = f"VCMD{k} d{k} 0 PWL(" + " ".join(pwl) + ")"
        lines.append(line)
    probes = parent.CURRENTS + ["i(vledload)", "v(bias)"]
    lines += [
        ".control",
        "set numdgt=15",
        "set wr_singlescale",
        f"setseed {seed}",
        "reset",
        "option klu",
        "save " + " ".join(probes),
        f"tran 50n {end}u 0 {step}n",
        "wrdata wave.tmp " + " ".join(probes),
    ]
    for k in range(64):
        dev = DRIVERS[k]
        lines += [
            f"let dv=@m.xarr.{dev}.m0[delvto]",
            f"let mu=@m.xarr.{dev}.m0[mulu0]",
            f"echo {k} $&dv $&mu >> draws.txt",
        ]
    deck = "\n".join(lines + ["quit", ".endc", ".end", ""])
    if meta.exists():
        record = json.loads(meta.read_text())
        assert (
            input_path.read_text() == deck
            and parent.sha(trace_path) == record["trace_sha256"]
        )
        return record
    input_path.write_text(deck)
    (d / "draws.txt").unlink(missing_ok=True)
    with log_path.open("wb") as out:
        subprocess.run(
            ["ngspice", "-b", "bench.spice"],
            cwd=d,
            stdout=out,
            stderr=subprocess.STDOUT,
            check=True,
        )
    assert not re.search(
        r"Error:|simulation\(s\) aborted|timestep too small",
        log_path.read_text(),
        re.IGNORECASE,
    )
    a = np.loadtxt(d / "wave.tmp")
    assert (
        a.shape[1] == 67
        and np.isfinite(a).all()
        and np.all(np.diff(a[:, 0]) > 0)
        and abs(a[-1, 0] * 1e6 - end) < 1e-6
    )
    t = a[:, 0]
    currents = a[:, 1:65]
    draws = np.loadtxt(d / "draws.txt")
    assert (
        draws.shape == (64, 3)
        and np.array_equal(draws[:, 0], np.arange(64))
        and len(set(draws[:, 1])) >= 60
    )

    def steady(start, end):
        v = currents[(t >= start * 1e-6) & (t <= end * 1e-6)] * 1e6
        assert len(v) >= 4
        return v.mean(axis=0), float(np.ptp(v, axis=0).max())

    record = {
        "corner": corner,
        "process": proc,
        "temp_C": temp,
        "rail_factor": rail,
        "LED_rail_factor": led_rail,
        "LED_temp_C": 27,
        "seed": seed,
        "simultaneous": group,
        "mode": mode,
        "step_ns": step,
        "set_mV": set_mv,
        "width_extra_ns": width,
        "model_sha256": parent.sha(MODEL),
        "deck_sha256": parent.sha(input_path),
        "log_sha256": parent.sha(log_path),
        "draws_sha256": parent.sha(d / "draws.txt"),
        "native_rows": len(t),
    }
    if mode == "frame":
        record["q_pC"] = (area(t, currents, 258e-6, 514e-6) * 1e12).tolist()
    elif mode == "dc":
        full, drift = steady(31, 35.9)
        ref = []
        for g in range(64 // group):
            row, noise = steady(67 + 32 * g, 71.9 + 32 * g)
            ref.extend(row[g * group : (g + 1) * group])
            drift = max(drift, noise)
        record.update(full_uA=full.tolist(), ref_uA=ref, drift_uA=drift)
    else:
        ids = list(range(8)) + list(range(56, 64))
        groups = list(dict.fromkeys(i // group for i in ids))
        t0 = 16 + 12 * len(groups)
        t1 = t0 + 26 * len(groups)
        full, drift = steady(t1 + 24, t1 + 29.9)
        dark, _ = steady(10, 15)
        q = []
        ref = []
        for j, g in enumerate(groups):
            start = 15 + 12 * j
            span = 12
            val = area(
                t, currents, start * 1e-6, (start + span) * 1e-6
            ) * 1e12 + dark * (256 - span)
            v, noise = steady(t0 + 26 * j + 17, t0 + 26 * j + 21.9)
            drift = max(drift, noise)
            q.extend(val[g * group : (g + 1) * group])
            ref.extend(v[g * group : (g + 1) * group])
        record.update(
            ids=ids,
            full_uA=full.tolist(),
            ref_uA=ref,
            q_pC=q,
            drift_uA=drift,
            relative_error_pct=(100 * (np.array(q) / ref - 1)).tolist(),
        )
    if "drift_uA" in record:
        assert record["drift_uA"] < 0.05, (key, record["drift_uA"])
    with (
        (d / "wave.tmp").open("rb") as src,
        trace_path.open("wb") as dest,
        gzip.GzipFile(
            fileobj=dest, mode="wb", filename="", mtime=0, compresslevel=2
        ) as gz,
    ):
        shutil.copyfileobj(src, gz)
    (d / "wave.tmp").unlink()
    record["trace_sha256"] = parent.sha(trace_path)
    meta.write_text(json.dumps(record, indent=2, allow_nan=False) + "\n")
    print(
        key,
        min(record.get("q_pC", record.get("full_uA"))),
        max(record.get("q_pC", record.get("full_uA"))),
        flush=True,
    )
    return record


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corners", nargs="+", choices=CORNERS, required=True)
    p.add_argument("--seeds", type=int, nargs="+", required=True)
    p.add_argument("--groups", type=int, nargs="+", choices=[2, 4, 8], required=True)
    p.add_argument(
        "--modes", nargs="+", choices=["screen", "dc", "frame"], default=["screen"]
    )
    p.add_argument("--step", type=int, default=250)
    p.add_argument("--set-mv", type=int, default=500)
    p.add_argument("--width", type=int, default=0)
    p.add_argument("--jobs", type=int, default=2)
    a = p.parse_args()
    with ThreadPoolExecutor(max_workers=a.jobs) as pool:
        list(
            pool.map(
                run,
                [
                    (c, s, g, m, a.step, a.set_mv, a.width)
                    for c in a.corners
                    for s in a.seeds
                    for g in a.groups
                    for m in a.modes
                ],
            )
        )
