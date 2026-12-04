"""Score the R3 array at identical PWM timings with a finite DAC and RSET errors."""

import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUTROOT = Path(os.environ.get("ARRAY8_REF_BUDGET_RERUN", ROOT)).expanduser().resolve()
OUT = OUTROOT / "build/array8-ref-budget"
EV = OUTROOT / "evidence/array8-ref-budget"
DOC = OUTROOT / "docs/research/array8-reference"
PVT = ROOT / "build/array8-pvt"
MODEL = ROOT / "build/array8-active-layout/r3/sim/array8_active_rc.spice"
LED_TEMP = "DLED anode cathode LED_SYNTHETIC temp=27"
SOURCES = {"ff": "ff_-40_105", "ss": "ss_85_95"}
PREVIOUS = json.loads((ROOT / "evidence/array8-pvt/pvt.json").read_text())["records"]
LSB = 0.25  # millivolts


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


@dataclass(frozen=True)
class Conditions:
    corner: str = "ff"
    code: int = 1988
    offset_mV: float = 0.0
    gain_pct: float = 0.0
    inl_lsb: float = 0.0
    resistor_pct: float = 0.0
    noise_mV: float = 0.0
    # ripple is a coherent disturbance. floor/ceiling tests hold its signed peak for both frames.
    noise_kind: str = "dc"
    maxstep_ns: int = 250

    @property
    def vdc_mV(self):
        return (
            self.code * LSB * (1 + self.gain_pct / 100)
            + self.offset_mV
            + self.inl_lsb * LSB
        )


def edge(corner, side, revised=False, kind="dc", step=250):
    return Conditions(
        corner=corner,
        code=1986 if revised else 1988,
        offset_mV=side * (0.1 if revised else 0.5),
        gain_pct=side * (0.02 if revised else 0.1),
        inl_lsb=side * 0.5,
        resistor_pct=-side * (0.1 if revised else 1),
        noise_mV=side * 0.5,
        noise_kind=kind,
        maxstep_ns=step,
    )


CASES = {
    "ff-wide-plus": edge("ff", 1),
    "ff-wide-minus": edge("ff", -1),
    "ff-narrow-plus": edge("ff", 1, True),
    "ss-narrow-minus": edge("ss", -1, True),
    "ff-rset-low": Conditions(resistor_pct=-1),
    "ff-dac-high": Conditions(offset_mV=0.5, gain_pct=0.1, inl_lsb=0.5),
    "ff-ripple-plus": Conditions(noise_mV=0.5, noise_kind="sine"),
    "ff-narrow-minus": edge("ff", -1, True),
    "ss-narrow-plus": edge("ss", 1, True),
    "ff-rset-high": Conditions(resistor_pct=1),
    "ff-dac-low": Conditions(offset_mV=-0.5, gain_pct=-0.1, inl_lsb=-0.5),
    "ff-rset-0p1-low": Conditions(resistor_pct=-0.1),
    "ff-only-0p1": Conditions(
        offset_mV=0.5, gain_pct=0.1, inl_lsb=0.5, resistor_pct=-0.1, noise_mV=0.5
    ),
    "ff-wide-sine": edge("ff", 1, kind="sine"),
    "ff-narrow-sine": edge("ff", 1, True, "sine"),
    "ss-narrow-sine": edge("ss", -1, True, "sine"),
    "ff-zero": Conditions(),
    "ff-one-code-lower": replace(edge("ff", 1, True), code=1985),
    "ss-one-code-lower": replace(edge("ss", -1, True), code=1985),
}


def integral(t, vals, lo_us, hi_us):
    """Integrate SI branch currents on native timesteps including linearly interpolated endpoints."""
    a, b = lo_us * 1e-6, hi_us * 1e-6
    assert t[0] <= a and b <= t[-1] + 1e-15 and b > a
    i = np.searchsorted(t, a, side="right")
    j = np.searchsorted(t, b, side="left")
    endpoints = np.array(
        [[np.interp(p, t, vals[:, k]) for k in range(vals.shape[1])] for p in (a, b)]
    )
    return np.trapezoid(
        np.vstack((endpoints[0], vals[i:j], endpoints[1])), np.r_[a, t[i:j], b], axis=0
    )


def reference(c):
    dc = c.vdc_mV
    # Peak of this tone lies at the pulse midpoint in every phase group.
    if c.noise_kind == "sine":
        src = f"DC {dc / 1000:.10f} SIN({dc / 1000:.10f} {abs(c.noise_mV) / 1000:.10f} 62.5k 0 0 {33.75 if c.noise_mV > 0 else 213.75})"
    else:
        src = f"{(dc + c.noise_mV) / 1000:.10f}"
    return f"VSET dac_ideal 0 {src}\nRDAC dac_ideal vset 50"


