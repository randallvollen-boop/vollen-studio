"""The pictures that stand for the things the operator keeps.

* GET  /api/covers — how far the sweep of the pictures has come.
* POST /api/covers/start — make a picture for every thing that has
  none. The kinds may be named: ``{"kinds": ["word_pose"]}``.
* POST /api/covers/stop — stop the sweep.
* GET  /api/covers/links — the pictures that stand for the poses in
  words and the expressions.
* POST /api/covers/{kind}/{id} — make the picture of one thing.
* PATCH /api/covers/{kind}/{id} — set the picture of one thing by hand,
  or take it away.

The kind of a saved prompt is ``prompt``: the picture of one saved
prompt is made at ``/api/covers/prompt/<id>``.

The sweep is low priority: it waits for the queue of the studio to be
empty, it makes one picture at a time, and it never stands in front of
a picture the operator asked for.

Every route here changes this Mac: it makes renders. It therefore
carries the mark of the page of this Mac, like every other change.
"""

from __future__ import annotations

from fastapi import APIRouter, Request

from studio_mac.api.jobs import public_job
from studio_mac.covers import (
    COVER_KIND_PROMPT,
    COVER_TOOL_IDS,
    cover_item_id,
)
from studio_mac.errors import StudioMacError, friendly_message
from studio_mac.models import (
    CoverLinkPublic,
    CoverLinksResponse,
    CoverSetRequest,
    CoverStartRequest,
    JobPublic,
    MediaType,
    PromptCoverRequest,
    PromptCoverStatePublic,
)

router = APIRouter()


def _state_of(state: dict) -> PromptCoverStatePublic:
    """The answer of the sweep, said in the words of the model."""

    return PromptCoverStatePublic(
        running=bool(state.get("running")),
        done=int(state.get("done") or 0),
        total=int(state.get("total") or 0),
        kinds=[str(kind) for kind in (state.get("kinds") or [])],
    )


def _kind_of(kind: str) -> str:
    """The kind a route names, or a refusal.

    The kind is part of the address: a picture of a saved prompt is
    ``/api/covers/prompt/<id>``.
    """

    name = str(kind or "")
    if name not in COVER_TOOL_IDS:
        raise StudioMacError(
            "not_found", friendly_message("not_found"), status=404
        )
    return name


def _thumb_url(app, job_id: str, artifact_id: str) -> str | None:
    """The small copy of a picture, when the picture is still there.

    Nothing when the picture is gone: a cover that points at a picture
    that is not there any more is no cover at all, and a broken image is
    never shown.
    """

    if not job_id or not artifact_id:
        return None
    if app is None:
        return None
    if app.state.jobs.get(job_id) is None:
        return None
    if app.state.artifacts.get(job_id, artifact_id) is None:
        return None
    return f"/api/jobs/{job_id}/artifacts/{artifact_id}/thumbnail"


@router.get("/api/covers", response_model=PromptCoverStatePublic)
async def cover_state(request: Request) -> PromptCoverStatePublic:
    """How far the sweep of the pictures has come."""

    return _state_of(request.app.state.covers.state())


@router.post("/api/covers/start", response_model=PromptCoverStatePublic)
async def start_covers(
    request: Request, payload: CoverStartRequest | None = None
) -> PromptCoverStatePublic:
    """Make a picture for every thing that has none.

    The kinds may be named: without a name the sweep takes every kind
    this Mac keeps a picture for, in the order of the sweep. The sweep
    runs in the background: the answer is at once.
    """

    kinds = payload.kinds if payload is not None else None
    state = await request.app.state.covers.start(kinds)
    return _state_of(state)


@router.post("/api/covers/stop", response_model=PromptCoverStatePublic)
async def stop_covers(request: Request) -> PromptCoverStatePublic:
    """Stop the sweep of the pictures."""

    state = await request.app.state.covers.stop()
    return _state_of(state)


