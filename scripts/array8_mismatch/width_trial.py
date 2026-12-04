"""Apply one extra 50 MHz tick to the failing, same-draw slow/hot/low frame."""

import numpy as np
from mismatch import run

if __name__ == "__main__":
    run(
        7102,
        "frame",
        temp=85,
        width=np.full(64, 20),
        step=350,
        suffix="-extend20",
        process="ss",
        rail=95,
    )
