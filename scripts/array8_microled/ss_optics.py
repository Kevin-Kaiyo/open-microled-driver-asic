"""Isolate optical sensitivity on the frozen slow/hot/low recovery-frame current."""

import gzip
import json

import numpy as np
from analyze import rx, score
from bench import ETA, EV, ROOT, SOURCE, sha, write_json


def main():
    case = SOURCE / "ss_hot_low-full-s80"
    reference = (
        ROOT
        / "evidence/driver-ab-20261118/b_final/unit6-r260-n4ff36-ss_hot_low-full-s80.json"
    )
    ref = json.loads(reference.read_text())["frames"][1]["frozen"]
    manifest = json.loads((case / "manifest.json").read_text())
    result = json.loads((case / "result.json").read_text())
    raw = case / "waveform.dat.gz"
    if sha(raw) != result["gzip_sha256"]:
        raise ValueError("Archived native waveform identity mismatch")
    with gzip.open(raw, "rt") as stream:
        values = np.loadtxt(
            stream, skiprows=1, usecols=(0, manifest["vectors"]["iled_cond"])
        )
    t, current = values.T
    ui = ETA / 1.6e9
    signal = rx(t, current)
    frame_time = 4736 * ui
    in_frame = (t > frame_time) & (t < 2 * frame_time)
    local = np.r_[0.0, t[in_frame] - frame_time, frame_time]
    y = np.r_[
        np.interp(frame_time, t, signal),
        signal[in_frame],
        np.interp(2 * frame_time, t, signal),
    ]
    bits = np.array(json.loads((case / "stimulus.json").read_text())["bits"])
    out = []
    for k in [0.0, 0.0001, 0.0005, 0.001, 0.0025, 0.005, 0.01, 0.03]:
        verdict = score(
            local, (1 + 4 * k) * y, bits, np.arange(576, 4672), ref["delay_UI"], ui
        )
        out.append(dict(direct_relative_coupling_each=k, **verdict))
    if (
        abs(out[0]["timing_UI"] - ref["timing_UI"]) > 1e-8
        or abs(out[0]["margin_uAeq"] - ref["vertical_uAeq"]) > 1e-7
    ):
        raise ValueError(
            "Isolated optical control differs from archived recovery frame"
        )
    write_json(
        EV / "slow-hot-optical.json",
        dict(
            mode="identical positive scaled optical waveform from four synchronously modulated immediate emitters; no electrical interaction in this separate sensitivity test",
            case=str(case.relative_to(ROOT)),
            optical_phase_UI=ref["delay_UI"],
            gzip_sha256=result["gzip_sha256"],
            reference_sha256=sha(reference),
            rows=out,
        ),
    )
    print(
        [
            (row["direct_relative_coupling_each"], row["timing_ps"], row["margin_uAeq"])
            for row in out
        ]
    )


if __name__ == "__main__":
    main()
