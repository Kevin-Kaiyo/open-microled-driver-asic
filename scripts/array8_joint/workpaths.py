"""Keep frozen upstream models in the repository and optionally isolate all new joint results."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
override = os.environ.get("ARRAY8_JOINT_RERUN_ROOT")
OUTPUT = Path(override).expanduser().resolve() if override else ROOT
RAW = OUTPUT / "build/array8-joint"
EV = OUTPUT / "evidence/array8-joint"
DOC = OUTPUT / "docs/research/array8-corners"
