"""Catalog bounded startup attempts and rejected transients without scoring truncated acquisitions."""

import gzip
import json
import re
import shutil

from run import EV, RAW, sha


def archive(in_progress=()):
    unsuccessful = []
    for deck in sorted(RAW.glob("*/bench.spice")):
        folder = deck.parent
        log = folder / "ngspice.log"
        if not log.exists():
            raise RuntimeError(f"Missing simulator log in {folder}")
        if (EV / (folder.name + ".json")).exists() or folder.name in in_progress:
            continue
        text = log.read_text()
        failure = re.search(r"Timestep too small; time = ([\d.e+-]+),[^\n]*", text)
        limit = folder / "solver-limit.json"
        if failure:
            last_us = float(failure[1]) * 1e6
            state = "solver_failure"
            reason = failure[0]
        elif limit.exists():
            progress = re.findall(r"Reference value\s*:\s*([\d.e+-]+)", text)
            last_us = float(progress[-1]) * 1e6 if progress else None
            state = "solver_budget"
            reason = json.loads(limit.read_text()).get("stop", "bounded diagnostic")
        elif (
            re.search(r"ngspice-47 done", text)
            and (folder / "diagnostic-wave.txt.gz").exists()
        ):
            state, reason, last_us = (
                "control_only",
                "separate measurement of monitor loading; full acquisition also imported and audited as stiff-normal-prime-h250",
                None,
            )
        else:
            raise RuntimeError(
                f"Unclassified case or acquisition still running in {folder}"
            )
        scratch = folder / "wave.tmp"
        if scratch.exists():
            destination = folder / "failed-wave.txt.gz"
            if destination.exists():
                raise RuntimeError(
                    f"Both scratch and archived partial exist in {folder}"
                )
            with (
                scratch.open("rb") as src,
                destination.open("wb") as dst,
                gzip.GzipFile(
                    filename="", fileobj=dst, mtime=0, mode="wb", compresslevel=2
                ) as out,
            ):
                shutil.copyfileobj(src, out)
            scratch.unlink()
        row = {
            "case": folder.name,
            "classification": state,
            "last_us": last_us,
            "reason": reason,
            "files": {p.name: sha(p) for p in sorted(folder.iterdir()) if p.is_file()},
        }
        unsuccessful.append(row)
    EV.mkdir(parents=True, exist_ok=True)
    (EV / "diagnostics.json").write_text(
        json.dumps(unsuccessful, indent=2, allow_nan=False) + "\n"
    )
    return unsuccessful


if __name__ == "__main__":
    rows = archive()
    print(
        f"Classified {len(rows)} diagnostics, with raw deck and log SHA-256 for each."
    )
