"""Independent time-weighted audit of full-frame, matched-phase and supply currents."""

import argparse
import csv
import json

import numpy as np
from run import (
    BASE,
    CASES,
    CENTER,
    EV,
    F0,
    MODEL,
    PROBES,
    RAW,
    VSET,
    expected_signal,
    make_deck,
    sha,
)

EXPECTED = [
    (k, 200)
    for k in (
        "quiet",
        "frame-pos",
        "frame-neg",
        "group-pos",
        "group-neg",
        "slot4-pos",
        "slot4-neg",
        "three-spurs",
    )
]
EXPECTED += [
    (k, 100) for k in ("quiet", "frame-pos", "frame-stress", "noise-1701", "noise-1702")
]


def midpoint_integral(t, values, lo, hi):
    left = np.maximum(t[:-1], lo)
    right = np.minimum(t[1:], hi)
    active = right > left
    delta = t[1:][active] - t[:-1][active]
    weight = ((left[active] + right[active]) / 2 - t[:-1][active]) / delta
    mid = (
        values[:-1][active]
        + (values[1:][active] - values[:-1][active]) * weight[:, None]
    )
    return np.sum(mid * (right[active] - left[active])[:, None], axis=0)


def phasor(values, time, hz):
    basis = np.exp(-2j * np.pi * (time - CENTER) * hz)
    return 2 * np.mean((values - values.mean()) * basis)


def read(case, step):
    folder = RAW / f"{case}-h{step}"
    record = json.loads((folder / "measure.json").read_text())
    for name, tag in (
        ("bench.spice", "deck"),
        ("trace.txt.gz", "trace"),
        ("ngspice.log", "log"),
    ):
        assert sha(folder / name) == record[tag + "_sha256"], (case, name)
    deck_text = (folder / "bench.spice").read_text()
    assert deck_text == make_deck(case, CASES[case], step)
    base_lines = BASE.read_text().splitlines()
    replay = {
        line.split()[0]: line
        for line in deck_text.splitlines()
        if line.startswith("VCMD")
    }
    assert len(replay) == 64
    for source_line in base_lines:
        if source_line.startswith("VCMD"):
            assert replay[source_line.split()[0]].startswith(source_line[:-1] + " ")
    for marker in (
        "DLED anode cathode LED_SYNTHETIC temp=27",
        "RSET sense 0 5000",
        "sw_stat_global=0 sw_stat_mismatch=0",
        ".temp -40",
        "VARR varray 0 5.25",
    ):
        assert marker in deck_text, marker
    a = np.loadtxt(folder / "trace.txt.gz")
    assert (
        len(a) == record["native_rows"]
        and abs(a[-1, 0] - 0.001056) < 1e-13
        and np.all(np.diff(a[:, 0]) > 0)
    )
    assert np.all(np.isfinite(a)) and a.shape[1] == len(PROBES) + 1
    t, y = a[:, 0], a[:, 1:65]
    q = midpoint_integral(t, y, 258e-6, 514e-6) * 1e12
    reference = np.empty(64)
    for ix in range(16):
        # Read the corresponding group while steadily enabled, same fractional phase as its pulse.
        delay = (770 if ix == 0 else 514 + 16 * ix) + 0.005
        group = slice(4 * ix, 4 * ix + 4)
        reference[group] = (
            midpoint_integral(t, y[:, group], delay * 1e-6, (delay + 1) * 1e-6) * 1e12
        )
    all_on = midpoint_integral(t, y, 800e-6, 1056e-6) * 1e6 / (256e-6)
    errors = [
        max(abs(q - record["q_pC"])),
        max(abs(reference - record["phase_matched_uA"])),
        max(abs(all_on - record["full_uA"])),
    ]
    assert max(errors) < 1e-7, (case, errors)
    time = (800 + np.arange(32768) * 256 / 32768) * 1e-6
    source = np.interp(time, t, a[:, 65])
    vsense = np.interp(time, t, a[:, 67])
    monitor = np.interp(time, t, a[:, 68]) * 1e6
    pixel0 = np.interp(time, t, a[:, 1]) * 1e6
    true_source = expected_signal(time, CASES[case])
    rms = 1000 * float(np.sqrt(np.mean((true_source - VSET) ** 2)))
    pk = 1000 * float(max(abs(true_source - VSET)))
    response = []
    for harmonic, amp, _ in CASES[case]:
        hz = harmonic * F0
        ref = phasor(source, time, hz) * 1e3
        response.append(
            {
                "frequency_Hz": hz,
                "sensed_gain_V_per_V": abs(phasor(vsense, time, hz) * 1e3 / ref),
                "sensed_phase_deg": np.angle(
                    phasor(vsense, time, hz) * 1e3 / ref, deg=True
                ),
                "monitor_uA_per_mV": abs(phasor(monitor, time, hz) / ref),
                "pixel0_uA_per_mV": abs(phasor(pixel0, time, hz) / ref),
                "monitor_phase_deg": np.angle(
                    phasor(monitor, time, hz) / ref, deg=True
                ),
            }
        )
    local = 100 * (q / reference - 1)
    phys = np.abs(q - 100) <= 2
    dyn = np.abs(local) <= 2
    dc = np.abs(all_on - 100) <= 5
    both = phys & dyn & dc
    assert int(both.sum()) == record["passed"]
    pin_drop_mV = (a[:, 66] - a[:, 65]) * 1e3
    frame_mask = (t >= 258e-6) & (t <= 514e-6)
    edge_index = int(np.argmax(abs(pin_drop_mV)))
    data = {
        "case": case,
        "step_ns": step,
        "max_integration_residual": max(errors),
        "wave_sha256": record["trace_sha256"],
        "raw": str(folder.relative_to(RAW.parent.parent)),
        "rows": len(t),
        "noise_peak_mV": pk,
        "noise_rms_mV": rms,
        "native_max_pin_minus_source_mV": float(abs(pin_drop_mV[edge_index])),
        "native_max_pin_drop_time_us": float(t[edge_index] * 1e6),
        "frame_pin_minus_source_range_mV": [
            float(pin_drop_mV[frame_mask].min()),
            float(pin_drop_mV[frame_mask].max()),
        ],
        "phase_matched_uA": reference.tolist(),
        "full_uA": all_on.tolist(),
        "q_pC": q.tolist(),
        "full_uA_min": float(all_on.min()),
        "full_uA_max": float(all_on.max()),
        "instant_full_uA": record["full_instantaneous_envelope_uA"],
        "min_q_pC": float(q.min()),
        "max_q_pC": float(q.max()),
        "high_margin_pC": 102 - float(q.max()),
        "worst_high_pixel": int(q.argmax()),
        "relative_pct_range": [float(local.min()), float(local.max())],
        "absolute_pass": int(phys.sum()),
        "local_pass": int(dyn.sum()),
        "full_pass": int(dc.sum()),
        "all_pass": int(both.sum()),
        "spectrum_all_on": response,
    }
    return data


