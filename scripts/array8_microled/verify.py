"""Audit the generated decks, trace identities and independent fixed-threshold decisions."""

import importlib.util
import json
import re

import numpy as np
from analyze import raw_vectors
from bench import BASE, BUILD, ETA, EV, PORTS, ROOT, SOURCE, VOLTS, sha, write_json
from explicit import VICTIM, ids, patterns


def positive_triangle(t, p):
    h = np.diff(t)
    left, right = p[:-1], p[1:]
    both = (left >= 0) & (right >= 0)
    area = np.sum(h[both] * (left[both] + right[both]) * 0.5)
    for pos, neg in [(left, right), (right, left)]:
        edge = (pos > 0) & (neg < 0)
        area += np.sum(h[edge] * 0.5 * pos[edge] ** 2 / (pos[edge] - neg[edge]))
    return float(area)


def independent_energy(cols, m, start, stop, n, explicit):
    t = cols["time"]
    mask = (t > start) & (t < stop)
    tt = np.r_[start, t[mask], stop]

    def integrate(p):
        values = np.r_[np.interp(start, t, p), p[mask], np.interp(stop, t, p)]
        return positive_triangle(tt, values)

    if explicit:
        joules = sum(
            integrate(-voltage * cols[f"i({port})"])
            for port, voltage in [
                ("vin", 3.3),
                ("vdd", 3.3),
                ("vref", 2.5),
                ("vled", 5.0),
            ]
        )
        joules += sum(
            integrate(-cols[f"v(cmd{k})"] * cols[f"i(vcmd{k})"])
            for k in m["active_ids"]
        )
    else:
        joules = n * sum(
            integrate(-cols[f"v({v})"] * cols[f"i({p})"]) for p, v in zip(PORTS, VOLTS)
        )
    return joules * 1e12 / (n * (stop - start) / m["UI_s"] * ETA)


