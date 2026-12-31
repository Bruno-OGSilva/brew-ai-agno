"""Rename the reports as mapped in data/documents.csv.

Dry run by default:  uv run python scripts/rename_files.py
Rename for real:     uv run python scripts/rename_files.py --apply
"""

import argparse
import csv
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read_map(manifest: Path) -> list[tuple[str, str]]:
    with manifest.open(encoding="utf-8-sig", newline="") as f:
        return [(row["original_file"], row["file"]) for row in csv.DictReader(f)]


def find_problems(root: Path, pairs: list[tuple[str, str]]) -> list[str]:
    problems = []
    for label, names in (("original", [o for o, _ in pairs]), ("new", [n for _, n in pairs])):
        seen = set()
        for name in names:
            # Windows ignores case, so names that differ only by case collide.
            if name.lower() in seen:
                problems.append(f"Two rows share the {label} name {name}")
            seen.add(name.lower())

    files_dir = (root / "files").resolve()
    for original, new in pairs:
        outside = [n for n in (original, new) if not (root / n).resolve().is_relative_to(files_dir)]
        if outside:
            problems.extend(f"Outside files/: {name}" for name in outside)
            continue
        if original == new:
            continue
        has_original, has_new = (root / original).is_file(), (root / new).exists()
        if has_original and has_new:
            problems.append(f"Both names exist, so renaming would overwrite: {new}")
        elif not has_original and not has_new:
            problems.append(f"Missing: {original}")
    return problems


def hash_files(root: Path) -> dict[str, str]:
    """SHA-256 of every file under files/, keyed by path relative to root."""
    result = {}
    for path in sorted((root / "files").rglob("*")):
        if path.is_file():
            with path.open("rb") as f:
                digest = hashlib.file_digest(f, "sha256").hexdigest()
            result[path.relative_to(root).as_posix()] = digest
    return result


def run(root: Path, manifest: Path, apply: bool) -> int:
    pairs = read_map(manifest)
    problems = find_problems(root, pairs)
    if problems:
        print("Nothing renamed. Problems found:")
        for problem in problems:
            print(f"  {problem}")
        return 1

    todo = [(o, n) for o, n in pairs if o != n and (root / o).is_file()]
    print(
        f"{len(pairs)} files listed, {len(todo)} to rename, {len(pairs) - len(todo)} done already"
    )
    for original, new in todo:
        print(f"  {original}\n    -> {new}")

    before = hash_files(root)
    listed = {name for pair in pairs for name in pair}
    for extra in sorted(before.keys() - listed):
        print(f"  Not in the manifest, left alone: {extra}")

    if not apply:
        print("Dry run: nothing renamed. Add --apply to rename.")
        return 0

    for original, new in todo:
        (root / original).rename(root / new)

    new_names = dict(todo)
    expected = {new_names.get(name, name): digest for name, digest in before.items()}
    after = hash_files(root)
    print(f"Files before: {len(before)}, after: {len(after)}")
    if after != expected:
        for name in sorted(expected.keys() | after.keys()):
            if expected.get(name) != after.get(name):
                print(f"  DIFFERENT: {name}")
        return 1
    print("Every file's contents are unchanged.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Rename the reports using data/documents.csv")
    parser.add_argument("--apply", action="store_true", help="rename (default is a dry run)")
    args = parser.parse_args()
    return run(ROOT, ROOT / "data" / "documents.csv", args.apply)


if __name__ == "__main__":
    sys.exit(main())
