"""Verify the paired Codex optimization study and reconstruct its result table."""
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
import sys

from optimization import BLOCKS, schedule
from verify_sweep import read


def verify(rows, blocks=BLOCKS, *, design=schedule):
    groups = defaultdict(list)
    for (block, build, trace, fixture), row in zip(design(blocks), rows, strict=True):
        assert row["block"] == block and row["build"] == build
        assert row["cpu_us"] > 0 and row["max_rss_kib"] > 0
        report = row["report"]
        assert report["schema_version"] == 2 and report["os"] == "linux"
        assert report["settings"] == dict(fixture=fixture, servers=25, iterations=1,
                                         snapshot=True, internal_trace=trace,
                                         delay_ms=0, timeout_sec=5, deadline_ms=2000)
        sample, = report["samples"]
        assert sample["codex"] == "0.180.0"
        servers = sample["servers"]
        assert set(servers) == {f"bench{i}" for i in range(25)}
        times = [sample["thread_ms"]]
        for server in servers.values():
            assert set(server["stages"]) <= set("+DIiNLl")
            assert server["launches"] == server["stages"].count("+")
            assert ("internal" in server) == trace
            assert set(server.get("internal", "")) <= set("WIiLlME")
            assert server["status"] in {"ready", "missing", "cancelled", "failed"}
            assert (server["status"] == "missing") == (server["observed_ms"] is None)
            times.append(server["observed_ms"])
        if trace:
            assert any(s["internal"] for s in servers.values())
        assert all(t is None or 0 <= t <= 2000 for t in times)
        assert sample["complete_ms"] == (None if None in times else max(times))
        assert report["unsuccessful_servers"] == sum(s["status"] != "ready" for s in servers.values())
        groups[build, trace, fixture].append(sample)
    return groups


def table(groups):
    print("| Build | Markers | Fixture | Incomplete sessions | Missing events | Median completion (ms) |")
    print("|---|---|---|---:|---:|---:|")
    for (build, trace, fixture), samples in sorted(groups.items()):
        elapsed = [s["complete_ms"] for s in samples if s["complete_ms"] is not None]
        missing = sum(s["status"] == "missing" for row in samples for s in row["servers"].values())
        label = "on" if trace else "off"
        midpoint = median(elapsed) if elapsed else "—"
        print(f"| {build} | {label} | {fixture} | {len(samples)-len(elapsed)}/{len(samples)} | {missing} | {midpoint} |")


def diagnostics(groups, builds=("opt0", "opt3")):
    for name, samples in sorted(groups.items()):
        outcomes = Counter((s["status"], s["runtime"], s["stages"], s.get("internal"), s["late_terminal"])
                           for sample in samples for s in sample["servers"].values())
        print(name, dict(outcomes))
    for trace in sorted({key[1] for key in groups}):
        pairs = Counter()
        for fixture in ("rust", "python"):
            left, right = (groups[b, trace, fixture] for b in builds)
            for a, b in zip(left, right, strict=True):
                pairs[a["complete_ms"] is None, b["complete_ms"] is None] += 1
        print("Markers", trace, "incomplete pairs", builds, dict(pairs))


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Verification requires assertions enabled")
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "data/optimization.jsonl.gz"
    groups = verify(read(path))
    table(groups)
    diagnostics(groups)