def make_deck(c, folder):
    key = SOURCES[c.corner] + "_frame_w0_v497_s50_d16000"
    source = PVT / key / "bench.spice"
    ref = next(r for r in PREVIOUS if r["key"] == key)
    assert sha(source) == ref["deck_sha256"] and sha(MODEL) == ref["model_sha256"]
    text = source.read_text()

    # Preserve source paths when running in a separate output directory.
    def relocate(m):
        return (
            m[1]
            + os.path.relpath((source.parent / m[2]).resolve(strict=True), folder)
            + '"'
        )

    text = re.sub(r'^(\.(?:lib|include) ")([^"]+)"', relocate, text, flags=re.MULTILINE)
    assert (
        LED_TEMP in text
        and text.count("VSET vset 0 0.497") == 1
        and text.count("RSET sense 0 5000") == 1
    )
    text = text.replace("VSET vset 0 0.497", reference(c)).replace(
        "RSET sense 0 5000", f"RSET sense 0 {5000 * (1 + c.resistor_pct / 100):.8f}"
    )
    hi = 3.465 if c.corner == "ff" else 3.135
    # Follow the second full frame with all-on and 16 same-group DC holds.
    # Each starts at the same ripple phase; adjacent current windows span full periods.
    for k in range(64):
        block = 1 + k // 4
        hold = 530 + 48 * block
        tail = f" 530u 0 530.01u {hi} 576u {hi} 576.01u 0 {hold}u 0 {hold + 0.01:g}u {hi} {hold + 46}u {hi} {hold + 46.01:g}u 0)"
        text, n = re.subn(
            rf"^(VCMD{k} [^\n]+)\)$",
            lambda m, suffix=tail: m[1] + suffix,
            text,
            flags=re.MULTILINE,
        )
        assert n == 1
    # Publish the explicit probe order; columns 65-70 follow currents 1-64.
    probes = (
        " ".join(f"i(vs{k})" for k in range(64))
        + " v(dac_ideal) v(vset) v(sense) i(vledload) v(bias) i(vset)"
    )
    for prefix in ("save", "wrdata run.tmp"):
        text, n = re.subn(
            "^" + re.escape(prefix) + r" .*$",
            prefix + " " + probes,
            text,
            flags=re.MULTILINE,
        )
        assert n == 1
    text, n = re.subn(
        r"^tran .*$", f"tran 100n 1346u 0 {c.maxstep_ns}n", text, flags=re.MULTILINE
    )
    assert n == 1
    return text


def evaluate(c, trace):
    t = trace[:, 0]
    y = trace[:, 1:65]
    assert (
        trace.shape[1] == 71
        and np.all(np.diff(t) > 0)
        and np.isfinite(trace).all()
        and abs(t[-1] - 1346e-6) < 1e-12
    )
    q = integral(t, y, 258, 514) * 1e12
    first = integral(t, y, 2, 258) * 1e12
    # Use the previous period to test settling, and the same-phase 1 us mean for local normalization.
    full = integral(t, y, 559.9, 575.9) * 1e6 / 16e-6
    compare = integral(t, y, 543.9, 559.9) * 1e6 / 16e-6
    drift = np.max(abs(full - compare))
    local = []
    mean_dc = []
    phase_delta = []
    for g in range(16):
        start = 578 + 48 * g
        sl = slice(4 * g, 4 * g + 4)
        # Last and penultimate 1-us windows have the same phase as that group's PWM pulse.
        ph = integral(t, y, start + 32.005, start + 33.005)[sl] * 1e12
        prev = integral(t, y, start + 16.005, start + 17.005)[sl] * 1e12
        drift = max(drift, float(max(abs(ph - prev))))
        avg = integral(t, y, start + 29.9, start + 45.9)[sl] * 1e6 / 16e-6
        local.extend(ph)
        mean_dc.extend(avg)
        phase_delta.extend(ph - avg)
    rel = (q / np.asarray(local) - 1) * 100
    rel_dc = (q / np.asarray(mean_dc) - 1) * 100
    mask = (t >= 559.9e-6) & (t <= 575.9e-6)
    imin = y[mask].min(axis=0) * 1e6
    imax = y[mask].max(axis=0) * 1e6
    fullok = (imin >= 95) & (imax <= 105)
    absok = (q >= 98) & (q <= 102)
    relok = np.abs(rel) <= 2
    assert drift < 0.035, (c, drift)
    return {
        "rows": len(t),
        "charge_pC": q.tolist(),
        "first_pC": first.tolist(),
        "local_phase_uA": local,
        "local_period_uA": mean_dc,
        "relative_pct": rel.tolist(),
        "relative_to_period_mean_pct": rel_dc.tolist(),
        "full_uA": full.tolist(),
        "min_full_uA": float(min(imin)),
        "max_full_uA": float(max(imax)),
        "full_periodic_stability_uA": float(max(abs(full - compare))),
        "max_periodic_stability_uA": float(drift),
        "absolute_pass": int(absok.sum()),
        "relative_pass": int(relok.sum()),
        "full_pass": int(fullok.sum()),
        "all_pass": int((absok & relok & fullok).sum()),
        "min_pC": float(q.min()),
        "max_pC": float(q.max()),
        "min_pixel": int(q.argmin()),
        "max_pixel": int(q.argmax()),
        "min_margin_pC": float(min(q.min() - 98, 102 - q.max())),
        "rel_min_pct": float(rel.min()),
        "rel_max_pct": float(rel.max()),
        "vset_mV_range": (trace[(t >= 258e-6) & (t <= 514e-6), 66] * 1000).min().item(),
        "vset_max_mV": float(trace[(t >= 258e-6) & (t <= 514e-6), 66].max() * 1000),
    }


