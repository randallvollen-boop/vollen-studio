"""Thumbnails for the picture-import preview, fetched by this Mac.

The phone never loads a candidate address itself: a page could list
addresses on the phone's own network. Every thumbnail goes through the same
checks as the import (public address or the operator's own host, pinned
connection, size cap, a readable picture).
"""

from __future__ import annotations

from fastapi import APIRouter, Query, Request
from fastapi.responses import Response

from studio_mac import prompt_import

router = APIRouter()


@router.get("/api/assets/import/thumb")
async def import_thumb(
    request: Request, url: str = Query(min_length=8, max_length=2000)
) -> Response:
    body, mime = await prompt_import.fetch_image(
        url, data_root=request.app.state.settings.data_root
    )
    return Response(content=body, media_type=mime,
                    headers={"Cache-Control": "private, max-age=600"})
