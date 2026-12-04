"""Run cold-start R3 extractions and replay a causal sampled readiness decision."""

import argparse
import csv
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
spec = spec_from_file_location("r3_pvt_fixture", ROOT / "scripts/array8_pvt/run.py")
fixture = module_from_spec(spec)
spec.loader.exec_module(fixture)
old, area = fixture.parent, fixture.area

MODEL = ROOT / "build/array8-active-layout/r3/sim/array8_active_rc.spice"
OUTPUT = Path(os.environ.get("ARRAY8_START_RERUN_ROOT", ROOT)).expanduser().resolve()
RAW = OUTPUT / "build/array8-ref-start"
EV = OUTPUT / "evidence/array8-ref-start"
SCENARIOS = (
    "normal",
    "late",
    "inhibit",
    "budget-low",
    "budget-high",
    "unloaded",
    "absent",
)
LOW_MV, HIGH_MV = 97.25, 101.75
END_PRIME = 64
PROBES = old.CURRENTS + [
    "v(rail,mon_hi)",
    "i(vledload)",
    "v(sense)",
    "v(vset)",
    "v(bias)",
    "v(refrail)",
    "v(pwm0)",
    "i(varr)",
]
DIGITAL_FIELDS = ("edge_us", "rst", "window_ok", "ready", "frame_start")


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def volts(name, node, value, delay, step=False):
    if step and not delay:
        return f"{name} {node} 0 {value:g}"
    if step:
        return f"{name} {node} 0 PWL(0 0 {delay}u 0 {delay + 0.01:.3f}u {value:g})"
    start = f" {delay}u 0" if delay else ""
    return f"{name} {node} 0 PWL(0 0{start} {delay + 1}u {value:g})"


def parameters(case):
    profile = next(
        (
            v
            for v in ("step", "stiff", "norton", "single", "single1985", "sequenced")
            if case.startswith(v + "-")
        ),
        "ramp",
    )
    step = profile != "ramp"
    case = case.removeprefix(profile + "-")
    sign = {"budget-low": -1, "budget-high": 1}.get(case, 0)
    nominal = 500.0 if profile == "stiff" else (496.50 if sign else 497.0)
    if profile == "single1985":
        assert sign
        nominal = 496.25
    return {
        "programmed_mV": nominal,
        "profile": profile,
        "dac_output_resistance_ohm": 0.0 if profile == "stiff" else 50.0,
        "step_rails": step,
        "offset_mV": sign * 0.10,
        "gain_frac": sign * 0.0002,
        "inl_mV": sign * 0.125,
        "rset_ohm": 5000 * (1 - sign * 0.001),
        "ripple_pk_mV": 0.5 if sign else 0.0,
        "ripple_Hz": 100e3,
        "ripple_phase_deg": 90 * sign,
        "monitor_R_ohm": (
            0.0
            if profile == "stiff" and case == "unloaded"
            else 1e-3
            if case == "unloaded"
            else 1000 * (1 + sign * 0.001)
        ),
        "comparator_offset_mV": sign * 0.1,
        "reference_rail_delay_us": 14 if case == "late" else 0,
        "reference_rail_present": case != "absent",
        "led_rail_delay_us": 3 if profile == "sequenced" else 0,
        "led_rail_rise_us": 1 if profile == "sequenced" else 0,
        "reset_first_valid_edge_us": 3,
    }


