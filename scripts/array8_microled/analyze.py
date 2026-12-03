"""Score the captured transistor currents at a frozen decision phase; evaluate RX optical leakage sensitivity."""

import argparse
import gzip
import json
import sys

import numpy as np
from bench import BASE, BUILD, ETA, EV, PORTS, ROOT, VOLTS, sha, write_json
from explicit import VICTIM, ids

sys.path.insert(0, str(ROOT / "scripts/driver_ab_20261118/b_review"))
import check


def raw_vectors(folder):
    meta = json.loads((folder / "run.json").read_text())
    raw = folder / "wave.raw.gz"
    if (
        sha(raw) != meta["waveform_sha256"]
        or sha(folder / "bench.spice") != meta["deck_sha256"]
    ):
        raise ValueError(f"Source checksum mismatch: {folder}")
    with gzip.open(raw, "rb") as stream:
        names = []
        count = None
        while True:
            line = stream.readline().decode().strip()
            if line == "Binary:":
                break
            if not line:
                raise ValueError(f"Invalid raw header: {folder}")
            if line.startswith("No. Points:"):
                count = int(line.split(":")[1])
            fields = line.split()
            if fields[0].isdigit():
                names.append(fields[1])
        values = np.frombuffer(stream.read(), dtype=np.float64).reshape(
            (count, len(names))
        )
    cols = {name: values[:, k] for k, name in enumerate(names)}
    t = cols["time"]
    if not (
        t[0] == 0
        and np.all(np.diff(t) > 0)
        and abs(t[-1] - meta["UI_s"] * meta["symbols"]) < 2e-16
    ):
        raise ValueError(f"Incomplete simulation: {folder}")
    return cols, meta


def rx(t, current):
    # Analytic filter for each linear interval used in the frozen receiver.
    return check.cascade(t, current * 1e6)


def score(t, y, bits, sel, phase, ui):
    errors, amp, tm = check.score(t, y, (sel + phase) * ui, bits[sel], 0, t[-1])
    timing = tm / ui
    return dict(
        errors=int(errors),
        symbols=len(sel),
        margin_uAeq=float(amp.min()),
        timing_UI=float(timing.min()),
        timing_ps=float(tm.min() * 1e12),
        violations=int(np.count_nonzero((amp < 7.5) | (timing < 0.37))),
        pass_screen=bool(errors == 0 and amp.min() >= 7.5 and timing.min() >= 0.37),
    )


def normalized_phase(t, y, bits, ui):
    return check.train(t * (check.UI / ui), y, bits)


def pole(t, x, tau):
    # Exact response to the linearly interpolated terminal voltage.
    h = np.diff(t) / tau
    w = -np.expm1(-h)
    gain = np.empty_like(h)
    small = h < 1e-3
    z = h[small]
    gain[small] = z * (0.5 + z * (-1 / 6 + z / 24))
    gain[~small] = 1 - w[~small] / h[~small]
    ramp = gain * np.diff(x)
    out = np.empty_like(x)
    out[0] = x[0]
    for i in range(len(h)):
        out[i + 1] = out[i] + w[i] * (x[i] - out[i]) + ramp[i]
    return out


def energy(cols, meta, active=None, nsymbol=None):
    # All seven physical classes of inputs/supplies. Zero-volt port sources deliver exactly zero power.
    t = cols["time"]
    nsymbol = nsymbol or meta["symbols"]
    tend = nsymbol * meta["UI_s"]
    keep = t < tend
    tt = np.r_[t[keep], tend]

    def crop(z):
        return np.r_[z[keep], np.interp(tend, t, z)]

    if active is None:
        count = meta["synchronous_lanes"]
        pwrs = {
            p: -cols[f"v({v})"] * cols[f"i({p})"] * count for p, v in zip(PORTS, VOLTS)
        }
    else:
        count = len(active)
        pwrs = {
            p: -v * cols[f"i({p})"]
            for p, v in zip(["vin", "vdd", "vref", "vled"], [3.3, 3.3, 2.5, 5.0])
        }
        pwrs.update(
            {f"cmd{k}": -cols[f"v(cmd{k})"] * cols[f"i(vcmd{k})"] for k in active}
        )
    # Do not add the simultaneous command currents before splitting positive/returned energy.
    joules = sum(check.energy(tt, crop(power)) for power in pwrs.values())
    positive, returned, net = joules * 1e12 / (count * nsymbol * ETA)
    # Two shared 100 nF banks with series 0.2 ohm. The explicit and reduced
    # representations have the same terminal waveform and time constant.
    delta = 0.0
    for rail in ("v(vdd)", "v(vin)"):
        cap = pole(tt, crop(cols[rail]), 20e-9)
        delta += 0.5 * 100e-9 * (cap[-1] ** 2 - cap[0] ** 2)
    return {
        "array_positive_mW": float(joules[0] / tend * 1e3),
        "change_shared_cap_energy_pJ_per_offered_netbit": float(
            delta * 1e12 / (count * nsymbol * ETA)
        ),
        "positive_pJ_per_offered_netbit": float(positive),
        "returned_pJ_per_offered_netbit": float(returned),
        "net_pJ_per_offered_netbit": float(net),
    }


