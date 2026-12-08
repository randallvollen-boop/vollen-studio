"""The boundary of the public tree.

The package stands on its own: it names no file of a repository that is not
here, and it imports nothing from one. The monorepo kept a header on every
file it vendored. Those headers are gone, and this test holds that they
stay gone.
"""

from __future__ import annotations

from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[2] / "studio_mac"


def test_no_file_points_into_another_repository() -> None:
    for path in sorted(PACKAGE.rglob("*")):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        assert "image-api" not in text, path
        assert "vendored from" not in text, path
