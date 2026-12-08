"""Small bounded readers for request bodies that are kept in memory."""

from fastapi import Request

from studio_mac.errors import StudioMacError


async def read_body_limited(
    request: Request, maximum: int, message: str, *, public: bool = False
) -> bytes:
    """Read a request body without buffering more than ``maximum`` bytes."""

    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > maximum:
            raise StudioMacError(
                "payload_too_large", message, status=413, public=public
            )
        chunks.append(chunk)
    return b"".join(chunks)
