#!/usr/bin/env python3
"""Run the elm (榆木) inquiry acceptance scenario against the local service code.

Usage:
    python3 scripts/run_inquiry_scenario.py [--database PATH]

Without --database the scenario runs in a disposable temporary SQLite file.
Exit code is 0 only when every narrative check (including the
2 榆木 + 62 松木 / 40 queries / 38 under 5ms performance gate) passes.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domain.inquiry_scenario import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