def link_refs():
    base_ev = (
        ROOT
        / "evidence/driver-ab-20261118/b_final/unit6-r260-n4ff36-tt-normal1-s40.json"
    )
    ref = json.loads(base_ev.read_text())["frames"][0]
    bits = np.array(json.loads((BASE / "stimulus.json").read_text())["bits"], dtype=int)
    col, meta = raw_vectors(BUILD / "frame-3.2G-n1")
    t = col["time"]
    ui = meta["UI_s"]
    y = rx(t, col["i(vsense)"])
    phase, train_errors = normalized_phase(t, y, bits, ui)
    full = score(t, y, bits, np.arange(576, 4672), phase, ui)
    stages = {}
    electrical = col["i(vsense)"] * 1e6
    for label, signal in [
        ("electrical_LED_current", electrical),
        ("after_200ps_optical_pole", pole(t, electrical, 200e-12)),
    ]:
        p, te = normalized_phase(t, signal, bits, ui)
        stages[label] = dict(
            training_errors=int(te),
            phase_UI=p,
            **score(t, signal, bits, np.arange(576, 4672), p, ui),
        )
    full.update(
        stages_individually_trained=stages,
        training_errors=int(train_errors),
        frozen_phase_UI=float(phase),
        energy=energy(col, meta),
        case=meta["case"],
        deck_sha256=meta["deck_sha256"],
        waveform_sha256=meta["waveform_sha256"],
    )
    return {1.6: ref["frozen"]["delay_UI"], 3.2: phase}, full


