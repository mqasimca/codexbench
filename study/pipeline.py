"""Run a release pipeline comparison using local builds and a standalone installation."""
import argparse
import hashlib
from pathlib import Path
import random
import shutil
import subprocess
import tempfile

from optimization import BLOCKS, FIXTURES, SEED, run

ARMS = ("raw", "stripped", "local-package", "official-alone", "official-copy", "installed")
OFFICIAL_SHA = "046cfe6da4cb02263537141873d63f8a7b457062aabc4a47d99a08c37ccec51b"


def schedule(blocks):
    rng = random.Random(SEED)
    for block in range(blocks):
        cases = [(arm, False, fixture) for arm in ARMS for fixture in FIXTURES]
        rng.shuffle(cases)
        for case in cases:
            yield block, *case


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def strip(binary, symbols):
    # Match the tag's Linux archive script. Only modify temporary copies.
    debug = symbols / (binary.name + ".debug")
    subprocess.run(["objcopy", "--only-keep-debug", binary, debug], check=True)
    subprocess.run(["strip", "--strip-debug", "--strip-unneeded", binary], check=True)
    subprocess.run(["objcopy", f"--add-gnu-debuglink={debug}", binary], check=True)


def prepare(root, release, package):
    installed = package / "bin/codex"
    if digest(installed) != OFFICIAL_SHA:
        raise ValueError("Expected the official x86-64 musl Codex 0.180.0 installation")
    paths = {"installed": installed}
    for arm in ARMS[:-1]:
        paths[arm] = root / arm / "bin/codex"
        paths[arm].parent.mkdir(parents=True)
    shutil.copy2(release / "codex", paths["raw"])
    shutil.copy2(paths["raw"], paths["stripped"])
    strip(paths["stripped"], root)
    shutil.copy2(paths["stripped"], paths["local-package"])
    for arm in ("official-alone", "official-copy"):
        shutil.copy2(installed, paths[arm])
    for arm in ("local-package", "official-copy"):
        base = paths[arm].parent.parent
        local = arm == "local-package"
        for helper in ("codex-code-mode-host", "codex-exec-server"):
            binary = base / "bin" / helper
            shutil.copy2((release if local else package / "bin") / helper, binary)
            if local:
                strip(binary, root)
        shutil.copy2(package / "codex-package.json", base)
        for folder in ("codex-resources", "codex-path"):
            shutil.copytree(package / folder, base / folder, symlinks=True)
        if local:
            bwrap = base / "codex-resources/bwrap"
            bwrap.unlink()
            shutil.copy2(release / "bwrap", bwrap)
        (base / "codex").symlink_to("bin/codex")
    hashes = {name: digest(binary) for name, binary in paths.items()}
    if (len(set(hashes.values())) != 3 or hashes["stripped"] != hashes["local-package"]
            or any(hashes[k] != OFFICIAL_SHA for k in ARMS[3:])):
        raise ValueError("Unexpected binary identities")
    for name, binary in paths.items():
        if subprocess.check_output([binary, "--version"], text=True).strip() != "codex-cli 0.180.0":
            raise ValueError("Unexpected version")
        print(name, hashes[name], flush=True)
    return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path, help="directory with the local release binaries")
    parser.add_argument("package", type=Path, help="official package root containing bin/codex")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("output exists")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent.resolve()) as temp:
        paths = prepare(Path(temp), args.release.resolve(strict=True), args.package.resolve(strict=True))
        run(paths, args.output, schedule(BLOCKS))


if __name__ == "__main__":
    main()
