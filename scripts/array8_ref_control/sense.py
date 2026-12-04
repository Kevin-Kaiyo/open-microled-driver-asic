"""Compare sensing the existing RSET pin with the independent LED mirror current on cold start."""

import argparse
import gzip
import json
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from gate import windows
from trim import EV, RAW, ROOT, integrate, sha

BASE = ROOT / "build/array8-pvt/ss_-40_95_screen_w0_v500_s300_d0_uic/bench.spice"
PROBES = [f"i(vs{i})" for i in range(64)] + [
    "v(sense)",
    "i(vledload)",
    "v(vset)",
    "v(bias)",
]


def execute(mode, first, step=250):
    assert (
        sha(BASE) == "cf2c334373fbef497530d243f9e0d3cb4f1987c339b2d21f8e19af343e14a8a5"
    )
    name = f"sense-{mode}-t{first}-h{step}"
    d = RAW / name
    d.mkdir(parents=True, exist_ok=True)
    EV.mkdir(parents=True, exist_ok=True)
    active = mode == "frame"
    end = first + 256 if active else (424 if mode == "dc" else 48)
    text = BASE.read_text().split(".control")[0]
    assert text.count("VSET vset 0 0.5\n") == 1
    # Fixed updated hardware, positive DAC error and low RSET. Separate from the shunt-monitor population.
    set_v = 0.49625 * (1 + 0.0002) + 0.0001 + 0.000125
    text = text.replace(
        "VSET vset 0 0.5",
        f"VDAC dcode 0 {set_v:.12g}\nRDAC dcode vset 50\nRPROBE sense 0 10Meg\nCPROBE sense 0 1p",
    )
    assert text.count("RSET sense 0 5000") == 1
    text = text.replace("RSET sense 0 5000", "RSET sense 0 4995")
    for k in range(64):
        g = k // 4
        pairs = [(0, 0)]
        holds = (
            [(first + 16 * g, first + 16 * g + 1)]
            if active
            else ([(64, 88), (104 + 20 * g, 121 + 20 * g)] if mode == "dc" else [])
        )
        for lo, hi in holds:
            pairs.extend([(lo, 0), (lo + 0.01, 3.135), (hi, 3.135), (hi + 0.01, 0)])
        cmd = (
            "PWL(" + " ".join(f"{t:g}u {v:g}" for t, v in pairs) + ")" if holds else "0"
        )
        text, n = re.subn(
            rf"^VCMD{k} d{k} 0 .*$", f"VCMD{k} d{k} 0 {cmd}", text, flags=re.MULTILINE
        )
        assert n == 1
    probes = " ".join(PROBES)
    text += f".control\nset numdgt=15\nset wr_singlescale\nsave {probes}\ntran 100n {end}u 0 {step}n uic\nwrdata wave.tmp {probes}\nquit\n.endc\n.end\n"
    net = d / "bench.spice"
    trace = d / "trace.gz"
    log = d / "ngspice.log"
    meta = EV / (name + ".json")
    if meta.exists() and trace.exists():
        row = json.loads(meta.read_text())
        assert text == net.read_text() and sha(trace) == row["trace_sha256"]
        return row
    net.write_text(text)
    with log.open("wb") as out:
        subprocess.run(
            ["ngspice", "-b", net.name],
            cwd=d,
            stdout=out,
            stderr=subprocess.STDOUT,
            check=True,
        )
    assert not re.search(
        r"timestep too small|^Error:|simulation\(s\) aborted",
        log.read_text(),
        re.MULTILINE | re.IGNORECASE,
    ), (d, log.read_text()[-410:])
    wave = d / "wave.tmp"
    a = np.loadtxt(wave)
    t = a[:, 0] * 1e6
    cur = a[:, 1:65]
    assert np.all(np.diff(t) > 0) and abs(t[-1] - end) < 1e-6 and np.isfinite(a).all()
    sensed = a[:, 65]
    monitor = a[:, 66] * 1e6
    edges = np.arange(1, end + 1)
    smp = np.interp(edges - 1e-6, t, sensed)
    mon = np.interp(edges - 1e-6, t, monitor)
    s_ok = (smp >= 0.49625 * 0.99) & (smp <= 0.49625 * 1.01)
    m_ok = (mon >= 97.25) & (mon <= 101.75)

    def ready(ok):
        ctrl = [(int(k), k < 3, int(v)) for k, v in zip(edges, ok, strict=True)]
        return next(
            (int(k) for k, r in zip(edges, windows(ctrl), strict=True) if r[1]), None
        )

    sf = ready(s_ok)
    mf = ready(m_ok)
    row = {
        "case": name,
        "mode": mode,
        "first": first,
        "sense_first_us": sf,
        "monitor_first_us": mf,
        "stop_us": end,
        "step_ns": step,
        "rows": len(t),
    }
    if sf is not None:
        sel = (t >= sf - 4) & (t < sf)
        row["monitor_4us_range_uA"] = [monitor[sel].min(), monitor[sel].max()]
        row["monitor_at_sense_release_uA"] = float(np.interp(sf - 0.001, t, monitor))
    if active:
        row["charge_pC"] = integrate(t, cur, first, end).tolist()
    if mode == "dc":

        def dc(lo, hi):
            return integrate(t, cur, lo, hi) / (hi - lo)

        row["full_uA"] = dc(82, 87).tolist()
        target = []
        for g in range(16):
            target.extend(dc(115 + 20 * g, 120 + 20 * g)[4 * g : 4 * g + 4])
        row["matched_uA"] = target
    with (
        wave.open("rb") as src,
        trace.open("wb") as dest,
        gzip.GzipFile(
            fileobj=dest, mode="wb", filename="", mtime=0, compresslevel=2
        ) as gz,
    ):
        shutil.copyfileobj(src, gz)
    wave.unlink()
    row.update(trace_sha256=sha(trace), deck_sha256=sha(net), log_sha256=sha(log))
    meta.write_text(json.dumps(row, indent=2, allow_nan=False) + "\n")
    print(name, sf, mf, flush=True)
    return row


