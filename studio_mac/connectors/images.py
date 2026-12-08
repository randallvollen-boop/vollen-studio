"""The pictures this studio sends to a provider, and the ones it keeps.

The studio keeps PNG, and a provider that takes a picture as an address
takes it as a PNG data address. The conversion lives here so that the
legacy connectors and the declarative ones produce the same bytes: a
picture that is already a PNG is kept byte for byte.
"""

from __future__ import annotations

import base64
import io
from pathlib import Path

from studio_mac.errors import StudioMacError, friendly_message


def as_png(data: bytes) -> tuple[bytes, str]:
    """The picture as a PNG, because the studio keeps PNG.

    The provider may answer with a webp or a jpeg. A picture this Mac can
    read is turned into a PNG here; a picture that is already a PNG is
    kept as it is, byte for byte.
    """

    from PIL import Image

    try:
        with Image.open(io.BytesIO(data)) as source:
            if (source.format or "").upper() == "PNG":
                return data, "image/png"
            mode = "RGBA" if "A" in source.mode or source.mode == "P" else "RGB"
            picture = source.convert(mode)
        buffer = io.BytesIO()
        picture.save(buffer, format="PNG")
    except Exception as exc:  # noqa: BLE001 - a picture this Mac cannot read
        raise StudioMacError(
            "provider_schema_error",
            friendly_message("provider_schema_error"),
            status=422,
        ) from exc
    return buffer.getvalue(), "image/png"


def data_url(path: Path) -> str:
    """The picture at that path as a PNG data address.

    The address carries the picture itself: nothing of this Mac is
    published, and the provider needs no address of ours to fetch it.
    """

    try:
        data = Path(path).read_bytes()
    except OSError as exc:
        raise StudioMacError(
            "artifact_not_found",
            friendly_message("artifact_not_found"),
            status=404,
        ) from exc
    picture, _mime_type = as_png(data)
    return "data:image/png;base64," + base64.b64encode(picture).decode("ascii")
