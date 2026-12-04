"""Stationary small-signal current noise and DAC transfer at the four-on pixel operating point."""

import argparse
import json
import re
import subprocess

import numpy as np
from trim import EV, RAW, ROOT, sha

BASE = ROOT / "build/array8-pvt/ff_-40_105_frame_w0_v497_s50_d16000/bench.spice"
MODEL = ROOT / "build/array8-active-layout/r3/sim/array8_active_rc.spice"
SLOT_S = 1e-6


def execute(points):
    d = RAW / f"stationary-noise-{points}ppd"
    d.mkdir(parents=True, exist_ok=True)
    assert (
        sha(BASE) == "973ff855c7f3f8f11a6dac52d2c51c29bfe839b8552d6c9b2b5cb73f5acfeae2"
    )
    text = BASE.read_text().split(".control")[0]
    # ngspice 47 implements its noise analysis with the Sparse solver.
    assert text.count(".option klu") == 1
    text = text.replace(".option klu", ".option sparse")
    assert text.count("VSET vset 0 0.497") == 1
    text = text.replace(
        "VSET vset 0 0.497", "VSET dcode 0 DC 0.497 AC 1\nRDAC dcode vset 50"
    )
    for i in range(64):
        text, n = re.subn(
            rf"^VCMD{i} d{i} 0 .*",
            f"VCMD{i} d{i} 0 {3.465 if i < 4 else 0:g}",
            text,
            flags=re.MULTILINE,
        )
        assert n == 1
    # A noiseless unity-transresistance controlled source observes the existing zero-volt branch sensor.
    text += f"""HREAD qmeter 0 VS0 1
.control
set wr_singlescale
set numdgt=15
op
print v(qmeter) v(sense) i(vs0)
ac dec {points} 10 1Meg
wrdata transfer.txt mag(v(qmeter))
noise v(qmeter) VSET dec {points} 10 1Meg
setplot noise1
wrdata density.txt onoise_spectrum
quit
.endc
.end
"""
    deck = d / "bench.spice"
    log = d / "ngspice.log"
    if not (
        (d / "density.txt").is_file()
        and (d / "transfer.txt").is_file()
        and deck.read_text() == text
    ):
        deck.write_text(text)
        with log.open("wb") as out:
            subprocess.run(
                ["ngspice", "-b", deck.name],
                cwd=d,
                stdout=out,
                stderr=subprocess.STDOUT,
                check=True,
            )
    console = log.read_text()
    assert not re.search(
        "error:|simulation.s. aborted|fatal error", console, re.IGNORECASE
    ), console[-1200:]
    dc = float(re.search(r"v\(qmeter\)\s*=\s*([-\d.e+]+)", console).group(1))
    assert 95e-6 < dc < 105e-6
    f, gain = np.loadtxt(d / "transfer.txt").T
    f2, asd = np.loadtxt(d / "density.txt").T
    assert np.allclose(f, f2) and len(f) == 5 * points + 1
    assert np.isclose(f[0], 10) and np.isclose(f[-1], 1e6)
    assert np.all(gain > 0) and np.all(asd > 0)
    # Rectangular integration of stationary current noise. The recorded density is one-sided.
    aperture = SLOT_S * np.sinc(f * SLOT_S)
    charge = lambda density: float(
        np.sqrt(np.trapezoid((density * aperture) ** 2, f)) * 1e12
    )
    return {
        "case": d.name,
        "pixel": 0,
        "group": [0, 1, 2, 3],
        "current_uA": dc * 1e6,
        "band_Hz": [10, 1000000],
        "pulse_us": 1,
        "points_per_decade": points,
        "rows": len(f),
        "intrinsic_rms_pC": charge(asd),
        "extra_DAC_rms_pC_per_1nV_per_sqrtHz": charge(gain * 1e-9),
        "low_frequency_transfer_uA_per_mV": float(gain[0] * 1000),
        "samples": [
            {
                "Hz": hz,
                "DAC_to_current_uA_per_mV": float(1000 * np.interp(hz, f, gain)),
                "modeled_current_pA_per_sqrtHz": float(1e12 * np.interp(hz, f, asd)),
            }
            for hz in (10, 3906.25, 62500, 250000, 1000000)
        ],
        "source_sha256": sha(BASE),
        "model_sha256": sha(MODEL),
        "files": {
            p.name: sha(p) for p in (deck, log, d / "transfer.txt", d / "density.txt")
        },
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--points", nargs="+", type=int, default=[16, 32])
    args = p.parse_args()
    vals = [execute(n) for n in args.points]
    if args.points == [16, 32]:
        a, b = vals
        assert abs(a["intrinsic_rms_pC"] / b["intrinsic_rms_pC"] - 1) < 0.015
        assert (
            abs(
                a["extra_DAC_rms_pC_per_1nV_per_sqrtHz"]
                / b["extra_DAC_rms_pC_per_1nV_per_sqrtHz"]
                - 1
            )
            < 0.015
        )
        EV.mkdir(parents=True, exist_ok=True)
        (EV / "spectrum.json").write_text(
            json.dumps(vals, indent=2, allow_nan=False) + "\n"
        )
    print(json.dumps(vals, indent=2))


if __name__ == "__main__":
    main()