@router.get("/api/covers/links", response_model=CoverLinksResponse)
async def cover_links(request: Request, kind: str | None = None) -> CoverLinksResponse:
    """The pictures that stand for the things of the word libraries.

    The saved prompts carry their own picture in the list of the
    prompts; the poses in words and the expressions carry theirs here.
    One kind may be named: without a name every kind is answered.
    """

    app = request.app
    wanted = [kind] if kind else list(COVER_TOOL_IDS)
    items: list[CoverLinkPublic] = []
    for name in wanted:
        if name not in COVER_TOOL_IDS:
            continue
        for link in app.state.covers.links_of(name):
            items.append(
                CoverLinkPublic(
                    kind=link["kind"],
                    item_id=link["item_id"],
                    job_id=link["job_id"],
                    artifact_id=link["artifact_id"],
                    thumb_url=_thumb_url(app, link["job_id"], link["artifact_id"]),
                )
            )
    return CoverLinksResponse(items=items)


@router.post("/api/covers/{kind}/{item_id}", status_code=202, response_model=JobPublic)
async def make_cover(
    kind: str, item_id: str, request: Request, payload: PromptCoverRequest | None = None
) -> JobPublic:
    """Make the picture of one thing, now.

    The operator asked for this one: it is made like any other picture
    they ask for, and it does not wait for the sweep.

    The engine may be named in the request. Without a name the rule of
    this Mac decides, and a name that this Mac does not publish is
    refused.
    """

    app = request.app
    name = _kind_of(kind)
    engine_id = payload.engine_id if payload is not None else None
    target = f"{name}:{item_id}" if name != COVER_KIND_PROMPT else str(item_id)
    record = await app.state.covers.make_one(target, engine_id=engine_id)
    return public_job(app, record)


@router.patch("/api/covers/{kind}/{item_id}", response_model=CoverLinkPublic)
async def set_cover(
    kind: str, item_id: str, request: Request, payload: CoverSetRequest
) -> CoverLinkPublic:
    """Set the picture that stands for one thing, or take it away.

    The picture is a picture of the gallery: the job that made it is
    named, and the picture of that job with it. The first picture of the
    job is used when none is named.
    """

    app = request.app
    name = _kind_of(kind)
    covers = app.state.covers
    target = f"{name}:{item_id}" if name != COVER_KIND_PROMPT else str(item_id)
    spec = covers.kind_of(target)
    if spec is None:
        raise StudioMacError(
            "not_found", friendly_message("not_found"), status=404
        )
    if spec.item(cover_item_id(target)) is None:
        raise StudioMacError(
            "not_found", friendly_message("not_found"), status=404
        )
    if payload.clear:
        spec.store.clear(cover_item_id(target))
    else:
        job_id = str(payload.job_id or "").strip()
        if not job_id:
            raise StudioMacError(
                "invalid_request",
                "Choose the picture to show for this one.",
                status=400,
                field="job_id",
            )
        if app.state.jobs.get(job_id) is None:
            raise StudioMacError(
                "job_not_found", friendly_message("job_not_found"), status=404
            )
        artifact_id = str(payload.artifact_id or "").strip()
        if artifact_id:
            artifact = app.state.artifacts.get(job_id, artifact_id)
            if artifact is None or artifact.media_type is not MediaType.IMAGE:
                raise StudioMacError(
                    "artifact_not_found",
                    "That job has no such picture to show.",
                    status=404,
                )
        else:
            pictures = [
                item
                for item in app.state.artifacts.list_for_job(job_id)
                if item.media_type is MediaType.IMAGE
            ]
            if not pictures:
                raise StudioMacError(
                    "artifact_not_found",
                    "That job has no picture to show.",
                    status=404,
                )
            artifact_id = pictures[0].artifact_id
        spec.store.set(cover_item_id(target), job_id=job_id, artifact_id=artifact_id)
    current = spec.store.get(cover_item_id(target)) or (None, None)
    return CoverLinkPublic(
        kind=name,
        item_id=cover_item_id(target),
        job_id=current[0] or "",
        artifact_id=current[1] or "",
        thumb_url=_thumb_url(app, current[0] or "", current[1] or ""),
    )