def audit():
    summary = json.loads((EV / "summary.json").read_text())
    manifest = json.loads((BASE / "manifest.json").read_text())
    frame = summary["frame_3p2"]
    assert len(manifest["devices"]) == 46
    inp = manifest["inputs"]
    for name in (
        "common.spice",
        "led.spice",
        "route_b.spice",
        "pdk/design.ngspice",
        "pdk/sm141064.ngspice",
        "receiver.py",
    ):
        assert sha(SOURCE / "inputs" / name) == inp[name]
    assert sha(BASE / "testbench.spice") == manifest["deck_sha256"]
    assert sha(BASE / "stimulus.json") == manifest["stimulus_sha256"]
    reducer_file = SOURCE / "inputs/receiver.py"
    spec = importlib.util.spec_from_file_location(
        "frozen_optical_cascade", reducer_file
    )
    real = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(real)
    records = []
    for folder in sorted(BUILD.iterdir()):
        if not (folder / "run.json").is_file():
            continue
        cc, m = raw_vectors(folder)
        t = cc["time"]
        deck = (folder / "bench.spice").read_text()
        log = (folder / "ngspice.log").read_text()
        assert "ngspice-47 done" in log and "simulation(s) aborted" not in log
        assert (folder / "inputs").resolve() == (SOURCE / "inputs").resolve()
        case = m["case"]
        r = m.get("rate_Gbps", m.get("net_Gbps"))
        ui = m["UI_s"]
        if "active_ids" in m:
            ix = m["active_ids"]
            n = len(ix)
            source = m["codewords"]
            assert ix == ids(n) and VICTIM in ix
            assert len(re.findall(r"(?m)^X\d+ ", deck)) == n
            for k, expected in patterns(ix, m["mode"]).items():
                assert source[str(k)] == list(expected)
                sample = (
                    np.interp(
                        (np.arange(len(expected)) + 0.5) * ui, t, cc[f"v(cmd{k})"]
                    )
                    > 1.65
                )
                assert np.array_equal(sample, expected)
            cond = cc[f"i(v.x{VICTIM}.vsense)"]
        else:
            cond = cc["i(vsense)"]
            n = m["synchronous_lanes"]
        # Independent native integration (two coupled state equations) and direct
        # threshold decisions. The main analysis uses two parallel first-order filters.
        optical, signal = real.filter_trace(t, cond)
        shift = 0
        phase = summary["rate_training_phases_UI"][str(float(r))]
        if case.startswith("slow-fault-"):
            slow = json.loads(
                (
                    EV
                    / ("slow-hot-array.json" if n == 64 else "slow-hot-four-banks.json")
                ).read_text()
            )
            phase = slow["frozen_phase_UI"]
            shift = 4736
            sel = np.arange(576, 4672)
            expected = slow["rows"][0]
            expected_e = slow["second_frame_drawn_pJ_per_attempted_netbit"]
            first, last = 4736, 9472
        elif case == frame["case"]:
            sel = np.arange(576, 4672)
            expected = frame
            expected_e = frame["energy"]["positive_pJ_per_offered_netbit"]
            first, last = 0, 4736
        else:
            sel = np.arange(32, 120)
            recording = next(c for c in summary["cases"] if c["case"] == case)
            expected = recording["center_scores"][0]
            expected_e = recording["energy_first128"]["positive_pJ_per_offered_netbit"]
            first, last = 0, 128
        read = np.interp((shift + sel + phase) * ui, t, signal) * 1e6
        bits = np.asarray(json.loads((BASE / "stimulus.json").read_text())["bits"])[sel]
        err = int(((read >= 62.5) != bits).sum())
        margin = float(((read - 62.5) * (2 * bits - 1)).min())
        assert (
            err == expected["errors"] and abs(margin - expected["margin_uAeq"]) < 1e-6
        )
        independent_e = independent_energy(
            cc, m, first * ui, last * ui, n, "active_ids" in m
        )
        assert abs(independent_e - expected_e) < 1e-6, (case, independent_e, expected_e)
        records.append(
            dict(
                case=case,
                instantiated_driver_MOS=46 * (n if "active_ids" in m else 1),
                independent_drawn_pJ_per_attempted_netbit=independent_e,
                native_points=len(t),
                independent_receiver_errors=err,
                independent_margin_uAeq=margin,
                deck_sha256=sha(folder / "bench.spice"),
                gzip_sha256=m["waveform_sha256"],
                run_manifest_sha256=sha(folder / "run.json"),
            )
        )
    assert len(records) == 20 and len(summary["paired_checks"]) == 3
    grid = json.loads((EV / "three-gbps-bandwidth.json").read_text())["rows"]
    assert len(grid) == 16 and sum(a["passes_full_screen"] for a in grid) == 2
    original = next(
        x for x in grid if x["optical_tau_ps"] == 200 and x["rx_3db_GHz"] == 1
    )
    assert (original["training_errors"], original["errors"]) == (
        frame["training_errors"],
        frame["errors"],
    )
    slow = json.loads((EV / "slow-hot-optical.json").read_text())["rows"]
    assert slow[0]["pass_screen"] and not slow[-1]["pass_screen"]
    out = EV / "validation.json"
    write_json(
        out,
        dict(
            scientific_source="22044ff (locked B variant originally 445863f)",
            independent_receiver_file_sha256=sha(reducer_file),
            records=records,
            checked_rate_grid=16,
            checked_original_fast_frame_decisions=frame["errors"],
            verified_input_identities={
                k: inp[k]
                for k in (
                    "common.spice",
                    "led.spice",
                    "route_b.spice",
                    "pdk/design.ngspice",
                    "pdk/sm141064.ngspice",
                    "receiver.py",
                )
            },
            sources={
                str(p.relative_to(ROOT)): sha(p)
                for p in sorted((ROOT / "scripts/array8_microled").glob("*.py"))
            },
            report_sha256=sha(EV / "summary.json"),
        ),
    )
    print(
        "Verified 20 native traces and all center zero-optical-crosstalk amplitude/error counts, 3 symmetry controls, and 16 bandwidth settings."
    )


if __name__ == "__main__":
    audit()
