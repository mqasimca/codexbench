"""Recompute the comparison from a complete block-randomized JSONL study."""
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import random
import sys


def audit(path):
    with (gzip.open(path, "rt") if path.suffix == ".gz" else path.open()) as f:
        rows = [json.loads(line) for line in f]
    assert rows and len(rows) % 4 == 0
    versions = sorted({row["report"]["samples"][0]["codex"] for row in rows})
    assert len(versions) == 2
    counts = defaultdict(Counter)
    seed = rows[0]["seed"]
    rng = random.Random(seed)
    settings = rows[0]["report"]["settings"]
    for block in range(len(rows)//4):
        order = [(i, n) for i in range(2) for n in (25, 50)]
        rng.shuffle(order)
        for pos, (i, n) in enumerate(order):
            row = rows[4*block+pos]
            report = row["report"]
            assert row["block"] == block and row["seed"] == seed
            assert report["schema_version"] == 2
            assert report["settings"] == dict(settings, servers=n)
            assert settings["snapshot"] and settings["delay_ms"] == 0
            sample, = report["samples"]
            if block == pos == 0 and versions[i] != sample["codex"]:
                versions.reverse()
            assert sample["codex"] == versions[i]
            servers = sample["servers"]
            assert set(servers) == {f"bench{j}" for j in range(n)}
            c = counts[(versions[i], n)]
            c["runs"] += 1
            missing = 0
            failures = 0
            for s in servers.values():
                assert s["launches"] == s["stages"].count("+")
                assert (s["observed_ms"] is None) == (s["status"] == "missing")
                if s["status"] == "missing":
                    missing += 1
                    c["starting"] += s["runtime"] == "starting"
                    c["listed"] += "l" in s["stages"]
                    c["late"] += s["late_terminal"]
                elif s["status"] != "ready":
                    failures += 1
                else:
                    c["ready"] += 1
                    c["connected"] += s["runtime"] == "connected"
            assert report["unsuccessful_servers"] == missing + failures
            assert (sample["complete_ms"] is None) == bool(missing)
            c["incomplete"] += bool(missing)
            c["missing"] += missing
            c["failed"] += failures
    print("| Codex | Servers | Runs | Incomplete | Missing | Starting | List sent | Late | Failed/cancelled | Ready | Connected |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for key, c in sorted(counts.items()):
        cols = "runs incomplete missing starting listed late failed ready connected".split()
        print("| " + " | ".join(map(str, [*key, *(c[col] for col in cols)])) + " |")


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Verification requires assertions enabled")
    audit(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "data/comparison.jsonl.gz")
