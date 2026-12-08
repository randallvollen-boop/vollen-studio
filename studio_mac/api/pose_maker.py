"""The pose maker: how pose pictures are made on this Mac.

* GET  /api/pose-maker — the method, the engine and the words in force.
* POST /api/pose-maker — make one pose picture out of one picture.

The picture is made by one edit job, and the job is tagged: when it
finishes, its picture is put in the Pose library with the job as its
parent. A job that fails leaves the library alone.

The POST changes this Mac: it makes a render. It therefore carries the
mark of the page of this Mac, like every other change.
"""

from __future__ import annotations

from fastapi import APIRouter, Request

from studio_mac import pose_maker
from studio_mac.api.jobs import public_job
from studio_mac.api.preferences import read_preferences
from studio_mac.errors import StudioMacError, friendly_message
from studio_mac.models import JobPublic, PoseMakerPublic, PoseMakerRequest

router = APIRouter()


@router.get("/api/pose-maker", response_model=PoseMakerPublic)
async def pose_maker_settings(request: Request) -> PoseMakerPublic:
    """How pose pictures are made on this Mac.

    The engines are the ones the picture service publishes: an engine that
    cannot run here is still published, and it says why.
    """

    app = request.app
    return pose_maker.public_settings(
        app.state.registry, read_preferences(app.state.db)
    )


@router.post("/api/pose-maker", status_code=202, response_model=JobPublic)
async def make_pose_picture(payload: PoseMakerRequest, request: Request) -> JobPublic:
    """Make one pose picture out of one picture.

    The picture the pose is copied from is named by the request: a library
    picture or a picture of the gallery. The job runs in the background,
    and the answer is at once.
    """

    app = request.app
    reference = payload.reference
    if not reference.asset_id and not reference.job_id:
        raise StudioMacError(
            "invalid_request",
            "Choose the picture to copy the pose from.",
            status=400,
            field="reference",
        )
    prefs = read_preferences(app.state.db)
    registry = app.state.registry
    engine_id = pose_maker.effective_engine(registry, prefs)
    if not engine_id:
        raise StudioMacError(
            "connector_unavailable",
            friendly_message("connector_unavailable"),
            status=409,
            field="engine_id",
        )
    source_width, source_height = pose_maker.source_size(
        app.state.assets, app.state.artifacts, reference
    )
    job_request = pose_maker.build_pose_request(
        engine_id=engine_id,
        connector_id=pose_maker.local_connector_id(registry),
        reference=reference,
        prompt=pose_maker.pose_prompt_of(prefs),
        # The pose picture follows the shape of the picture the pose was
        # copied from, and it is made at the small tier of that shape.
        source_width=source_width,
        source_height=source_height,
    )
    record = await app.state.runner.submit(job_request)
    return public_job(app, record)
