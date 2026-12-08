"""Describe: what the studio asks a picture service to say about a picture.

The screen picks one picture, asks the operator to agree that the picture
leaves this Mac, and then shows the words the service wrote. This module
holds the three things that never change:

* the question the service is asked;
* the normalized small picture block shared by the provider dialects;
* the way a connector is driven for one description.

Nothing here knows a provider's name, and nothing here holds a key.
"""

from __future__ import annotations

import base64
import io
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from studio_mac.connectors.base import Connector, SubmitContext
from studio_mac.errors import StudioMacError, friendly_message
from studio_mac.models import DescribeRequest, JobState, JobSubmitRequest

#: The question the description service is asked.
DESCRIBE_PROMPT = "Describe this image faithfully for reuse as an image prompt."

#: The only profile there is.
DESCRIBE_PROFILE = "caption"

#: The picture's long side, in pixels, on the way to the service. The tokens
#: stay low: a smaller picture is enough to describe a picture.
PICTURE_LONG_SIDE = 1024

#: The mime type the picture travels as.
PICTURE_MEDIA_TYPE = "image/jpeg"

#: The most the service may be asked about.
MAX_PICTURE_BYTES = 20 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class DescribePlan:
    """One describe request, ready to be sent."""

    prompt: str
    image_bytes: bytes
    media_type: str = PICTURE_MEDIA_TYPE


def staged_picture(artifact_dir: Path) -> Path:
    """The reference picture the runner staged for the job.

    The runner stages the pictures a job carries as ``reference_image-001``,
    ``reference_image-002`` and so on, in the order the request lists them
    (older builds named them ``ref-1``, ``ref-2``).
    """

    found: list[tuple[int, Path]] = []
    folder = Path(artifact_dir)
    candidates = list(folder.glob("reference_image-*")) or list(folder.glob("ref-*"))
    for path in candidates:
        if not path.is_file():
            continue
        stem = path.name.rsplit("-", 1)[-1].split(".", 1)[0]
        try:
            number = int(stem)
        except ValueError:
            number = 0
        found.append((number, path))
    if not found:
        raise StudioMacError(
            "artifact_not_found", friendly_message("artifact_not_found"), status=404
        )
    return sorted(found, key=lambda item: item[0])[0][1]


def downscale_jpeg(
    image_bytes: bytes,
    *,
    long_side: int = PICTURE_LONG_SIDE,
    quality: int = 85,
) -> bytes:
    """The picture as JPEG, its long side at most ``long_side`` pixels.

    ``thumbnail`` only ever shrinks, so a small picture stays small.
    """

    from PIL import Image

    with Image.open(io.BytesIO(image_bytes)) as source:
        picture = source.convert("RGB")
        picture.thumbnail((long_side, long_side))
        buffer = io.BytesIO()
        picture.save(buffer, format="JPEG", quality=quality)
        return buffer.getvalue()


def plan_request(payload: DescribeRequest, artifact_dir: Path) -> DescribePlan:
    """Normalize a describe request into the question and the picture.

    The question is fixed: there is one profile, and it always asks for the
    same words. The picture is the one the runner staged for the job.
    """

    profile = str(getattr(payload, "profile", DESCRIBE_PROFILE) or DESCRIBE_PROFILE)
    if profile != DESCRIBE_PROFILE:
        raise StudioMacError(
            "invalid_request", "That profile is not known here.", status=400, field="profile"
        )
    return plan_from_picture(artifact_dir)


#: The most words the operator may add to a description.
MAX_DIRECTION_CHARS = 500


def describe_prompt(direction: str | None = None, overrides: Mapping[str, str] | None = None) -> str:
    """The question for the service: the fixed one, then the operator's own
    words about what to focus on, when there are any."""

    words = " ".join(str(direction or "").split())[:MAX_DIRECTION_CHARS]
    from studio_mac.editable_prompts import effective_prompt
    prompt = effective_prompt(overrides, "describe.image")
    if not words:
        return prompt
    return prompt + "\n\n" + effective_prompt(overrides, "describe.direction_lead") + words


def plan_from_picture(
    artifact_dir: Path, direction: str | None = None, overrides: Mapping[str, str] | None = None
) -> DescribePlan:
    """The plan for the picture the runner staged for a job."""

    path = staged_picture(Path(artifact_dir))
    data = path.read_bytes()
    if not data:
        raise StudioMacError(
            "artifact_not_found", friendly_message("artifact_not_found"), status=404
        )
    if len(data) > MAX_PICTURE_BYTES:
        raise StudioMacError(
            "payload_too_large", friendly_message("payload_too_large"), status=413
        )
    return DescribePlan(
        prompt=describe_prompt(direction, overrides),
        image_bytes=downscale_jpeg(data),
        media_type=PICTURE_MEDIA_TYPE,
    )


def image_block(
    image_bytes: bytes, *, media_type: str = PICTURE_MEDIA_TYPE
) -> dict[str, Any]:
    """One picture as a content block, in the shape the cloud services take.

    This is the block the description service sends: a base64 picture
    with its media type. Anything that puts a picture in front of a model
    uses this one, so the shape stays the same everywhere.
    """

    encoded = base64.b64encode(image_bytes).decode("ascii")
    return {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": media_type,
            "data": encoded,
        },
    }


def response_text(data: Mapping[str, Any]) -> str:
    """The words out of an Anthropic-dialect answer."""

    if not isinstance(data, Mapping):
        return ""
    parts = data.get("content")
    if not isinstance(parts, list):
        return ""
    text = "".join(
        str(part.get("text") or "")
        for part in parts
        if isinstance(part, Mapping) and part.get("type") == "text"
    )
    return text.strip()


async def describe_with(
    connector: Connector,
    request: JobSubmitRequest,
    artifact_dir: Path,
    *,
    job_id: str = "describe",
) -> str:
    """One description, through any connector that can give one.

    The connector is driven the way the runner drives it: submit, poll,
    fetch. The words are taken from the finished result.
    """

    context = SubmitContext(
        job_id=job_id,
        request=request,
        artifact_dir=Path(artifact_dir),
    )
    submitted = await connector.submit(context)
    polled = await connector.poll(submitted.external_id)
    if polled.state is JobState.FAILED:
        raise StudioMacError(
            polled.error_code or "internal_error",
            friendly_message(polled.error_code or "internal_error"),
            status=502,
        )
    fetched = await connector.fetch(
        submitted.external_id, dict(polled.result or {}), Path(artifact_dir)
    )
    result = dict(polled.result or {})
    result.update(dict(fetched.result or {}))
    for key in ("description", "text", "caption"):
        value = result.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    raise StudioMacError(
        "internal_error", "No description came back. Try again.", status=500
    )
