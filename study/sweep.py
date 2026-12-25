"""Linux-only blocked comparison of Rust and Python fixtures."""
import argparse
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile


def measure(command, env):
    # Linux wait4 aggregates charged CPU time. maxrss is a single-process high water mark.
    with tempfile.TemporaryFile() as output:
        with subprocess.Popen(command, stdout=output, env=env) as child:
            _, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
            if child.returncode not in (0, 2):
                raise RuntimeError(f"probe exited {child.returncode}")
            output.seek(0)
            report = json.load(output)
            if child.returncode != (2 if report["unsuccessful_servers"] else 0):
                raise ValueError("inconsistent exit code")
    return dict(cpu_us=round((usage.ru_utime + usage.ru_stime) * 1e6),
                max_rss_kib=usage.ru_maxrss, report=report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bin", type=Path, help="directory containing codex")
    parser.add_argument("output", type=Path)
    parser.add_argument("--internal", action="store_true")
    parser.add_argument("--blocks", type=int, default=10)
    parser.add_argument("--seed", type=int, default=31415)
    parser.add_argument("--deadline-ms", type=int, default=2000)
    parser.add_argument("--sizes", nargs="+", type=int, default=list(range(15, 36)))
    args = parser.parse_args()
    if args.blocks < 1 or len(set(args.sizes)) != len(args.sizes):
        parser.error("positive block count and unique sizes required")
    folder = args.bin.resolve(strict=True)
    version = subprocess.check_output([folder / "codex", "--version"], text=True).split()[-1]
    env = dict(os.environ, PATH=str(folder) + os.pathsep + os.environ["PATH"])
    rng = random.Random(args.seed)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open("x") as out:
        for block in range(args.blocks):
            cases = [(f, n) for f in ("rust", "python") for n in args.sizes]
            rng.shuffle(cases)
            for fixture, size in cases:
                cmd = ["target/release/codexbench", "mcp", "--snapshot", "--json",
                       "--fixture", fixture, "--servers", str(size), "--iterations", "1",
                       "--deadline-ms", str(args.deadline_ms)]
                if args.internal:
                    cmd.append("--internal-trace")
                row = measure(cmd, env)
                sample, = row["report"]["samples"]
                if sample["codex"] != version:
                    raise ValueError("wrong binary")
                if args.internal and not any(s["internal"] for s in sample["servers"].values()):
                    raise ValueError("Codex build lacks instrumentation")
                print(json.dumps(dict(block=block, seed=args.seed, **row),
                                 separators=(",", ":")), file=out, flush=True)


if __name__ == "__main__":
    main()
