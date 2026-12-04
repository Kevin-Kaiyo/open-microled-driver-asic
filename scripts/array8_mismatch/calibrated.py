"""Challenge the exact slow/hot 64-pixel frame with the board code learned from row zero."""

from concurrent.futures import ThreadPoolExecutor
import json
from mismatch import ROOT, run

if __name__ == "__main__":
    code = json.loads((ROOT / "evidence/array8-joint/hot-s7102-code.json").read_text())
    assert code["seed"] == 7102 and code["training_lanes"] == list(range(8))
    assert code["heldout_lanes"] == list(range(8, 64)) and code["selected_mV"] == 508

    def verify(kind):
        return run(
            code["seed"],
            kind,
            temp=85,
            step={"dc": 350, "rows": 500, "frame": 350}[kind],
            process="ss",
            rail=95,
            half=True,
            vset_mV=code["selected_mV"],
        )

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(verify, ("frame", "rows", "dc")))
