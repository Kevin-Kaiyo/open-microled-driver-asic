"""Score the first frame against same-pattern steady current and audit the sampled interlock."""

import argparse
import csv
import json
from importlib.util import module_from_spec, spec_from_file_location
from itertools import product
from pathlib import Path

import numpy as np

spec = spec_from_file_location("startup_r3", Path(__file__).with_name("run.py"))
bench = module_from_spec(spec)
spec.loader.exec_module(bench)
RAW, EV = bench.RAW, bench.EV


def integrate(t, values, lo, hi):
    """Input time in microseconds, branch current in amps. Return pC."""
    selected = (t > lo) & (t < hi)
    boundaries = [[np.interp(v, t, c) for c in values.T] for v in (lo, hi)]
    return (
        np.trapezoid(
            np.vstack([boundaries[0], values[selected], boundaries[1]]),
            np.r_[lo, t[selected], hi],
            axis=0,
        )
        * 1e6
    )


def open_trace(r):
    d = RAW / r["name"]
    for field, filename in (
        ("deck", "bench.spice"),
        ("trace", "trace.txt.gz"),
        ("log", "ngspice.log"),
        ("edges", "edges.csv"),
    ):
        assert bench.sha(d / filename) == r[field + "_sha256"], d
    assert bench.sha(bench.MODEL) == r["model_sha256"]
    a = np.loadtxt(d / "trace.txt.gz")
    t = a[:, 0] * 1e6
    assert (
        len(a) == r["rows"]
        and np.all(np.diff(t) > 0)
        and abs(t[-1] - r["end_us"]) < 1e-7
    )
    text = (d / "bench.spice").read_text()
    regenerated, end = bench.deck(
        d, r["case"], r["mode"], r["frame_start_us"], r["maxstep_ns"]
    )
    assert text == regenerated and end == r["end_us"], f"Cannot regenerate {d.name}"
    assert (
        'ngspice" ss\n' in text
        and ".temp -40\n" in text
        and "LED_SYNTHETIC temp=27" in text
        and text.count("RCMD") == 64
    )
    assert np.isfinite(a).all()
    return d, a, t


def audit_edges(r, d, a, t):
    """Calculate release using the first consecutive four observations, without using the RTL state machine."""
    with (d / "edges.csv").open() as f:
        rows = [{k: int(v) for k, v in row.items()} for row in csv.DictReader(f)]
    clock = np.arange(1, r["end_us"] + 1)
    pin = (
        np.interp(clock - 1e-6, t, a[:, 65]) * 1e3
        + r["parameters"]["comparator_offset_mV"]
    )
    valid = (pin >= bench.LOW_MV) & (pin <= bench.HIGH_MV)
    assert np.array_equal(valid, [row["window_ok"] for row in rows])
    first = None
    for i in range(len(valid) - 3):
        if clock[i] >= r["parameters"]["reset_first_valid_edge_us"] and all(
            valid[i : i + 4]
        ):
            first = int(clock[i]) + 6
            break
    first = first if first and first <= r["end_us"] else None
    assert first == r["release_us"]
    if first is not None:
        assert [row["edge_us"] for row in rows if row["frame_start"]] == [first]
        assert next(row["edge_us"] for row in rows if row["ready"]) == first - 1
    return rows


