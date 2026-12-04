"""R3 FS/-40 C/+5% code 1985 high-error endpoint: native two-frame and independent DC transients."""

import argparse
import gzip
import hashlib
import json
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.array8_ref_budget.run import integral

RAW = ROOT / "build/array8-ref-control"
EV = ROOT / "evidence/array8-ref-control/mixed.json"
PVT = ROOT / "build/array8-pvt"
SOURCE = "fs_-40_105_grid_w0_v497_s550_d16000"
PEX = ROOT / "build/array8-active-layout/r3/sim/array8_active_rc.spice"
INDEX = json.loads((ROOT / "evidence/array8-pvt/pvt.json").read_text())["records"]
BASE = next(x for x in INDEX if x["key"] == SOURCE)
SOURCE_V = (1985 * 0.25 * 1.0002 + 0.10 + 0.5 * 0.25 + 0.5) / 1000
PROBES = [f"i(vs{k})" for k in range(64)] + [
    "v(dac_ideal)",
    "v(vset)",
    "v(sense)",
    "i(vledload)",
    "v(bias)",
    "i(varr)",
    "v(pwm0)",
]
ENDS = {"frame": 514, "dc": 626}


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def folder(mode):
    return RAW / f"fs-1985-{mode}"


def drive(pixel, mode):
    group = pixel // 4
    if mode == "frame":
        starts = [2 + 16 * group, 258 + 16 * group]
        spans = [(start, start + 1) for start in starts]
    else:
        start = 48 + 36 * group
        spans = [(2, 44), (start, start + 34)]
    nodes = ["0 0"]
    for lo, hi in spans:
        nodes.extend(
            [
                f"{lo:.7f}u 0",
                f"{lo + 0.01:.7f}u 3.465",
                f"{hi:.7f}u 3.465",
                f"{hi + 0.01:.7f}u 0",
            ]
        )
    return f"VCMD{pixel} d{pixel} 0 PWL(" + " ".join(nodes) + ")"


def deck(mode):
    old = PVT / SOURCE / "bench.spice"
    assert sha(old) == BASE["deck_sha256"] and sha(PEX) == BASE["model_sha256"]
    text = old.read_text()
    assert (
        'ngspice" fs\n' in text
        and ".temp -40" in text
        and "DLED anode cathode LED_SYNTHETIC temp=27" in text
    )
    for required in (
        "VREFRAIL refrail_board 0 3.465",
        "VARR varray 0 5.25",
        "VSET vset 0 0.497",
        "RSET sense 0 5000",
    ):
        assert required in text, required
    text = text.replace(
        "VSET vset 0 0.497", f"VSET dac_ideal 0 {SOURCE_V:.10f}\nRDAC dac_ideal vset 50"
    )
    text = text.replace("RSET sense 0 5000", "RSET sense 0 4995")
    for k in range(64):
        text, n = re.subn(rf"^VCMD{k} .+$", drive(k, mode), text, flags=re.MULTILINE)
        assert n == 1
    for cmd in ("save", "wrdata run.tmp"):
        text, n = re.subn(
            "^" + re.escape(cmd) + r" .+$",
            cmd + " " + " ".join(PROBES),
            text,
            flags=re.MULTILINE,
        )
        assert n == 1
    text, n = re.subn(
        r"^tran .+$", f"tran 100n {ENDS[mode]}u 0 125n", text, flags=re.MULTILINE
    )
    assert n == 1
    return text


def run(mode):
    d = folder(mode)
    d.mkdir(parents=True, exist_ok=True)
    net, log, wave = d / "bench.spice", d / "ngspice.log", d / "trace.txt.gz"
    if wave.exists():
        assert net.read_text() == deck(mode)
        return
    net.write_text(deck(mode))
    with log.open("wb") as stream:
        subprocess.run(
            ["ngspice", "-b", net.name],
            cwd=d,
            stdout=stream,
            stderr=subprocess.STDOUT,
            check=True,
        )
    check_log(log)
    tmp = d / "run.tmp"
    packed = d / "trace.partial.gz"
    with (
        tmp.open("rb") as s,
        packed.open("wb") as t,
        gzip.GzipFile(
            fileobj=t, mode="wb", mtime=0, filename="", compresslevel=2
        ) as out,
    ):
        shutil.copyfileobj(s, out)
    packed.replace(wave)
    tmp.unlink()


