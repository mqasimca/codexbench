"""Audit randomized experimental runs and summarize measurements."""
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import random
from statistics import median
import sys


def read(path):
    with (gzip.open(path, "rt") if path.suffix == ".gz" else path.open()) as f:
        return [json.loads(line) for line in f]


def audit(rows, internal, sizes, blocks, seed, deadline):
    assert len(rows) == len(sizes) * 2 * blocks
    rng = random.Random(seed)
    it = iter(rows)
    groups = defaultdict(list)
    for block in range(blocks):
        cases = [(f, n) for f in ("rust", "python") for n in sizes]
        rng.shuffle(cases)
        for fixture, size in cases:
            row = next(it)
            assert row["seed"] == seed and row["block"] == block
            assert row["cpu_us"] > 0 and row["max_rss_kib"] > 0
            report = row["report"]
            assert report["schema_version"] == 2 and report["os"] == "linux"
            assert report["settings"] == dict(fixture=fixture, servers=size, iterations=1,
                                             timeout_sec=5, delay_ms=0, snapshot=True,
                                             internal_trace=internal, deadline_ms=deadline)
            sample, = report["samples"]
            assert sample["codex"] == "0.180.0"
            servers = sample["servers"]
            assert set(servers) == {f"bench{i}" for i in range(size)}
            times = [sample["thread_ms"]]
            for s in servers.values():
                assert set(s["stages"]) <= set("+DIiNLl")
                assert s["launches"] == s["stages"].count("+")
                assert (s["observed_ms"] is None) == (s["status"] == "missing")
                assert s["status"] in {"ready", "failed", "cancelled", "missing"}
                assert ("internal" in s) == internal
                if internal:
                    assert set(s["internal"]) <= set("WIiLlME")
                times.append(s["observed_ms"])
            if internal:
                assert any(s["internal"] for s in servers.values())
            assert sample["complete_ms"] == (None if None in times else max(times))
            assert report["unsuccessful_servers"] == sum(s["status"] != "ready" for s in servers.values())
            groups[fixture].append(row)
    return groups


def summarize(build, fixture, rows):
    samples = [r["report"]["samples"][0] for r in rows]
    incomplete = Counter(len(s["servers"]) for s in samples if s["complete_ms"] is None)
    servers = [s for sample in samples for s in sample["servers"].values()]
    missing = [s for s in servers if s["status"] == "missing"]
    print(build, fixture, len(samples), "sessions,", len(servers), "servers")
    print("Incomplete by size", dict(sorted(incomplete.items())))
    print("Missing", len(missing), "of which late", sum(s["late_terminal"] for s in missing))
    print("Fixture / internal / runtime", Counter((s["stages"], s.get("internal"), s["runtime"]) for s in missing))
    print("Outcomes", Counter((s["status"], s["runtime"]) for s in servers))
    print("Median CPU ms", round(median(r["cpu_us"] for r in rows)/1000, 1),
          "median max RSS MiB", round(median(r["max_rss_kib"] for r in rows)/1024, 1))


def confirmation(rows, internal):
    assert 1 <= len(rows) <= 100
    for index, row in enumerate(rows, 1):
        assert row["attempt"] == index
        report = row["report"]
        sample, = report["samples"]
        assert sample["codex"] == "0.180.0"
        assert report["settings"] == dict(fixture="python", servers=25, iterations=1,
                                         delay_ms=0, timeout_sec=5, deadline_ms=13000,
                                         internal_trace=internal, snapshot=True)
        assert set(sample["servers"]) == {f"bench{i}" for i in range(25)}
        missing = [s for s in sample["servers"].values() if s["status"] == "missing"]
        assert (sample["complete_ms"] is None) == bool(missing)
        if missing:
            assert index == len(rows)
    assert missing or len(rows) == 100
    print("13-second control", len(rows), "attempts,", len(missing), "missing")
    for s in missing:
        print(s["stages"], s.get("internal"), s["runtime"], "late", s["late_terminal"])


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Verification requires assertions enabled")
    for name in ("stock", "traced", "untraced"):
        path = Path(sys.argv[1]) / f"{name}.jsonl" if len(sys.argv)>1 else Path(__file__).parent / f"data/{name}.jsonl.gz"
        results = audit(read(path), name == "traced", range(15, 36), 5 if name == "untraced" else 10, 31415, 2000)
        for key in ("rust", "python"):
            summarize(name, key, results[key])
        if name == "untraced":
            continue
        followup = path.with_name(path.name.replace(name, name + "-long", 1))
        confirmation(read(followup), name == "traced")
