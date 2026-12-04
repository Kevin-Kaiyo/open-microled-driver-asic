"""Run paired noise injections on the frozen cold/fast R3 display extraction."""

import argparse
import gzip
import hashlib
import json
import math
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "build/array8-ref-noise"
EV = ROOT / "evidence/array8-ref-noise"
DOC = ROOT / "docs/research/array8-reference"
BASE = ROOT / "build/array8-pvt/ff_-40_105_frame_w0_v497_s50_d16000/bench.spice"
BASE_SHA = "973ff855c7f3f8f11a6dac52d2c51c29bfe839b8552d6c9b2b5cb73f5acfeae2"
MODEL = ROOT / "build/array8-active-layout/r3/sim/array8_active_rc.spice"
MODEL_SHA = "8245655dff61db72b4c8845a8c887821947576feb3b29975088c6ccbbe97d28e"
VSET = 0.497
FRAME_US = 256.0
F0 = 1e6 / FRAME_US
CENTER = 258.505e-6
PROBES = [f"i(vs{i})" for i in range(64)] + [
    "v(dacout)",
    "v(vset)",
    "v(sense)",
    "i(vledload)",
    "v(bias)",
]
FREQUENCIES = {"frame": 1, "group": 16, "slot4": 64}
CASES = {"quiet": []}
for band, multiplier in FREQUENCIES.items():
    for sign in (-1, 1):
        CASES[band + ("-neg" if sign < 0 else "-pos")] = [
            (multiplier, 0.0005, sign * 90.0)
        ]
# Three coherent engineering spurs. Sum of individual peaks bounds their aggregate.
CASES["frame-stress"] = [(1, 0.002, 90.0)]
CASES["three-spurs"] = [(1, 0.00025, 30), (16, 0.00015, 170), (64, 0.00010, -40)]


def random_phase_noise(seed):
    """One explicit periodic band-limited noise realization, bounded in continuous time."""
    harmonics = np.array([1, 2, 4, 7, 10, 14, 19, 25, 32, 40, 51, 64])
    phase = np.random.default_rng(seed).uniform(-math.pi, math.pi, len(harmonics))
    phase_axis = np.arange(16384)[:, None] * (2 * math.pi / 16384)
    peak_grid = np.max(np.abs(np.sin(phase_axis * harmonics + phase).sum(axis=1)))
    # A bound on |dx/dtheta| is sum(k). Every phase lies within half a grid step.
    peak_bound = peak_grid + math.pi * harmonics.sum() / len(phase_axis)
    return [
        (int(k), float(0.0005 / peak_bound), math.degrees(p))
        for k, p in zip(harmonics, phase)
    ]


for seed in (1701, 1702):
    CASES[f"noise-{seed}"] = random_phase_noise(seed)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def expected_signal(t, coefficients):
    value = np.zeros_like(t) + VSET
    for tone, amplitude, phase in coefficients:
        value += amplitude * np.sin(
            2 * math.pi * tone * F0 * (t - CENTER) + math.radians(phase)
        )
    return value


def ref_time(group):
    # Groups 1..15 follow the end of frame 2; group 0 has one extra whole-frame delay.
    return 514 + 16 * group if group else 770


