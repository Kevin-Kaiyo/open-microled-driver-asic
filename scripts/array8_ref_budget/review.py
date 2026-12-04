"""Replay all native reference-budget waveforms, scores and netlist corners."""

import argparse
import json
import re
from dataclasses import asdict, replace

import numpy as np
from run import (
    CASES,
    EV,
    MODEL,
    OUT,
    PREVIOUS,
    PVT,
    ROOT,
    SOURCES,
    make_deck,
    sha,
)


def integrate_clipped(t, y, lo, hi):
    """Independent integration by clipping each native segment, without reconstructing an endpoint array."""
    a, b = lo * 1e-6, hi * 1e-6
    ind = (t[:-1] < b) & (t[1:] > a)
    x0 = t[:-1][ind]
    x1 = t[1:][ind]
    left = np.maximum(x0, a)
    right = np.minimum(x1, b)
    factor = ((left + right) * 0.5 - x0) / (x1 - x0)
    return (right - left) @ (y[:-1][ind] + factor[:, None] * (y[1:][ind] - y[:-1][ind]))


def old_record(kind, corner):
    name = (
        SOURCES[corner]
        + f"_{kind}_w0_v497_s"
        + ("50" if kind == "frame" else "300")
        + "_d16000"
    )
    r = next(v for v in PREVIOUS if v["key"] == name)
    wave = PVT / name / "trace.txt.gz"
    assert sha(wave) == r["trace_sha256"] and sha(MODEL) == r["model_sha256"]
    return r, wave


def previous_baseline(corner):
    fr, path = old_record("frame", corner)
    dc, dcpath = old_record("dc", corner)
    x = np.loadtxt(path)
    q = integrate_clipped(x[:, 0], x[:, 1:65], 258, 514) * 1e12
    assert np.allclose(q, fr["charge_pC"], rtol=0, atol=1e-7)
    local = np.asarray(dc["row_uA"])
    full = np.asarray(dc["full_uA"])
    rel = (q / local - 1) * 100
    grid = [
        next(
            r
            for r in PREVIOUS
            if r["key"] == f"{SOURCES[corner]}_grid_w0_v{v}_s550_d16000"
        )
        for v in (497, 500)
    ]
    slope = (np.array(grid[1]["charge_pC"]) - grid[0]["charge_pC"]) / 3
    return {
        "corner": corner,
        "previous_grid_records": [r["key"] for r in grid],
        "previous_grid_charge_slope_pC_per_mV": [slope.min(), slope.max()],
        "min_pC": q.min(),
        "max_pC": q.max(),
        "min_pixel": int(q.argmin()),
        "max_pixel": int(q.argmax()),
        "relative_pct": rel.tolist(),
        "charge_pC": q.tolist(),
        "full_uA": full.tolist(),
        "all_pass": int(
            ((abs(q - 100) <= 2) & (abs(full - 100) <= 5) & (abs(rel) <= 2)).sum()
        ),
        "frame_wave_sha256": sha(path),
        "dc_wave_sha256": sha(dcpath),
    }