def check_log(path):
    message = path.read_text()
    assert "Using KLU" in message and message.rstrip().endswith("ngspice-47 done")
    assert not re.search(
        r"timestep too small|simulation\(s\) aborted|^Error:",
        message,
        re.IGNORECASE | re.MULTILINE,
    )
    rows = re.findall(r"No\. of Data Rows\s*:\s*(\d+)", message)
    assert len(rows) == 1
    return int(rows[0])


def read_native(mode):
    d = folder(mode)
    assert (d / "bench.spice").read_text() == deck(mode)
    expected_rows = check_log(d / "ngspice.log")
    wave = np.loadtxt(d / "trace.txt.gz")
    assert (
        wave.shape == (expected_rows, 1 + len(PROBES))
        and np.isfinite(wave).all()
        and np.all(np.diff(wave[:, 0]) > 0)
    )
    assert abs(wave[-1, 0] - ENDS[mode] * 1e-6) < 1e-12
    assert np.max(abs(wave[:, 65] - SOURCE_V)) < 1e-9
    t = wave[:, 0]
    return (
        t,
        wave,
        {
            "end_us": ENDS[mode],
            "rows": len(t),
            "files_sha256": {
                name: sha(d / name)
                for name in ("bench.spice", "ngspice.log", "trace.txt.gz")
            },
        },
    )


def mean(t, y, lo, hi):
    return integral(t, y, lo, hi) * 1e12 / (hi - lo)


def clip_charge(t, y, lo, hi):
    left, right = lo * 1e-6, hi * 1e-6
    choose = (t[:-1] < right) & (t[1:] > left)
    x0, x1 = t[:-1][choose], t[1:][choose]
    a, b = np.maximum(x0, left), np.minimum(x1, right)
    return (
        (b - a)
        @ (
            y[:-1][choose]
            + (y[1:][choose] - y[:-1][choose])
            * (((a + b) / 2 - x0) / (x1 - x0))[:, None]
        )
        * 1e12
    )


def values_at_window(t, y, lo, hi):
    sel = (t > lo * 1e-6) & (t < hi * 1e-6)
    return np.vstack(
        (
            [np.interp(lo * 1e-6, t, c) for c in y.T],
            y[sel],
            [np.interp(hi * 1e-6, t, c) for c in y.T],
        )
    )


def old_reference():
    directory = PVT / SOURCE
    files = {
        "trace.txt.gz": "trace_sha256",
        "bench.spice": "deck_sha256",
        "ngspice.log": "log_sha256",
    }
    for name, key in files.items():
        assert sha(directory / name) == BASE[key]
    a = np.loadtxt(directory / "trace.txt.gz")
    t = a[:, 0]
    y = a[:, 1:65]
    q = integral(t, y, 16, 272) * 1e12
    full = mean(t, y, 292, 295.9)
    groups = []
    for g in range(16):
        lo = 314 + 16 * g
        groups.extend(mean(t, y[:, 4 * g : 4 * g + 4], lo, lo + 3.9))
    assert np.max(abs(q - BASE["charge_pC"])) < 1e-7
    assert (
        np.max(abs(full - BASE["full_uA"])) < 0.01
        and np.max(abs(np.subtract(groups, BASE["row_uA"]))) < 0.01
    )
    return {
        "key": SOURCE,
        "hashes": {name: BASE[k] for name, k in files.items()},
        "grid_charge_pC": q.tolist(),
        "full_uA": full.tolist(),
        "local_group_uA": groups,
        "preframe_monitor_uA": float(np.interp(14.9e-6, t, a[:, 67]) * 1e6),
        "at_end_monitor_uA": float(a[-1, 67] * 1e6),
        "grid_maxstep_ns": 550,
        "frame_window_us": [16, 272],
    }


