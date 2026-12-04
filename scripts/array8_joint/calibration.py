"""Select a single external VSET trim for one tile using one calibration image.

Only the development pulse (row zero) and its eight-pixel mean contribute to the code.
Apply the frozen result to other patterns, individual pixels and two complete frames.
"""

import argparse
import json
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np

spec = spec_from_file_location("array8_joint_bench", Path(__file__).with_name("run.py"))
bench = module_from_spec(spec)
spec.loader.exec_module(bench)
EV, run = bench.EV, bench.run

QUANTUM_MV = 1
MIN_MV, MAX_MV = 475, 525
TARGET_PC = 100.0


def select(training):
    assert training["mode"] == "screen" and training["set_mV"] == 500
    # The first two four-pixel pulses together are one eight-pixel row.
    positions = [i for i, k in enumerate(training["ids"]) if k < 8]
    assert len(positions) == 8
    mean = float(np.mean(np.asarray(training["q_pC"])[positions]))
    v = round((training["set_mV"] * TARGET_PC / mean) / QUANTUM_MV) * QUANTUM_MV
    return mean, max(MIN_MV, min(MAX_MV, v))


def apply(corner, seed, mode, step, apply_to=None):
    training = EV / f"{corner}-s{seed}-g4-screen-h250-v500-w0.json"
    data = json.loads(training.read_text())
    mean, code = select(data)
    picked = {
        "corner": corner,
        "seed": seed,
        "source": training.name,
        "training_lanes": list(range(8)),
        "observed_mean_pC": mean,
        "nominal_mV": 500,
        "selected_mV": code,
        "quantum_mV": QUANTUM_MV,
        "limit_mV": [MIN_MV, MAX_MV],
        "heldout_lanes": list(range(8, 64)),
    }
    target = EV / f"{corner}-s{seed}-code.json"
    encoded = json.dumps(picked, indent=2) + "\n"
    if target.exists():
        assert target.read_text() == encoded, target
    else:
        with NamedTemporaryFile(mode="w", dir=EV, delete=False) as temp:
            temp.write(encoded)
        Path(temp.name).replace(target)
    return run((apply_to or corner, seed, 4, mode, step, code, 0))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("corner")
    p.add_argument("seed", type=int)
    p.add_argument("mode", choices=["screen", "frame", "dc"])
    p.add_argument("--step", type=int, default=250)
    p.add_argument(
        "--apply-to",
        choices=bench.CORNERS,
        help="Reuse the trained code at a different rail setting",
    )
    a = p.parse_args()
    apply(a.corner, a.seed, a.mode, a.step, a.apply_to)
