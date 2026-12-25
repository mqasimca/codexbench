"""Audit and summarize the interleaved pipeline measurements."""
from collections import Counter
from pathlib import Path
import sys

from optimization import FIXTURES
from pipeline import ARMS, schedule
from verify_optimization import table, verify
from verify_sweep import confirmation, read

PAIRS = (("raw", "stripped"), ("stripped", "local-package"),
         ("official-alone", "official-copy"), ("official-copy", "installed"),
         ("local-package", "official-copy"))


def summarize(groups):
    for arm in ARMS:
        samples = [s for f in FIXTURES for s in groups[arm, False, f]]
        counts = Counter((s["status"], s["runtime"], s["stages"], s["late_terminal"])
                         for sample in samples for s in sample["servers"].values())
        print(arm, sum(s["complete_ms"] is None for s in samples), "incomplete", dict(counts))
    for first, second in PAIRS:
        pairs = Counter()
        for fixture in FIXTURES:
            left, right = (groups[b, False, fixture] for b in (first, second))
            for a, b in zip(left, right, strict=True):
                pairs[a["complete_ms"] is None, b["complete_ms"] is None] += 1
        print("Incomplete pairs", first, second, dict(pairs))


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Verification requires assertions enabled")
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "data/pipeline.jsonl.gz"
    results = verify(read(path), design=schedule)
    table(results)
    summarize(results)
    if len(sys.argv) == 1:
        for label in ("official", "local"):
            print(label, "isolated")
            confirmation(read(path.with_name(f"pipeline-{label}-long.jsonl.gz")), False)
