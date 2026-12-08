"""The cut of a card into poses: the routes of the tool.

* GET  /api/pose-cards/cut — the cut the Mac suggests for a picture.
* POST /api/pose-cards — cut a card into panels and make a pose of each.
* GET  /api/pose-cards/{run_id} — how far the cut has come.
* POST /api/pose-cards/{run_id}/cancel — stop the cut.

The cut runs in the background: the answer is at once, and the browser
asks how far it has come.

The POST changes this Mac: it makes renders. It therefore carries the
mark of the page of this Mac, like every other change.
"""

from __future__ import annotations

from fastapi import APIRouter, Request

from studio_mac import pose_cards
from studio_mac.errors import StudioMacError
from studio_mac.models import (
    PoseCardAccepted,
    PoseCardCreateRequest,
    PoseCardCutPublic,
    PoseCardProgress,
)

router = APIRouter()


def public_progress(run: pose_cards.PoseCardRun) -> PoseCardProgress:
    """How far a cut has come."""

    return PoseCardProgress(
        state=run.state,
        total=run.total,
        done=run.done,
        layout=run.layout,
        name=run.name,
        pose_asset_ids=list(run.pose_asset_ids),
        error=run.error,
    )


@router.get("/api/pose-cards/cut", response_model=PoseCardCutPublic)
async def cut_of_picture(
    request: Request,
    job_id: str | None = None,
    asset_id: str | None = None,
) -> PoseCardCutPublic:
    """The cut the Mac suggests for a picture.

    The picture is a gallery picture or a library one. The cut follows
    the shape of the picture, or the layout of the card the picture came
    from. The operator may choose another one.
    """

    app = request.app
    engine = pose_cards.engine_for(app)
    if not job_id and not asset_id:
        raise StudioMacError(
            "invalid_request",
            "Choose the card the poses are made from.",
            status=400,
            field="source",
        )
    source = (
        pose_cards.ReferenceInput(job_id=job_id)
        if job_id
        else pose_cards.ReferenceInput(asset_id=str(asset_id))
    )
    pose_cards.source_reference(app, source)
    cut = engine.cut_of(source)
    return PoseCardCutPublic(**cut)


@router.post("/api/pose-cards", status_code=202, response_model=PoseCardAccepted)
async def start_cut(
    payload: PoseCardCreateRequest, request: Request
) -> PoseCardAccepted:
    """Cut a card into panels and make a pose picture of every panel.

    The work goes as one block: every panel of the cut waits behind the
    work that is already there, and no later job slips in between the
    panels. A block that does not fit in the queue is refused.
    """

    app = request.app
    engine = pose_cards.engine_for(app)
    source = pose_cards.source_reference(app, payload.source)
    run = await engine.start(
        source=source, layout=payload.layout, render=payload.render
    )
    return PoseCardAccepted(
        run_id=run.run_id,
        state=run.state,
        total=run.total,
        done=run.done,
        layout=run.layout,
        name=run.name,
    )


@router.get("/api/pose-cards/{run_id}", response_model=PoseCardProgress)
async def get_cut(run_id: str, request: Request) -> PoseCardProgress:
    """How far a cut has come."""

    engine = pose_cards.engine_for(request.app)
    run = engine.run(run_id)
    if run is None:
        raise StudioMacError(
            "not_found",
            "That cut is not known on this Mac.",
            status=404,
        )
    return public_progress(run)


@router.post("/api/pose-cards/{run_id}/cancel", response_model=PoseCardProgress)
async def cancel_cut(run_id: str, request: Request) -> PoseCardProgress:
    """Stop a cut."""

    engine = pose_cards.engine_for(request.app)
    run = await engine.cancel(run_id)
    return public_progress(run)
