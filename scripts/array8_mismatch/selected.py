"""Pick minimum- and maximum-current virtual dies using fully-on DC evidence only."""

from concurrent.futures import ThreadPoolExecutor
import json
from mismatch import EV, SEEDS, run, write


def main():
    rows = [
        r
        for r in json.loads((EV / "dc-screen.json").read_text())
        if r["local"] and not r["case"].endswith("repeat")
    ]
    assert {r["seed"] for r in rows} == set(SEEDS)
    selected = [
        min(rows, key=lambda r: min(r["current_uA"]))["seed"],
        max(rows, key=lambda r: max(r["current_uA"]))["seed"],
    ]
    write(
        EV / "selection.json",
        dict(
            screen="global array minimum and maximum under uniform DC before reading minimum-code results",
            seeds=selected,
            pilot=7101,
        ),
    )
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(
            pool.map(
                lambda pair: run(
                    pair[0], pair[1], step=500 if pair[1] == "rows" else 350
                ),
                [(s, k) for s in selected for k in ("frame", "rows")],
            )
        )


if __name__ == "__main__":
    main()
