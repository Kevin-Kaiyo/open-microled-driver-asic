"""Whole slow/hot/low two-frame fault sequence for 64 synchronized B circuits on one shared supply fixture."""

import argparse
import gzip
import json
import os
import shutil
import subprocess

import numpy as np
from analyze import check, normalized_phase, raw_vectors, rx, score
from bench import BUILD, EV, PORTS, ROOT, SHARED, SOURCE, VOLTS, sha, write_json

PARENT = SOURCE / "ss_hot_low-full-s40"


def simulate(lanes):
    folder = BUILD / f"slow-fault-1.6G-n{lanes}"
    folder.mkdir(parents=True, exist_ok=True)
    if not (folder / "inputs").exists():
        (folder / "inputs").symlink_to(
            os.path.relpath(SOURCE / "inputs", folder), target_is_directory=True
        )
    text = (PARENT / "testbench.spice").read_text()
    parent = json.loads((PARENT / "manifest.json").read_text())
    assert sha(PARENT / "testbench.spice") == parent["deck_sha256"]
    lines = []
    for raw in text.split(".save ")[0].splitlines():
        v = raw.split()
        if v and v[0].lower() in SHARED:
            value = float(v[-1]) * (
                1 / lanes if v[0].lower().startswith("c") else lanes
            )
            raw = " ".join(v[:-1] + [f"{value:.16g}"])
        lines.append(raw.replace("../inputs/", "inputs/"))
    modes = [l for l in text.splitlines() if l.lower().startswith("tran ")]
    assert len(modes) == 1
    scope = ["i(vsense)", "v(vdd)", "v(vdd_c)", "v(vin_c)", "v(out)"]
    for v, p in zip(VOLTS, PORTS):
        scope.extend([f"v({v})", f"i({p})"])
    vec = " ".join(scope)
    lines += [
        ".save " + vec,
        ".control",
        "set filetype=binary",
        modes[0],
        "write wave.raw " + vec,
        "quit",
        ".endc",
        ".end",
    ]
    deck = folder / "bench.spice"
    deck.write_text("\n".join(lines) + "\n")
    raw = folder / "wave.raw.gz"
    meta_path = folder / "run.json"
    if (
        not meta_path.exists()
        or json.loads(meta_path.read_text())["deck_sha256"] != sha(deck)
        or not raw.exists()
    ):
        with (folder / "ngspice.log").open("w") as out:
            subprocess.run(
                ["ngspice", "-b", deck.name],
                cwd=folder,
                stdout=out,
                stderr=subprocess.STDOUT,
                check=True,
            )
        assert "simulation(s) aborted" not in (folder / "ngspice.log").read_text()
        plain = folder / "wave.raw"
        with (
            plain.open("rb") as rd,
            raw.open("wb") as dest,
            gzip.GzipFile(
                fileobj=dest, mode="wb", filename="", mtime=0, compresslevel=3
            ) as wr,
        ):
            shutil.copyfileobj(rd, wr)
        plain.unlink()
        write_json(
            meta_path,
            dict(
                case=folder.name,
                rate_Gbps=1.6,
                UI_s=check.UI,
                symbols=9472,
                synchronous_lanes=lanes,
                deck_sha256=sha(deck),
                waveform_sha256=sha(raw),
                log_sha256=sha(folder / "ngspice.log"),
                stimulus_sha256=sha(PARENT / "stimulus.json"),
                parent_deck_sha256=parent["deck_sha256"],
                description=f"SS hot low supply, {lanes} matched lanes per common supply bank with simultaneous protection, F1+F2",
            ),
        )
    return folder


def evaluate(folder):
    c, m = raw_vectors(folder)
    lanes = m["synchronous_lanes"]
    t = c["time"]
    y = rx(t, c["i(vsense)"])
    bits = np.array(json.loads((PARENT / "stimulus.json").read_text())["bits"])
    duration = 4736 * check.UI
    phase, train_errors = normalized_phase(t, y, bits, check.UI)
    mask = (t > duration) & (t < 2 * duration)
    local = np.r_[0.0, t[mask] - duration, duration]

    def f2(z):
        return np.r_[np.interp(duration, t, z), z[mask], np.interp(2 * duration, t, z)]

    signal = f2(y)
    rows = []
    for k in [0.0, 0.0001, 0.0005, 0.001, 0.0025, 0.005, 0.01]:
        result = score(
            local, (1 + 4 * k) * signal, bits, np.arange(576, 4672), phase, check.UI
        )
        rows.append(dict(direct_relative_coupling_each=k, **result))
    ledger = sum(
        check.energy(local, f2(-c[f"v({v})"] * c[f"i({p})"]))
        for v, p in zip(VOLTS, PORTS)
    )
    decrement = sum(
        0.5 * 100e-9 * (f2(c[f"v({v}_c)"])[-1] ** 2 - f2(c[f"v({v}_c)"])[0] ** 2)
        for v in ("vin", "vdd")
    )
    ref = json.loads(
        (
            ROOT
            / "evidence/driver-ab-20261118/b_final/unit6-r260-n4ff36-ss_hot_low-full-s40.json"
        ).read_text()
    )["frames"][1]
    result = dict(
        model="64 identical active transmitters. Symmetry reduction of common lumped VIN/VDD/VREF/VLED, common fault assertion/release; FF stress and mismatch untested.",
        case=folder.name,
        lanes_per_supply_bank=lanes,
        banks_for_64=64 // lanes,
        native_points=len(t),
        frozen_phase_UI=phase,
        first_training_errors=train_errors,
        package_gzip_sha256=m["waveform_sha256"],
        reference_single_lane=ref["frozen"],
        single_lane_pJ_per_bit=ref["total_pJ_bit"]["drawn"],
        min_vdd_V_full=float(c["v(vdd)"].min()),
        max_out_V_full=float(c["v(out)"].max()),
        second_frame_drawn_pJ_per_attempted_netbit=float(ledger[0] * 1e12 / 4096),
        second_frame_returned_pJ_per_attempted_netbit=float(ledger[1] * 1e12 / 4096),
        second_frame_change_shared_cap_pJ_per_attempted_netbit=float(
            decrement * 1e12 / (lanes * 4096)
        ),
        second_frame_total_array_drawn_mW=float(ledger[0] * 64 / (duration) * 1e3),
        rows=rows,
    )
    write_json(
        EV / ("slow-hot-array.json" if lanes == 64 else "slow-hot-four-banks.json"),
        result,
    )
    print(
        result["first_training_errors"],
        rows[0],
        result["second_frame_drawn_pJ_per_attempted_netbit"],
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--lanes-per-bank", type=int, choices=[16, 64], default=64)
    evaluate(simulate(p.parse_args().lanes_per_bank))