def report(verify_existing=False):
    t, frame, fmeta = read_native("frame")
    td, d, dmeta = read_native("dc")
    ref = old_reference()
    first = integral(t, frame[:, 1:65], 2, 258) * 1e12
    q = integral(t, frame[:, 1:65], 258, 514) * 1e12
    independent = clip_charge(t, frame[:, 1:65], 258, 514)
    residual = float(max(abs(q - independent)))
    assert residual < 1e-7
    full = mean(td, d[:, 1:65], 27.9, 43.9)
    full_drift = np.max(abs(full - mean(td, d[:, 1:65], 11.9, 27.9)))
    envelope = values_at_window(td, d[:, 1:65], 27.9, 43.9) * 1e6
    full_ok = np.all((envelope >= 95) & (envelope <= 105), axis=0)
    matched = []
    group_drift = []
    plateau = []
    for g in range(16):
        start = 48 + 36 * g
        y = d[:, 1 + g * 4 : 5 + g * 4]
        now = mean(td, y, start + 32.005, start + 33.005)
        earlier = mean(td, y, start + 16.005, start + 17.005)
        broad = mean(td, y, start + 17.9, start + 33.9)
        matched.extend(now)
        group_drift.extend(abs(now - earlier))
        plateau.extend(broad)
    matched = np.asarray(matched)
    assert max(full_drift, max(group_drift)) < 0.035
    rel = (q / matched - 1) * 100
    q_ok = (q >= 98) & (q <= 102)
    local_ok = abs(rel) <= 2
    joint = full_ok & q_ok & local_ok
    source_q = -float(integral(t, frame[:, 70:71], 258, 514)[0] * 1e12)
    assert abs(source_q - sum(q)) < 1
    probes = {}
    for label, time, trace, tr in (
        ("frame_before_slot0", 1.9, frame, t),
        ("frame_before_slot258", 257.9, frame, t),
        ("DC_before_slot0", 1.9, d, td),
        ("DC_after_all_groups", 625.9, d, td),
    ):
        sample = [float(np.interp(time * 1e-6, tr, trace[:, i])) for i in range(65, 70)]
        probes[label] = {
            "time_us": time,
            "DAC_open_mV": sample[0] * 1000,
            "VSET_mV": sample[1] * 1000,
            "SENSE_mV": sample[2] * 1000,
            "RSET_current_uA": sample[2] / 4995 * 1e6,
            "monitor_uA": sample[3] * 1e6,
            "bias_V": sample[4],
        }
    a, b = probes["frame_before_slot0"], probes["DC_before_slot0"]
    assert (
        abs(a["monitor_uA"] - b["monitor_uA"]) < 0.02
        and abs(a["RSET_current_uA"] - b["RSET_current_uA"]) < 0.02
    )
    # Compare two complete switching frames to distinguish repeated pulses from grid startup.
    current_delta = matched - np.asarray(ref["local_group_uA"])
    qdelta = q - ref["grid_charge_pC"]
    full_delta = full - np.asarray(ref["full_uA"])
    pin = frame[:, 71]
    half = pin >= 1.7325
    ix = np.flatnonzero(half[1:] != half[:-1])
    rising_and_falling = [
        float(
            1e6 * (t[j] + (1.7325 - pin[j]) / (pin[j + 1] - pin[j]) * (t[j + 1] - t[j]))
        )
        for j in ix
        if t[j] > 257e-6
    ]
    assert (
        len(rising_and_falling) == 2
        and 0.99 < rising_and_falling[1] - rising_and_falling[0] < 1.01
    )
    deps = {}
    for relative in re.findall(
        r'^\.(?:include|lib) "([^"]+)"', deck("frame"), re.MULTILINE
    ):
        path = (folder("frame") / relative).resolve(strict=True)
        deps[str(path.relative_to(ROOT))] = sha(path)
    obj = {
        "corner": {
            "mos": "fs",
            "die_C": -40,
            "LED_instance_C": 27,
            "rails_percent": 105,
            "reference_rail_V": 3.465,
            "LED_rail_V": 5.25,
            "resistor_model": "res_typical",
            "local_mismatch": False,
        },
        "source": {
            "code": 1985,
            "LSB_mV": 0.25,
            "offset_mV": 0.1,
            "gain_pct": 0.02,
            "INL_LSB": 0.5,
            "constant_low_frequency_peak_mV": 0.5,
            "open_circuit_mV": SOURCE_V * 1000,
            "output_R_ohm": 50,
            "RSET_ohm": 4995,
        },
        "simulation": {
            "maxstep_ns": 125,
            "pulse_rise_fall_ns": 10,
            "group_size": 4,
            "group_separation_us": 16,
            "frame_windows_us": [[2, 258], [258, 514]],
            "DC_all_on_us": [2, 44],
            "DC_full_measure_us": [27.9, 43.9],
            "DC_first_group_start_us": 48,
            "DC_group_interval_us": 36,
            "DC_hold_us": 34,
            "matched_average_offset_us": [32.005, 33.005],
            "previous_average_offset_us": [16.005, 17.005],
            "initial_conditions": "DC operating point",
        },
        "native_files": {"frame": fmeta, "dc": dmeta},
        "old_ideal_497mV": ref,
        "PEX_sha256": sha(PEX),
        "model_dependencies_sha256": deps,
        "pixel0_second_frame_half_amplitude_times_us": rising_and_falling,
        "full_current_minus_old_uA_range": [
            float(min(full_delta)),
            float(max(full_delta)),
        ],
        "monitor_before_frame_minus_old_uA": a["monitor_uA"]
        - ref["preframe_monitor_uA"],
        "ideal_setting_change_uA": SOURCE_V / 4995 * 1e6 - 0.497 / 5000 * 1e6,
        "raw_columns": ["time_s"] + PROBES,
        "monitor_measurements": probes,
        "full_range_uA": [float(np.min(envelope)), float(np.max(envelope))],
        "min_pC": float(min(q)),
        "max_pC": float(max(q)),
        "min_pixel": int(q.argmin()),
        "max_pixel": int(q.argmax()),
        "lower_margin_pC": float(min(q) - 98),
        "upper_margin_pC": float(102 - max(q)),
        "relative_range_pct": [float(min(rel)), float(max(rel))],
        "full_pass": int(full_ok.sum()),
        "absolute_pass": int(q_ok.sum()),
        "relative_pass": int(local_ok.sum()),
        "all_pass": int(joint.sum()),
        "first_pC": first.tolist(),
        "charge_pC": q.tolist(),
        "full_uA": full.tolist(),
        "local_group_uA": matched.tolist(),
        "relative_pct": rel.tolist(),
        "per_pixel_pass": [
            {
                "pixel": i,
                "full": bool(full_ok[i]),
                "absolute": bool(q_ok[i]),
                "relative": bool(local_ok[i]),
            }
            for i in range(64)
        ],
        "full_settling_delta_uA": float(full_drift),
        "max_group_settling_delta_uA": float(max(group_drift)),
        "max_local_mean_vs_long_window_uA": float(
            max(abs(matched - np.asarray(plateau)))
        ),
        "native_integration_residual_pC": residual,
        "supply_minus_64_branches_pC": float(source_q - sum(q)),
        "second_minus_first_pC_range": [float(min(q - first)), float(max(q - first))],
        "local_group_current_minus_old_uA": [
            float(min(current_delta)),
            float(max(current_delta)),
        ],
        "Q_minus_old_grid_pC_range": [float(min(qdelta)), float(max(qdelta))],
        "comparison_limit": "Old FS record is an ideal 497 mV first pattern frame with 550 ns maximum step. The revised endpoint is the repeated second frame at 125 ns. The difference includes the source, RSET, prior activity and step changes.",
    }
    EV.parent.mkdir(exist_ok=True, parents=True)
    if verify_existing and EV.is_file():
        saved = json.loads(EV.read_text())
        assert saved["native_files"] == obj["native_files"], (
            "archived mixed-corner file identity changed"
        )
        assert saved["per_pixel_pass"] == obj["per_pixel_pass"]
        assert np.max(abs(np.subtract(saved["charge_pC"], q))) < 1e-7
    tmp = folder("dc") / "mixed.json.tmp"
    tmp.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n")
    tmp.replace(EV)
    print(
        f"FS code 1985: {obj['all_pass']}/64, {min(q):.6f}..{max(q):.6f} pC, upper margin {obj['upper_margin_pC']:.6f} pC",
        flush=True,
    )
    return obj


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--audit", action="store_true")
    args = p.parse_args()
    if not args.audit:
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(run, ENDS))
    report(verify_existing=args.audit)