def steady(r, a, t):
    y = a[:, 1:65]
    dfull = integrate(t, y, 77.9, 87.9) / 10
    ref = []
    p2p = []
    phase_residual = []
    for g in range(16):
        lo, hi = 110.9 + g * 20, 120.9 + g * 20
        sub = y[:, g * 4 : g * 4 + 4]
        ref.extend(integrate(t, sub, lo, hi) / 10)
        phase_residual.extend(
            abs(np.interp(hi, t, c) - np.interp(lo, t, c)) * 1e6 for c in sub.T
        )
        p2p.extend(np.ptp(sub[(t >= lo) & (t <= hi)], axis=0) * 1e6)
    return {
        "full_uA": dfull.tolist(),
        "matched_uA": ref,
        "settled_full_pp_uA": float(
            np.ptp(y[(t >= 77.9) & (t <= 87.9)], axis=0).max() * 1e6
        ),
        "settled_group_pp_uA": float(max(p2p)),
        "group_endpoint_drift_same_phase_uA": float(max(phase_residual)),
        "full_endpoint_drift_same_phase_uA": float(
            max(abs(np.interp(87.9, t, c) - np.interp(77.9, t, c)) * 1e6 for c in y.T)
        ),
        "monitor_uA_at64": float(np.interp(63.9, t, a[:, 66]) * 1e6),
        "monitor_steady_mean_uA": float(integrate(t, a[:, 66:67], 53.9, 63.9)[0] / 10),
        "set_resistor_mean_uA": float(
            integrate(t, a[:, 67:68] / r["parameters"]["rset_ohm"], 53.9, 63.9)[0] / 10
        ),
        "vset_steady_range_mV": stats(a[(t >= 53.9) & (t <= 63.9), 68] * 1e3),
        "monitor_steady_range_uA": stats(a[(t >= 53.9) & (t < 63.9), 66] * 1e6),
        "mean_monitor_shunt_uA_60_to_64": (
            float(
                integrate(t, a[:, 65:66] / r["parameters"]["monitor_R_ohm"], 60, 64)[0]
                / 4
            )
            if r["parameters"]["monitor_R_ohm"]
            else None
        ),
    }


def previous_unloaded(loaded):
    folder = bench.ROOT / "build/array8-pvt/ss_-40_95_grid_w0_v500_s550_d16000"
    rec = json.loads((folder / "score.json").read_text())
    assert rec["corner"] == ["ss", -40, 95] and rec["model_sha256"] == bench.sha(
        bench.MODEL
    )
    assert rec["set_mV"] == 500 and rec["column_group_offset_ns"] == 16000
    for key, name in (
        ("trace_sha256", "trace.txt.gz"),
        ("deck_sha256", "bench.spice"),
        ("log_sha256", "ngspice.log"),
    ):
        assert rec[key] == bench.sha(folder / name)
    deck = (folder / "bench.spice").read_text()
    assert "VLEDLOAD rail led_anode 0" in deck and "RSET sense 0 5000" in deck
    wave = np.loadtxt(folder / "trace.txt.gz")
    t = wave[:, 0] * 1e6
    full = integrate(t, wave[:, 1:65], 292, 295.9) / 3.9
    per = []
    for g in range(16):
        lo = 314 + 16 * g
        per.extend(integrate(t, wave[:, 1 + 4 * g : 5 + 4 * g], lo, lo + 3.9) / 3.9)
    cold = bench.ROOT / "build/array8-pvt/ss_-40_95_screen_w0_v500_s300_d0_uic"
    cold_record = json.loads((cold / "score.json").read_text())
    assert (
        cold_record["model_sha256"] == rec["model_sha256"]
        and cold_record["corner"] == rec["corner"]
    )
    for field, file in (
        ("trace_sha256", "trace.txt.gz"),
        ("deck_sha256", "bench.spice"),
        ("log_sha256", "ngspice.log"),
    ):
        assert cold_record[field] == bench.sha(cold / file)
    cold_deck = (cold / "bench.spice").read_text()
    assert (
        "VLEDLOAD rail led_anode 0" in cold_deck
        and "VSET vset 0 0.5" in cold_deck
        and "104u 0 300n uic" in cold_deck
    )
    cold_trace = np.loadtxt(cold / "trace.txt.gz")
    cold_full = integrate(cold_trace[:, 0] * 1e6, cold_trace[:, 1:65], 95, 99.9) / 4.9
    return {
        "cold_start_baseline_folder": str(cold.relative_to(bench.ROOT)),
        "cold_start_unloaded_trace_sha256": cold_record["trace_sha256"],
        "cold_start_104us_monitor_uA": float(cold_trace[-1, 67] * 1e6),
        "cold_start_full_pixel_max_abs_delta_uA": float(
            max(abs(cold_full - loaded["full_uA"]))
        ),
        "baseline_folder": str(folder.relative_to(bench.ROOT)),
        "unloaded_trace_sha256": rec["trace_sha256"],
        "initial_conditions": rec["initial_conditions"],
        "baseline_maxstep_ns": rec["maxstep_ns"],
        "unloaded_monitor_final_uA": float(wave[-1, 67] * 1e6),
        "loaded_quiet_monitor_mean_uA": loaded["monitor_steady_mean_uA"],
        "full_pixel_max_abs_delta_uA": float(max(abs(full - loaded["full_uA"]))),
        "matched_pixel_max_abs_delta_uA": float(
            max(abs(np.subtract(per, loaded["matched_uA"])))
        ),
    }


