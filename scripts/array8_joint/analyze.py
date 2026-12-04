"""Independently score and replay combined PVT and mismatch experiments on the R3 macro."""

import argparse
import csv
import json

import numpy as np
from calibration import bench, select
from workpaths import DOC

CORNERS, EV, MODEL, RAW, ROOT, parent = (
    bench.CORNERS,
    bench.EV,
    bench.MODEL,
    bench.RAW,
    bench.ROOT,
    bench.parent,
)


def charge(t, y, lo, hi):
    """Linear interpolation at each endpoint, trapezoidal integration in pC."""
    interval = (t > lo) & (t < hi)
    edge = [[np.interp(s, t, col) for col in y.T] for s in (lo, hi)]
    yy = np.vstack((edge[0], y[interval], edge[1]))
    return np.trapezoid(yy, np.r_[lo, t[interval], hi], axis=0) * 1e6


def verify_trace(meta, d):
    for label, file in [
        ("deck", "bench.spice"),
        ("log", "ngspice.log"),
        ("draws", "draws.txt"),
        ("trace", "trace.gz"),
    ]:
        assert parent.sha(d / file) == meta[label + "_sha256"], (d, file)
    assert parent.sha(MODEL) == meta["model_sha256"]
    proc, temp, _rail, led = CORNERS[meta["corner"]]
    net = (d / "bench.spice").read_text()
    for line in (
        f".temp {temp}",
        f"VSET vset 0 {meta['set_mV'] / 1000:g}",
        f"VARR varray 0 {5 * led:g}",
        f"setseed {meta['seed']}",
        "DLED anode cathode LED_SYNTHETIC temp=27",
    ):
        assert line in net.splitlines(), (d, line)
    assert f'ngspice" {proc}\n' in net and "sw_stat_mismatch=1" in net
    assert (d / "ngspice.log").read_text().rstrip().endswith("ngspice-47 done")
    a = np.loadtxt(d / "trace.gz")
    t = a[:, 0] * 1e6
    y = a[:, 1:65]
    assert (
        len(t) == meta["native_rows"]
        and np.isfinite(a).all()
        and np.all(np.diff(t) > 0)
    )
    g = meta["simultaneous"]

    def dc(lo, hi):
        return y[(t >= lo) & (t <= hi)].mean(axis=0) * 1e6

    mode = meta["mode"]
    if mode == "frame":
        q = charge(t, y, 258, 514)
    elif mode == "screen":
        ids = meta["ids"]
        banks = list(dict.fromkeys(k // g for k in ids))
        base = 16 + 12 * len(banks)
        full = base + 26 * len(banks)
        ref = []
        q = []
        # Each 12 us measurement contains its full switching transient.
        for j, bank in enumerate(banks):
            s = 15 + 12 * j
            part = charge(t, y, s, s + 12) + 244 * dc(10, 15)
            chosen = slice(bank * g, (bank + 1) * g)
            q.extend(part[chosen])
            ref.extend(dc(base + 26 * j + 17, base + 26 * j + 21.9)[chosen])
        assert np.allclose(ref, meta["ref_uA"], atol=1e-6, rtol=0)
        assert np.allclose(
            dc(full + 24, full + 29.9), meta["full_uA"], atol=1e-6, rtol=0
        )
    else:
        assert np.allclose(dc(31, 35.9), meta["full_uA"], atol=1e-6, rtol=0)
        independent = []
        for j in range(64 // g):
            independent.extend(dc(67 + 32 * j, 71.9 + 32 * j)[j * g : (j + 1) * g])
        assert np.allclose(independent, meta["ref_uA"], atol=1e-6, rtol=0)
    if mode != "dc":
        assert np.allclose(q, meta["q_pC"], atol=1e-6, rtol=0)
    return np.loadtxt(d / "draws.txt")[:, 1:]


def score(row, reference, name):
    ids = np.array(row.get("ids", list(range(64))))
    q = np.array(row["q_pC"])
    ref = np.array(reference["ref_uA"])
    full = np.array(reference["full_uA"])
    rel = (q / ref - 1) * 100
    local = np.abs(rel) <= 2
    absolute = np.abs(q - 100) <= 2
    dc = np.abs(full[ids] - 100) <= 5
    details = []
    for i, k in enumerate(ids):
        details.append(
            {
                "case": name,
                "pixel": int(k),
                "q_pC": q[i],
                "matched_current_uA": ref[i],
                "relative_pct": rel[i],
                "full_current_uA": full[k],
                "pass_all": bool((dc & local & absolute)[i]),
            }
        )
    return {
        "name": name,
        "corner": row["corner"],
        "seed": row["seed"],
        "mode": row["mode"],
        "g": row["simultaneous"],
        "step_ns": row["step_ns"],
        "vset_mV": row["set_mV"],
        "n": len(q),
        "q_min_pC": min(q),
        "q_max_pC": max(q),
        "relative_min_pct": min(rel),
        "relative_max_pct": max(rel),
        "full_min_uA": min(full),
        "full_max_uA": max(full),
        "full64_pass": int(np.count_nonzero(np.abs(full - 100) <= 5)),
        "absolute_pass": int(absolute.sum()),
        "relative_pass": int(local.sum()),
        "joint_pass": int((dc & local & absolute).sum()),
        "heldout_n": int((ids >= 8).sum()),
        "heldout_pass": int(((ids >= 8) & dc & local & absolute).sum()),
    }, details


def analyze():
    records = {}
    fingerprints = {}
    draws_cases = {}
    for path in sorted(EV.glob("*-h*-v*-w*.json")):
        meta = json.loads(path.read_text())
        dv = verify_trace(meta, RAW / path.stem)
        key = (
            meta["corner"],
            meta["seed"],
            meta["simultaneous"],
            meta["mode"],
            meta["step_ns"],
            meta["set_mV"],
        )
        assert key not in records
        records[key] = (meta, path.stem)
        # Mobility scales can depend on the corner, but switching programs or VSET must not change the draw.
        match = (meta["corner"], meta["seed"])
        if match in fingerprints:
            assert np.array_equal(fingerprints[match], dv), (path, match)
        else:
            fingerprints[match] = dv
        draws_cases.setdefault(match, []).append(path.stem)
    results = []
    details = []
    for key, (r, name) in records.items():
        if r["mode"] == "dc":
            continue
        if r["mode"] == "frame":
            dc_key = key[:3] + ("dc",) + key[4:]
            if dc_key not in records:
                continue
            ref, ref_name = records[dc_key]
        else:
            ref, ref_name = r, name
        case, pixels = score(r, ref, name)
        case["matched_case"] = ref_name
        results.append(case)
        details.extend(pixels)
    codes = []
    for path in sorted(EV.glob("*-code.json")):
        rec = json.loads(path.read_text())
        base = json.loads((EV / rec["source"]).read_text())
        mean, code = select(base)
        assert (
            abs(mean - rec["observed_mean_pC"]) < 1e-10 and code == rec["selected_mV"]
        )
        codes.append(rec)
    if details:
        with (RAW / "pixel-results.csv").open("w", newline="") as out:
            writer = csv.DictWriter(
                out, fieldnames=details[0].keys(), lineterminator="\n"
            )
            writer.writeheader()
            writer.writerows(details)
    tolerances = []
    for r in codes:
        corner, seed, code = r["corner"], r["seed"], r["selected_mV"]
        if code == 500:
            continue
        pairs = []
        for voltage in (500, code):
            cases = [
                x
                for x in results
                if (x["corner"], x["seed"], x["mode"], x["vset_mV"])
                == (corner, seed, "frame", voltage)
            ]
            if len(cases) == 1:
                pairs.append(
                    [e["q_pC"] for e in details if e["case"] == cases[0]["name"]]
                )
        if len(pairs) != 2:
            continue
        original, final = np.asarray(pairs)
        slopes = (final - original) / (code - 500)
        if not np.all(slopes > 0):
            continue
        lower = code + (98 - final) / slopes
        upper = code + (102 - final) / slopes
        tolerances.append(
            {
                "corner": corner,
                "seed": seed,
                "selected_mV": code,
                "measured_charge_margin_pC": float(
                    min((final - 98).min(), (102 - final).min())
                ),
                "estimated_VSET_min_mV": float(lower.max()),
                "estimated_VSET_max_mV": float(upper.min()),
                "limiting_low_pixel": int(lower.argmax()),
                "limiting_high_pixel": int(upper.argmin()),
                "sensitivity_pC_per_mV": [float(slopes.min()), float(slopes.max())],
            }
        )
    result = {
        "model_sha256": parent.sha(MODEL),
        "traces_verified": len(records),
        "rows_verified": sum(r["native_rows"] for r, _ in records.values()),
        "same_draw_comparisons": sum(len(v) - 1 for v in draws_cases.values()),
        "codes": codes,
        "local_linear_VSET_estimates": tolerances,
        "cases": results,
    }
    (EV / "joint-summary.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    return result


def verify_coverage(data):
    """Fail a final report if a promised baseline, adverse corner or held-out repeat is missing."""
    observed = {
        (r["corner"], r["seed"], r["g"], r["mode"], r["vset_mV"]) for r in data["cases"]
    }
    codes = {(r["corner"], r["seed"]): r["selected_mV"] for r in data["codes"]}
    expected = set()
    for corner in ("hot", "cold"):
        for seed in (7102, 7111, 8111):
            adjusted = codes[(corner, seed)]
            expected.update((corner, seed, g, "screen", 500) for g in (8, 4))
            expected.add((corner, seed, 4, "screen", adjusted))
            if seed == 8111:
                expected.update((corner, seed, 4, "frame", v) for v in (500, adjusted))
    for corner, other in (("hot", "hotLEDhigh"), ("cold", "coldLEDlow")):
        expected.update(
            (other, 8111, 4, "screen", v) for v in (500, codes[(corner, 8111)])
        )
    assert expected <= observed, sorted(expected - observed)
    assert all(r["n"] == (64 if r["mode"] == "frame" else 16) for r in data["cases"])


def plot():
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib import font_manager
    from matplotlib import pyplot as plt

    families = {f.name for f in font_manager.fontManager.ttflist}
    font = next(
        x
        for x in ("PingFang SC", "Noto Sans CJK SC", "Hiragino Sans GB", "DejaVu Sans")
        if x in families
    )
    plt.rcParams.update(
        {
            "font.family": [font, "DejaVu Sans"],
            "axes.unicode_minus": False,
            "axes.spines.top": False,
            "axes.spines.right": False,
        }
    )
    with (RAW / "pixel-results.csv").open() as f:
        pixels = list(csv.DictReader(f))
    codes = {
        r["corner"]: r["selected_mV"]
        for r in json.loads((EV / "joint-summary.json").read_text())["codes"]
        if r["seed"] == 8111
    }
    fig, axes = plt.subplots(2, 2, figsize=(10, 6.6), layout="constrained")
    for col, (corner, title) in enumerate(
        [("hot", "慢工艺 · 85 °C · 低压"), ("cold", "快工艺 · −40 °C · 高压")]
    ):
        for ax, (field, limits, label) in zip(
            axes[:, col],
            [
                ("q_pC", (98, 102), "最低码电荷（pC）"),
                ("relative_pct", (-2, 2), "相对本地稳态的偏差（%）"),
            ],
        ):
            ax.axhspan(*limits, color="#e7f1ed")
            for bound in limits:
                ax.axhline(bound, color="#66837b", lw=0.7, ls="--")
            ax.axvspan(-0.5, 7.5, color="#60788e", alpha=0.12)
            for code, color in {500: "#97603c", codes[corner]: "#08696a"}.items():
                name = f"{corner}-s8111-g4-frame-h200-v{code}-w0"
                rows = [r for r in pixels if r["case"] == name]
                assert len(rows) == 64, name
                ax.plot(
                    [int(r["pixel"]) for r in rows],
                    [float(r[field]) for r in rows],
                    lw=1,
                    color=color,
                    marker=".",
                    ms=3,
                    label=f"VSET {code} mV",
                )
            ax.set(ylabel=label, xlim=(-1, 64))
        axes[0, col].set_title(title)
        axes[0, col].legend(frameon=False, fontsize=9)
        axes[1, col].set_xlabel("像素序号，灰色区域为校准所用首行")
    DOC.mkdir(parents=True, exist_ok=True)
    fig.savefig(DOC / "joint-charge.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plot", action="store_true")
    opt = parser.parse_args()
    summary = analyze()
    print(summary["traces_verified"], "native traces verified")
    if opt.plot:
        verify_coverage(summary)
        plot()
