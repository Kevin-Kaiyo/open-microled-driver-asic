"""Check every active primitive's realized local parameters across MOS corners."""

import re
import subprocess

import numpy as np
from mismatch import EV, MODEL, OUTPUT, RAW, base, bench, write


def read_all(process, temp, supply):
    devices = [
        line.split()[0].lower()
        for line in MODEL.read_text().splitlines()
        if re.match(r"^X\d+ \S+ \S+ \S+ \S+ [np]fet_0[56]v0 ", line)
    ]
    assert len(devices) == len(set(devices)) == 359
    directory = RAW / f"primitive-draws-7102-{process}"
    directory.mkdir(parents=True, exist_ok=True)
    source = bench(
        directory,
        7102,
        "dc",
        True,
        temp,
        np.zeros(64),
        350,
        process=process,
        rail=supply,
    )
    header = source.split("\ntran 50n")[0]
    commands = [header, "tran 0.05n 0.1n"]
    for name in devices:
        commands.extend(
            [
                f"let dv=@m.xarr.{name}.m0[delvto]",
                f"let mu=@m.xarr.{name}.m0[mulu0]",
                f"echo {name} $&dv $&mu >> all-draws.txt",
            ]
        )
    deck = directory / "bench.spice"
    deck.write_text("\n".join([*commands, "quit", ".endc", ".end", ""]))
    data = directory / "all-draws.txt"
    data.unlink(missing_ok=True)
    with (directory / "ngspice.log").open("w") as log:
        subprocess.run(
            ["ngspice", "-b", deck.name],
            cwd=directory,
            stdout=log,
            stderr=subprocess.STDOUT,
            check=True,
            timeout=300,
        )
    parsed = {}
    for line in data.read_text().splitlines():
        name, threshold, mobility = line.split()
        parsed[name] = (float(threshold), float(mobility))
    assert list(parsed) == devices and all(
        np.isfinite(v).all() for v in parsed.values()
    )
    # Prove the raw mini-bench uses the same intrinsic values as the full-array 42 us DC solve.
    dc = RAW / (
        "dc-s7102-m1-t27-h350"
        if process == "typical"
        else "dc-s7102-m1-t85-h350-ss-v95"
    )
    expected = np.loadtxt(dc / "draws.txt")
    assert np.array_equal([parsed[OUTPUT[i]] for i in range(64)], expected[:, 1:])
    return parsed, dict(
        deck=base.sha(deck),
        table=base.sha(data),
        log=base.sha(directory / "ngspice.log"),
    )


if __name__ == "__main__":
    nominal, tt = read_all("typical", 27, 100)
    slow, ss = read_all("ss", 85, 95)
    assert nominal == slow
    write(
        EV / "all-primitive-draws.json",
        dict(
            seed=7102,
            reference=tt,
            challenge=ss,
            active_devices=len(nominal),
            intrinsic_fields=["delvto (V)", "mulu0 (factor)"],
            identical_realized_values=True,
            output_matches_full_dc_count=64,
            evidence="0.1 ns transistor readback, same seed and reset; no electrical performance inferred",
        ),
    )
