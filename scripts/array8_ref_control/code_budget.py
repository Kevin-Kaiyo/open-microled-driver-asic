"""Estimate common reference-code headroom from the preceding R3 charge-versus-voltage data."""

import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OLD = ROOT / "build/array8-pvt"
DEST = ROOT / "evidence/array8-ref-control/code-budget.json"


def load(prefix, name):
    path = OLD / f"{prefix}_{name}_d16000" / "score.json"
    row = json.loads(path.read_text())
    return np.array(row["charge_pC"]), row["trace_sha256"]


cases = []
for corner in ("ff_-40_105", "ss_85_95"):
    q, base = load(corner, "frame_w0_v497_s50")
    a, lo = load(corner, "grid_w0_v497_s550")
    b, hi = load(corner, "grid_w0_v500_s550")
    gain = (b - a) / 3
    assert np.all(gain > 0)
    cases.append(
        (
            q,
            gain,
            {
                "corner": corner,
                "second_frame_sha256": base,
                "grid_497_sha256": lo,
                "grid_500_sha256": hi,
                "gain_range_pC_per_mV": [gain.min(), gain.max()],
            },
        )
    )
results = []
for tag, offset, gerr, rerr in [
    ("wide", 0.50, 0.001, 0.01),
    ("precision", 0.1, 0.0002, 0.001),
]:
    peak = offset + 0.125 + 0.50
    sweep = []
    for code in range(1880, 2089):
        mv = code * 0.25
        # RSET error acts through V/R, represented as an ideal equivalent DAC voltage.
        low = (mv * (1 - gerr) - peak) / (1 + rerr)
        high = (mv * (1 + gerr) + peak) / (1 - rerr)
        lower = min((q + gain * (low - 497)).min() for q, gain, _ in cases)
        upper = max((q + gain * (high - 497)).max() for q, gain, _ in cases)
        sweep.append(
            {
                "code": code,
                "nominal_mV": mv,
                "equivalent_mV": [low, high],
                "at_least_pC": lower,
                "at_most_pC": upper,
                "charge_headroom_pC": min(lower - 98, 102 - upper),
            }
        )
    best = max(sweep, key=lambda r: r["charge_headroom_pC"])
    results.append(
        {
            "spec": tag,
            "passing_codes": [r["code"] for r in sweep if r["charge_headroom_pC"] >= 0],
            "best": best,
            "study_points": [r for r in sweep if r["code"] in {1985, 1986, 1988}],
        }
    )
DEST.parent.mkdir(parents=True, exist_ok=True)
DEST.write_text(
    json.dumps(
        {
            "method": "two-corner local linear planning model about the measured 497mV second frame",
            "inputs": [r for _, _, r in cases],
            "specs": results,
        },
        indent=2,
    )
    + "\n"
)
for result in results:
    print(result["spec"], result["passing_codes"], result["best"])
