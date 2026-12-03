"""Change only two modeled poles on one frozen 3.2 Gb/s electrical waveform."""

import json

import numpy as np
from analyze import normalized_phase, pole, raw_vectors, rx, score
from bench import BASE, BUILD, EV, write_json


def main():
    col, meta = raw_vectors(BUILD / "frame-3.2G-n1")
    t = col["time"]
    current = 1e6 * col["i(vsense)"]
    ui = meta["UI_s"]
    bits = np.array(json.loads((BASE / "stimulus.json").read_text())["bits"])
    tau_opt = [25.0, 50.0, 100.0, 200.0]
    bw_rx = [1.0, 2.0, 4.0, 8.0]
    poles = set(
        [a * 1e-12 for a in tau_opt] + [1 / (2 * np.pi * f * 1e9) for f in bw_rx]
    )
    filtered = {tau: pole(t, current, tau) for tau in poles}
    rows = []
    for a in tau_opt:
        for f in bw_rx:
            ta, tb = a * 1e-12, 1 / (2 * np.pi * f * 1e9)
            y = (ta * filtered[ta] - tb * filtered[tb]) / (ta - tb)
            if (a, f) == (200.0, 1.0):
                assert np.allclose(y, rx(t, col["i(vsense)"]), rtol=1e-10, atol=1e-8)
            phase, train_errors = normalized_phase(t, y, bits, ui)
            verdict = score(t, y, bits, np.arange(576, 4672), phase, ui)
            rows.append(
                dict(
                    optical_tau_ps=a,
                    rx_3db_GHz=f,
                    training_errors=train_errors,
                    trained_phase_UI=phase,
                    passes_full_screen=bool(
                        train_errors == 0 and verdict["pass_screen"]
                    ),
                    **verdict,
                )
            )
    write_json(
        EV / "three-gbps-bandwidth.json",
        dict(
            original_grid="50/100/200 ps by 1/2/4 GHz: zero combinations met the full acceptance criteria; 25 ps and 8 GHz added as an exploratory bracket.",
            candidate="N=1 final B transistor waveform, TT, nominal supplies, net 3.2 Gb/s",
            assumptions="Each pole pair is a counterfactual receiver / emitter-dynamics assumption; the fixed reference is 200 ps and 1 GHz; energy for implementing faster optical/receiver stages is unmodeled.",
            conduction_waveform_gzip_sha256=meta["waveform_sha256"],
            threshold_uAeq=62.5,
            two_screen_limits=dict(timing_UI=0.37, margin_uAeq=7.5),
            rows=rows,
        ),
    )
    for r in rows:
        print(
            r["optical_tau_ps"],
            r["rx_3db_GHz"],
            r["training_errors"],
            r["errors"],
            r["timing_ps"],
            r["margin_uAeq"],
            r["passes_full_screen"],
        )


if __name__ == "__main__":
    main()
