import csv

import pytest

from scripts.rename_files import run


@pytest.fixture
def project(tmp_path):
    (tmp_path / "files").mkdir()

    def build(pairs, on_disk):
        for name in on_disk:
            (tmp_path / name).write_text(f"contents of {name}")
        manifest = tmp_path / "documents.csv"
        with manifest.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["file", "original_file"])
            writer.writerows((new, original) for original, new in pairs)
        return tmp_path, manifest

    return build


def names(root):
    return sorted(p.name for p in (root / "files").iterdir())


PAIRS = [("files/a.pdf", "files/x.pdf"), ("files/b.pdf", "files/y.pdf")]


def test_dry_run_changes_nothing(project):
    root, manifest = project(PAIRS, ["files/a.pdf", "files/b.pdf"])
    assert run(root, manifest, apply=False) == 0
    assert names(root) == ["a.pdf", "b.pdf"]


def test_apply_keeps_contents_and_is_safe_to_repeat(project):
    root, manifest = project(PAIRS, ["files/a.pdf", "files/b.pdf"])
    for _ in range(2):
        assert run(root, manifest, apply=True) == 0
        assert names(root) == ["x.pdf", "y.pdf"]
        assert (root / "files/x.pdf").read_text() == "contents of files/a.pdf"


@pytest.mark.parametrize(
    ("pairs", "on_disk"),
    [
        (PAIRS, ["files/a.pdf"]),  # b is missing
        ([PAIRS[0], ("files/b.pdf", "files/X.pdf")], ["files/a.pdf", "files/b.pdf"]),  # same name
        (PAIRS, ["files/a.pdf", "files/b.pdf", "files/y.pdf"]),  # would overwrite y
        ([PAIRS[0], ("files/b.pdf", "y.pdf")], ["files/a.pdf", "files/b.pdf"]),  # leaves files/
    ],
)
def test_any_problem_stops_every_rename(project, pairs, on_disk):
    root, manifest = project(pairs, on_disk)
    before = names(root)
    assert run(root, manifest, apply=True) == 1
    assert names(root) == before
