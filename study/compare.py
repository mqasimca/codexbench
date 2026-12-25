"""Randomized paired startup study. Supply two absolute Codex bin directories."""
import argparse
import json
import os
from pathlib import Path
import random
import subprocess


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bins", nargs=2, type=Path)
    parser.add_argument("--blocks", type=int, default=100)
    parser.add_argument("--seed", type=int, default=2718)
    parser.add_argument("--deadline-ms", type=int, default=2000)
    parser.add_argument("--out", type=Path, default=Path("local/comparison.jsonl"))
    args = parser.parse_args()
    if args.blocks < 1:
        parser.error("blocks must be positive")
    bins = [folder.resolve(strict=True) for folder in args.bins]
    versions = [subprocess.check_output([folder / "codex", "--version"], text=True).split()[-1]
                for folder in bins]
    if versions[0] == versions[1]:
        parser.error("two distinct Codex versions required")
    rng = random.Random(args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x") as out:
        for block in range(args.blocks):
            cases = [(i, n) for i in range(2) for n in (25, 50)]
            rng.shuffle(cases)
            for i, n in cases:
                command = ["target/release/codexbench", "mcp", "--snapshot", "--json",
                           "--servers", str(n), "--iterations", "1",
                           "--deadline-ms", str(args.deadline_ms)]
                env = dict(os.environ, PATH=str(bins[i]) + os.pathsep + os.environ["PATH"])
                proc = subprocess.run(command, env=env, stdout=subprocess.PIPE, timeout=200)
                if proc.returncode not in (0, 2):
                    proc.check_returncode()
                report = json.loads(proc.stdout)
                sample = report["samples"][0]
                if sample["codex"] != versions[i] or report["schema_version"] != 2:
                    raise ValueError("unexpected Codex or schema version")
                print(json.dumps(dict(block=block, seed=args.seed, report=report),
                                 separators=(",", ":")), file=out, flush=True)


if __name__ == "__main__":
    run()
