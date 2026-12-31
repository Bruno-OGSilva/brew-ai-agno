"""Send the current commit plus the search index to the private repo that Render deploys.

The index holds the reports' full text, so it must never reach the public repo. This builds the
extra commit without touching your files or branches, and pushes it only to the remote named
"private".

git remote add private <address of the private repo>     once
uv run python scripts/push_private.py
"""

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
INDEX = "tmp/chroma"


def git(*args: str, **env: str) -> str:
    done = subprocess.run(
        ["git", *args],
        cwd=ROOT,
        env=os.environ | env,
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode:
        sys.exit(f"git {args[0]} failed: {done.stderr.strip()}")
    return done.stdout.strip()


def github_name(url: str) -> str | None:
    found = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$", url)
    return found[1].lower() if found else None


def check_private(url: str, public_url: str) -> None:
    if url == public_url or (github_name(url) and github_name(url) == github_name(public_url)):
        sys.exit('Stopped: the "private" remote is the public repo.')
    if name := github_name(url):
        # Asked without logging in, GitHub says 404 for a private repo.
        status = httpx.get(
            f"https://api.github.com/repos/{name}", follow_redirects=True
        ).status_code
        if status != 404:
            sys.exit(f"Stopped: can't confirm that {name} is private (GitHub answered {status}).")


def main() -> None:
    if git("status", "--porcelain"):
        sys.exit("Stopped: commit your changes first.")
    if not (ROOT / INDEX / "chroma.sqlite3").exists():
        sys.exit("Stopped: there is no search index. Run: uv run python -m src.ingest")
    check_private(git("remote", "get-url", "private"), git("remote", "get-url", "origin"))

    with tempfile.TemporaryDirectory() as folder:
        env = {"GIT_INDEX_FILE": str(Path(folder) / "index")}
        git("read-tree", "HEAD", **env)
        git("add", "--force", INDEX, **env)
        tree = git("write-tree", **env)
    commit = git("commit-tree", tree, "-p", "HEAD", "-m", "Add the search index for deployment")
    # Forced, because this copy is rebuilt from the public code every time.
    git("push", "--force", "private", f"{commit}:refs/heads/main")
    print(f"Sent {git('rev-parse', '--short', 'HEAD')} and the search index to the private repo.")


if __name__ == "__main__":
    main()