def stats(x):
    return [float(np.min(x)), float(np.max(x))]


def report(complete):
    records = [json.loads(f.read_text()) for f in sorted(EV.glob("*-h*.json"))]
    primes = {r["case"]: r for r in records if r["mode"] == "prime"}
    dc = {}
    dc_by_run = {}
    results = []
    disabled = []
    checks = []
    pixels = []
    logs = {}
    for r in records:
        d, a, t = open_trace(r)
        cmd = a[:, 71]
        logs[r["name"]] = (d / "edges.csv").read_text().splitlines()
        audit_edges(r, d, a, t)
        if r["mode"] == "dc":
            dc_by_run[r["name"]] = steady(r, a, t)
            # Keep the finer of two DC acquisitions for this corner.
            if r["case"] not in dc or r["maxstep_ns"] < dc[r["case"]]["maxstep_ns"]:
                dc[r["case"]] = {
                    **dc_by_run[r["name"]],
                    "maxstep_ns": r["maxstep_ns"],
                    "name": r["name"],
                }
        if r["mode"] == "prime":
            pre = np.where(t >= 3)[0]
            pin = a[:, 65] * 1e3
            changes = (
                r["parameters"]["comparator_offset_mV"] + pin >= bench.LOW_MV
            ) & (r["parameters"]["comparator_offset_mV"] + pin <= bench.HIGH_MV)
            hits = pre[changes[pre]]
            first_native = float(t[hits[0]]) if len(hits) else None
            crossing = None
            if len(hits) and hits[0] > 0:
                j = hits[0]
                previous = pin[j - 1] + r["parameters"]["comparator_offset_mV"]
                following = pin[j] + r["parameters"]["comparator_offset_mV"]
                threshold = bench.LOW_MV if previous < bench.LOW_MV else bench.HIGH_MV
                if (
                    min(previous, following) <= threshold <= max(previous, following)
                    and following != previous
                ):
                    crossing = float(
                        t[j - 1]
                        + (threshold - previous)
                        / (following - previous)
                        * (t[j] - t[j - 1])
                    )

            edge = np.arange(3, r["end_us"] + 1)
            sample_mv = np.interp(edge - 1e-6, t, pin)
            offset_check = {}
            for lower, upper in product((-0.1, 0, 0.1), repeat=2):
                inside = (bench.LOW_MV <= sample_mv + lower) & (
                    sample_mv + upper <= bench.HIGH_MV
                )
                streak = np.flatnonzero(
                    np.convolve(inside.astype(int), np.ones(4, dtype=int), mode="valid")
                    == 4
                )
                offset_check[f"{lower:g},{upper:g}"] = (
                    int(edge[streak[0]] + 6) if len(streak) else None
                )
            checks.append(
                {
                    "case": r["case"],
                    "release_us": r["release_us"],
                    "monitor_at_16_uA": float(np.interp(16 - 0.001, t, a[:, 66]) * 1e6),
                    "monitor_at_end_uA": float(a[-1, 66] * 1e6),
                    "frame_us_by_lower_and_upper_comparator_offsets_mV": offset_check,
                    "first_in_window_us": crossing,
                    "first_native_sample_in_window_us": first_native,
                    "min_sense_mV": float(np.min(pin)),
                    "max_sense_mV": float(np.max(pin)),
                }
            )
        if r["mode"] == "dark":
            q = integrate(t, a[:, 1:65], 64, 320)
            assert np.allclose(q, r["last256_charge_pC"], atol=1e-7, rtol=0)
            assert not any(x.split(",")[-1] == "1" for x in logs[r["name"]][1:])
            disabled.append(
                {
                    "name": r["name"],
                    "observed_us": r["end_us"],
                    "q_pC": stats(q),
                    "max_abs_gate0_V": float(max(abs(cmd))),
                    "max_abs_gate0_after_reset_V": float(max(abs(cmd[t >= 3]))),
                    "peak_abs_current_after_64us_uA": float(
                        abs(a[t >= 64, 1:65]).max() * 1e6
                    ),
                }
            )
    for r in records:
        if r["mode"] != "frame":
            continue
        d, a, t = open_trace(r)
        first = r["frame_start_us"]
        end = first + 256
        if r["case"] not in primes:
            continue
        decision = primes[r["case"]]["release_us"]
        is_ready = decision == first
        if is_ready:
            assert r["release_us"] == decision
            assert (
                logs[r["name"]][: first + 1]
                == logs[primes[r["case"]]["name"]][: first + 1]
            ), r["name"]
        ref = dc.get(r["case"])
        if ref is None:
            continue
        full = np.asarray(ref["full_uA"])
        matched = np.asarray(ref["matched_uA"])
        q = integrate(t, a[:, 1:65], first, end)
        assert np.allclose(q, r["charge_pC"], atol=1e-7, rtol=0)
        err = (q / matched - 1) * 100
        pdc = np.abs(full - 100) <= 5
        pabs = np.abs(q - 100) <= 2
        prel = np.abs(err) <= 2
        qall = pdc & pabs & prel
        mask = np.abs(a[:, 71]) > 0.5 * 3.135
        crossings = []
        for j in np.where(mask[1:] != mask[:-1])[0]:
            if t[j + 1] < first - 0.1:
                continue
            crossings.append(
                t[j]
                + (0.5 * 3.135 - a[j, 71])
                * (t[j + 1] - t[j])
                / (a[j + 1, 71] - a[j, 71])
            )
        assert len(crossings) == 2 and 0.99 < crossings[1] - crossings[0] < 1.01, (
            r["name"],
            crossings,
        )
        # The actual electrical disturbance while blanking and signed charge OF the active frame are different metrics.
        before = t < first
        source_q = -integrate(t, a[:, -1:], first, end)[0]
        recent_mask = (t > first - 4) & (t < first)
        recent = (
            np.r_[
                np.interp(first - 4, t, a[:, 66]),
                a[recent_mask, 66],
                np.interp(first - 1e-6, t, a[:, 66]),
            ]
            * 1e6
        )
        settled = ref["monitor_steady_mean_uA"]

        results.append(
            {
                "name": r["name"],
                "case": r["case"],
                "release_mode": "window" if is_ready else "fixed",
                "start_us": first,
                "step_ns": r["maxstep_ns"],
                "expected_release_us": decision,
                "full_uA": stats(full),
                "q_pC": stats(q),
                "local_pct": stats(err),
                "passed_dc": int(pdc.sum()),
                "passed_abs": int(pabs.sum()),
                "passed_local": int(prel.sum()),
                "passed_joint": int(qall.sum()),
                "failed_pixels": np.flatnonzero(~qall).tolist(),
                "first_group_pC": stats(q[:4]),
                "last_row_pC": stats(q[56:]),
                "monitor_at_start_uA": float(r["monitor_uA_at_first"]),
                "monitor_preceding_4us_uA": stats(recent),
                "monitor_preceding_4us_max_deviation_from_DC_pct": float(
                    abs(recent / settled - 1).max() * 100
                ),
                "pre_frame_gate0_peak_mV": float(np.max(np.abs(a[before, 71])) * 1000),
                "pre_frame_charge_pC_from_first_saved_sample": stats(
                    integrate(t, a[:, 1:65], t[0], first)
                ),
                "first_saved_ns": float(t[0] * 1000),
                "gate0_width_us": crossings[1] - crossings[0],
                "supply_minus_branches_frame_pC": float(source_q - q.sum()),
                "dc_key": r["case"],
                "settled_group_pp_uA": ref["settled_group_pp_uA"],
            }
        )
        for k in range(64):
            pixels.append(
                {
                    "case": r["name"],
                    "pixel": k,
                    "row0": k // 8,
                    "col0": k % 8,
                    "slot_us_in_frame": (k // 4) * 16,
                    "full_uA": full[k],
                    "matched_uA": matched[k],
                    "q_pC": q[k],
                    "local_pct": err[k],
                    "passed": int(qall[k]),
                }
            )
    step_change = None
    both = [
        r
        for r in results
        if r["case"] == "stiff-normal" and r["release_mode"] == "window"
    ]
    if len(both) == 2:
        p = [[r["q_pC"] for r in pixels if r["case"] == v["name"]] for v in both]
        step_change = float(max(abs(np.subtract(*p))))
    code_step = {}
    for endpoint in ("low", "high"):
        names = [f"{prefix}-budget-{endpoint}" for prefix in ("single", "single1985")]
        pair = [
            next(
                (
                    r
                    for r in results
                    if r["case"] == name and r["release_mode"] == "window"
                ),
                None,
            )
            for name in names
        ]
        if all(pair):
            before, after = pair
            by_name = {r["name"]: r for r in records}
            old_rec, new_rec = (by_name[r["name"]] for r in pair)
            # All physical settings except programmed code (and the label for its source profile) must match.
            for key in set(old_rec["parameters"]) & set(new_rec["parameters"]) - {
                "programmed_mV",
                "profile",
            }:
                assert old_rec["parameters"][key] == new_rec["parameters"][key], key
            assert (
                new_rec["parameters"]["programmed_mV"]
                - old_rec["parameters"]["programmed_mV"]
                == -0.25
            )
            netlist_proof = {}
            comparisons = {
                "blank": [primes[n]["name"] for n in names],
                "matched_DC": [dc[n]["name"] for n in names],
            }
            if before["start_us"] == after["start_us"]:
                comparisons["full_frame"] = [r["name"] for r in pair]
            for mode, identifiers in comparisons.items():
                texts = [
                    (RAW / n / "bench.spice").read_text().splitlines()
                    for n in identifiers
                ]
                differences = [(a, b) for a, b in zip(*texts, strict=True) if a != b]
                assert len(differences) == 1 and all(
                    v.startswith("VSET dac_source 0 SIN(") for v in differences[0]
                ), differences
                netlist_proof[mode] = {
                    "decks": identifiers,
                    "only_changed_source_line": list(differences[0]),
                }
            delta = np.subtract(new_rec["charge_pC"], old_rec["charge_pC"])
            code_step[endpoint] = {
                "netlist_comparisons": netlist_proof,
                "frame_start_1986_us": before["start_us"],
                "frame_start_1985_us": after["start_us"],
                "delta_Q1985_minus_Q1986_pC": delta.tolist(),
                "delta_range_pC": stats(delta),
                "median_delta_pC": float(np.median(delta)),
                "worst_margin_1986_pC": min(
                    before["q_pC"][0] - 98, 102 - before["q_pC"][1]
                ),
                "worst_margin_1985_pC": min(
                    after["q_pC"][0] - 98, 102 - after["q_pC"][1]
                ),
                "worst_local_pct_margin_1986": 2 - max(map(abs, before["local_pct"])),
                "worst_local_pct_margin_1985": 2 - max(map(abs, after["local_pct"])),
            }
    sensor = None
    if all(s in dc for s in ("stiff-normal", "stiff-unloaded")):
        sensor = {
            "comparison": "zero-ohm current probe versus physical high-side shunt and input capacitance, same UIC startup and stiff 500 mV",
            "monitor_uA": [
                dc[s]["monitor_uA_at64"] for s in ("stiff-unloaded", "stiff-normal")
            ],
            "full_pixel_max_abs_delta_uA": float(
                max(
                    abs(
                        np.subtract(
                            dc["stiff-normal"]["full_uA"],
                            dc["stiff-unloaded"]["full_uA"],
                        )
                    )
                )
            ),
            "matched_pixel_max_abs_delta_uA": float(
                max(
                    abs(
                        np.subtract(
                            dc["stiff-normal"]["matched_uA"],
                            dc["stiff-unloaded"]["matched_uA"],
                        )
                    )
                )
            ),
        }
    historical = previous_unloaded(dc["stiff-normal"]) if "stiff-normal" in dc else None
    if complete:
        expected = {
            ("stiff-normal", "fixed"),
            ("stiff-normal", "window"),
            ("stiff-late", "fixed"),
            ("stiff-late", "window"),
            ("single-budget-low", "window"),
            ("single-budget-high", "window"),
            ("single1985-budget-low", "window"),
            ("single1985-budget-high", "window"),
        }
        assert expected <= {(r["case"], r["release_mode"]) for r in results}
        blocked_names = {r["name"] for r in disabled}
        assert {"stiff-inhibit-dark-h250", "stiff-absent-dark-h250"} <= blocked_names
        assert all(
            r["max_abs_gate0_after_reset_V"] < 0.05
            and r["peak_abs_current_after_64us_uA"] < 0.1
            for r in disabled
        )
        assert len(code_step) == 2
        assert step_change is not None and step_change < 0.05
        assert (
            historical
            and historical["cold_start_full_pixel_max_abs_delta_uA"] < 0.01
            and historical["matched_pixel_max_abs_delta_uA"] < 0.01
        )
        assert primes["stiff-late"]["release_us"] > primes["stiff-normal"]["release_us"]
        assert (
            primes["stiff-inhibit"]["release_us"] is None
            and primes["stiff-absent"]["release_us"] is None
        )
        assert all(
            r["passed_joint"] == 64 for r in results if r["release_mode"] == "window"
        )
        assert all(
            set(r["frame_us_by_lower_and_upper_comparator_offsets_mV"].values())
            == {r["release_us"]}
            for r in checks
        )
        assert next(
            r["failed_pixels"]
            for r in results
            if r["case"] == "stiff-late" and r["release_mode"] == "fixed"
        ) == [0, 1, 2, 3]
    if pixels:
        with (EV / "pixel-audit.csv").open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=pixels[0], lineterminator="\n")
            w.writeheader()
            w.writerows(
                {
                    k: round(float(v), 8)
                    if k in ("full_uA", "matched_uA", "q_pC", "local_pct")
                    else v
                    for k, v in row.items()
                }
                for row in pixels
            )
    doc = {
        "model_sha256": bench.sha(bench.MODEL),
        "wave_count": len(records),
        "native_rows": sum(r["rows"] for r in records),
        "waveform_columns": ["time_s"]
        + [f"LED_{index}_A" for index in range(64)]
        + [
            "monitor_shunt_drop_V",
            "monitor_LED_A",
            "RSET_sense_V",
            "programmed_input_V",
            "mirror_bias_V",
            "reference_rail_V",
            "pixel_0_PWM_pin_V",
            "array_supply_source_A",
        ],
        "digital_rule": {
            "clock_Hz": 1e6,
            "synchronizer_stages": 2,
            "good_samples": 4,
            "reset_valid_at_us": 3,
            "shunt_window_mV": [bench.LOW_MV, bench.HIGH_MV],
            "monitor_resistor_nominal_ohm": 1000,
            "output_observer": "differential monitor-shunt voltage, behavioral comparator, no monitor analog layout",
        },
        "dc": dc,
        "late_DC_refinement_max_delta_uA": (
            float(
                max(
                    abs(
                        np.subtract(
                            dc_by_run["stiff-late-dc-h125"]["matched_uA"],
                            dc_by_run["stiff-late-dc-h250"]["matched_uA"],
                        )
                    )
                )
            )
            if {"stiff-late-dc-h125", "stiff-late-dc-h250"} <= dc_by_run.keys()
            else None
        ),
        "observations": checks,
        "frames": results,
        "blocked": disabled,
        "sensor_loading": sensor,
        "historical_unloaded_crosscheck": historical,
        "normal_step_delta_pC": step_change,
        "fixed_code_step_1986_to_1985": code_step,
    }
    (EV / "summary.json").write_text(json.dumps(doc, indent=2, allow_nan=False) + "\n")
    print(
        json.dumps(
            [
                {
                    k: r[k]
                    for k in (
                        "case",
                        "release_mode",
                        "start_us",
                        "q_pC",
                        "passed_joint",
                    )
                }
                for r in results
            ]
        ),
        flush=True,
    )
    return doc


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--complete", action="store_true")
    report(p.parse_args().complete)
