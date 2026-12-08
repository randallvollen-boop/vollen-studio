"""The Frame from a video tool: the tool is published, and the picture it
makes may be brought into the gallery.

The frame itself is drawn in the browser, on the device of the operator.
The Mac only takes the picture that comes out of it, and keeps it like
any other picture of the gallery.
"""

from __future__ import annotations

import struct
import zlib

from fastapi.testclient import TestClient

from studio_mac.registry import TOOL_CATALOG


def png_bytes(width: int = 2, height: int = 2) -> bytes:
    """A small valid picture, built without any library."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    raw = b"".join(b"\x00" + b"\x0c\x22\x38" * width for _ in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def test_the_catalog_carries_the_frame_tool() -> None:
    found = [item for item in TOOL_CATALOG if item.id == "frame"]

    assert len(found) == 1
    frame = found[0]
    assert frame.route == "#frame"
    assert frame.label == "Frame from a video"
    # The frame is made on this Mac: the tool needs no service, and it
    # is therefore there for every Mac.
    assert frame.media_type is None


def test_the_frame_tool_is_published_and_may_run_now(client: TestClient) -> None:
    body = client.get("/api/bootstrap").json()
    tools = {item["id"]: item for item in body["tools"]}

    assert tools["frame"]["route"] == "#frame"
    assert tools["frame"]["available"] is True
    assert tools["frame"]["reason"] is None


def test_a_frame_may_be_brought_into_the_gallery(client: TestClient) -> None:
    response = client.post(
        "/api/jobs/import",
        content=png_bytes(),
        headers={"Content-Type": "image/png", "X-Studio-Tool": "frame"},
    )

    assert response.status_code == 201, response.text
    job = response.json()
    assert job["tool_id"] == "frame"
    assert job["state"] == "completed"
    assert job["artifacts"][0]["media_type"] == "image"
