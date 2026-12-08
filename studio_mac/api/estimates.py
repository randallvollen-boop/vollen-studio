"""The estimate route: how long a render takes on this Mac.

The answer comes from the renders this Mac has already made. Until there is
enough history, a measured typical is used instead.
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request

from studio_mac import estimates
from studio_mac.api.preferences import read_preferences
from studio_mac.families import effective_max_refs
from studio_mac.models import EstimatePublic
from studio_mac.repositories import lane_of

router = APIRouter()


@router.get("/api/estimate", response_model=EstimatePublic)
async def estimate_render(
    request: Request,
    connector_id: str = "local_comfy",
    engine_id: str | None = None,
    refs: int = 0,
    speed_lora: bool | None = None,
    capability: str | None = None,
    width: int | None = None,
    height: int | None = None,
    edit_size: Literal["match", "set"] | None = None,
    source_job_id: str | None = None,
    source_asset_id: str | None = None,
    source_artifact_id: str | None = None,
    source_duration_ms: int | None = Query(default=None, ge=1),
    video_resolution: Annotated[
        str, Query(pattern=r"^(480p|720p|[1-9][0-9]{1,4}x[1-9][0-9]{1,4})$")
    ] | None = None,
    steps: int | None = Query(default=None, ge=1, le=1000),
    video_duration_s: float | None = Query(default=None, ge=1, le=15),
) -> EstimatePublic:
    """How long this kind of render takes on this Mac.

    The engine, the number of reference pictures, the speed setting and the
    size of the picture say which kind of render is meant. The picture a
    job starts from counts as one of the reference pictures.

    The number of pictures is held to the limit this Mac may carry: the
    model says what it can take and the operator says how many this Mac
    will do.

    The shape of the work may be told as well: the steps the model runs,
    the length that was asked for and the size of the canvas. What is not
    told is taken from the request itself.
    """

    prefs = read_preferences(request.app.state.db)
    limit = effective_max_refs(engine_id, prefs)
    count = max(0, min(limit, int(refs)))
    the_request = {
        "capability": capability or "t2i",
        "engine_id": engine_id or "",
        "references": [{} for _ in range(count)],
        "speed_lora": speed_lora,
        "width": width,
        "height": height,
        "edit_size": edit_size or ("set" if width and height else "match"),
    }
    if video_resolution:
        the_request["video_resolution"] = video_resolution
    if steps is not None:
        the_request["steps"] = steps
    if video_duration_s is not None:
        the_request["video_duration_s"] = video_duration_s
    value = estimates.estimate(
        request.app.state.db,
        the_request,
        limit,
        connector_id=connector_id,
        source_duration_s=(
            source_duration_ms / 1000.0
            if source_duration_ms is not None else None
        ),
    )
    lane = lane_of(connector_id)
    snapshot = request.app.state.jobs.queue_snapshot()
    value["queue_wait_s"] = snapshot.waits.get(lane, 0)
    return EstimatePublic(**value)
