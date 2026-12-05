"""Verify tag identity, immutable release assets, and the complete Python package index."""

import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

specification = importlib.util.spec_from_file_location("package_release", Path(__file__).resolve().parents[1] / "scripts/package_release.py")
release = importlib.util.module_from_spec(specification)
specification.loader.exec_module(release)


class PackageReleaseTests(unittest.TestCase):
    """Check package release identity and registry integrity at publication boundaries."""

    def test_only_stable_release_tags_are_accepted(self):
        """Normalize stable tags and reject branch names, prereleases, and leading zeros."""
        self.assertEqual(release.release_version("v1.2.3"), "1.2.3")
        for tag in ["main", "1.2.3", "v01.2.3", "v1.2", "v1.2.3rc1"]:
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                release.release_version(tag)

    def test_wheel_metadata_must_match_the_tag(self):
        """Reject a version label that disagrees with the built Python distribution."""
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            with zipfile.ZipFile(directory / "tichu-1.2.3-py3-none-any.whl", "w") as wheel:
                wheel.writestr("tichu-1.2.3.dist-info/METADATA", "Name: tichu\nVersion: 1.2.3\nRequires-Python: >=3.12\n")
            (directory / "tichu-1.2.3.tar.gz").write_bytes(b"source fixture")
            metadata = release.prepare_metadata(directory, "v1.2.3", "a" * 40)
            self.assertEqual(len(metadata["artifacts"]), 2)
            self.assertEqual(metadata["version"], "1.2.3")
            with self.assertRaises(ValueError):
                release.prepare_metadata(directory, "v1.2.4", "a" * 40)

    def test_published_asset_cannot_be_overwritten(self):
        """Stop a retry when a release file differs from its already published asset."""
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            (directory / "release.json").write_text("{}")
            published = {"draft": False, "assets": [{"name": "release.json", "digest": "sha256:" + "0" * 64}]}
            with patch.object(release, "request_json", return_value=published), self.assertRaises(ValueError):
                release.publish(directory, "v1.2.3", "owner/repository")

    def test_index_preserves_all_release_versions_and_hashes(self):
        """Keep old and new distributions available for version constraints and lockfiles."""
        records = []
        manifests = []
        for version in ["1.2.3", "1.2.4"]:
            name = f"tichu-{version}-py3-none-any.whl"
            records.append({"draft": False, "prerelease": False, "tag_name": "v" + version, "assets": [
                {"name": "release.json", "browser_download_url": "https://example.test/" + version},
                {"name": name, "browser_download_url": "https://example.test/" + name, "digest": "sha256:" + "a" * 64},
            ]})
            manifests.append(io.BytesIO(json.dumps({"tag": "v" + version, "version": version, "artifacts": [{"name": name, "sha256": "a" * 64, "requires_python": ">=3.12"}]}).encode()))
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            with patch.object(release, "request_json", return_value=records), patch.object(release.urllib.request, "urlopen", side_effect=manifests):
                release.build_index(directory, "owner/repository")
            index = (directory / "simple/tichu/index.html").read_text()
            self.assertIn("tichu-1.2.3", index)
            self.assertIn("tichu-1.2.4", index)
            self.assertIn("#sha256=" + "a" * 64, index)
            self.assertIn('data-requires-python="&gt;=3.12"', index)


if __name__ == "__main__":
    unittest.main()