def neighbor(a, b):
    return abs(a // 8 - b // 8) + abs(a % 8 - b % 8) == 1


def compact(folder, phase, leaks):
    col, meta = raw_vectors(folder)
    t = col["time"]
    ui = meta["UI_s"]
    explicit = "active_ids" in meta
    active = meta["active_ids"] if explicit else ids(meta["synchronous_lanes"])
    n = len(active)
    mode = meta["mode"] if explicit else "sync"
    if explicit:
        bits = {int(k): np.asarray(v) for k, v in meta["codewords"].items()}
        light = {k: rx(t, col[f"i(v.x{k}.vsense)"]) for k in active}
    else:
        b = np.array(
            json.loads((BASE / "stimulus.json").read_text())["bits"][: meta["symbols"]]
        )
        bits = dict.fromkeys(active, b)
        light = dict.fromkeys(active, rx(t, col["i(vsense)"]))
    sel = np.arange(32, 120)
    # Same 128 symbols (including startup) for paired energy comparisons.
    report = dict(
        case=meta["case"],
        active=n,
        rate_Gbps=ETA / ui / 1e9,
        solver="explicit" if explicit else "symmetry_reduced",
        mode=mode,
        phase_UI=phase,
        center_scores=[],
        energy_first128=energy(col, meta, active if explicit else None, 128),
        min_local_VDD_first128=float(col["v(vdd)"][t <= 128 * ui].min()),
        max_out_V_first128=float(
            col["v(x27.out)" if explicit else "v(out)"][t <= 128 * ui].max()
        ),
        deck_sha256=meta["deck_sha256"],
        waveform_sha256=meta["waveform_sha256"],
        current_startup="enabled DC operating point",
    )
    waves = {}
    for alpha in leaks:
        # Positive flux from each nearest active neighbor enters this photodetector.
        # Coefficient relative to the direct path; other lanes/ambient omitted and fixed RX threshold retained.
        passed = 0
        all_errors = 0
        lane_values = []
        for k in active:
            nb = [q for q in active if neighbor(k, q)]
            y = light[k] if alpha == 0 else light[k] + alpha * sum(light[q] for q in nb)
            verdict = score(t, y, bits[k], sel, phase, ui)
            passed += int(verdict["pass_screen"])
            all_errors += verdict["errors"]
            lane_values.append(
                [k, verdict["timing_ps"], verdict["margin_uAeq"], verdict["errors"]]
            )
            if k == VICTIM:
                row = dict(
                    coupling_per_neighbor=alpha,
                    active_nearest_neighbors=len(nb),
                    **verdict,
                )
                waves[alpha] = y
        row.update(
            passing_lanes=int(passed),
            window_errors_all_lanes=int(all_errors),
            scored_lane_symbols=int(n * len(sel)),
            lanes_id_timing_ps_margin_uAeq_errors=lane_values,
        )
        report["center_scores"].append(row)
    # Include a compact reconstruction of the actual central RX input and local rail around the worst display trace.
    if n in (1, 64) and explicit:
        tu = np.linspace(48, 58, 1201)
        save = {f"RX_{a}": np.interp(tu * ui, t, sig) for a, sig in waves.items()}
        np.savez_compressed(
            folder / "center_excerpt.npz",
            time_UI=tu,
            vdd_V=np.interp(tu * ui, t, col["v(vdd)"]),
            **save,
        )
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--partial", action="store_true")
    args = p.parse_args()
    EV.mkdir(parents=True, exist_ok=True)
    phases, full = link_refs()
    cases = []
    for folder in sorted(BUILD.iterdir()):
        if (
            folder.name.startswith(("array-", "sync-"))
            and (folder / "run.json").exists()
        ):
            m = json.loads((folder / "run.json").read_text())
            cases.append(
                compact(
                    folder,
                    phases[round(ETA / m["UI_s"] / 1e9, 1)],
                    [0.0, 0.0025, 0.005, 0.01, 0.03, 0.05, 0.10],
                )
            )
    expected = 17
    if not args.partial and len(cases) != expected:
        raise ValueError(f"{len(cases)} cases of {expected} complete")
    comparisons = []
    for r in [1.6, 3.2]:
        for n in [1, 4]:
            lookup = {
                a["solver"]: a
                for a in cases
                if round(a["rate_Gbps"], 1) == r
                and a["active"] == n
                and a["mode"] == "sync"
            }
            if len(lookup) == 2:
                e, s = lookup["explicit"], lookup["symmetry_reduced"]
                metric = "positive_pJ_per_offered_netbit"
                delta = abs(e["energy_first128"][metric] - s["energy_first128"][metric])
                dt = abs(
                    e["center_scores"][0]["timing_ps"]
                    - s["center_scores"][0]["timing_ps"]
                )
                comparisons.append(
                    dict(rate_Gbps=r, n=n, delta_pJ_per_bit=delta, delta_timing_ps=dt)
                )
                if delta > 0.002 or dt > 0.5:
                    raise ValueError(
                        f"Explicit and reduced disagree {r}/{n}/{delta}/{dt}"
                    )
    report = dict(
        schema=1,
        level="TT schematic and nearest-neighbour optical sensitivity",
        bits_scored_in_short_window=[32, 120],
        acceptance="per scored window: 0 bit errors, >=7.5 uAeq, >=0.37 UI; short-window screen only",
        current_netlist="unit6-r260-n4ff36",
        optical_tau_ps=200,
        rx_3dB_GHz=1,
        threshold_uAeq=62.5,
        rate_training_phases_UI=phases,
        net_payload_factor=ETA,
        disabled_lane_assumption="unpowered, disconnected, zero optical flux",
        comparator_model="y_i=intrinsic_i+k*sum(four directly adjacent active neighbours), direct path fixed, no automatic gain or DC correction; k assumed",
        solver_note="Shared VIN/VDD/VREF/VLED impedances as parent one-lane bench; ideal ground; no distributed metal parameters, optical layout, thermal or mismatch. Per-lane reference unchanged.",
        energy_boundary="positive supply and external command energy divided by offered net-bit-equivalent denominator; no simulated RX power; no goodput claim",
        parent_single_TT_1p6="evidence/driver-ab-20261118/b_final/unit6-r260-n4ff36-tt-normal1-s40.json",
        frame_3p2=full,
        paired_checks=comparisons,
        cases=cases,
    )
    dest = BUILD / "partial.json" if args.partial else EV / "summary.json"
    write_json(dest, report)
    print(
        dest,
        "new full frame:",
        full,
        "coupling cases:",
        len(cases),
        "pairs:",
        comparisons,
        flush=True,
    )


if __name__ == "__main__":
    main()