def main(partial):
    existing = [
        (k, s) for k, s in EXPECTED if (RAW / f"{k}-h{s}/measure.json").exists()
    ]
    if not partial:
        assert set(existing) == set(EXPECTED), sorted(set(EXPECTED) - set(existing))
    records = [read(k, s) for k, s in existing]
    by_key = {(r["case"], r["step_ns"]): r for r in records}
    for row in records:
        key = ("quiet", row["step_ns"])
        if key in by_key:
            d = np.array(row["q_pC"]) - by_key[key]["q_pC"]
            row["delta_to_quiet_pC"] = [float(d.min()), float(d.max())]
        print(
            row["case"],
            row["step_ns"],
            row["absolute_pass"],
            row["all_pass"],
            row["max_q_pC"],
            row["spectrum_all_on"][:1],
        )
    if partial:
        return
    quiet = by_key["quiet", 100]
    prior = BASE.parent
    frame = json.loads((prior / "score.json").read_text())
    dc = json.loads(
        (prior.parent / "ff_-40_105_dc_w0_v497_s300_d16000/score.json").read_text()
    )
    refinements = {}
    for name in ("quiet", "frame-pos"):
        fine, coarse = by_key[name, 100], by_key[name, 200]
        d = max(abs(np.asarray(fine["q_pC"]) - coarse["q_pC"]))
        refinements[name] = {
            "maximum_charge_change_pC": float(d),
            "coarse_pass": coarse["all_pass"],
            "fine_pass": fine["all_pass"],
        }
        assert d < 0.01 and coarse["all_pass"] == fine["all_pass"], (name, d)
    # The quiet source finite output impedance and shortened reference slots are measured as controls.
    frozen_controls = {
        "frozen_frame_charge_sha256": frame["trace_sha256"],
        "frozen_dc_sha256": dc["trace_sha256"],
        "max_delta_charge_pC": float(
            max(abs(np.array(quiet["q_pC"]) - frame["charge_pC"]))
        ),
        "max_delta_reference_uA": float(
            max(abs(np.array(quiet["phase_matched_uA"]) - dc["row_uA"]))
        ),
        "max_delta_all_on_uA": float(
            max(abs(np.array(quiet["full_uA"]) - dc["full_uA"]))
        ),
    }
    assert frozen_controls["max_delta_reference_uA"] < 0.02
    model_inputs = RAW.parent / "pwm-reference-v2/20261024/inputs"
    model_hashes = {
        name: sha(model_inputs / name)
        for name in ("design.ngspice", "sm141064.ngspice")
    }
    assert model_hashes == {
        "design.ngspice": "091cb530bf85160a1f07878fb81f789ca367d018991c8ab41a584cd1a85c6692",
        "sm141064.ngspice": "677822db50bf8968f77854bb455006ac5c245deb46ecfc8b352934e752135c46",
    }
    result = {
        "model_sha256": model_hashes,
        "cases": records,
        "checked_rows": sum(r["rows"] for r in records),
        "frozen_input_sha256": sha(BASE),
        "PEX_sha256": sha(MODEL),
        "quiet_against_frozen": frozen_controls,
        "step_refinements": refinements,
    }
    EV.mkdir(parents=True, exist_ok=True)
    (EV / "noise.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    fields = [
        "case",
        "step_ns",
        "noise_peak_mV",
        "noise_rms_mV",
        "min_q_pC",
        "max_q_pC",
        "high_margin_pC",
        "worst_high_pixel",
        "absolute_pass",
        "local_pass",
        "full_pass",
        "all_pass",
        "full_uA_min",
        "full_uA_max",
    ]
    with (EV / "noise.csv").open("w", newline="") as fp:
        out = csv.DictWriter(
            fp, fieldnames=fields, extrasaction="ignore", lineterminator="\n"
        )
        out.writeheader()
        out.writerows(records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--partial", action="store_true")
    main(parser.parse_args().partial)
