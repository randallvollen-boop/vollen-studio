#!/usr/bin/env python3
"""Draw the pose sheets of this Mac, and write them out.

The studio ships two pose sheets: the whole body and the head alone. They
are drawn here, with Pillow and with no model at all, and they are
written into the folder the studio serves them from:

    studio_mac/studio_mac/web/img/pose-sheets/

Run it from anywhere:

    python3 studio_mac/tools/make_pose_sheets.py

The rules of the sheets live in ``studio_mac/pose_sheets.py``: this is
the tool that writes them out, not the place they are decided.
"""

from __future__ import annotations

import sys
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

from studio_mac import pose_sheets  # noqa: E402  (the path is set above)


def main() -> int:
    """Write every sheet, and say where they went."""

    written = pose_sheets.write_sheets()
    for path in written:
        size = path.stat().st_size
        print(f"{path} ({size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
