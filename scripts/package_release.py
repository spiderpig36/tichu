"""Publish immutable Python release assets and build their GitHub Pages package index."""

import argparse
import email
import hashlib
import html
import json
import os
from pathlib import Path
import re
import urllib.error
import urllib.parse
import urllib.request
import zipfile


def release_version(tag):
    """Normalize an exact stable release tag.

    Args:
        tag: Git tag in vMAJOR.MINOR.PATCH form.
    Returns:
        Normalized Python version without the v prefix.
    Raises:
        ValueError: When the tag is not a stable release version.
    """
    if not re.fullmatch(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", tag):
        raise ValueError("Expected a stable release tag such as v1.2.3")
    return tag[1:]


def request_json(method, path, payload=None):
    """Call the GitHub API with the current job credential.

    Args:
        method: HTTP method.
        path: GitHub REST path.
        payload: Optional JSON request body.
    Returns:
        Parsed response, or None for an empty response.
    Raises:
        urllib.error.HTTPError: When GitHub rejects the request.
        urllib.error.URLError: When GitHub cannot be reached.
    """
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "tichu-package-release", "Content-Type": "application/json"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request("https://api.github.com" + path, method=method, headers=headers, data=json.dumps(payload).encode() if payload is not None else None)
    with urllib.request.urlopen(request, timeout=60) as response:
        content = response.read()
        return json.loads(content) if content else None


def prepare_metadata(directory, tag, revision):
    """Validate the built distribution and record immutable release checksums.

    Args:
        directory: Directory containing the wheel and source distribution.
        tag: Stable release tag.
        revision: Source commit SHA.
    Returns:
        Release metadata mapping.
    Raises:
        ValueError: When distribution files or embedded versions do not match the tag.
    """
    version = release_version(tag)
    wheels = list(directory.glob("*.whl"))
    sources = list(directory.glob("*.tar.gz"))
    if len(wheels) != 1 or len(sources) != 1 or sources[0].name != f"tichu-{version}.tar.gz":
        raise ValueError("Expected exactly one versioned engine wheel and source distribution")
    with zipfile.ZipFile(wheels[0]) as archive:
        metadata = email.message_from_bytes(archive.read(next(name for name in archive.namelist() if name.endswith(".dist-info/METADATA"))))
    if metadata["Name"] != "tichu" or metadata["Version"] != version:
        raise ValueError("Wheel package identity or version does not match the release tag")
    artifacts = [{"name": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "requires_python": metadata["Requires-Python"]} for path in sorted([*wheels, *sources])]
    result = {"tag": tag, "version": version, "revision": revision, "artifacts": artifacts}
    (directory / "release.json").write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    (directory / "SHA256SUMS").write_text("".join(f"{item['sha256']}  {item['name']}\n" for item in artifacts))
    return result


def publish(directory, tag, repository):
    """Upload a complete immutable release, using a draft until all files exist.

    Args:
        directory: Prepared distribution directory.
        tag: Stable release tag.
        repository: GitHub owner/repository name.
    Raises:
        ValueError: When an existing asset differs from the prepared content.
        urllib.error.HTTPError: When GitHub rejects publication.
    """
    release_version(tag)
    base = "/repos/" + repository + "/releases"
    try:
        release = request_json("GET", base + "/tags/" + tag)
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        release = request_json("POST", base, {"tag_name": tag, "name": tag, "draft": True, "generate_release_notes": True})
    assets = {asset["name"]: asset for asset in release["assets"]}
    for path in sorted(directory.iterdir()):
        if not path.is_file():
            continue
        digest = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
        if path.name in assets:
            if assets[path.name].get("digest") != digest:
                raise ValueError("Existing release asset has different content: " + path.name)
            continue
        if not release["draft"]:
            raise ValueError("A published release is immutable and is missing an expected asset")
        upload = release["upload_url"].split("{", 1)[0] + "?" + urllib.parse.urlencode({"name": path.name})
        request = urllib.request.Request(upload, method="POST", data=path.read_bytes(), headers={"Authorization": "Bearer " + os.environ["GITHUB_TOKEN"], "Content-Type": "application/octet-stream", "User-Agent": "tichu-package-release"})
        with urllib.request.urlopen(request, timeout=120) as response:
            uploaded = json.load(response)
            if uploaded.get("digest") != digest:
                raise ValueError("GitHub asset checksum differs from the local distribution")
    if release["draft"]:
        request_json("PATCH", base + "/" + str(release["id"]), {"draft": False})
    print("Published immutable engine release " + tag)


def build_index(directory, repository):
    """Generate a complete Simple package index from published release manifests.

    Args:
        directory: Pages artifact output directory.
        repository: GitHub owner/repository name.
    Raises:
        ValueError: When release metadata or uploaded checksums are inconsistent.
        urllib.error.HTTPError: When release metadata cannot be downloaded.
    """
    links = []
    page = 1
    while True:
        releases = request_json("GET", f"/repos/{repository}/releases?per_page=100&page={page}")
        for release in releases:
            if release["draft"] or release["prerelease"]:
                continue
            try:
                version = release_version(release["tag_name"])
            except ValueError:
                continue
            assets = {asset["name"]: asset for asset in release["assets"]}
            if "release.json" not in assets:
                continue
            with urllib.request.urlopen(assets["release.json"]["browser_download_url"], timeout=60) as response:
                metadata = json.load(response)
            if metadata["version"] != version or metadata["tag"] != release["tag_name"]:
                raise ValueError("Release manifest version mismatch")
            for artifact in metadata["artifacts"]:
                asset = assets[artifact["name"]]
                if asset.get("digest") != "sha256:" + artifact["sha256"]:
                    raise ValueError("Package index checksum differs from the uploaded release asset")
                url = asset["browser_download_url"] + "#sha256=" + artifact["sha256"]
                links.append(f'<a href="{html.escape(url, quote=True)}" data-requires-python="{html.escape(artifact["requires_python"], quote=True)}">{html.escape(artifact["name"])}</a>')
        if len(releases) < 100:
            break
        page += 1
    if not links:
        raise ValueError("No complete engine package releases are available for the index")
    package = directory / "simple/tichu"
    package.mkdir(parents=True, exist_ok=True)
    (package / "index.html").write_text('<!doctype html><html><head><meta name="pypi:repository-version" content="1.0"></head><body>\n' + "\n".join(sorted(links)) + "\n</body></html>\n")
    (directory / "simple/index.html").write_text('<!doctype html><html><body><a href="tichu/">tichu</a></body></html>\n')
    (directory / "index.html").write_text('<!doctype html><html><body><a href="simple/">Tichu Python package index</a></body></html>\n')
    print(f"Indexed {len(links)} Python distribution files")


def main():
    """Validate tags, prepare distributions, publish releases, or build the Pages index.

    Raises:
        ValueError: When package identity or immutable release content is invalid.
        urllib.error.HTTPError: When GitHub rejects an operation.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["version", "metadata", "publish", "index"])
    parser.add_argument("--tag", default=os.environ.get("GITHUB_REF_NAME", ""))
    parser.add_argument("--revision", default=os.environ.get("GITHUB_SHA", ""))
    parser.add_argument("--repository", default=os.environ.get("GITHUB_REPOSITORY", "spiderpig36/tichu"))
    parser.add_argument("--directory", type=Path, default=Path("dist"))
    arguments = parser.parse_args()
    if arguments.command == "version":
        print("version=" + release_version(arguments.tag))
    elif arguments.command == "metadata":
        prepare_metadata(arguments.directory, arguments.tag, arguments.revision)
    elif arguments.command == "publish":
        publish(arguments.directory, arguments.tag, arguments.repository)
    else:
        build_index(arguments.directory, arguments.repository)


if __name__ == "__main__":
    main()