def deck(folder, case, mode, first, maxstep):
    par = parameters(case)
    source = old.deck(
        folder,
        MODEL,
        old.FULL,
        "stagger",
        maxstep,
        old.expected_ports(MODEL),
        old.offsets(),
        True,
        False,
    )
    led = old.INPUTS / "microled.spice"
    text = source.split(".control")[0]
    text = text.replace(
        f'.include "{os.path.relpath(led, folder)}"',
        led.read_text().replace(
            "DLED anode cathode LED_SYNTHETIC\n",
            "DLED anode cathode LED_SYNTHETIC temp=27\n",
        ),
    )
    assert ".temp 27" in text and '" typical\n' in text
    text = text.replace(".temp 27", ".temp -40").replace('" typical\n', '" ss\n')
    text = text.replace(
        "VLEDLOAD rail led_anode 0",
        f"RMON rail mon_hi {par['monitor_R_ohm']:.12g}\nCMON rail mon_hi 1p\nVLEDLOAD mon_hi led_anode 0",
    )
    unloaded = par["monitor_R_ohm"] == 0
    if unloaded:
        text = text.replace(
            "RMON rail mon_hi 0\nCMON rail mon_hi 1p\nVLEDLOAD mon_hi led_anode 0",
            "VLEDLOAD rail led_anode 0",
        )
    monitor_low = "led_anode" if unloaded else "mon_hi"
    nominal = (
        par["programmed_mV"] * (1 + par["gain_frac"]) + par["offset_mV"] + par["inl_mV"]
    )
    dac = volts("VSETDC", "dac_dc", nominal / 1000, 0, par["step_rails"])
    amp = par["ripple_pk_mV"] * 0.001
    dac += f"\nVDACNOISE dac_source dac_dc SIN(0 {amp:.12g} {par['ripple_Hz']:.12g} 1u 0 {par['ripple_phase_deg']})\nRDAC dac_source vset 50"
    if par["profile"] == "stiff":
        assert "budget" not in case
        dac = "VSET vset 0 0.5"
    elif par["profile"] == "norton":
        dac = (
            f"ISET 0 vset SIN({nominal / 50000:.12g} {amp / 50:.12g} {par['ripple_Hz']:.12g} 1u 0 {par['ripple_phase_deg']})"
            "\nRDAC vset 0 50"
        )
    elif par["profile"] in ("single", "single1985"):
        dac = (
            f"VSET dac_source 0 SIN({nominal / 1000:.12g} {amp:.12g} {par['ripple_Hz']:.12g} 1u 0 {par['ripple_phase_deg']})"
            "\nRDAC dac_source vset 50"
        )
    text = text.replace("VSET vset 0 .5", dac).replace(
        "RSET sense 0 5000", f"RSET sense 0 {par['rset_ohm']:.12g}"
    )
    for name, value in [
        ("VREFRAIL", 0 if case.endswith("absent") else 3.135),
        ("VSAFE", 3.135),
        ("VBUF", 3.135),
        ("VLED", 4.75),
        ("VRAW", 0 if case.endswith("inhibit") else 3.135),
        ("VPERMIT", 3.135),
        ("VARR", 4.75),
    ]:
        rx = rf"^{name} (\S+) 0 \S+$"
        text, count = re.subn(
            rx,
            lambda m, name=name, value=value: volts(
                name,
                m[1],
                value,
                par["reference_rail_delay_us"] if name == "VREFRAIL" else 0,
                par["step_rails"],
            ),
            text,
            flags=re.MULTILINE,
        )
        assert count == 1, name
        if par["profile"] == "sequenced" and name in ("VLED", "VARR"):
            text = re.sub(
                rf"^{name} (\S+) 0 .*",
                lambda m, name=name, value=value: volts(name, m[1], value, 3),
                text,
                flags=re.MULTILINE,
            )
    if mode == "prime":
        end = END_PRIME
    elif mode == "dc":
        end = 64 + 20 * 16 + 40
    elif mode == "dark":
        end = 320
    else:
        end = first + 256
    for i in range(64):
        group = i // 4
        if mode == "dc":
            spans = [(64, 88), (104 + 20 * group, 121 + 20 * group)]
        elif mode == "frame":
            spans = [(first + 16 * group, first + 16 * group + 1)]
        else:
            spans = []
        if spans:
            points = ["0 0"]
            for lo, hi in spans:
                points += [
                    f"{lo}u 0",
                    f"{lo + 0.010:.6f}u 3.135",
                    f"{hi}u 3.135",
                    f"{hi + 0.010:.6f}u 0",
                ]
            value = "PWL(" + " ".join(points) + ")"
        else:
            value = "0"
        text, count = re.subn(
            rf"^VCMD{i} d{i} 0 .*", f"VCMD{i} d{i} 0 {value}", text, flags=re.MULTILINE
        )
        assert count == 1
    lines = [
        ".control",
        "set numdgt=15",
        "set wr_singlescale",
        "save "
        + " ".join(
            f"v(rail) v({monitor_low})" if node == "v(rail,mon_hi)" else node
            for node in PROBES
        ),
        f"tran 100n {end:g}u 0 {maxstep}n uic",
        f"let mon_drop = v(rail) - v({monitor_low})",
        "wrdata wave.tmp "
        + " ".join("mon_drop" if node == "v(rail,mon_hi)" else node for node in PROBES),
        "quit",
        ".endc",
        ".end",
        "",
    ]
    assert "LED_SYNTHETIC temp=27" in text
    return text + "\n".join(lines), end


def edges(a, case, end):
    p = parameters(case)
    # At startup reset is asserted on two complete 1 MHz rising edges. All state is cleared by POR.
    s1 = s2 = streak = ready = 0
    rows = []
    for n in range(1, int(end) + 1):
        if n > a[-1, 0] * 1e6 + 1e-7:
            break
        mv = np.interp((n - 1e-6) * 1e-6, a[:, 0], a[:, 65]) * 1e3
        good = int(LOW_MV <= mv + p["comparator_offset_mV"] <= HIGH_MV)
        rst = int(n < p["reset_first_valid_edge_us"])
        first = int(ready and not any(r["frame_start"] for r in rows))
        if rst:
            s1 = s2 = streak = ready = first = 0
        else:
            streak = min(4, streak + 1) if s2 else 0
            ready = int(bool(ready or streak == 4))
            s1, s2 = good, s1
        rows.append(
            {
                "edge_us": n,
                "rst": rst,
                "window_ok": good,
                "ready": ready,
                "frame_start": first,
            }
        )
    return rows


