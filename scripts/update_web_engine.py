"""Advance the web app's engine pin from a successful push to engine main."""

import argparse
import os
from pathlib import Path
import re
import subprocess


def execute(arguments, cwd=None):
    """Run a checked Git command without a shell.

    Args:
        arguments: Program and argument list.
        cwd: Optional working directory.
    Returns:
        Captured standard output.
    Raises:
        subprocess.CalledProcessError: When Git exits unsuccessfully.
        subprocess.TimeoutExpired: When Git exceeds two minutes.
    """
    return subprocess.run(arguments, cwd=cwd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, timeout=120).stdout.strip()


def update_engine_revision(checkout, revision, engine_repository):
    """Commit the newest engine revision without overwriting concurrent web changes.

    Args:
        checkout: Disposable authenticated web app checkout.
        revision: Engine source commit SHA from the push event.
        engine_repository: Public engine repository URL.
    Returns:
        True when a web commit was pushed, otherwise False for an unchanged or stale revision.
    Raises:
        ValueError: When source metadata, branch, or checkout state is invalid.
        RuntimeError: When repeated concurrent web pushes prevent publication.
        subprocess.CalledProcessError: When Git operations fail.
    """
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Expected a full engine commit SHA")
    if execute(["git", "status", "--porcelain"], cwd=checkout):
        raise ValueError("Engine updates require a clean disposable web checkout")
    execute(["git", "config", "user.name", "github-actions[bot]"], cwd=checkout)
    execute(["git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"], cwd=checkout)
    for attempt in range(5):
        remote = execute(["git", "ls-remote", engine_repository, "refs/heads/main"])
        if not remote:
            raise ValueError("Engine main branch is missing")
        if remote.split()[0] != revision:
            return False
        execute(["git", "fetch", "origin", "main"], cwd=checkout)
        execute(["git", "reset", "--hard", "origin/main"], cwd=checkout)
        pin = checkout / ".github/engine-revision"
        if pin.read_text().strip() == revision:
            return False
        pin.write_text(revision + "\n")
        execute(["git", "add", "--", ".github/engine-revision"], cwd=checkout)
        execute(["git", "commit", "-m", f"Update Tichu engine to {revision[:12]}"], cwd=checkout)
        try:
            execute(["git", "push", "origin", "HEAD:refs/heads/main"], cwd=checkout)
            return True
        except subprocess.CalledProcessError:
            if attempt == 4:
                raise RuntimeError("Could not publish the engine pin after five Git push attempts") from None
    raise RuntimeError("Engine pin publication did not finish")


def main():
    """Update the web dependency from its dedicated GitHub Actions checkout.

    Raises:
        ValueError: When invoked outside Actions or with invalid source metadata.
        RuntimeError: When concurrent web pushes prevent publication.
        subprocess.CalledProcessError: When Git operations fail.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    arguments = parser.parse_args()
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise ValueError("Run the engine update from a disposable GitHub Actions checkout")
    changed = update_engine_revision(arguments.checkout.resolve(), arguments.revision, "https://github.com/spiderpig36/tichu.git")
    print("Updated the engine pin; the web build will start from the pushed commit." if changed else "Engine pin is current or a newer engine push supersedes this run.")


if __name__ == "__main__":
    main()
