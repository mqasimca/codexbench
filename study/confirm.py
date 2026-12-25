"""Repeat the Python control at the original 13-second deadline, stopping on a gap."""
import argparse
import json
import os
from pathlib import Path
from sweep import measure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bin", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--internal", action="store_true")
    args = parser.parse_args()
    folder = args.bin.resolve(strict=True)
    (folder / "codex").resolve(strict=True)
    env = dict(os.environ, PATH=str(folder) + os.pathsep + os.environ["PATH"])
    command = ["target/release/codexbench", "mcp", "--fixture", "python",
               "--iterations", "1", "--servers", "25", "--snapshot", "--json",
               "--deadline-ms", "13000"]
    if args.internal:
        command.append("--internal-trace")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as out:
        for attempt in range(1, 101):
            row = measure(command, env)
            print(json.dumps(dict(attempt=attempt, **row), separators=(",", ":")),
                  file=out, flush=True)
            if row["report"]["samples"][0]["complete_ms"] is None:
                break


if __name__ == "__main__":
    main()