def batch(case, mode, maxstep, first=None, adopt=False):
    assert any(case == item or case.endswith("-" + item) for item in SCENARIOS)
    if mode == "gated":
        prime = json.loads((EV / f"{case}-prime-h250.json").read_text())
        first = prime["release_us"]
        mode = "dark" if first is None else "frame"
    name = f"{case}-{mode}" + (f"-t{first}" if mode == "frame" else "") + f"-h{maxstep}"
    d = RAW / name
    d.mkdir(parents=True, exist_ok=True)
    EV.mkdir(parents=True, exist_ok=True)
    path = d / "bench.spice"
    raw = d / "trace.txt.gz"
    log = d / "ngspice.log"
    meta = EV / (name + ".json")
    text, end = deck(d, case, mode, first, maxstep)
    if meta.exists():
        rec = json.loads(meta.read_text())
        assert text == path.read_text() and sha(raw) == rec["trace_sha256"]
        return rec
    if adopt:
        assert (
            path.read_text() == text
            and (d / "wave.tmp").is_file()
            and "ngspice-47 done" in log.read_text()[-300:]
        )
    else:
        path.write_text(text)
        with log.open("wb") as out:
            r = subprocess.run(
                ["ngspice", "-b", path.name],
                cwd=d,
                stdout=out,
                stderr=subprocess.STDOUT,
                check=False,
            )
        assert (
            not r.returncode
            and "ngspice-47 done" in log.read_text()
            and not re.search(
                r"timestep too small|tran simulation\(s\) aborted|^Error:",
                log.read_text(),
                re.MULTILINE | re.IGNORECASE,
            )
        ), name
    wave = d / "wave.tmp"
    a = np.loadtxt(wave)
    t = a[:, 0]
    y = a[:, 1:65]
    assert (
        a.shape[1] == len(PROBES) + 1
        and abs(t[-1] - end * 1e-6) < 1e-12
        and np.all(np.diff(t) > 0)
        and np.isfinite(a).all()
    )
    with (
        wave.open("rb") as src,
        raw.open("wb") as out,
        gzip.GzipFile(
            filename="", fileobj=out, mode="wb", mtime=0, compresslevel=2
        ) as gz,
    ):
        shutil.copyfileobj(src, gz)
    wave.unlink()
    crossing = edges(a, case, end)
    with (d / "edges.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=DIGITAL_FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(crossing)
    release = next((r["edge_us"] for r in crossing if r["frame_start"]), None)
    rec = {
        "name": name,
        "case": case,
        "mode": mode,
        "frame_start_us": first,
        "release_us": release,
        "end_us": end,
        "maxstep_ns": maxstep,
        "rows": len(t),
        "parameters": parameters(case),
        "model_sha256": sha(MODEL),
        "deck_sha256": sha(path),
        "trace_sha256": sha(raw),
        "log_sha256": sha(log),
        "edges_sha256": sha(d / "edges.csv"),
    }
    if mode == "frame":
        q = area(t, y, first * 1e-6, end * 1e-6) * 1e12
        rec.update(
            charge_pC=q.tolist(),
            monitor_uA_at_first=float(
                np.interp((first - 0.001) * 1e-6, t, a[:, 66]) * 1e6
            ),
            pre_Q_all_pC=(area(t, y, t[0], first * 1e-6) * 1e12).tolist(),
            pre_frame_max_abs_gate0_V=float(np.max(np.abs(a[t < first * 1e-6, 71]))),
        )
    if mode == "dark":
        rec.update(
            last256_charge_pC=(
                area(t, y, (end - 256) * 1e-6, end * 1e-6) * 1e12
            ).tolist(),
            max_abs_gate0_V=float(np.abs(a[:, 71]).max()),
        )
    if mode == "dc":

        def avg(lo, hi):
            sel = (t >= lo * 1e-6) & (t <= hi * 1e-6)
            return (
                area(t, y, lo * 1e-6, hi * 1e-6) / (hi - lo) * 1e12,
                np.ptp(y[sel], axis=0) * 1e6,
            )

        full, df = avg(77.9, 87.9)
        ref = []
        ds = []
        for g in range(16):
            v, delta = avg(110.9 + 20 * g, 120.9 + 20 * g)
            ref.extend(v[g * 4 : g * 4 + 4])
            ds.extend(delta[g * 4 : g * 4 + 4])
        rec.update(
            full_uA=full.tolist(),
            matched_uA=ref,
            full_settled_pp_uA=float(max(df)),
            matched_settled_pp_uA=float(max(ds)),
        )
    old.save(meta, rec)
    print(name, "release", release, flush=True)
    return rec


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "case",
        choices=SCENARIOS
        + tuple(
            p + "-" + c
            for c in SCENARIOS
            for p in ("step", "stiff", "norton", "single", "single1985", "sequenced")
        ),
    )
    p.add_argument("mode", choices=["prime", "gated", "frame", "dc"])
    p.add_argument("--step", type=int, default=250)
    p.add_argument("--first", type=int)
    p.add_argument(
        "--adopt",
        action="store_true",
        help="Finalize an already completed raw transient; verify original bench first",
    )
    opt = p.parse_args()
    batch(opt.case, opt.mode, opt.step, opt.first, opt.adopt)
