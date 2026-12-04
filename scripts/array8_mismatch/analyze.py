"""Read every raw frame or settled load window and check the local mismatch mechanism."""

import json
import re
import numpy as np
from mismatch import RAW, EV, ROOT, MODEL, SEEDS, base, write


def sources():
    lock = json.loads((ROOT / "layout/pdk-lock.json").read_text())
    model = base.INPUTS / "sm141064.ngspice"
    text = model.read_text()
    sub = re.search(r"(?ms)^\.subckt nfet_06v0 d g s b .*?^\.ends", text)[0]
    for expr in (
        "par_vth=0.01155",
        "par_l=4e-7",
        "par_w=-5e-7",
        "par_k=0.0000",
        "mis_vth=agauss(0,var_vth,1)",
        "delvto='mis_vth*sw_stat_mismatch'",
    ):
        assert expr in sub
    provenance = json.loads(
        (ROOT / "evidence/array8-active-layout/r3/pex.json").read_text()
    )
    assert base.sha(MODEL) == provenance["exports"][MODEL.name]
    assert (
        base.sha(ROOT / "layout/array8_active/r3/array8_layout.gds")
        == provenance["gds_sha256"]
    )
    return dict(
        full_rc_sha256=base.sha(MODEL),
        gds_sha256=provenance["gds_sha256"],
        primitive_commit=lock["primitive_commit"],
        includes={
            p: base.sha(base.INPUTS / p)
            for p in ("sm141064.ngspice", "design.ngspice", "microled.spice")
        },
    )