def make_deck(case, coefficients, step):
    source = BASE.read_text()
    assert sha(BASE) == BASE_SHA and sha(MODEL) == MODEL_SHA
    assert BASE.parent.parent.parent == RAW.parent
    header = source.split(".control\n")[0]
    terms = []
    for tone, amplitude, phase in coefficients:
        terms.append(
            f"{amplitude:g}*sin({2 * math.pi * tone * F0:.16g}*(time-{CENTER:.10g})+({math.radians(phase):.16g}))"
        )
    error = "+".join(terms) or "0"
    old = "VSET vset 0 0.497"
    new = "\n".join(
        [
            "* DAC 12 bit, 1.024 V full scale, code 1988. Internal ripple + finite output R.",
            "VSET dacbase 0 0.497",
            f"BDAC dacout dacbase v={error}",
            "RDAC dacout vset 50",
        ]
    )
    assert header.count(old) == 1
    lines = header.replace(old, new).splitlines()
    for index, line in enumerate(lines):
        if line.startswith("VCMD"):
            pixel = int(line.split()[0][4:])
            when = ref_time(pixel // 4)
            # Preserve both original display frames verbatim before appending calibration patterns.
            assert line.endswith(")")
            times = [
                (when - 12, 0),
                (when - 11.99, 3.465),
                (when + 3, 3.465),
                (when + 3.01, 0),
                (780, 0),
                (780.01, 3.465),
            ]
            lines[index] = (
                line[:-1] + " " + " ".join(f"{t:.6f}u {v:g}" for t, v in times) + ")"
            )
    probes = " ".join(PROBES)
    lines += [
        ".control",
        "set numdgt=15",
        "set wr_singlescale",
        "save " + probes,
        f"tran 100n 1056u 0 {step}n",
        "wrdata wave.tmp " + probes,
        "quit",
        ".endc",
        ".end",
        "",
    ]
    return "\n".join(lines)


def integrate(t, y, lo, hi):
    selected = (t > lo) & (t < hi)
    edges = [[np.interp(x, t, col) for col in y.T] for x in (lo, hi)]
    return np.trapezoid(
        np.vstack((edges[0], y[selected], edges[1])), np.r_[lo, t[selected], hi], axis=0
    )


def native(case, step):
    coefficients = CASES[case]
    key = f"{case}-h{step}"
    folder = RAW / key
    folder.mkdir(parents=True, exist_ok=True)
    EV.mkdir(parents=True, exist_ok=True)
    source = make_deck(case, coefficients, step)
    deck, log, raw, gz = (
        folder / k for k in ("bench.spice", "ngspice.log", "wave.tmp", "trace.txt.gz")
    )
    ledger = folder / "measure.json"
    if ledger.exists():
        record = json.loads(ledger.read_text())
        assert (
            deck.read_text() == source
            and sha(gz) == record["trace_sha256"]
            and sha(log) == record["log_sha256"]
        )
        return
    deck.write_text(source)
    with log.open("wb") as writer:
        subprocess.run(
            ["ngspice", "-b", deck.name],
            cwd=folder,
            stdout=writer,
            stderr=subprocess.STDOUT,
            check=True,
        )
    text = log.read_text()
    assert (
        text.rstrip().endswith("ngspice-47 done")
        and "simulation(s) aborted" not in text
        and "timestep too small" not in text.lower()
    ), key
    a = np.loadtxt(raw)
    t, y = a[:, 0], a[:, 1:65]
    assert (
        np.all(np.isfinite(a))
        and a.shape[1] == 1 + len(PROBES)
        and np.all(np.diff(t) > 0)
    )
    assert (
        abs(t[-1] - 1056e-6) < 1e-12
        and np.max(np.abs(a[:, 65] - expected_signal(t, coefficients))) < 1e-8
    )
    q = integrate(t, y, 258e-6, 514e-6) * 1e12
    matched_current = []
    for group in range(16):
        target = ref_time(group) + 0.005
        ix = slice(group * 4, group * 4 + 4)
        # The mean plateau current over the very same phase and 50%-crossing integration width.
        matched_current.extend(
            integrate(t, y[:, ix], target * 1e-6, (target + 1) * 1e-6) * 1e12
        )
    full = integrate(t, y, 800e-6, 1056e-6) * 1e6 / (256e-6)
    full_samples = y[(t >= 800e-6) & (t <= 1056e-6)] * 1e6
    gate = (
        (np.abs(q - 100) <= 2)
        & (np.abs(q / np.array(matched_current) - 1) <= 0.02)
        & (np.abs(full - 100) <= 5)
    )
    with (
        raw.open("rb") as src,
        gz.open("wb") as dest,
        gzip.GzipFile(
            filename="", fileobj=dest, mode="wb", mtime=0, compresslevel=3
        ) as out,
    ):
        shutil.copyfileobj(src, out)
    raw.unlink()
    result = {
        "case": case,
        "maxstep_ns": step,
        "noise_components": coefficients,
        "frame_us": [258, 514],
        "full_average_us": [800, 1056],
        "q_pC": q.tolist(),
        "phase_matched_uA": matched_current,
        "relative_pct": (100 * (q / np.array(matched_current) - 1)).tolist(),
        "full_uA": full.tolist(),
        "full_instantaneous_envelope_uA": [
            float(full_samples.min()),
            float(full_samples.max()),
        ],
        "passed": int(gate.sum()),
        "min_q_pC": q.min(),
        "max_q_pC": q.max(),
        "worst_high_pixel": int(q.argmax()),
        "native_rows": len(a),
        "deck_sha256": sha(deck),
        "trace_sha256": sha(gz),
        "log_sha256": sha(log),
        "base_deck_sha256": BASE_SHA,
        "pex_sha256": MODEL_SHA,
    }
    ledger.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(key, result["passed"], result["max_q_pC"], len(a), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cases", nargs="+", choices=list(CASES))
    p.add_argument("--step", type=int, default=200)
    p.add_argument("--jobs", type=int, default=3)
    a = p.parse_args()
    with ThreadPoolExecutor(max_workers=a.jobs) as pool:
        list(pool.map(lambda case: native(case, a.step), a.cases))
