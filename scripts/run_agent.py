"""Run FeeLoop once from the command line.

  python scripts/run_agent.py              # execute (mock gateway by default)
  python scripts/run_agent.py --dry-run    # decide only, change nothing
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from feeloop.agent import run  # noqa: E402
from feeloop.config import Settings  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--dry-run", action="store_true")
ap.add_argument("--no-llm", action="store_true")
a = ap.parse_args()
s = Settings()
s.dry_run = a.dry_run or s.dry_run
out = run(s, use_llm=not a.no_llm)
print(json.dumps({k: v for k, v in out["summary"].items() if k != "policy"}, indent=2))
