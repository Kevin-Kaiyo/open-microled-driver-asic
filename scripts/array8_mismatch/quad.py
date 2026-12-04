"""Challenge the timing change with the same low-current virtual die at slow/hot/low."""

from concurrent.futures import ThreadPoolExecutor
from mismatch import run

if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(
            pool.map(
                lambda kind: run(
                    7102,
                    kind,
                    temp=85,
                    step={"rows": 500, "frame": 350}[kind],
                    process="ss",
                    rail=95,
                    half=True,
                ),
                ("rows", "frame"),
            )
        )
