"""Reconstruct the GNU and musl results from all six conditions in each block."""
from pathlib import Path
import sys

from targets import schedule
from verify_optimization import diagnostics, table, verify
from verify_sweep import read

if __name__ == "__main__":
    if not __debug__:
        sys.exit("Verification requires assertions enabled")
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "data/targets.jsonl.gz"
    groups = verify(read(path), design=schedule)
    table(groups)
    diagnostics(groups, ("gnu", "musl"))
