"""Verify automatic engine pin updates against independent local Git repositories."""

import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

specification = importlib.util.spec_from_file_location("update_web_engine", Path(__file__).resolve().parents[1] / "scripts/update_web_engine.py")
automation = importlib.util.module_from_spec(specification)
specification.loader.exec_module(automation)


class WebReleaseTests(unittest.TestCase):
    """Check pin advancement, stale-run rejection, and concurrent web edit preservation."""

    def create_repository(self, root, name, files):
        """Create an editor checkout and a bare origin containing fixture files.

        Args:
            root: Fixture root.
            name: Repository name.
            files: Relative file names and contents.
        Returns:
            Editor checkout and bare origin paths.
        """
        checkout = root / name
        automation.execute(["git", "init", "--initial-branch=main", str(checkout)])
        automation.execute(["git", "config", "user.name", "Fixture"], cwd=checkout)
        automation.execute(["git", "config", "user.email", "fixture@example.test"], cwd=checkout)
        for name, content in files.items():
            path = checkout / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        automation.execute(["git", "add", "."], cwd=checkout)
        automation.execute(["git", "commit", "-m", "Initial fixture"], cwd=checkout)
        remote = checkout.with_suffix(".git")
        automation.execute(["git", "clone", "--bare", str(checkout), str(remote)])
        automation.execute(["git", "remote", "add", "origin", str(remote)], cwd=checkout)
        return checkout, remote

    def test_engine_push_advances_only_the_dependency_pin(self):
        """Publish the exact engine SHA while preserving web source files."""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            engine, engine_origin = self.create_repository(root, "engine", {"source.py": "engine"})
            _, web_origin = self.create_repository(root, "web", {".github/engine-revision": "a" * 40 + "\n", "web.txt": "Preserve web source"})
            checkout = root / "runner"
            automation.execute(["git", "clone", str(web_origin), str(checkout)])
            revision = automation.execute(["git", "rev-parse", "HEAD"], cwd=engine)
            self.assertTrue(automation.update_engine_revision(checkout, revision, str(engine_origin)))
            self.assertEqual((checkout / ".github/engine-revision").read_text().strip(), revision)
            self.assertEqual((checkout / "web.txt").read_text(), "Preserve web source")
            self.assertFalse(automation.update_engine_revision(checkout, revision, str(engine_origin)))

    def test_stale_engine_push_cannot_replace_a_newer_pin(self):
        """Skip obsolete engine runs before modifying the web repository."""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            engine, engine_origin = self.create_repository(root, "engine", {"source.py": "engine"})
            revision = automation.execute(["git", "rev-parse", "HEAD"], cwd=engine)
            _, web_origin = self.create_repository(root, "web", {".github/engine-revision": revision + "\n"})
            checkout = root / "runner"
            automation.execute(["git", "clone", str(web_origin), str(checkout)])
            self.assertFalse(automation.update_engine_revision(checkout, "0" * 40, str(engine_origin)))
            self.assertEqual((checkout / ".github/engine-revision").read_text().strip(), revision)

    def test_retry_preserves_concurrent_web_changes(self):
        """Retry a racing web push without losing another developer's source commit."""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            engine, engine_origin = self.create_repository(root, "engine", {"source.py": "engine"})
            editor, web_origin = self.create_repository(root, "web", {".github/engine-revision": "a" * 40 + "\n"})
            checkout = root / "runner"
            automation.execute(["git", "clone", str(web_origin), str(checkout)])
            revision = automation.execute(["git", "rev-parse", "HEAD"], cwd=engine)
            original = automation.execute
            competing = False

            def execute_with_competing_push(arguments, cwd=None):
                """Insert one web source change before the dependency commit is pushed.

                Args:
                    arguments: Child command arguments.
                    cwd: Working directory.
                Returns:
                    Original command output.
                Raises:
                    subprocess.CalledProcessError: When the first pin push loses the race.
                """
                nonlocal competing
                if arguments[:2] == ["git", "push"] and not competing:
                    competing = True
                    (editor / "new-web-source.txt").write_text("Concurrent source")
                    original(["git", "add", "."], cwd=editor)
                    original(["git", "commit", "-m", "Concurrent web edit"], cwd=editor)
                    original(["git", "push", "origin", "main"], cwd=editor)
                return original(arguments, cwd=cwd)

            with patch.object(automation, "execute", execute_with_competing_push):
                self.assertTrue(automation.update_engine_revision(checkout, revision, str(engine_origin)))
            self.assertEqual((checkout / "new-web-source.txt").read_text(), "Concurrent source")


if __name__ == "__main__":
    unittest.main()
