"""Compare local GNU and musl Codex binaries against the official musl build."""
import argparse
import hashlib
from pathlib import Path
import random
import subprocess

from optimization import BLOCKS, FIXTURES, SEED, binaries, run

TARGETS = ("gnu", "musl", "stock")


def schedule(blocks):
    rng = random.Random(SEED)
    for block in range(blocks):
        cases = [(build, False, fixture) for build in TARGETS for fixture in FIXTURES]
        rng.shuffle(cases)
        for case in cases:
            yield block, *case


def validate(paths):
    # The local GNU build uses the system dynamic loader. Both musl builds are static.
    digests = set()
    for name, path in paths.items():
        headers = subprocess.check_output(["readelf", "-lW", path], text=True)
        if ("INTERP" in headers) != (name == "gnu"):
            raise ValueError(f"unexpected ELF linkage for {name}")
        with path.open("rb") as binary:
            digest = hashlib.file_digest(binary, "sha256").hexdigest()
        if digest in digests:
            raise ValueError("duplicate executable contents")
        digests.add(digest)
        print(name, digest, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for build in TARGETS:
        parser.add_argument(build, type=Path, help="bin directory for " + build)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    paths = binaries([args.gnu, args.musl, args.stock], TARGETS)
    validate(paths)
    run(paths, args.output, schedule(BLOCKS))


if __name__ == "__main__":
    main()