def verify(d):
    p = RAW / d["case"]
    assert (
        base.sha(p / "ngspice.log") == d["log"]
        and base.sha(p / "trace.gz") == d["wave"]
        and base.sha(p / "bench.spice") == d["deck"]
        and base.sha(p / "draws.txt") == d["draws"]
    )
    src = (p / "bench.spice").read_text()
    assert f"setseed {d['seed']}\nreset\n" in src
    data = np.loadtxt(p / "trace.gz")
    t = data[:, 0]
    assert abs(t[0]) < 1e-15 and np.all(np.diff(t) > 0) and np.isfinite(data).all()
    draws = np.loadtxt(p / "draws.txt")
    assert np.array_equal(draws[:, 0], np.arange(64))
    assert np.array_equal(draws[:, 1] * 1000, d["threshold_offsets_mV"])
    assert np.array_equal(draws[:, 2], d["mobility_scales"])
    if d["mode"] == "frame":
        current = data[:, 1:65]

        def charge_pC(low, high):
            # Independently cut and integrate each partial linear segment in seconds.
            left = np.maximum(t[:-1], low)
            right = np.minimum(t[1:], high)
            active = right > left
            midpoint = 0.5 * (left[active] + right[active])
            weight = (midpoint - t[:-1][active]) / np.diff(t)[active]
            samples = (
                current[:-1][active]
                + weight[:, None] * np.diff(current, axis=0)[active]
            )
            return (right[active] - left[active]) @ samples * 1e12

        low, high = 258e-6, 514e-6
        q = charge_pC(low, high)
        first_q = charge_pC(2e-6, low)
        assert np.max(np.abs(q - d["q_pC"])) < 1e-8
        in_frame = (t >= low) & (t < high)
        return dict(
            max_charge_delta_pC=float(np.max(abs(q - d["q_pC"]))),
            max_first_to_second_charge_delta_pC=float(np.max(np.abs(q - first_q))),
            last_two_prepulse_bias_delta_mV=1e3
            * float(
                np.diff(np.interp(np.array([low, high]) - 50e-9, t, data[:, 66]))[0]
            ),
            peak_combined_pixel_current_mA=1e3 * current[in_frame].sum(axis=1).max(),
            shared_bias_peak_to_peak_mV=1e3 * np.ptp(data[in_frame, 66]),
        )

    # Integrate settled currents by time. The producer instead averages its
    # native sample values over the window; unequal sampling is negligible
    # only if the physical transients have settled by then.
    pixel = np.arange(64)
    if d["mode"] == "dc":
        start = np.full(64, 36.0)
    elif d.get("pixels_per_group", 8) == 4:
        start = 21.0 + 24.0 * (pixel // 4)
    else:
        start = 37.0 + 40.0 * (pixel // 8)
    differences = []
    for k, begin in enumerate(start):
        end = (begin + 5.0) * 1e-6
        begin *= 1e-6
        ts = np.r_[begin, t[(t > begin) & (t < end)], end]
        ys = np.interp(ts, t, data[:, 1 + k])
        average_uA = np.trapezoid(ys, ts) * 1e6 / (end - begin)
        differences.append(abs(average_uA - d["current_uA"][k]))
    assert max(differences) < 0.05, d["case"]
    return dict(max_settled_mean_delta_uA=float(max(differences)))


def main():
    src = sources()
    allcases = [json.loads(p.read_text()) for p in sorted(RAW.glob("*/result.json"))]
    by = {d["case"]: d for d in allcases}
    verified = {d["case"]: verify(d) for d in allcases}
    dc = [by[f"dc-s{s}-m1-t27-h350"] for s in SEEDS]
    nulls = [d for d in allcases if not d["local"]]
    assert len(nulls) == 2 and np.array_equal(
        nulls[0]["current_uA"], nulls[1]["current_uA"]
    )
    assert all(not np.any(n["threshold_offsets_mV"]) for n in nulls)
    replay = by["dc-s7101-m1-t27-h350-repeat"]
    assert (
        replay["current_uA"] == dc[0]["current_uA"]
        and replay["draws"] == dc[0]["draws"]
        and replay["wave"] == dc[0]["wave"]
    )
    for d in allcases:
        if d["local"]:
            pure = dc[d["seed"] - SEEDS.start]
            assert d["draws"] == pure["draws"], d["case"]
    current = np.asarray([d["current_uA"] for d in dc])
    dv = np.asarray([d["threshold_offsets_mV"] for d in dc])
    null = np.array(nulls[0]["current_uA"])
    resid = current - null
    resid -= resid.mean(axis=1, keepdims=True)
    centered = dv - dv.mean(axis=1, keepdims=True)
    slope = np.linalg.lstsq(centered.reshape(-1, 1), resid.ravel(), rcond=None)[0][0]
    theo = 0.7071 * 11.55 / np.sqrt((4 - 0.4) * (20 + 0.5))
    dcs = dict(
        seed_ids=list(SEEDS),
        min_uA=current.min(),
        max_uA=current.max(),
        pixel_pass=int(np.sum(abs(current - 100) <= 5)),
        total_pixels=current.size,
        total_tiles=len(dc),
        passing_tiles=int(np.sum(np.all(abs(current - 100) <= 5, axis=1))),
        tile_means_uA=current.mean(axis=1).tolist(),
        tile_min_uA=current.min(axis=1).tolist(),
        tile_max_uA=current.max(axis=1).tolist(),
        spread_of_tile_means_uA=float(np.std(current.mean(axis=1), ddof=1)),
        output_dvth_sample_sd_mV=dv.std(ddof=1),
        output_dvth_range_mV=[dv.min(), dv.max()],
        output_dvth_model_sigma_mV=theo,
        output_distinct_offsets_per_tile=[len(np.unique(row)) for row in dv],
        null_distinct_current_values_per_coordinate=1,
        replay_bit_identical=True,
        current_vs_output_threshold_fit_uA_per_mV=slope,
        within_tile_correlation=np.corrcoef(centered.ravel(), resid.ravel())[0, 1],
    )
    rows = []
    for frame in sorted(
        (v for v in allcases if v["mode"] == "frame"), key=lambda d: d["case"]
    ):

        def same_bias(candidate):
            return all(
                candidate.get(key, default) == frame.get(key, default)
                for key, default in [
                    ("seed", None),
                    ("temp_C", 27),
                    ("process", "typical"),
                    ("rails_percent", 100),
                    ("local", True),
                    ("pixels_per_group", 8),
                    ("vset_mV", 500),
                ]
            )

        peers = [v for v in allcases if v["mode"] == "rows" and same_bias(v)]
        assert len(peers) == 1, (frame["case"], peers)
        row = peers[0]
        q = np.asarray(frame["q_pC"])
        i = np.asarray(row["current_uA"])
        e = 100 * (q / i - 1)
        a = np.abs(q - 100) <= 2
        b = np.abs(e) <= 2
        rows.append(
            dict(
                case=frame["case"],
                reference=row["case"],
                frame_trace=frame["wave"],
                row_ref_trace=row["wave"],
                q_pC=q.tolist(),
                local_ref_uA=i.tolist(),
                q_range_pC=[q.min(), q.max()],
                relative_pct=e.tolist(),
                relative_range_pct=[e.min(), e.max()],
                abs_pass=int(a.sum()),
                local_pass=int(b.sum()),
                joint_pass=int((a & b).sum()),
                first_abs_failure=[int(n) for n in np.flatnonzero(~a)[:1]],
                worst_absolute_id=int(np.argmax(abs(q - 100))),
                worst_relative_id=int(np.argmax(abs(e))),
                peak_tail_drift_uA=row["max_tail_drift_uA"],
                time_step_ns=frame["maxstep_ns"],
                seed=frame["seed"],
                temp_C=frame["temp_C"],
                pixels_per_group=frame.get("pixels_per_group", 8),
                width_ns=frame["width_ns"][0],
                vset_mV=frame.get("vset_mV", 500),
                decision="per-lane same active group at DC x nominal 1 us, fixed absolute 100 pC",
            )
        )
    refinements = []
    for finer in rows:
        if finer["time_step_ns"] != 175:
            continue
        coarse = next(
            r for r in rows if r["case"] == finer["case"].replace("h175", "h350")
        )
        diff = np.abs(np.asarray(finer["q_pC"]) - coarse["q_pC"])
        refinements.append(
            dict(
                coarse=coarse["case"],
                fine=finer["case"],
                max_abs_delta_pC=diff.max(),
                mean_abs_delta_pC=diff.mean(),
                worst_pixel=int(np.argmax(diff)),
                coarse_joint_pass=coarse["joint_pass"],
                fine_joint_pass=finer["joint_pass"],
            )
        )
    result = dict(
        sources=src,
        screen=dcs,
        selected=json.loads((EV / "selection.json").read_text()),
        frames=rows,
        timestep_sensitivity=refinements,
        independent_audit=verified,
    )
    tuned_frame = next((r for r in rows if r["vset_mV"] == 508), None)
    if tuned_frame is not None:
        code_path = ROOT / "evidence/array8-joint/hot-s7102-code.json"
        code = json.loads(code_path.read_text())
        quad = next(
            r for r in rows if r["case"] == tuned_frame["case"].replace("-vset508", "")
        )
        full = by["dc-s7102-m1-t85-h350-ss-v95-quad-vset508"]
        paired_decks = {}
        for pre, post in (
            (quad["case"], tuned_frame["case"]),
            (quad["reference"], tuned_frame["reference"]),
            ("dc-s7102-m1-t85-h350-ss-v95", full["case"]),
        ):
            original = (RAW / pre / "bench.spice").read_text()
            modified = (RAW / post / "bench.spice").read_text()
            assert original.count("VSET vset 0 .5\n") == 1
            assert (
                original.replace("VSET vset 0 .5\n", "VSET vset 0 0.508000000\n")
                == modified
            )
            paired_decks[pre] = post
        q = np.array(tuned_frame["q_pC"])
        e = np.array(tuned_frame["relative_pct"])
        current = np.array(full["current_uA"])
        passed = (abs(q - 100) <= 2) & (abs(e) <= 2) & (abs(current - 100) <= 5)
        prior_q = np.array(quad["q_pC"])
        initial_below = np.flatnonzero(prior_q < 98)
        assert code["selected_mV"] == tuned_frame[
            "vset_mV"
        ] and initial_below.tolist() == [53]
        result["same_die_board_calibration"] = dict(
            stage="settings derived from row 0 only; remeasure the full 8x8 native frame, group DC and fully-on DC",
            source_sha256=base.sha(code_path),
            paired_decks_differ_only_in_VSET=paired_decks,
            baseline=quad["case"],
            candidate=tuned_frame["case"],
            fully_on_case=full["case"],
            fully_on_uA=current.tolist(),
            fully_on_range_uA=[current.min(), current.max()],
            group_dc_range_uA=[
                min(tuned_frame["local_ref_uA"]),
                max(tuned_frame["local_ref_uA"]),
            ],
            absolute_headroom_pC=min(q.min() - 98, 102 - q.max()),
            local_headroom_pp=min(e.min() + 2, 2 - e.max()),
            lanes_missing_any=np.flatnonzero(~passed).tolist(),
            trained_row_pass=int(passed[code["training_lanes"]].sum()),
            heldout_pass=int(passed[code["heldout_lanes"]].sum()),
            other_than_pixel53=int(np.delete(passed, 53).sum()),
            pixel53=dict(
                before_pC=prior_q[53],
                after_pC=q[53],
                relative_pct=e[53],
                fully_on_uA=current[53],
            ),
            full_dc_sha256=full["wave"],
        )
    write(EV / "summary.json", result)
    for row in rows:
        print(
            row["case"],
            row["q_range_pC"],
            row["relative_range_pct"],
            row["abs_pass"],
            row["local_pass"],
            row["joint_pass"],
            flush=True,
        )


if __name__ == "__main__":
    main()
