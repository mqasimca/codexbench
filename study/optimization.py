"""Interleave two local opt levels, with and without markers, and a stock control."""
import argparse
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile

from sweep import measure

BUILDS = ("opt0", "opt3", "stock")
FIXTURES = ("rust", "python")
SEED = 70659
BLOCKS = 50


def schedule(blocks):
    rng = random.Random(SEED)
    for block in range(blocks):
        cases = [(build, trace, fixture) for build in BUILDS
                 for trace in (False, True) if not (trace and build == "stock")
                 for fixture in FIXTURES]
        rng.shuffle(cases)
        for case in cases:
            yield block, *case


def binaries(dirs, names=BUILDS):
    paths = {name: (folder / "codex").resolve(strict=True)
             for name, folder in zip(names, dirs, strict=True)}
    if len({(p.stat().st_dev, p.stat().st_ino) for p in paths.values()}) != 3:
        raise ValueError("supply three distinct binaries")
    for path in paths.values():
        version = subprocess.check_output([path, "--version"], text=True).strip()
        if version != "codex-cli 0.180.0":
            raise ValueError("Codex CLI 0.180.0 required")
    return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for build in BUILDS:
        parser.add_argument(build, type=Path, help="bin directory for " + build)
    parser.add_argument("output", type=Path)
    parser.add_argument("--blocks", type=int, default=BLOCKS)
    args = parser.parse_args()
    if args.blocks < 1:
        parser.error("positive block count required")
    paths = binaries([args.opt0, args.opt3, args.stock])
    run(paths, args.output, schedule(args.blocks))


def run(paths, output, cases):
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as directory, output.open("x") as out:
        link = Path(directory) / "codex"
        env = dict(os.environ, PATH=directory + os.pathsep + os.environ["PATH"])
        for block, build, trace, fixture in cases:
            link.unlink(missing_ok=True)
            link.symlink_to(paths[build])
            command = ["target/release/codexbench", "mcp", "--json", "--snapshot",
                       "--fixture", fixture, "--servers", "25", "--iterations", "1",
                       "--timeout-sec", "5", "--deadline-ms", "2000"]
            if trace:
                command.append("--internal-trace")
            row = measure(command, env)
            sample, = row["report"]["samples"]
            if sample["codex"] != "0.180.0":
                raise ValueError("unexpected version")
            if trace and not any(s.get("internal") for s in sample["servers"].values()):
                raise ValueError("missing instrumentation")
            print(json.dumps(dict(block=block, build=build, **row), separators=(",", ":")),
                  file=out, flush=True)


if __name__ == "__main__":
    main()
