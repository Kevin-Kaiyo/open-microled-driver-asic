"""Train one shared 12-bit reference code on the VARRAY meter, then validate every LED current."""

import argparse
import gzip
import hashlib
import json
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "build/array8-ref-control"
EV = ROOT / "evidence/array8-ref-control"
BASE = ROOT / "build/array8-pvt/ff_-40_105_grid_w0_v497_s550_d16000/bench.spice"
OLD = ROOT / "build/array8-joint/cold-s8111-g4-frame-h200-v489-w0"
INITIAL = 1988
PINS = [f"i(vs{k})" for k in range(64)] + [
    "i(varr)",
    "v(vset)",
    "v(sense)",
    "i(vledload)",
    "v(bias)",
]


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def integrate(t, cur, lo, hi):
    inside = (lo < t) & (t < hi)
    ends = [[np.interp(edge, t, col) for col in cur.T] for edge in (lo, hi)]
    return (
        np.trapezoid(
            np.vstack((ends[0], cur[inside], ends[1])), np.r_[lo, t[inside], hi], axis=0
        )
        * 1e6
    )


def bench(code, sign, phase, step):
    assert (
        sha(BASE) == "d258cc909c77909bf2fc4d75ab9c4adb9c172ad05692876b2e1bc5474ea89ec9"
    )
    manifest = json.loads(
        (ROOT / "evidence/array8-joint" / f"{OLD.name}.json").read_text()
    )
    assert sha(OLD / "bench.spice") == manifest["deck_sha256"]
    assert sha(OLD / "draws.txt") == manifest["draws_sha256"]
    assert (
        sha(ROOT / "build/array8-active-layout/r3/sim/array8_active_rc.spice")
        == manifest["model_sha256"]
    )
    text = BASE.read_text().split(".control")[0]
    assert "sw_stat_mismatch=0" in text
    text = text.replace("sw_stat_mismatch=0", "sw_stat_mismatch=1")
    # The three static error terms retain their specified signs across this local code change.
    volts = code * 0.00025 * (1 + sign * 0.001) + sign * (0.0005 + 0.000125)
    assert "VSET vset 0 0.497" in text and "RSET sense 0 5000" in text
    text = text.replace(
        "VSET vset 0 0.497",
        f"VDAC dcode 0 {volts:.12f}\nVNOISE noise 0 SIN(0 0.0005 31250 0 0 {phase})\nVENV envelope 0 PWL(0 1 528u 1 529u 0)\nBDRV src dcode V=V(noise)*V(envelope)\nRDAC src vset 50",
    )
    text = text.replace(
        "RSET sense 0 5000", f"RSET sense 0 {int(5000 * (1 - sign * 0.01))}"
    )
    for k in range(64):
        group = k // 4
        pairs = [(0, 0)]
        for start in (16 + 16 * group, 272 + 16 * group):
            pairs.extend(
                [
                    (start, 0),
                    (start + 0.01, 3.465),
                    (start + 1, 3.465),
                    (start + 1.01, 0),
                ]
            )
        at = 560 + 16 * group
        pairs.extend(
            [
                (528, 0),
                (529, 3.465),
                (552, 3.465),
                (553, 0),
                (at, 0),
                (at + 1, 3.465),
                (at + 14, 3.465),
                (at + 15, 0),
            ]
        )
        program = " ".join(f"{t:.7f}u {v:g}" for t, v in pairs)
        text, n = re.subn(
            rf"^VCMD{k} d{k} 0 .*$",
            f"VCMD{k} d{k} 0 PWL({program})",
            text,
            flags=re.MULTILINE,
        )
        assert n == 1
    readback = OLD.joinpath("bench.spice").read_text().split("let dv=", 1)[1]
    probes = " ".join(PINS)
    return (
        text
        + f".control\nset numdgt=15\nset wr_singlescale\nsetseed 8111\nreset\noption klu\nsave {probes}\ntran 100n 816u 0 {step}n\nwrdata wave.tmp {probes}\nlet dv="
        + readback
    )


def assess(path):
    a = np.loadtxt(path)
    t = a[:, 0] * 1e6
    y = a[:, 1:65]
    assert (
        a.shape[1] == 1 + len(PINS)
        and np.isfinite(a).all()
        and np.all(np.diff(t) > 0)
        and abs(t[-1] - 816) < 1e-7
    )
    charge = integrate(t, y, 272, 528)
    # Board training first frame, only the two banks of row zero contribute to the code.
    meter = -integrate(t, a[:, 65:66], 16, 48)[0] / 8
    row0 = integrate(t, y, 16, 272)[:8].mean()

    def dc(lo, hi):
        samples = y[(t > lo) & (t < hi)] * 1e6
        return samples.mean(axis=0), np.ptp(samples, axis=0).max()

    full, drift = dc(548, 551.9)
    matched = []
    for bank in range(16):
        vals, spread = dc(570 + 16 * bank, 573.9 + 16 * bank)
        matched.extend(vals[4 * bank : 4 * bank + 4])
        drift = max(drift, spread)
    assert drift < 0.01
    relative = (charge / matched - 1) * 100
    good = (abs(charge - 100) <= 2) & (abs(relative) <= 2) & (abs(full - 100) <= 5)
    return {
        "time_samples": len(t),
        "first_row_meter_pC": float(meter),
        "actual_row_mean_pC": float(row0),
        "charge_pC": charge.tolist(),
        "relative_pct": relative.tolist(),
        "full_uA": full.tolist(),
        "matched_uA": matched,
        "dc_drift_uA": drift,
        "good": int(sum(good)),
        "held_out_good": int(sum(good[8:])),
        "Q_range": [charge.min(), charge.max()],
        "worst_margin_pC": float(min(charge.min() - 98, 102 - charge.max())),
        "full_range": [full.min(), full.max()],
        "relative_range": [relative.min(), relative.max()],
    }


