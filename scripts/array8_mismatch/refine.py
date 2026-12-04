"""Repeat the limiting slow-hot waveform with a smaller numerical time step."""

import argparse
from mismatch import run

if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--four", action="store_true")
    a = args.parse_args()
    run(7102, "frame", temp=85, step=175, process="ss", rail=95, half=a.four)