def audit():
    summary = json.loads((EV / "sense-check.json").read_text())
    cells = {}
    for name in [
        summary["prime"],
        summary["dc"],
        *[f["case"] for f in summary["frames"]],
    ]:
        row = json.loads((EV / (name + ".json")).read_text())
        folder = RAW / name
        for path, key in [
            ("trace.gz", "trace_sha256"),
            ("bench.spice", "deck_sha256"),
            ("ngspice.log", "log_sha256"),
        ]:
            assert sha(folder / path) == row[key], (name, path)
        native = np.loadtxt(folder / "trace.gz")
        assert len(native) == row["rows"]
        clock = np.arange(1, row["stop_us"] + 1)
        voltage = np.interp(clock - 1e-6, native[:, 0] * 1e6, native[:, 65])
        valid = abs(voltage / 0.49625 - 1) <= 0.01
        good4 = [i + 7 for i in range(2, len(valid) - 3) if all(valid[i : i + 4])]
        assert row["sense_first_us"] == next(
            (v for v in good4 if v <= row["stop_us"]), None
        )
        cells[name] = valid
        if row["mode"] == "frame":
            time = native[:, 0]
            start, end = row["first"] * 1e-6, row["stop_us"] * 1e-6
            left = np.maximum(time[:-1], start)
            right = np.minimum(time[1:], end)
            valid_segments = right > left
            alpha = (
                (left[valid_segments] + right[valid_segments]) / 2
                - time[:-1][valid_segments]
            ) / np.diff(time)[valid_segments]
            currents = native[:, 1:65]
            mids = (
                currents[:-1][valid_segments]
                + alpha[:, None] * np.diff(currents, axis=0)[valid_segments]
            )
            q = (right[valid_segments] - left[valid_segments]) @ mids * 1e12
            assert max(abs(q - row["charge_pC"])) < 1e-7
    delayed = next(f for f in summary["frames"] if f["time_us"] == f["readiness_us"])
    n = delayed["time_us"]
    assert np.array_equal(cells[summary["prime"]][:n], cells[delayed["case"]][:n])
    print(
        "Checked all SENSE samples through release at",
        n,
        "us and independently integrated both 64-pixel frames.",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--prime-only", action="store_true")
    p.add_argument("--audit", action="store_true")
    o = p.parse_args()
    if o.audit:
        audit()
        raise SystemExit(0)
    trial = execute("prime", 0)
    if not o.prime_only:
        assert trial["sense_first_us"] is not None
        with ThreadPoolExecutor(3) as pool:
            rows = list(
                pool.map(
                    lambda pair: execute(*pair),
                    [("dc", 0), ("frame", 4), ("frame", trial["sense_first_us"])],
                )
            )
        dc, *frames = rows
        outcome = []
        for f in frames:
            q = np.array(f["charge_pC"])
            local = (q / dc["matched_uA"] - 1) * 100
            good = (
                (abs(q - 100) <= 2)
                & (abs(local) <= 2)
                & (abs(np.array(dc["full_uA"]) - 100) <= 5)
            )
            outcome.append(
                {
                    "case": f["case"],
                    "time_us": f["first"],
                    "readiness_us": f["sense_first_us"],
                    "passes": int(good.sum()),
                    "charge_pC": [q.min(), q.max()],
                    "relative_pct": [local.min(), local.max()],
                }
            )
        (EV / "sense-check.json").write_text(
            json.dumps(
                {"prime": trial["case"], "dc": dc["case"], "frames": outcome}, indent=2
            )
            + "\n"
        )
