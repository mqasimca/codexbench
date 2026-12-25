"""Check each measured observation against the summaries and print a Markdown table."""

import gzip
import json
import math
import sys
from pathlib import Path


def stats(values):
    ordered = sorted(x for x in values if x is not None)
    if not ordered:
        return None
    return {f"p{p}": ordered[math.ceil(p * len(ordered) / 100) - 1] for p in (50, 95, 99)}


def verify(root, case):
    path = root / f"{case}.json"
    raw = path.read_bytes() if path.exists() else gzip.decompress(path.with_suffix(".json.gz").read_bytes())
    report = json.loads(raw)
    opts = report["settings"]
    n = 5 if case == "timeout" else int(case)
    samples = report["samples"]
    assert report["schema_version"] in (1, 2)
    assert opts["servers"] == n
    assert len(samples) == opts["iterations"] == (5 if case == "timeout" else 100)
    assert opts["delay_ms"] == (10000 if case == "timeout" else 0)
    assert opts["timeout_sec"] == (1 if case == "timeout" else 5)
    first, complete = [], []
    unsuccessful = 0
    for sample in samples:
        servers = sample["servers"]
        assert set(servers) == {f"bench{i}" for i in range(n)}
        ready = []
        observed = [sample["thread_ms"]]
        for item in servers.values():
            status = item["status"]
            assert status in ("ready", "failed", "cancelled", "missing")
            assert (item["observed_ms"] is None) == (status == "missing")
            observed.append(item["observed_ms"])
            if status == "ready":
                ready.append(item["observed_ms"])
            else:
                unsuccessful += 1
        first.append(min(ready, default=None))
        complete.append(None if None in observed else max(observed))
        assert sample["complete_ms"] == complete[-1]
    assert report["unsuccessful_servers"] == unsuccessful
    assert report["first_ready_ms"] == stats(first)
    assert report["complete_ms"] == stats(complete)
    summary = stats(complete) or {}
    print("|", case, "|", len(samples), "|", complete.count(None), "|", unsuccessful,
          "|", (stats(first) or {}).get("p50", "—"), "|",
          " | ".join(str(summary.get(p, "—")) for p in ("p50", "p95", "p99")), "|")


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Verification requires assertions enabled")
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "data"
    print("| Servers | Runs | Incomplete | Non-ready servers | First p50 | All p50 | All p95 | All p99 |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|")
    for name in ("1", "5", "10", "25", "50", "timeout"):
        verify(folder, name)
