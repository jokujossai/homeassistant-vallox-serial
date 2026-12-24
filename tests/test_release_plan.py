import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

import release_plan as rp  # noqa: E402


@pytest.mark.parametrize(
    ("a", "b", "result"),
    [
        ("0.1.0", "0.1.0", 0),
        ("0.2.0", "0.1.9", 1),
        ("0.10.0", "0.9.0", 1),
        ("1.0.0", "1.0.0-beta.1", 1),
        ("1.0.0-beta.1", "1.0.0", -1),
        ("1.0.0-beta.2", "1.0.0-beta.10", -1),
        ("1.0.0-alpha", "1.0.0-alpha.1", -1),
        ("1.0.0-alpha.beta", "1.0.0-alpha.1", 1),
    ],
)
def test_compare(a, b, result):
    assert rp.compare(a, b) == result


@pytest.mark.parametrize("bad", ["1.0", "01.0.0", "1.0.0-01", "v1.0.0", "1.0.0+build"])
def test_invalid(bad):
    with pytest.raises(rp.ReleaseError):
        rp.parse(bad)


CHANGELOG = """# Changelog

## Unreleased

## 0.2.0 - 2027-01-02

### Fixed

- Something.

## 0.1.0 - 2026-12-24

### Added

- First.
"""


def test_release_notes():
    assert rp.release_notes(CHANGELOG, "0.2.0") == "### Fixed\n\n- Something."
    assert rp.release_notes(CHANGELOG, "0.1.0") == "### Added\n\n- First."


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (CHANGELOG, "No changelog section"),
        ("## 0.3.0\n\n- x\n", "no date"),
        ("## 0.3.0 - 2027-01-01\n\n", "empty"),
    ],
)
def test_release_notes_errors(text, message):
    with pytest.raises(rp.ReleaseError, match=message):
        rp.release_notes(text, "0.3.0")


def test_current_version_has_release_notes():
    """The version in manifest.json must have a dated changelog section."""
    import json

    root = Path(__file__).parent.parent
    version = json.loads((root / rp.MANIFEST).read_text())["version"]
    rp.parse(version)
    assert rp.release_notes((root / rp.CHANGELOG).read_text(), version)