def run(sign, code, phase, step=200):
    name = (
        f"ff-s8111-{('high' if sign == 1 else 'low')}-code{code}-phase{phase}-h{step}"
    )
    d = RAW / name
    d.mkdir(parents=True, exist_ok=True)
    EV.mkdir(parents=True, exist_ok=True)
    net = d / "bench.spice"
    log = d / "ngspice.log"
    trace = d / "trace.gz"
    dest = EV / (name + ".json")
    text = bench(code, sign, phase, step)
    if dest.is_file() and trace.is_file():
        r = json.loads(dest.read_text())
        assert (
            net.read_text() == text
            and sha(trace) == r["trace_sha256"]
            and sha(log) == r["log_sha256"]
        )
        return r
    net.write_text(text)
    (d / "draws.txt").unlink(missing_ok=True)
    with log.open("wb") as out:
        subprocess.run(
            ["ngspice", "-b", net.name],
            cwd=d,
            stdout=out,
            stderr=subprocess.STDOUT,
            check=True,
        )
    output = log.read_text()
    assert "ngspice-47 done" in output and not re.search(
        r"Error:|timestep too small|simulation\(s\) aborted", output, re.IGNORECASE
    ), d
    assert sha(d / "draws.txt") == sha(OLD / "draws.txt")
    raw = d / "wave.tmp"
    result = assess(raw)
    with (
        raw.open("rb") as src,
        trace.open("wb") as dst,
        gzip.GzipFile(
            fileobj=dst, mode="wb", filename="", mtime=0, compresslevel=2
        ) as gz,
    ):
        shutil.copyfileobj(src, gz)
    raw.unlink()
    result.update(
        case=name,
        code=code,
        sign=sign,
        phase_deg=phase,
        maxstep_ns=step,
        RSET_ohm=int(5000 * (1 - sign * 0.01)),
        draws_sha256=sha(d / "draws.txt"),
        deck_sha256=sha(net),
        trace_sha256=sha(trace),
        log_sha256=sha(log),
    )
    dest.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(name, result["good"], result["Q_range"], flush=True)
    return result


def experiment(sign):
    before = run(sign, INITIAL, 90)
    code = int(np.clip(round(INITIAL * 100 / before["first_row_meter_pC"]), 0, 4095))
    with ThreadPoolExecutor(2) as pool:
        controls = list(pool.map(lambda phase: run(sign, code, phase), (90, 270)))
    return {
        "initial": before["case"],
        "training_mean_pC": before["first_row_meter_pC"],
        "shared_code": code,
        "frozen_before_phase_test": True,
        "validated": [r["case"] for r in controls],
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--audit", action="store_true")
    args = p.parse_args()
    if args.audit:
        groups = json.loads((EV / "selection.json").read_text())
        audit = []
        for group in groups:
            before = json.loads((EV / (group["initial"] + ".json")).read_text())
            assert (
                round(INITIAL * 100 / before["first_row_meter_pC"])
                == group["shared_code"]
            )
            for name in [group["initial"], *group["validated"]]:
                stored = json.loads((EV / (name + ".json")).read_text())
                folder = RAW / name
                assert all(
                    sha(folder / path) == stored[key]
                    for path, key in [
                        ("trace.gz", "trace_sha256"),
                        ("ngspice.log", "log_sha256"),
                        ("bench.spice", "deck_sha256"),
                        ("draws.txt", "draws_sha256"),
                    ]
                )
                net = bench(
                    stored["code"],
                    stored["sign"],
                    stored["phase_deg"],
                    stored["maxstep_ns"],
                )
                assert net == (folder / "bench.spice").read_text()
                a = np.loadtxt(folder / "trace.gz")
                t = a[:, 0]
                currents = a[:, 1:65]
                left = np.maximum(t[:-1], 272e-6)
                right = np.minimum(t[1:], 528e-6)
                used = right > left
                # Independent integral of each piecewise-linear segment over the frame overlap.
                weights = ((left[used] + right[used]) / 2 - t[:-1][used]) / np.diff(t)[
                    used
                ]
                midpoint = (
                    currents[:-1][used]
                    + weights[:, None] * np.diff(currents, axis=0)[used]
                )
                q = (right[used] - left[used]) @ midpoint * 1e12
                fresh = assess(folder / "trace.gz")
                delta = float(max(abs(q - stored["charge_pC"])))
                assert delta < 1e-7 and fresh["good"] == stored["good"]
                assert stored["held_out_good"] <= 56
                audit.append(
                    {
                        "case": name,
                        "integration_difference_pC": delta,
                        "rows": len(t),
                        "wave_sha256": sha(folder / "trace.gz"),
                        "meter_minus_first_row_pC": stored["first_row_meter_pC"]
                        - stored["actual_row_mean_pC"],
                    }
                )
        assert len(audit) == 6 and len({r["case"] for r in audit}) == 6
        (EV / "trim-audit.json").write_text(json.dumps(audit, indent=2) + "\n")
        print(
            "Independent waveform audit passed",
            max(r["integration_difference_pC"] for r in audit),
            "pC",
        )
    else:
        with ThreadPoolExecutor(2) as pool:
            result = list(pool.map(experiment, (1, -1)))
        (EV / "selection.json").write_text(json.dumps(result, indent=2) + "\n")
