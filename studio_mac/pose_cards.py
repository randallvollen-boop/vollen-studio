"""Reference cards into poses: cutting a card into panels, and making a
pose picture of every panel.

A card is a sheet of poses. Turning that sheet back into poses is the
other way round: the sheet is cut into panels, and every panel becomes a
pose picture of its own, kept in the Pose library.

The rules of the tool live here, and nowhere else:

* the cuts a card may be cut into, and the one the Mac suggests before
  the operator chooses;
* the cut itself: the cells of a card this Mac laid out are cut where
  they were put - no gutter and no label - and any other sheet is cut
  into equal parts, with Pillow and with no model at all: a panel is a
  piece of the picture, not a picture of its own;
* the way a panel becomes a pose picture: the pose maker of this Mac,
  every panel of a cut admitted at once, as one block of the queue;
* the names the poses get in the library, and the parent each one keeps;
* and the rule that a card which is already made of mannequins needs no
  render at all: its panels are saved as they are.

The work goes one block at a time: every panel of a cut waits for its
turn behind the work that is already there, and the line that says how
far the cut has come is true.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

from studio_mac import cards
from studio_mac import pose_maker
from studio_mac.db import transaction
from studio_mac.errors import StudioMacError, friendly_message, sanitize_exception
from studio_mac.logging_setup import get_logger
from studio_mac.models import (
    AssetKind,
    ConnectorKind,
    ErrorBody,
    JobState,
    MediaType,
    ReferenceInput,
)
from studio_mac.repositories import JobRecord

LOGGER = get_logger("studio_mac.pose_cards")

#: The tool the picture service records a pose of a panel under. It is
#: not the tool of the pose maker: the pictures of a cut are named after
#: the card they came from, and this Mac gives them that name itself.
POSE_CARD_TOOL_ID = "pose-card"

#: The tool the picture service records a cut panel under. A panel is a
#: piece of a picture, and it is not a picture of the gallery.
PANEL_TOOL_ID = "pose-panel"

#: The group the cut panels of a run are kept in, under the id of the run.
PANEL_GROUP_SUFFIX = ":panels"

#: The note of a card job that says where the cells of the sheet are.
#: Every cell is four numbers: how far from the left and from the top,
#: and how wide and how high.
CELL_RECTS_KEY = "cells"

#: The note of a panel job that says how the cut of its run has ended.
RUN_STATE_KEY = "run_state"

#: The cuts a card may be cut into: the panels across and the panels
#: down.
PANEL_LAYOUTS: dict[str, tuple[int, int]] = {
    "2x1": (2, 1),
    "2x2": (2, 2),
    "3x2": (3, 2),
    "3x3": (3, 3),
    "1x4": (1, 4),
    "4x1": (4, 1),
}

#: The name each cut is shown under.
PANEL_LAYOUT_LABELS: dict[str, str] = {
    "2x1": "2×1 (2 panels)",
    "2x2": "2×2 (4 panels)",
    "3x2": "3×2 (6 panels)",
    "3x3": "3×3 (9 panels)",
    "1x4": "1×4 (4 panels)",
    "4x1": "4×1 (4 panels)",
}

#: The states a cut never leaves.
FINISHED_RUN_STATES = frozenset({"completed", "failed", "cancelled"})

#: The states a cut is not started again from. A cut that was stopped
#: stays stopped, and a cut that failed stays failed: the panels of a
#: cut say so, and the Mac believes them.
STOPPED_RUN_STATES = frozenset({"failed", "cancelled"})

#: How long a cut waits between two looks at a pose job.
POLL_INTERVAL_S = 2.0

#: The name a card goes by when nothing else is known of it.
DEFAULT_CARD_NAME = "Card"

#: The longest a name of the Pose library may be.
MAX_POSE_NAME = 60


def utc_now() -> datetime:
    """The clock the cut shares with the rest of the product."""

    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------
# the cuts
# --------------------------------------------------------------------------


def grid_of(layout: str) -> tuple[int, int]:
    """The panels across and the panels down of a cut.

    A cut that this Mac does not know is refused with the same 400 as
    every other wrong request.
    """

    wanted = str(layout or "").strip()
    if wanted not in PANEL_LAYOUTS:
        raise StudioMacError(
            "invalid_request",
            "That cut is not known on this Mac.",
            status=400,
            field="layout",
        )
    return PANEL_LAYOUTS[wanted]


def panel_count(layout: str) -> int:
    """How many panels a cut has."""

    columns, rows = grid_of(layout)
    return columns * rows


def preselect_layout(
    width: Any,
    height: Any,
    card_layout: str = "",
) -> str:
    """The cut the Mac suggests for a picture.

    A picture that came from a card is cut the way the card was laid
    out: the panels of a 2x2 card are four, and the panels of a 3x3
    card are nine. Any other picture is cut by its shape: a tall
    picture is a column of four, a wide one a row of four, and a square
    one a grid of four.

    The operator may choose another cut: this is only a suggestion.
    """

    if str(card_layout or "").strip() in PANEL_LAYOUTS:
        return str(card_layout).strip()
    shape = pose_maker.nearest_shape(width, height)
    if shape == "portrait":
        return "1x4"
    if shape in ("landscape", "wide"):
        return "4x1"
    return "2x2"


def cell_rects_of(request: Any) -> list[tuple[int, int, int, int]]:
    """The cells of a card sheet, as they are kept with the job.

    A card this Mac laid out says where every cell is: the panel of a
    pose is cut out of the sheet exactly where the pose was put, and no
    gutter and no label comes with it. A sheet that came from elsewhere
    has no cells, and it is cut into equal parts.
    """

    raw = (request or {}).get(CELL_RECTS_KEY)
    if not isinstance(raw, list):
        return []
    rects: list[tuple[int, int, int, int]] = []
    for item in raw:
        if not isinstance(item, (list, tuple)) or len(item) != 4:
            continue
        try:
            left, top, width, height = (int(value) for value in item)
        except (TypeError, ValueError):
            continue
        if left < 0 or top < 0 or width < 1 or height < 1:
            continue
        rects.append((left, top, width, height))
    return rects


def equal_rects(
    width: int, height: int, columns: int, rows: int
) -> list[tuple[int, int, int, int]]:
    """The cells of a sheet that is cut into equal parts.

    The sheet is divided into the same number of columns and rows, and
    every cell is the same size. What is left over on the right and at
    the bottom - a picture that does not divide evenly - is left out,
    so that every panel is the same size as every other one.
    """

    cell_width = width // columns
    cell_height = height // rows
    if cell_width < 1 or cell_height < 1:
        raise StudioMacError(
            "invalid_request",
            "That picture is too small to cut into panels.",
            status=400,
            field="source",
        )
    return [
        (
            (index % columns) * cell_width,
            (index // columns) * cell_height,
            cell_width,
            cell_height,
        )
        for index in range(columns * rows)
    ]


def clamped_rects(
    rects: Sequence[tuple[int, int, int, int]], width: int, height: int
) -> list[tuple[int, int, int, int]]:
    """The cells of a cut, kept inside the picture.

    A cell that lies outside the picture is not a cell: it is left out.
    """

    kept: list[tuple[int, int, int, int]] = []
    for left, top, cell_width, cell_height in rects:
        left = max(0, min(int(left), width))
        top = max(0, min(int(top), height))
        cell_width = max(0, min(int(cell_width), width - left))
        cell_height = max(0, min(int(cell_height), height - top))
        if cell_width < 1 or cell_height < 1:
            continue
        kept.append((left, top, cell_width, cell_height))
    return kept


def cut_panels(
    source: Path,
    layout: str,
    destination: Path,
    cells: Sequence[tuple[int, int, int, int]] = (),
) -> list[Path]:
    """Cut a picture into panels and write them out.

    The panels are the cells of the card, when the picture is the sheet
    of a card this Mac laid out: every panel is exactly the picture that
    was put in that cell. Any other picture is cut into equal cells.

    The panels are read from the left to the right and from the top to
    the bottom, and they are numbered that way: panel one is the first
    one the eye finds.
    """

    from PIL import Image

    destination.mkdir(parents=True, exist_ok=True)
    with Image.open(source) as opened:
        picture = opened.convert("RGB")
        width, height = picture.size
        if cells:
            rects = list(cells)
        else:
            columns, rows = grid_of(layout)
            rects = equal_rects(width, height, columns, rows)
        paths: list[Path] = []
        for index, (left, top, cell_width, cell_height) in enumerate(
            clamped_rects(rects, width, height)
        ):
            panel = picture.crop(
                (left, top, left + cell_width, top + cell_height)
            )
            path = destination / f"panel-{index + 1}.png"
            panel.save(path, format="PNG")
            paths.append(path)
    return paths


# --------------------------------------------------------------------------
# the run
# --------------------------------------------------------------------------


class PoseCardCancelled(Exception):
    """The operator stopped the cut."""


@dataclass
class PoseCardRun:
    """One cut, from the moment it is asked for to the moment it ends."""

    run_id: str
    source: dict[str, str]
    layout: str
    total: int
    name: str
    render: bool = True
    state: str = "queued"
    done: int = 0
    pose_asset_ids: list[str] = field(default_factory=list)
    pose_job_ids: list[str] = field(default_factory=list)
    error: ErrorBody | None = None
    current_job_id: str | None = None
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task[None] | None = None


def dump_source(reference: ReferenceInput) -> dict[str, str]:
    """The picture a cut is made from, as it is kept with the run."""

    if reference.job_id:
        return {"job_id": str(reference.job_id)}
    return {"asset_id": str(reference.asset_id or "")}


def read_source(source: dict[str, str]) -> ReferenceInput:
    """The picture a cut is made from, read back from the run."""

    if source.get("job_id"):
        return ReferenceInput(job_id=str(source["job_id"]))
    return ReferenceInput(asset_id=str(source.get("asset_id") or ""))


class PoseCardEngine:
    """Cuts cards into poses. One cut at a time."""

    def __init__(
        self,
        *,
        db: Any,
        settings: Any,
        registry: Any,
        jobs: Any,
        artifacts: Any,
        assets: Any,
        runner: Any,
        runs: dict[str, PoseCardRun],
        preferences_provider: Callable[[], Any] | None = None,
    ) -> None:
        self._db = db
        self._settings = settings
        self._registry = registry
        self._jobs = jobs
        self._artifacts = artifacts
        self._assets = assets
        self._runner = runner
        self._runs = runs
        self._preferences_provider = preferences_provider

    # -- the state of the cut ----------------------------------------------

    def run(self, run_id: str) -> PoseCardRun | None:
        """The cut with this id, when this Mac knows it."""

        return self._runs.get(run_id)

    def busy(self) -> bool:
        """Whether a cut is running right now."""

        return any(run.state in ("queued", "running") for run in self._runs.values())

    def _preferences(self) -> Any | None:
        """The operator's own settings, or None when they cannot be read."""

        if self._preferences_provider is None:
            return None
        try:
            return self._preferences_provider()
        except Exception:  # noqa: BLE001 - a missing setting must not stop a cut
            return None

    def _private_carries_to_edits(self) -> bool:
        """Whether a new result keeps the Private mark of its input."""

        return self._runner.private_carries_to_edits()

    def _source_is_private(self, run: PoseCardRun) -> bool:
        """Whether the picture the cut is made from is Private.

        The panel is a piece of that picture: it carries its mark, so that
        the pose made of the panel keeps the mark as well.
        """

        source_job_id = run.source.get("job_id")
        if not source_job_id:
            asset_id = run.source.get("asset_id") or ""
            asset = self._assets.metadata(asset_id) if asset_id else None
            source_job_id = asset.source_job_id if asset is not None else None
        if not source_job_id:
            return False
        record = self._jobs.get(source_job_id)
        return record is not None and record.hidden_private

    # -- the picture --------------------------------------------------------

    def source_size(self, reference: ReferenceInput) -> tuple[int | None, int | None]:
        """The size of the picture a cut is made from."""

        return pose_maker.source_size(self._assets, self._artifacts, reference)

    def card_layout_of(self, reference: ReferenceInput) -> str:
        """The layout of the card a picture came from, when it came from one.

        A card is a sheet that this Mac laid out, and the sheet says how
        it was laid out: a picture that is the sheet of a card is cut the
        way that card was.
        """

        if not reference.job_id:
            return ""
        record = self._jobs.get(reference.job_id)
        if record is None:
            return ""
        request = record.request or {}
        return str(request.get("layout") or "")

    def card_cells_of(self, reference: ReferenceInput) -> list[tuple[int, int, int, int]]:
        """The cells of the card a picture came from, when it came from one.

        The sheet of a card this Mac laid out says where every pose was
        put. Those places are the panels of the cut: a panel is the pose
        itself, without the gutter and without the label.
        """

        if not reference.job_id:
            return []
        record = self._jobs.get(reference.job_id)
        if record is None:
            return []
        return cell_rects_of(record.request or {})

    def card_name_of(self, reference: ReferenceInput) -> str:
        """The name a card goes by.

        The name of the picture the card was made from, with "card"
        behind it: a card made from a picture called Mara is the Mara
        card. A card made by this Mac says its name on the sheet, so a
        sheet that is picked again keeps the name it was given.
        """

        if reference.asset_id:
            asset = self._assets.get(reference.asset_id)
            if asset is not None:
                name = str(getattr(asset, "display_name", "") or "").strip()
                if name:
                    return cards.card_name(name)[:MAX_POSE_NAME]
            return DEFAULT_CARD_NAME
        if reference.job_id:
            record = self._jobs.get(reference.job_id)
            if record is not None:
                request = record.request or {}
                name = str(request.get("name") or "").strip()
                if name:
                    return name[:MAX_POSE_NAME]
        return DEFAULT_CARD_NAME

    def cut_of(self, reference: ReferenceInput) -> dict[str, Any]:
        """The cut the Mac suggests for a picture, and what it is called."""

        width, height = self.source_size(reference)
        card_layout = self.card_layout_of(reference)
        layout = preselect_layout(width, height, card_layout)
        cells = self.card_cells_of(reference)
        return {
            "layout": layout,
            "name": self.card_name_of(reference),
            "panels": len(cells) if cells else panel_count(layout),
            "width": width,
            "height": height,
            "card_layout": card_layout,
        }

    # -- starting and stopping ---------------------------------------------

    async def start(
        self,
        *,
        source: ReferenceInput,
        layout: str = "",
        render: bool = True,
    ) -> PoseCardRun:
        """Take a card and cut it into poses. It runs in the background.

        The layout is the one the operator chose; an empty text means
        the one the Mac suggests.
        """

        wanted = str(layout or "").strip()
        if not wanted:
            wanted = str(self.cut_of(source)["layout"])
        grid_of(wanted)
        cells = self.card_cells_of(source)
        run = PoseCardRun(
            run_id=uuid.uuid4().hex,
            source=dump_source(source),
            layout=wanted,
            total=len(cells) if cells else panel_count(wanted),
            name=self.card_name_of(source),
            render=bool(render),
        )
        self._runs[run.run_id] = run
        run.task = asyncio.create_task(self._run(run))
        return run

    async def cancel(self, run_id: str) -> PoseCardRun:
        """Ask a cut to stop.

        The pose that runs is stopped where it is, and no further panel
        is started. The intent is kept with the panels of the cut: a cut
        that was stopped does not come back when the Mac starts again.
        """

        run = self._runs.get(run_id)
        if run is None:
            raise StudioMacError(
                "not_found",
                "That cut is not known on this Mac.",
                status=404,
            )
        if run.state in FINISHED_RUN_STATES:
            raise StudioMacError(
                "invalid_state", friendly_message("invalid_state"), status=409
            )
        run.cancel_event.set()
        job_id = run.current_job_id
        if job_id:
            try:
                await self._runner.cancel(job_id)
            except StudioMacError:
                pass
        # The pose that waits leaves the queue as well: no panel of a
        # stopped cut is made after it.
        for record in self._jobs.list_queue_group(run.run_id):
            try:
                await self._runner.cancel(record.job_id)
            except StudioMacError:
                pass
        self._keep_state(run, "cancelled")
        return run

    # -- running one cut ---------------------------------------------------

    async def _run(self, run: PoseCardRun) -> None:
        try:
            await self._work(run)
            run.state = "completed"
        except PoseCardCancelled:
            run.state = "cancelled"
        except asyncio.CancelledError:
            run.state = "cancelled"
            raise
        except StudioMacError as exc:
            run.state = "failed"
            run.error = ErrorBody(code=exc.code, message=exc.message)
        except Exception as exc:  # noqa: BLE001 - a cut never breaks the product
            LOGGER.error("the cut failed: %s", sanitize_exception(exc))
            run.state = "failed"
            run.error = ErrorBody(
                code="internal_error", message=friendly_message("internal_error")
            )
        finally:
            run.current_job_id = None
            if run.state in STOPPED_RUN_STATES:
                self._keep_state(run, run.state)

    async def _work(self, run: PoseCardRun) -> None:
        """Cut the card and make a pose of every panel.

        Every panel is made by one job, and every job of the cut is
        admitted at once: the cut is taken as a whole into the queue, or
        not at all.
        """

        reference = read_source(run.source)
        source_path = self._source_path(reference)
        panel_jobs = self._cut_panels(run, source_path, self.card_cells_of(reference))
        run.total = len(panel_jobs)
        if not run.render:
            for index, panel_job in enumerate(panel_jobs):
                self._check_cancelled(run)
                self._save_panel(run, panel_job)
                run.done = index + 1
            return
        records = self._pose_jobs_of(run)
        if not records:
            self._check_cancelled(run)
            records = await self._submit_poses(run, panel_jobs)
        await self._await_jobs(run, records)
        for record in records:
            self._save_pose(run, record)

    def _cut_panels(
        self,
        run: PoseCardRun,
        source_path: Path,
        cells: Sequence[tuple[int, int, int, int]],
    ) -> list[JobRecord]:
        """Cut the card into panels and keep every panel as a job of its own.

        A panel is cut straight into the artifact of its own job: there
        is no second copy of the card anywhere.
        """

        from PIL import Image

        existing = {
            int((record.request or {}).get("panel_index", -1)): record
            for record in self._jobs.list_queue_group(run.run_id + PANEL_GROUP_SUFFIX)
        }
        records: list[JobRecord] = []
        with Image.open(source_path) as opened:
            picture = opened.convert("RGB")
            width, height = picture.size
            if cells:
                rects = list(cells)
            else:
                columns, rows = grid_of(run.layout)
                rects = equal_rects(width, height, columns, rows)
            for index, rect in enumerate(clamped_rects(rects, width, height)):
                self._check_cancelled(run)
                found = existing.get(index)
                if found is not None:
                    records.append(found)
                    continue
                records.append(self._make_panel_job(run, index, picture, rect))
        return records

    def _source_path(self, reference: ReferenceInput) -> Path:
        """Where the picture a cut is made from lives."""

        if reference.job_id:
            for item in self._artifacts.list_for_job(reference.job_id):
                if item.media_type is not MediaType.IMAGE:
                    continue
                path = self._artifacts.resolve_read_path(item)
                if path.is_file():
                    return path
        elif reference.asset_id:
            asset = self._assets.get(reference.asset_id)
            if asset is not None:
                path = self._assets.resolve_read_path(asset)
                if path.is_file():
                    return path
        raise StudioMacError(
            "artifact_not_found",
            friendly_message("artifact_not_found"),
            status=404,
            field="source",
        )

    def _panel_jobs(self, run: PoseCardRun) -> list[JobRecord]:
        """The panel jobs of a cut, in the order the panels stand."""

        return self._jobs.list_queue_group(run.run_id + PANEL_GROUP_SUFFIX)

    def _make_panel_job(
        self,
        run: PoseCardRun,
        index: int,
        picture: Any,
        rect: tuple[int, int, int, int],
    ) -> JobRecord:
        """Keep one cut panel as a picture of its own.

        A panel has to be a picture the runner may read: the pose job
        carries it as its one reference. The panel is cut straight into
        the artifact of its own job, so that the card is kept nowhere
        else. The panel is a piece of the card, and it says so: it is
        not a picture of the gallery.
        """

        job_id = uuid.uuid4().hex
        job_dir = self._settings.artifacts_root / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        temporary = job_dir / ".incoming-panel"
        left, top, width, height = rect
        picture.crop((left, top, left + width, top + height)).save(
            temporary, format="PNG"
        )
        now = utc_now()
        record = JobRecord(
            job_id=job_id,
            tool_id=PANEL_TOOL_ID,
            capability="edit",
            connector_id="browser_import",
            connector_kind=ConnectorKind.BROWSER,
            media_type=MediaType.IMAGE,
            state=JobState.COMPLETED,
            external_id=None,
            request={
                "tool": PANEL_TOOL_ID,
                "pose_card_id": run.run_id,
                "panel_index": index,
                "layout": run.layout,
                "card_name": run.name,
                "render": run.render,
                "total": run.total,
                "source": run.source,
            },
            result=None,
            created_at=now,
            updated_at=now,
            completed_at=now,
            error_code=None,
            error_message=None,
            parent_job_id=run.source.get("job_id") or None,
            hidden_private=(
                self._private_carries_to_edits() and self._source_is_private(run)
            ),
            privacy="private",
            offbox_consent_at=None,
            cancel_requested=False,
            queue_group_id=run.run_id + PANEL_GROUP_SUFFIX,
            queue_group_order=index,
        )
        try:
            with transaction(self._db):
                self._jobs.create(record)
                self._artifacts.create_owned_from_temp(
                    job_id=job_id,
                    temp_path=temporary,
                    mime_type="image/png",
                    media_type=MediaType.IMAGE,
                    ordinal=0,
                )
        except StudioMacError:
            temporary.unlink(missing_ok=True)
            raise
        return record

    def _save_panel(self, run: PoseCardRun, panel_job: JobRecord) -> None:
        """Keep one panel as a pose picture, without making one.

        A card that is already made of mannequins needs no render: the
        panel is the pose picture, and it is saved as it is.
        """

        asset = pose_maker.save_pose_picture(
            self._artifacts,
            self._assets,
            panel_job,
            name=self._pose_name(run),
        )
        if asset is not None:
            run.pose_asset_ids.append(str(asset.asset_id))

    def _save_pose(self, run: PoseCardRun, pose_job: JobRecord) -> None:
        """Keep the pose picture of one panel in the library."""

        asset = pose_maker.save_pose_picture(
            self._artifacts,
            self._assets,
            pose_job,
            name=self._pose_name(run),
        )
        if asset is not None:
            run.pose_asset_ids.append(str(asset.asset_id))

    def _pose_jobs_of(self, run: PoseCardRun) -> list[JobRecord]:
        """The pose jobs of a cut, in the order the panels stand."""

        found = [
            record
            for record in self._jobs.list_queue_group(run.run_id)
            if int((record.request or {}).get("panel_index", -1)) >= 0
        ]
        found.sort(key=lambda record: int((record.request or {}).get("panel_index", 0)))
        return found

    def _pose_job(self, run: PoseCardRun, index: int) -> JobRecord | None:
        """The pose job of this panel, when the cut already made one."""

        for record in self._pose_jobs_of(run):
            if int((record.request or {}).get("panel_index", -1)) == index:
                return record
        return None

    async def _submit_poses(
        self, run: PoseCardRun, panel_jobs: Sequence[JobRecord]
    ) -> list[JobRecord]:
        """Ask for the pose picture of every panel, all at once.

        The poses of a cut are admitted together, as one block of the
        queue: the block waits its turn behind the work that is already
        there, no later job slips in between the panels, and a block that
        does not fit in the queue is not taken at all.
        """

        prefs = self._preferences()
        engine_id = pose_maker.effective_engine(self._registry, prefs)
        if not engine_id:
            raise StudioMacError(
                "connector_unavailable",
                friendly_message("connector_unavailable"),
                status=409,
                field="engine_id",
            )
        requests = []
        notes = []
        for index, panel_job in enumerate(panel_jobs):
            width, height = self._panel_size(panel_job)
            requests.append(
                pose_maker.build_pose_request(
                    engine_id=engine_id,
                    connector_id=pose_maker.local_connector_id(self._registry),
                    reference=ReferenceInput(job_id=panel_job.job_id),
                    prompt=pose_maker.pose_prompt_of(prefs),
                    source_width=width,
                    source_height=height,
                    tool_id=POSE_CARD_TOOL_ID,
                )
            )
            notes.append(
                {
                    "pose_card_id": run.run_id,
                    "panel_index": index,
                    "panel_job_id": panel_job.job_id,
                }
            )
        records = await self._runner.submit_batch(
            requests, group_id=run.run_id, notes=notes
        )
        run.pose_job_ids = [record.job_id for record in records]
        return records

    def _panel_size(self, panel_job: JobRecord) -> tuple[int | None, int | None]:
        """The size of one cut panel."""

        for item in self._artifacts.list_for_job(panel_job.job_id):
            if item.media_type is not MediaType.IMAGE:
                continue
            if item.width and item.height:
                return int(item.width), int(item.height)
        return None, None

    def _pose_name(self, run: PoseCardRun) -> str:
        """The name the next pose of the cut gets.

        The poses of a cut are named after the card they came from, one
        number apart: "Mara pose 1", "Mara pose 2". The number is the
        first one the Pose library does not hold yet, so a second cut of
        the same card does not take the name of the first one.

        The number is kept whole: the name of the card is shortened to
        make room for it, so that a long name never gives two poses the
        same one.
        """

        for index in range(1, 100):
            suffix = f" pose {index}"
            stem = run.name[: max(1, MAX_POSE_NAME - len(suffix))].strip()
            candidate = f"{stem}{suffix}"
            if self._assets.find_by_name(AssetKind.POSE, candidate) is None:
                return candidate
        suffix = " pose"
        stem = run.name[: max(1, MAX_POSE_NAME - len(suffix))].strip()
        return f"{stem}{suffix}"

    async def _await_jobs(
        self, run: PoseCardRun, records: Sequence[JobRecord]
    ) -> None:
        """Wait for every pose of the cut to end, without blocking the loop."""

        while True:
            self._check_cancelled(run)
            done = 0
            for record in records:
                current = self._jobs.get(record.job_id)
                if current is None:
                    raise StudioMacError(
                        "job_not_found", friendly_message("job_not_found"), status=404
                    )
                if current.state is JobState.CANCELLED:
                    raise PoseCardCancelled()
                if current.state is JobState.FAILED:
                    code = current.error_code or "internal_error"
                    raise StudioMacError(
                        code,
                        current.error_message or friendly_message(code),
                        status=409,
                    )
                if current.state is JobState.COMPLETED:
                    done += 1
                elif current.state in (JobState.SUBMITTED, JobState.RUNNING):
                    run.current_job_id = record.job_id
                    run.state = "running"
            run.done = done
            if done >= len(records):
                return
            await asyncio.sleep(POLL_INTERVAL_S)

    @staticmethod
    def _check_cancelled(run: PoseCardRun) -> None:
        if run.cancel_event.is_set():
            raise PoseCardCancelled()

    # -- coming back after a restart ---------------------------------------

    def _panel_is_done(self, run: PoseCardRun, index: int, panel_job: JobRecord) -> bool:
        """Whether the pose of this panel is already in the library.

        A panel that was rendered is kept under the job that made it, and
        a panel that was saved as it is under the panel job itself.
        """

        if run.render:
            pose_job = self._pose_job(run, index)
            if pose_job is None:
                return False
            return (
                self._assets.find_by_source_job(AssetKind.POSE, pose_job.job_id)
                is not None
            )
        return (
            self._assets.find_by_source_job(AssetKind.POSE, panel_job.job_id)
            is not None
        )

    def _keep_state(self, run: PoseCardRun, state: str) -> None:
        """Keep how the cut ended with the panels of the cut.

        The panels of a cut are the only trace it leaves behind. The
        state of the cut is kept with them, so that a cut that was
        stopped stays stopped when the Mac starts again.
        """

        for record in self._panel_jobs(run):
            try:
                self._jobs.set_request_notes(record.job_id, {RUN_STATE_KEY: state})
            except StudioMacError:  # noqa: BLE001 - a lost note is not a failure
                continue

    def _pose_assets_of(
        self, run: PoseCardRun, panels: Sequence[JobRecord]
    ) -> list[str]:
        """The pose pictures of a cut that are in the library already."""

        found: list[str] = []
        for index, panel_job in enumerate(panels):
            pose_job = self._pose_job(run, index) if run.render else panel_job
            if pose_job is None:
                continue
            asset = self._assets.find_by_source_job(AssetKind.POSE, pose_job.job_id)
            if asset is not None:
                found.append(str(asset.asset_id))
        return found

    async def restore(self) -> None:
        """Find the cuts that were running when the product stopped.

        The panels of a cut are kept in a group of their own, under the
        id of the cut, and they say everything the cut needs to go on:
        the picture it was made from, the cut, and the name it goes by.

        A cut that has ended is not started again: a cut that was
        stopped stays stopped, and a cut that is done stays done. A cut
        that is done is still found, so that the browser may ask how far
        it has come and be told that it is over.
        """

        for group_id in self._jobs.list_queue_groups():
            if not group_id.endswith(PANEL_GROUP_SUFFIX):
                continue
            run_id = group_id[: -len(PANEL_GROUP_SUFFIX)]
            if run_id in self._runs:
                continue
            panels = self._jobs.list_queue_group(group_id)
            if not panels:
                continue
            request = panels[0].request or {}
            source = request.get("source") or {}
            if not isinstance(source, dict):
                source = {}
            run = PoseCardRun(
                run_id=run_id,
                source={str(key): str(value) for key, value in source.items()},
                layout=str(request.get("layout") or "2x2"),
                total=int(request.get("total") or len(panels)),
                name=str(request.get("card_name") or DEFAULT_CARD_NAME),
                render=bool(request.get("render", True)),
            )
            state = str(request.get(RUN_STATE_KEY) or "")
            if state in FINISHED_RUN_STATES:
                # The cut has ended: it does not go on.
                run.state = state
                run.done = run.total if state == "completed" else run.done
                run.pose_asset_ids = self._pose_assets_of(run, panels)
                self._runs[run_id] = run
                continue
            if all(
                self._panel_is_done(run, index, record)
                for index, record in enumerate(panels)
            ):
                # The cut is done: its poses are in the library.
                run.state = "completed"
                run.done = run.total
                run.pose_asset_ids = self._pose_assets_of(run, panels)
                self._runs[run_id] = run
                continue
            self._runs[run_id] = run
            run.task = asyncio.create_task(self._run(run))


