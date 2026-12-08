"""Small copies of pictures for the tiles.

A picture with a see-through part (a cut out) keeps it: its small copy
is a PNG with the same transparency. A JPEG has none, and flattening a
cut out to one shows the whole original picture that hides under the
clear part. Every other picture gets a JPEG, as before.
"""

from __future__ import annotations

from pathlib import Path

#: The media type of each kind of small copy.
JPEG = "image/jpeg"
PNG = "image/png"


def has_alpha(image) -> bool:
    """Whether a picture has a see-through part."""

    if image.mode in ("RGBA", "LA", "PA", "RGBa", "La"):
        return True
    return "transparency" in image.info


def thumbnail(
    source: Path, stem: Path, edge: int, *, quality: int = 80
) -> tuple[Path, str] | None:
    """The small copy of a picture, made once and kept beside ``stem``.

    ``stem`` is the cache path without its extension. The answer is the
    file and its media type, or None when this Mac cannot make one.
    """

    try:
        from PIL import Image
    except ImportError:
        return None
    try:
        with Image.open(source) as image:
            clear = has_alpha(image)
            destination = stem.with_name(stem.name + (".png" if clear else ".jpg"))
            media_type = PNG if clear else JPEG
            if destination.is_file():
                return destination, media_type
            destination.parent.mkdir(parents=True, exist_ok=True)
            picture = image.convert("RGBA" if clear else "RGB")
            picture.thumbnail((edge, edge))
            if clear:
                picture.save(destination, format="PNG", optimize=True)
            else:
                picture.save(destination, format="JPEG", quality=quality)
    except Exception:  # noqa: BLE001 - a missing thumbnail is not a failure
        return None
    return destination, media_type