def review(complete=False):
    EV.mkdir(exist_ok=True, parents=True)
    summary = {}
    residual = 0.0
    ref_err = 0.0
    drifts = []
    dependencies = {}
    for m in sorted(OUT.glob("*/metrics.json")):
        rec = json.loads(m.read_text())
        name = rec["case"]
        d = m.parent
        base = re.sub("-h[0-9]+$", "", name)
        c = CASES[base]
        if base != name:
            c = replace(c, maxstep_ns=int(name.split("-h")[-1]))
        assert rec["config"] == asdict(c) and name == d.name
        text = (d / "bench.spice").read_text()
        assert text == make_deck(c, d)
        for path in re.findall(r'^\.(?:include|lib) "([^"]+)"', text, re.MULTILINE):
            file = (d / path).resolve(strict=True)
            key = str(file.relative_to(ROOT))
            if key not in dependencies:
                dependencies[key] = sha(file)
        log = (d / "ngspice.log").read_text()
        assert log.rstrip().endswith("ngspice-47 done") and "Using KLU" in log
        rec["operating_point_solver_notes"] = [
            line.strip()
            for line in log.split("Note: No compatibility", 1)[0].splitlines()
            if line.strip()
        ]
        for key, source in (
            ("log", "ngspice.log"),
            ("deck", "bench.spice"),
            ("trace", "trace.txt.gz"),
        ):
            assert sha(d / source) == rec[f"{key}_sha256"]
        x = np.loadtxt(d / "trace.txt.gz")
        t = x[:, 0]
        y = x[:, 1:65]
        q = integrate_clipped(t, y, 258, 514) * 1e12
        assert max(abs(q - rec["charge_pC"])) < 1e-7
        if c.noise_kind == "dc":
            assert np.allclose(
                x[x[:, 0] >= 258e-6, 65],
                (c.vdc_mV + c.noise_mV) / 1000,
                atol=1e-9,
                rtol=0,
            )
        else:
            angle = np.deg2rad(33.75 if c.noise_mV > 0 else 213.75)
            expected = (
                c.vdc_mV + abs(c.noise_mV) * np.sin(2 * np.pi * 62500 * t + angle)
            ) / 1000
            assert max(abs(x[t >= 258e-6, 65] - expected[t >= 258e-6])) < 1e-9
        left = int(np.searchsorted(t, 258e-6))
        right = int(np.searchsorted(t, 514e-6))
        if not left < right or abs(t[-1] - 1346e-6) > 1e-12:
            raise ValueError(name)
        ref = []
        for k in range(16):
            st = 578 + 48 * k + 32.005
            ref.extend(integrate_clipped(t, y[:, 4 * k : 4 * k + 4], st, st + 1) * 1e12)
        ref_err = max(ref_err, float(max(abs(np.array(ref) - rec["local_phase_uA"]))))
        residual = max(residual, float(max(abs(q - rec["charge_pC"]))))
        full = y[(t >= 559.9e-6) & (t <= 575.9e-6)] * 1e6
        bounds = (q >= 98) & (q <= 102)
        relative = np.abs(100 * (q / np.asarray(ref) - 1)) <= 2
        full_ok = np.all((full >= 95) & (full <= 105), axis=0)
        independently_scored = {
            "absolute_pass": bounds.sum(),
            "relative_pass": relative.sum(),
            "full_pass": full_ok.sum(),
            "all_pass": (bounds & relative & full_ok).sum(),
            "min_pixel": q.argmin(),
            "max_pixel": q.argmax(),
        }
        assert all(rec[key] == count for key, count in independently_scored.items())
        drifts.append(rec["max_periodic_stability_uA"])
        r_actual = 5000 * (1 + c.resistor_pct / 100)
        frame = x[left:right]
        rec["reference_readback"] = {
            "preframe_sense_mV": float(1000 * np.interp(1e-6, t, x[:, 67])),
            "preframe_Iset_uA": float(1e6 * np.interp(1e-6, t, x[:, 67]) / r_actual),
            "preframe_monitor_uA": float(1e6 * np.interp(1e-6, t, x[:, 68])),
            "peak_DAC_series_drop_uV": float(
                np.max(np.abs(frame[:, 65] - frame[:, 66])) * 1e6
            ),
            "second_frame_source_mV": [
                float(1e3 * frame[:, 65].min()),
                float(1e3 * frame[:, 65].max()),
            ],
            "second_frame_vset_mV": [
                float(1e3 * frame[:, 66].min()),
                float(1e3 * frame[:, 66].max()),
            ],
            "monitor_second_frame_uA": [
                float(1e6 * frame[:, 68].min()),
                float(1e6 * frame[:, 68].max()),
            ],
        }
        summary[name] = rec
    expected = set(CASES) | {"ff-narrow-plus-h125", "ss-narrow-minus-h125"}
    if complete:
        assert expected == set(summary), (
            expected - set(summary),
            set(summary) - expected,
        )
    if residual > 1e-7 or ref_err > 1e-7:
        raise ValueError((residual, ref_err))
    if not summary:
        raise ValueError("No completed raw SPICE cases")
    controls = []
    for n in ("ff-narrow-plus", "ss-narrow-minus"):
        if n + "-h125" not in summary or n not in summary:
            continue
        orig = summary[n]
        fine = summary[n + "-h125"]
        controls.append(
            {
                "case": n,
                "max_delta_pC": float(
                    max(abs(np.array(orig["charge_pC"]) - fine["charge_pC"]))
                ),
                "same_pass_count": orig["all_pass"] == fine["all_pass"],
            }
        )
    base = {c: previous_baseline(c) for c in ("ff", "ss")}
    result = {
        "model_sha256": sha(MODEL),
        "native_simulator": "ngspice 47, KLU",
        "deck_dependencies_sha256": dependencies,
        "test_conditions": {
            "pwm_on_time_us": 1,
            "phase_groups": 16,
            "simultaneous_pixels": 4,
            "phase_interval_us": 16,
            "second_frame_us": [258, 514],
            "full_bright_extrema_us": [559.9, 575.9],
            "transient_stop_us": 1346,
            "synthetic_LED_temperature_C": 27,
        },
        "passed_criteria": {
            "full_bright_uA": [95, 105],
            "Q_pC": [98, 102],
            "relative_pct": [-2, 2],
        },
        "complete": expected == set(summary),
        "cases": summary,
        "original": base,
        "fine_checks": controls,
        "native_runs": len(summary),
        "verified_steps": sum(v["rows"] for v in summary.values()),
        "maximum_charge_reintegration_residual_pC": residual,
        "maximum_phase_DC_reintegration_residual_uA": ref_err,
        "max_last_two_period_delta_uA": max(drifts),
    }
    (EV / "results.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--complete", action="store_true")
    r = review(p.parse_args().complete)
    print(r["native_runs"], r["verified_steps"], r["fine_checks"])