# --------------------------------------------------------------------------
# the application
# --------------------------------------------------------------------------


def ensure_pose_card_state(app: Any) -> dict[str, PoseCardRun]:
    """The state of the cuts of this application."""

    if getattr(app.state, "pose_cards", None) is None:
        app.state.pose_cards = {}
    return app.state.pose_cards


def engine_for(app: Any) -> PoseCardEngine:
    """The cut engine of this application, made once."""

    runs = ensure_pose_card_state(app)
    engine = getattr(app.state, "pose_card_engine", None)
    if engine is None:
        engine = PoseCardEngine(
            db=app.state.db,
            settings=app.state.settings,
            registry=app.state.registry,
            jobs=app.state.jobs,
            artifacts=app.state.artifacts,
            assets=app.state.assets,
            runner=app.state.runner,
            runs=runs,
            preferences_provider=lambda: _preferences_of(app),
        )
        app.state.pose_card_engine = engine
    return engine


def _preferences_of(app: Any) -> Any:
    """The operator's own settings, read from the database of this Mac."""

    from studio_mac.api.preferences import read_preferences

    return read_preferences(app.state.db)


def source_reference(app: Any, source: Any) -> ReferenceInput:
    """The picture a cut is made from: a gallery picture or a library one."""

    if getattr(source, "job_id", None):
        if app.state.jobs.get(source.job_id) is None:
            raise StudioMacError(
                "job_not_found",
                friendly_message("job_not_found"),
                status=404,
                field="source",
            )
        return ReferenceInput(job_id=source.job_id)
    if getattr(source, "asset_id", None):
        if app.state.assets.get(source.asset_id) is None:
            raise StudioMacError(
                "asset_not_found",
                friendly_message("asset_not_found"),
                status=404,
                field="source",
            )
        return ReferenceInput(asset_id=source.asset_id)
    raise StudioMacError(
        "invalid_request",
        "Choose the card the poses are made from.",
        status=400,
        field="source",
    )
