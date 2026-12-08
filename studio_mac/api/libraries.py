"""The libraries of this Mac, said in numbers.

* GET /api/libraries/summary — how much each library holds, and a few of
  the newest pictures of each one.

This is the answer behind the cards that Libraries opens with: one card
for each library, with a number on it and a few small pictures, and one
card for the saved prompts. It is made to be cheap. It carries no name,
no prompt and no word of the operator's own: only counts and the
addresses of a few thumbnails.
"""

from __future__ import annotations

from fastapi import APIRouter, Request

from studio_mac.api.preferences import read_preferences
from studio_mac.api.presets import cover_thumb_url
from studio_mac.models import AssetKind, LibrarySummaryEntry, LibrarySummaryResponse

router = APIRouter()

#: How many pictures a card of a library shows. Three is what fits in one
#: row of a card on a phone.
THUMBNAIL_COUNT = 3


def _thumbnail_of(asset_id: str) -> str:
    """The address of the small copy of one library picture."""

    return f"/api/assets/{asset_id}/thumbnail"


@router.get("/api/libraries/summary", response_model=LibrarySummaryResponse)
async def library_summary(request: Request) -> LibrarySummaryResponse:
    """How much each library holds, and the newest pictures of each one.

    The four picture libraries are counted by their pictures. The Pose
    library holds poses in words as well, and those are counted
    separately, so that the card may say *8 pictures, 12 words*. The
    expression library, the videos and the LoRAs are counted by their own
    things: entries, clips and files. The saved prompts are counted too:
    they are a card of the same screen.
    """

    app = request.app
    assets = app.state.assets
    counts = assets.counts()
    preferences = read_preferences(app.state.db)

    items: list[LibrarySummaryEntry] = []
    for kind in (AssetKind.CHARACTER, AssetKind.POSE, AssetKind.OUTFIT,
                 AssetKind.LOCATION):
        items.append(
            LibrarySummaryEntry(
                kind=kind.value,
                count=int(counts.get(kind, 0)),
                word_count=(
                    len(preferences.word_poses.items)
                    if kind is AssetKind.POSE
                    else 0
                ),
                thumbnails=[
                    _thumbnail_of(record.asset_id)
                    for record in assets.newest(kind=kind, limit=THUMBNAIL_COUNT)
                ],
            )
        )

    items.append(
        LibrarySummaryEntry(
            kind="expression",
            count=len(preferences.expressions.items),
        )
    )

    clips = app.state.videos.newest(limit=THUMBNAIL_COUNT)
    items.append(
        LibrarySummaryEntry(
            kind="video",
            count=int(app.state.videos.count()),
            thumbnails=[
                f"/api/videos/{record.video_id}/poster"
                for record in clips
                if record.poster_path
            ],
        )
    )

    items.append(
        LibrarySummaryEntry(
            kind="lora",
            count=int(app.state.loras.count()),
        )
    )

    # The saved prompts are a card of the Libraries screen, so their
    # number belongs with the numbers of the other libraries. The
    # pictures are the ones that stand for the prompts: a prompt
    # without one shows nothing on a card.
    items.append(
        LibrarySummaryEntry(
            kind="prompts",
            count=int(app.state.presets.count()),
            thumbnails=[
                thumbnail
                for thumbnail in (
                    cover_thumb_url(app, record)
                    for record in app.state.presets.newest_covers(limit=THUMBNAIL_COUNT)
                )
                if thumbnail
            ],
        )
    )
    return LibrarySummaryResponse(items=items)
