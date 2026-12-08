"""The product as a plain Python program: ``python -m studio_mac``.

The same server the start script runs, on the same loopback address and
the same port. The port comes from STUDIO_MAC_PORT and the data root
from STUDIO_MAC_DATA_ROOT, exactly as the start script uses them, so
that both ways of starting the product behave the same.

The product never binds anything but 127.0.0.1 and never starts ComfyUI:
the operator starts ComfyUI by hand.
"""

from __future__ import annotations

import os

import uvicorn

from studio_mac.config import DEFAULT_PORT, LOOPBACK_HOST

#: How long the server may keep an idle connection open.
TIMEOUT_KEEP_ALIVE = 75


def port() -> int:
    """The port this product listens on."""

    raw = str(os.environ.get("STUDIO_MAC_PORT") or "").strip()
    if not raw:
        return DEFAULT_PORT
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_PORT
    return value if 1 <= value <= 65535 else DEFAULT_PORT


def main() -> None:
    """Run the server until it is stopped."""

    uvicorn.run(
        "studio_mac.app:app",
        host=LOOPBACK_HOST,
        port=port(),
        workers=1,
        timeout_keep_alive=TIMEOUT_KEEP_ALIVE,
        access_log=False,
        log_level="error",
    )


if __name__ == "__main__":
    main()
