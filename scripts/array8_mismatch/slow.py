"""Apply local mismatch to the slow/hot/low rail corner using the low-DC endpoint seed."""

from concurrent.futures import ThreadPoolExecutor
from mismatch import run

if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(
            pool.map(
                lambda kind: run(
                    7102,
                    kind,
                    temp=85,
                    step={"dc": 350, "rows": 500, "frame": 350}[kind],
                    process="ss",
                    rail=95,
                ),
                ("dc", "rows", "frame"),
            )
        )
