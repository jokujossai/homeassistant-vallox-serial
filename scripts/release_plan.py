#!/usr/bin/env python3
"""Decide whether the version on main is a new release.

The version in manifest.json is the single source of truth. A push to main
with a version that has no tag yet publishes a release: the tag is placed on
the commit that introduced the version and the notes come from its dated
CHANGELOG.md section. An unchanged version publishes nothing, a lower one fails.

Writes key=value lines for GitHub Actions to $GITHUB_OUTPUT (or stdout) and
the release notes to the file given with --notes.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys

MANIFEST = "custom_components/vallox_serial/manifest.json"
CHANGELOG = "CHANGELOG.md"

_SEMVER = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-((?:0|[1-9]\d*|\d*[A-Za-z-][0-9A-Za-z-]*)(?:\.(?:0|[1-9]\d*|\d*[A-Za-z-][0-9A-Za-z-]*))*))?$"
)


class ReleaseError(Exception):
    pass


def parse(version: str) -> tuple[tuple[int, int, int], list[str]]:
    match = _SEMVER.match(version)
    if not match:
        raise ReleaseError(f"Invalid SemVer: {version}")
    core = (int(match[1]), int(match[2]), int(match[3]))
    return core, match[4].split(".") if match[4] else []


def compare(a: str, b: str) -> int:
    """SemVer precedence: -1, 0 or 1."""
    (core_a, pre_a), (core_b, pre_b) = parse(a), parse(b)
    if core_a != core_b:
        return 1 if core_a > core_b else -1
    if not pre_a or not pre_b:
        # A release ranks above its pre-releases.
        return (not pre_a) - (not pre_b)
    for x, y in zip(pre_a, pre_b):
        if x == y:
            continue
        if x.isdigit() and y.isdigit():
            return 1 if int(x) > int(y) else -1
        if x.isdigit() != y.isdigit():
            return -1 if x.isdigit() else 1
        return 1 if x > y else -1
    return (len(pre_a) > len(pre_b)) - (len(pre_a) < len(pre_b))


def release_notes(changelog: str, version: str) -> str:
    """Body of the '## <version> - YYYY-MM-DD' section."""
    for section in re.split(r"^## ", changelog, flags=re.M)[1:]:
        heading, _, body = section.partition("\n")
        if heading.split(" - ")[0].strip() != version:
            continue
        if not re.fullmatch(rf"{re.escape(version)} - \d{{4}}-\d{{2}}-\d{{2}}", heading.strip()):
            raise ReleaseError(f"Changelog section for {version} has no date: '## {heading}'")
        if not (notes := body.strip()):
            raise ReleaseError(f"Changelog section for {version} is empty")
        return notes
    raise ReleaseError(f"No changelog section '## {version} - YYYY-MM-DD'")


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def _version_at(ref: str) -> str:
    version = json.loads(_git("show", f"{ref}:{MANIFEST}"))["version"]
    parse(version)
    return version


def _released_versions() -> list[str]:
    versions = []
    for tag in _git("tag", "--list", "v*").splitlines():
        try:
            parse(tag[1:])
        except ReleaseError:
            continue
        versions.append(tag[1:])
    return versions


def plan() -> dict[str, str]:
    version = _version_at("HEAD")
    tag = f"v{version}"
    released = _released_versions()
    newer = [v for v in released if compare(v, version) > 0]
    if newer:
        raise ReleaseError(f"Version {version} is lower than released {max(newer)}")

    if version in released:
        # Tag exists: publish only if its release is missing (rerun after a failure).
        commit = _git("rev-parse", f"{tag}^{{commit}}")
        tag_exists = "true"
    else:
        # The release is the commit that introduced the version, so a queued
        # run never releases later changes made under the same version.
        commit = _git("rev-parse", "HEAD")
        for parent in _git("rev-list", "--first-parent", "HEAD").splitlines()[1:]:
            try:
                if _version_at(parent) != version:
                    break
            except (subprocess.CalledProcessError, KeyError, ReleaseError):
                break
            commit = parent
        tag_exists = "false"

    try:
        changelog = _git("show", f"{commit}:{CHANGELOG}")
    except subprocess.CalledProcessError as err:
        raise ReleaseError(f"No {CHANGELOG} in {commit[:7]}") from err
    notes = release_notes(changelog, version)
    return {
        "version": version,
        "tag": tag,
        "commit": commit,
        "tag_exists": tag_exists,
        "prerelease": "true" if parse(version)[1] else "false",
        "notes": notes,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--notes", required=True, help="file to write the release notes to")
    args = parser.parse_args()
    try:
        result = plan()
    except ReleaseError as err:
        print(f"::error::{err}", file=sys.stderr)
        return 1
    with open(args.notes, "w", encoding="utf-8") as fh:
        fh.write(result.pop("notes") + "\n")
    lines = "".join(f"{k}={v}\n" for k, v in result.items())
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a", encoding="utf-8") as fh:
            fh.write(lines)
    else:
        sys.stdout.write(lines)
    return 0


if __name__ == "__main__":
    sys.exit(main())