def run(item, *, adopt=False):
    name, c = item
    folder = OUT / name
    folder.mkdir(parents=True, exist_ok=True)
    deck = make_deck(c, folder)
    bench = folder / "bench.spice"
    log = folder / "ngspice.log"
    trace = folder / "trace.txt.gz"
    record = folder / "metrics.json"
    if record.exists():
        d = json.loads(record.read_text())
        assert (
            bench.read_text() == deck
            and sha(bench) == d["deck_sha256"]
            and sha(trace) == d["trace_sha256"]
            and sha(log) == d["log_sha256"]
        )
        return
    if adopt:
        if bench.read_text() != deck or not log.read_bytes().rstrip().endswith(
            b"ngspice-47 done"
        ):
            raise ValueError(
                f"Cannot adopt an unfinished or different solver input ({name})"
            )
        returncode = 0
    else:
        bench.write_text(deck)
        with log.open("wb") as out:
            result = subprocess.run(
                ["ngspice", "-b", "bench.spice"],
                cwd=folder,
                stdout=out,
                stderr=subprocess.STDOUT,
                check=False,
            )
        returncode = result.returncode
    tmp = folder / "run.tmp"
    tail = log.read_text()
    if (
        returncode
        or not tmp.is_file()
        or re.search(
            r"^Error:|timestep too small|simulation\(s\) aborted",
            tail,
            re.MULTILINE | re.IGNORECASE,
        )
    ):
        raise RuntimeError(name + " " + tail[-700:])
    metrics = evaluate(c, np.loadtxt(tmp))
    with (
        tmp.open("rb") as fi,
        trace.open("wb") as fo,
        gzip.GzipFile(
            filename="", fileobj=fo, mode="wb", mtime=0, compresslevel=2
        ) as z,
    ):
        shutil.copyfileobj(fi, z)
    tmp.unlink()
    metrics.update(
        case=name,
        config=asdict(c),
        deck_sha256=sha(bench),
        trace_sha256=sha(trace),
        log_sha256=sha(log),
    )
    record.write_text(json.dumps(metrics, indent=2, allow_nan=False) + "\n")
    print(name, metrics["min_pC"], metrics["max_pC"], metrics["all_pass"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "cases", nargs="*", metavar="CASE", help="default: all " + ", ".join(CASES)
    )
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument(
        "--step",
        type=int,
        help="override maximum integration step for a convergence control",
    )
    p.add_argument(
        "--adopt-finished",
        action="store_true",
        help="Score a completed original solver output after a parent process was interrupted",
    )
    args = p.parse_args()
    if unknown := set(args.cases) - set(CASES):
        p.error(f"Unknown cases {sorted(unknown)}")
    table = [(n, CASES[n]) for n in (args.cases or list(CASES))]
    if args.step:
        table = [
            (n + f"-h{args.step}", replace(c, maxstep_ns=args.step)) for n, c in table
        ]
    with ThreadPoolExecutor(args.jobs) as pool:
        list(pool.map(lambda item: run(item, adopt=args.adopt_finished), table))
