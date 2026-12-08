"""Reference cards: one person, several poses, on one sheet.

A *standard* says how a sheet is built: how many poses there are, what each
one asks for, and what the background looks like. A *card* takes one picture
and makes those poses, then lays them out on a single sheet.

Every pose is an ordinary job, made through the same runner every other
picture uses, so this Mac still makes one picture at a time. The poses of one
card are admitted together, as one block of the queue: they wait their turn
behind the work that is already there, and no later job slips in between
them.

A card may also be made in ONE picture: the whole sheet of five views is
drawn at once, with a sheet of skeletons as the guide. That way is in
``character_sheet.py``, and the sheet of poses it needs is in
``pose_sheets.py``.
"""

from __future__ import annotations

import asyncio
import json
import math
import sqlite3
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

from studio_mac import character_sheet
from studio_mac import estimates
from studio_mac import host
from studio_mac.registry import canonical_capabilities
from studio_mac.db import transaction
from studio_mac.errors import StudioMacError, friendly_message, sanitize_exception
from studio_mac.logging_setup import get_logger
from studio_mac.models import (
    ConnectorKind,
    ErrorBody,
    JobState,
    JobSubmitRequest,
    MediaType,
    ReferenceInput,
)
from studio_mac.repositories import JobRecord

LOGGER = get_logger("studio_mac.cards")

#: The layouts a standard may use, and the number of poses each one holds.
LAYOUTS: dict[str, int] = {"2x2": 4, "3x3": 9}

#: The layouts a card made from pose pictures may use: the panels across
#: and the panels down. The layout follows the number of poses, and the
#: first layout that holds them all is the one that is used.
POSE_CARD_LAYOUTS: tuple[tuple[int, str], ...] = (
    (2, "2x1"),
    (4, "2x2"),
    (6, "3x2"),
    (9, "3x3"),
)

#: The fewest pose pictures a card may be made from, and the most.
MIN_CARD_POSES = 2
MAX_CARD_POSES = 9

#: The ways a card may be made: one picture per pose, or one picture.
MODES: tuple[str, ...] = ("per_pose", "single")

#: The ways a card may be made by the card engine itself: one picture per
#: pose, one picture in all, or one picture of a whole sheet of poses.
CARD_MODES: tuple[str, ...] = ("per_pose", "single", "sheet")

#: The layouts of a card made in one picture: a shipped five-view sheet, or
#: one pose from an ordinary pose picture.
SHEET_LAYOUT = "5x1"
SINGLE_POSE_LAYOUT = "1x1"

#: The tool the picture service records a card and its poses under.
TOOL_ID = "ref_card"

#: The states a card may be in.
CARD_STATES: tuple[str, ...] = (
    "queued",
    "running",
    "composing",
    "completed",
    "failed",
    "cancelled",
)

#: The states a card never leaves.
FINISHED_CARD_STATES = frozenset({"completed", "failed", "cancelled"})

#: How long a card waits between two looks at a pose job.
POLL_INTERVAL_S = 5.0

#: The gap between two poses on a composed card, in pixels.
GUTTER_PX = 16

#: The room under a pose for its label, in pixels.
LABEL_HEIGHT_PX = 20

#: The longest a standard name may be.
MAX_NAME = 60

#: The longest a pose label may be.
MAX_LABEL = 40

#: The longest a pose prompt or a background may be.
MAX_PROMPT = 600

#: The name of the group that holds the finished sheet of a card. The poses
#: of a card live in a group of their own, under the id of the card.
SHEET_GROUP_SUFFIX = ":sheet"

#: The sentences that keep the face of the person and lend only the body
#: of the pose. They are the words the composer writes, so that a card
#: made from pose pictures holds the same lock as a picture made in Quick
#: Create.
IDENTITY_SENTENCE = (
    "Use the person in image 1 as the subject. Keep their face, "
    "hairstyle, skin tone and body shape exactly the same."
)

#: The sentence that says that the pose picture lends the body and
#: nothing else.
POSE_SENTENCE = (
    "Change only the body position to match the pose in image 2. "
    "Do not take the face, hair, clothing or background from image 2."
)

#: What one panel of a card made from pose pictures asks for. The pose
#: itself comes from the picture, so nothing else is said about it.
POSE_CELL_PROMPT = "Full body, in the pose of the picture"

#: The background a card made from pose pictures uses: the one this Mac
#: ships with.
DEFAULT_BACKGROUND = (
    "Plain light grey studio background, even soft light. Same person, "
    "same face, same hair and same clothing as the reference picture. "
    "Photorealistic."
)

#: The ids of the standards this Mac ships with.
SHIPPED_STANDARD_IDS: dict[str, str] = {"2x2": "std-2x2", "3x3": "std-3x3"}

#: The poses the shipped standards hold. They are the default text of a
#: cell that a word pose does not fill, and they stand in for the
#: shipped standards when the operator has deleted them.
SHIPPED_CELLS: dict[str, tuple[tuple[str, str], ...]] = {
    "2x2": (
        ("Front", "Full body, facing the camera, standing straight, arms relaxed"),
        ("Three-quarter", "Full body, turned 45 degrees to the left, standing"),
        ("Profile", "Full body, side profile facing left, standing"),
        ("Back", "Full body, seen from behind, standing"),
    ),
    "3x3": (
        ("Front", "Full body, facing the camera, standing straight, arms relaxed"),
        ("Three-quarter", "Full body, turned 45 degrees to the left, standing"),
        ("Profile", "Full body, side profile facing left, standing"),
        ("Back", "Full body, seen from behind, standing"),
        ("Three-quarter right", "Full body, turned 45 degrees to the right, standing"),
        ("Profile right", "Full body, side profile facing right, standing"),
        ("Face close-up", "Head and shoulders, facing the camera, neutral expression"),
        ("Sitting", "Full body, sitting on a simple stool, facing the camera"),
        ("Walking", "Full body, mid-stride walking toward the camera"),
    ),
}

#: The background the shipped standards hold.
SHIPPED_BACKGROUND = (
    "Plain light grey studio background, even soft light. Same person, "
    "same face, same hair and same clothing as the reference picture. "
    "Photorealistic."
)

#: The fewest word poses a template may be made of, and the most.
MIN_WORD_POSES = 4
MAX_WORD_POSES = 9

#: The name a template made of word poses gets, before the operator
#: changes it.
WORD_POSE_TEMPLATE_NAME = "Word poses"


def utc_now() -> datetime:
    """The clock the cards share with the rest of the product."""

    return datetime.now(timezone.utc)


def _stamp(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def _moment(text: str | None) -> datetime:
    """A stored moment, read back as an aware moment in UTC."""

    if not text:
        return utc_now()
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _field(cell: Any, key: str) -> str:
    """One field of a pose, whether it came as a model or as a mapping."""

    if isinstance(cell, dict):
        return str(cell.get(key) or "")
    return str(getattr(cell, key, "") or "")


def _dump_cells(cells: Sequence["CardCell"]) -> str:
    return json.dumps(
        [{"label": cell.label, "prompt": cell.prompt} for cell in cells],
        ensure_ascii=False,
    )


def _read_cells(text: str | None) -> tuple["CardCell", ...]:
    """The poses of a standard, read back from the database."""

    if not text:
        return ()
    try:
        loaded = json.loads(text)
    except (TypeError, ValueError):
        return ()
    if not isinstance(loaded, list):
        return ()
    cells: list[CardCell] = []
    for item in loaded:
        if not isinstance(item, dict):
            continue
        cells.append(
            CardCell(
                label=str(item.get("label") or ""),
                prompt=str(item.get("prompt") or ""),
            )
        )
    return tuple(cells)


# --------------------------------------------------------------------------
# the standards
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CardCell:
    """One pose of a card: what it is called and what it asks for."""

    label: str
    prompt: str


@dataclass(frozen=True, slots=True)
class CardStandardRecord:
    """A standard, as it is stored."""

    standard_id: str
    name: str
    layout: str
    mode: str
    background: str
    cells: tuple[CardCell, ...]
    created_at: datetime
    updated_at: datetime


def validate_standard(
    *,
    name: Any,
    layout: Any,
    mode: Any,
    background: Any,
    cells: Any,
) -> dict[str, Any]:
    """Check a standard against the table and return it in its stored form.

    Every rule is checked here, so a wrong standard always gets the same
    400 answer and the same field name.
    """

    clean_name = str(name or "").strip()
    if not 1 <= len(clean_name) <= MAX_NAME:
        raise StudioMacError(
            "invalid_request",
            f"The name must be between 1 and {MAX_NAME} characters.",
            status=400,
            field="name",
        )
    clean_layout = str(layout or "").strip()
    if clean_layout not in LAYOUTS:
        raise StudioMacError(
            "invalid_request",
            f"That layout is not known on {host.device_phrase()}.",
            status=400,
            field="layout",
        )
    clean_mode = str(mode or "").strip()
    if clean_mode not in MODES:
        raise StudioMacError(
            "invalid_request",
            f"That way of making a card is not known on {host.device_phrase()}.",
            status=400,
            field="mode",
        )
    clean_background = str(background or "").strip()
    if len(clean_background) > MAX_PROMPT:
        raise StudioMacError(
            "invalid_request",
            f"The background must be at most {MAX_PROMPT} characters.",
            status=400,
            field="background",
        )
    wanted = LAYOUTS[clean_layout]
    given = list(cells or [])
    if len(given) != wanted:
        raise StudioMacError(
            "invalid_request",
            f"A {clean_layout} standard needs exactly {wanted} poses.",
            status=400,
            field="cells",
        )
    clean_cells: list[CardCell] = []
    for cell in given:
        label = _field(cell, "label").strip()
        prompt = _field(cell, "prompt").strip()
        if not 1 <= len(label) <= MAX_LABEL:
            raise StudioMacError(
                "invalid_request",
                f"Every pose needs a label of 1 to {MAX_LABEL} characters.",
                status=400,
                field="cells",
            )
        if not 1 <= len(prompt) <= MAX_PROMPT:
            raise StudioMacError(
                "invalid_request",
                f"Every pose needs a prompt of 1 to {MAX_PROMPT} characters.",
                status=400,
                field="cells",
            )
        clean_cells.append(CardCell(label=label, prompt=prompt))
    return {
        "name": clean_name,
        "layout": clean_layout,
        "mode": clean_mode,
        "background": clean_background,
        "cells": tuple(clean_cells),
    }


class CardStandardsRepository:
    """The card_standards table: the layouts a card may use."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._conn = conn
        self._clock = clock

    def _row(self, row: sqlite3.Row) -> CardStandardRecord:
        return CardStandardRecord(
            standard_id=row["standard_id"],
            name=row["name"],
            layout=row["layout"],
            mode=row["mode"],
            background=row["background"],
            cells=_read_cells(row["cells_json"]),
            created_at=_moment(row["created_at"]),
            updated_at=_moment(row["updated_at"]),
        )

    # -- reading -----------------------------------------------------------

    def list(self) -> list[CardStandardRecord]:
        rows = self._conn.execute(
            "SELECT * FROM card_standards ORDER BY name COLLATE NOCASE ASC"
        ).fetchall()
        return [self._row(row) for row in rows]

    def get(self, standard_id: str) -> CardStandardRecord | None:
        row = self._conn.execute(
            "SELECT * FROM card_standards WHERE standard_id = ?", (standard_id,)
        ).fetchone()
        if row is None:
            return None
        return self._row(row)

    def find_by_name(self, name: str) -> CardStandardRecord | None:
        row = self._conn.execute(
            "SELECT * FROM card_standards WHERE name = ?", (name,)
        ).fetchone()
        if row is None:
            return None
        return self._row(row)

    # -- writing -----------------------------------------------------------

    def create(
        self,
        *,
        name: str,
        layout: str,
        mode: str,
        background: str,
        cells: Sequence[Any],
    ) -> CardStandardRecord:
        """Save a new standard."""

        clean = validate_standard(
            name=name,
            layout=layout,
            mode=mode,
            background=background,
            cells=cells,
        )
        now = self._clock()
        record = CardStandardRecord(
            standard_id=uuid.uuid4().hex,
            name=clean["name"],
            layout=clean["layout"],
            mode=clean["mode"],
            background=clean["background"],
            cells=clean["cells"],
            created_at=now,
            updated_at=now,
        )
        try:
            self._conn.execute(
                """
                INSERT INTO card_standards (
                    standard_id, name, layout, mode, background, cells_json,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.standard_id,
                    record.name,
                    record.layout,
                    record.mode,
                    record.background,
                    _dump_cells(record.cells),
                    _stamp(record.created_at),
                    _stamp(record.updated_at),
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise StudioMacError(
                "duplicate_name", "That name is already used.", status=409
            ) from exc
        return record

    def update(
        self,
        standard_id: str,
        *,
        name: str | None = None,
        layout: str | None = None,
        mode: str | None = None,
        background: str | None = None,
        cells: Sequence[Any] | None = None,
    ) -> CardStandardRecord:
        """Change a standard. A part that is not given keeps its value."""

        current = self.get(standard_id)
        if current is None:
            raise StudioMacError(
                "not_found",
                f"That reference standard is not known on {host.device_phrase()}.",
                status=404,
            )
        clean = validate_standard(
            name=current.name if name is None else name,
            layout=current.layout if layout is None else layout,
            mode=current.mode if mode is None else mode,
            background=current.background if background is None else background,
            cells=list(current.cells) if cells is None else list(cells),
        )
        try:
            self._conn.execute(
                """
                UPDATE card_standards
                   SET name = ?, layout = ?, mode = ?, background = ?,
                       cells_json = ?, updated_at = ?
                 WHERE standard_id = ?
                """,
                (
                    clean["name"],
                    clean["layout"],
                    clean["mode"],
                    clean["background"],
                    _dump_cells(clean["cells"]),
                    _stamp(self._clock()),
                    standard_id,
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise StudioMacError(
                "duplicate_name", "That name is already used.", status=409
            ) from exc
        updated = self.get(standard_id)
        assert updated is not None
        return updated

    def delete(self, standard_id: str) -> bool:
        cursor = self._conn.execute(
            "DELETE FROM card_standards WHERE standard_id = ?", (standard_id,)
        )
        return cursor.rowcount > 0

    def copy(self, standard_id: str) -> CardStandardRecord:
        """Save a copy of a standard under a name that is not used yet."""

        current = self.get(standard_id)
        if current is None:
            raise StudioMacError(
                "not_found",
                f"That reference standard is not known on {host.device_phrase()}.",
                status=404,
            )
        for attempt in range(1, 100):
            candidate = _copy_name(current.name, attempt)
            if self.find_by_name(candidate) is None:
                return self.create(
                    name=candidate,
                    layout=current.layout,
                    mode=current.mode,
                    background=current.background,
                    cells=list(current.cells),
                )
        raise StudioMacError(
            "duplicate_name", "That name is already used.", status=409
        )


def _copy_name(name: str, attempt: int) -> str:
    """The name a copy gets: "Name copy", then "Name copy 2", and so on."""

    tail = " copy" if attempt == 1 else f" copy {attempt}"
    stem = name[: max(1, MAX_NAME - len(tail))]
    return f"{stem}{tail}"


# --------------------------------------------------------------------------
# the cards made from pose pictures
# --------------------------------------------------------------------------


def layout_for_count(count: int) -> str:
    """The layout of a card made from this many pose pictures.

    The layout follows the number of poses: two of them stand side by
    side, three or four in a grid of two, five or six in a grid of
    three, and seven or more in a grid of three by three.
    """

    for wanted, layout in POSE_CARD_LAYOUTS:
        if count <= wanted:
            return layout
    return POSE_CARD_LAYOUTS[-1][1]


def columns_of(layout: str) -> int:
    """How many panels stand across a sheet of this layout."""

    return 2 if str(layout or "").strip().startswith("2") else 3


def card_name(picture_name: str, fallback: str = "") -> str:
    """The name a card goes by: the name of the picture it was made from.

    A card made from a picture called Mara is the Mara card. The name is
    what the poses of the card are named after, so that the poses of a
    card are told apart from the poses made of the picture itself.
    """

    name = str(picture_name or "").strip()
    if not name:
        return str(fallback or "").strip()
    return f"{name} card"[:MAX_NAME].strip()


# --------------------------------------------------------------------------
# the templates made of word poses
# --------------------------------------------------------------------------


def word_pose_cell(word_pose: Any) -> CardCell:
    """The cell a word pose fills.

    The name of the pose is the label of the cell, and the words of the
    pose are what the cell asks for. The link is a copy: a word pose
    that is edited later does not change a template that was made of it.
    """

    return CardCell(
        label=str(getattr(word_pose, "label", "") or "").strip(),
        prompt=str(getattr(word_pose, "phrase", "") or "").strip(),
    )


def word_pose_layout(count: int) -> str:
    """The layout of a template made of this many word poses.

    Four of them fill a grid of two, and nine of them a grid of three.
    """

    return "2x2" if count <= 4 else "3x3"


def template_from_word_poses(
    standards: Any,
    word_poses: Sequence[Any],
    ids: Sequence[str],
) -> dict[str, Any]:
    """A template made of word poses, in the order they were picked.

    The cells the word poses do not fill keep the text of the shipped
    standard of that layout, so that a template made of four word poses
    still holds nine useful cells when it is made of nine.

    The word poses are named by their id. One that is not on this Mac is
    refused: a template never holds a cell that asks for nothing.
    """

    wanted = [str(item).strip() for item in ids if str(item).strip()]
    if not MIN_WORD_POSES <= len(wanted) <= MAX_WORD_POSES:
        raise StudioMacError(
            "invalid_request",
            f"Choose between {MIN_WORD_POSES} and {MAX_WORD_POSES} word poses.",
            status=400,
            field="word_pose_ids",
        )
    by_id = {str(getattr(item, "id", "") or ""): item for item in word_poses}
    cells: list[CardCell] = []
    for wanted_id in wanted:
        entry = by_id.get(wanted_id)
        if entry is None:
            raise StudioMacError(
                "not_found",
                f"That pose in words is not known on {host.device_phrase()}.",
                status=404,
                field="word_pose_ids",
            )
        cell = word_pose_cell(entry)
        if not cell.label or not cell.prompt:
            raise StudioMacError(
                "invalid_request",
                "That pose in words cannot fill a cell.",
                status=400,
                field="word_pose_ids",
            )
        cells.append(cell)
    layout = word_pose_layout(len(cells))
    defaults = shipped_cells(standards, layout)
    while len(cells) < len(defaults):
        cells.append(defaults[len(cells)])
    return {
        "name": WORD_POSE_TEMPLATE_NAME,
        "layout": layout,
        "mode": "per_pose",
        "background": SHIPPED_BACKGROUND,
        "cells": tuple(cells),
    }


def shipped_cells(standards: Any, layout: str) -> tuple[CardCell, ...]:
    """The cells the shipped standard of this layout holds.

    The shipped standard is the one this Mac made: the operator may
    have changed it, and then their words are the ones that are kept.
    A standard that is not there any more falls back to the text this
    Mac ships with.
    """

    standard_id = SHIPPED_STANDARD_IDS.get(str(layout))
    if standard_id and standards is not None:
        standard = standards.get(standard_id)
        if standard is not None:
            return tuple(standard.cells)
    return tuple(
        CardCell(label=label, prompt=prompt)
        for label, prompt in SHIPPED_CELLS.get(str(layout), ())
    )


def free_template_name(standards: Any, base: str = WORD_POSE_TEMPLATE_NAME) -> str:
    """A name the standards of this Mac do not hold yet.

    A template made of word poses is called "Word poses 1", then "Word
    poses 2", and so on: the first name that is free is the one that is
    used.
    """

    if standards is None:
        return f"{base} 1"
    if standards.find_by_name(f"{base} 1") is None:
        return f"{base} 1"
    for number in range(2, 100):
        candidate = f"{base} {number}"
        if standards.find_by_name(candidate) is None:
            return candidate
    return f"{base} 1"


# --------------------------------------------------------------------------
# the cards
# --------------------------------------------------------------------------


class CardCancelled(Exception):
    """The operator stopped the card."""


@dataclass
class CardRun:
    """One card, from the moment it is asked for to the moment it ends."""

    card_id: str
    standard_id: str
    total: int
    layout: str = "2x2"
    labels: list[str] = field(default_factory=list)
    name: str = ""
    mode: str = "per_pose"
    state: str = "queued"
    done: int = 0
    job_id: str | None = None
    cell_job_ids: list[str] = field(default_factory=list)
    error: ErrorBody | None = None
    current_job_id: str | None = None
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task[None] | None = None
    queue_position: int | None = None
    eta_s: int | None = None
    speed_lora: bool = True
    per_pose_s: int | None = None
    remaining_s: int | None = None
    #: The picture service that draws the poses. Empty: this Mac's own.
    connector_id: str = ""


def _ask_for_consent(cloud: bool, consent: bool) -> None:
    """Refuse a card on a cloud service the operator has not agreed to.

    The poses of a card leave this Mac one by one, and every one of them
    is paid for. The agreement is asked once, for the whole card.
    """

    if cloud and not consent:
        raise StudioMacError(
            "offbox_consent_required",
            "A card on a cloud service needs your OK first.",
            status=422,
            field="offbox_consent",
        )


def _cell_index(pose: Any) -> int:
    """The place of a pose in its card."""

    try:
        return int((pose.request or {}).get("cell_index") or 0)
    except (TypeError, ValueError):
        return 0


def _ordered_poses(poses: Sequence[Any]) -> list[Any]:
    """The poses of a card, in the order they stand on the sheet."""

    return sorted(poses, key=_cell_index)


def _membership_is_complete(poses: Sequence[Any], total: int) -> bool:
    """Whether every pose of a card was taken.

    The card says how many poses it has. The poses that are there must be
    all of them, each one of them once, and each one in its place.
    """

    if len(poses) != total:
        return False
    indices = sorted(_cell_index(pose) for pose in poses)
    return indices == list(range(total))


class CardEngine:
    """Makes the cards. One card at a time."""

    def __init__(
        self,
        *,
        db: sqlite3.Connection,
        settings: Any,
        registry: Any,
        jobs: Any,
        artifacts: Any,
        assets: Any,
        runner: Any,
        standards: CardStandardsRepository,
        runs: dict[str, CardRun],
    ) -> None:
        self._db = db
        self._settings = settings
        self._registry = registry
        self._jobs = jobs
        self._artifacts = artifacts
        self._assets = assets
        self._runner = runner
        self._standards = standards
        self._runs = runs
        self._clock = utc_now

    @property
    def standards(self) -> CardStandardsRepository:
        return self._standards

    # -- the cards ---------------------------------------------------------

    def run(self, card_id: str) -> CardRun | None:
        """The card with this id, when this Mac knows it."""

        return self._runs.get(card_id)

    def busy(self) -> bool:
        """Whether a card is running right now."""

        return any(
            run.state not in FINISHED_CARD_STATES for run in self._runs.values()
        )

    async def start(
        self,
        *,
        source: ReferenceInput,
        standard: CardStandardRecord,
        speed_lora: bool,
        connector_id: str = "",
        offbox_consent: bool = False,
    ) -> CardRun:
        """Take a card and start it. It runs in the background.

        Every pose is admitted at once, as one block of the queue: the
        block waits its turn behind the work that is already there, and no
        later job slips in between the poses. A card on a cloud service
        has no queue here: its poses go out one by one, and each one is
        a picture that is paid for.
        """

        connector_id, _engine_id, cloud = self._connector(connector_id)
        _ask_for_consent(cloud, offbox_consent)
        run = CardRun(
            card_id=uuid.uuid4().hex,
            standard_id=standard.standard_id,
            total=1 if standard.mode == "single" else len(standard.cells),
            layout=standard.layout,
            labels=[cell.label for cell in standard.cells],
            name=card_name(self._source_name(source), standard.name),
            mode=standard.mode,
            speed_lora=speed_lora,
            connector_id=connector_id,
        )
        requests = self._build_requests(
            source, standard, speed_lora, connector_id, offbox_consent
        )
        notes = [
            {
                "card_id": run.card_id,
                # How many poses the card has: a card that was not taken
                # whole says so, and the poses that were taken are not
                # sent again.
                "card_total": run.total,
                "standard_id": standard.standard_id,
                "cell_index": index,
                "cell_label": (
                    standard.cells[index].label
                    if index < len(standard.cells)
                    else ""
                ),
                "layout": standard.layout,
                "kind": "template",
                "mode": standard.mode,
                "name": run.name,
            }
            for index in range(len(requests))
        ]
        if cloud:
            # Cloud jobs are taken one by one, so retain the run before the
            # first one can be accepted.
            self._runs[run.card_id] = run
        records = await self._submit(requests, run, notes, cloud)
        if run.state in ("failed", "cancelled"):
            return run
        run.cell_job_ids = [record.job_id for record in records]
        self._runs[run.card_id] = run
        self._paint_queue(run)
        run.task = asyncio.create_task(self._run(run))
        return run

    async def _submit(
        self,
        requests: list[JobSubmitRequest],
        run: CardRun,
        notes: list[dict[str, Any]],
        cloud: bool,
    ) -> list[Any]:
        """Take the poses of a card.

        A card on this Mac is one block of the queue: the poses wait
        their turn together. A card on a cloud service has no queue
        here: every pose goes out one by one, and each one is a picture
        that is paid for.
        """

        if cloud:
            records = []
            try:
                for index, request in enumerate(requests):
                    # The operator may stop the card while it is still
                    # being taken: no more poses are sent after that.
                    self._check_cancelled(run)
                    # The pose is written with the group it belongs to
                    # and the notes of the card, so that the card is
                    # found again after a restart.
                    record = await self._runner.submit(
                        request,
                        group_id=run.card_id,
                        group_order=index,
                        request_notes=notes[index],
                    )
                    records.append(record)
                    run.cell_job_ids.append(record.job_id)
            except CardCancelled:
                # The card was stopped while it was being taken: the
                # poses that were taken are stopped as well.
                await self._stop_poses(run)
                run.state = "cancelled"
            except Exception as exc:  # noqa: BLE001 - clean up partial cards
                for record in records:
                    try:
                        await self._runner.cancel(record.job_id)
                    except StudioMacError:
                        pass
                run.state = "failed"
                if isinstance(exc, StudioMacError):
                    run.error = ErrorBody(code=exc.code, message=exc.message)
                else:
                    LOGGER.error("card submission failed: %s", sanitize_exception(exc))
                    run.error = ErrorBody(
                        code="internal_error", message=friendly_message("internal_error")
                    )
            return records
        return await self._runner.submit_batch(
            requests, group_id=run.card_id, notes=notes
        )

    async def start_from_poses(
        self,
        *,
        source: ReferenceInput,
        poses: Sequence[tuple[ReferenceInput, str]],
        speed_lora: bool,
        connector_id: str = "",
        offbox_consent: bool = False,
    ) -> CardRun:
        """Take a card made from pose pictures and start it.

        The pose pictures are the panels of the sheet, in the order they
        stand on it, and the layout of the sheet follows how many there
        are. Every panel is an ordinary card pose: the person of the
        card is drawn in the pose of the picture, and the picture lends
        the body and nothing else.
        """

        connector_id, _engine_id, cloud = self._connector(connector_id)
        _ask_for_consent(cloud, offbox_consent)
        layout = layout_for_count(len(poses))
        run = CardRun(
            card_id=uuid.uuid4().hex,
            standard_id="",
            total=len(poses),
            layout=layout,
            labels=[label for _reference, label in poses],
            name=card_name(self._source_name(source), "Card"),
            speed_lora=speed_lora,
            connector_id=connector_id,
        )
        requests = self._build_pose_requests(
            source, poses, speed_lora, connector_id, offbox_consent
        )
        notes = [
            {
                "card_id": run.card_id,
                # How many poses the card has: a card that was not taken
                # whole says so, and the poses that were taken are not
                # sent again.
                "card_total": run.total,
                "standard_id": "",
                "cell_index": index,
                "cell_label": label,
                "layout": layout,
                "kind": "poses",
                "mode": run.mode,
                "name": run.name,
            }
            for index, (_reference, label) in enumerate(poses)
        ]
        if cloud:
            # See start(): cloud poses are accepted separately.
            self._runs[run.card_id] = run
        records = await self._submit(requests, run, notes, cloud)
        if run.state in ("failed", "cancelled"):
            return run
        run.cell_job_ids = [record.job_id for record in records]
        self._runs[run.card_id] = run
        self._paint_queue(run)
        run.task = asyncio.create_task(self._run(run))
        return run

    async def start_sheet(
        self,
        *,
        source: ReferenceInput,
        sheet: ReferenceInput,
        words: str = "",
        stock_sheet: bool = True,
        fast: bool = True,
    ) -> CardRun:
        """Take a person and a pose guide, and draw the result in one render.

        The sheet of poses is the guide: it is image 1, and the person is
        image 2. The render is one edit job, and the sheet it draws is the
        sheet of the card - it is kept in the group of the sheet, like the
        sheet of every other card.

        The sheet is always drawn in the fast steps of the model: the LoRA
        of the pose sheets rides in front of the speed LoRA, and the speed
        LoRA is still there.
        """

        connector_id, engine_id, _cloud = self._local_or_fail()
        width, height = character_sheet.sheet_size(self._published_sizes(engine_id))
        request = character_sheet.build_sheet_request(
            engine_id=engine_id,
            connector_id=connector_id,
            character=source,
            pose_sheet=sheet,
            words=words,
            stock_sheet=stock_sheet,
            width=width,
            height=height,
            tool_id=TOOL_ID,
            fast=fast,
        )
        layout = SHEET_LAYOUT if stock_sheet else SINGLE_POSE_LAYOUT
        run = CardRun(
            card_id=uuid.uuid4().hex,
            standard_id="",
            total=1,
            layout=layout,
            labels=["Sheet"],
            name=card_name(self._source_name(source), "Card"),
            mode="sheet",
            speed_lora=True,
        )
        notes = [
            {
                "card_id": run.card_id,
                # How many poses the card has: a card that was not taken
                # whole says so, and the poses that were taken are not
                # sent again.
                "card_total": run.total,
                "standard_id": "",
                "cell_index": 0,
                "cell_label": "Sheet",
                "layout": layout,
                "kind": "sheet",
                "mode": "sheet",
                "name": run.name,
            }
        ]
        records = await self._runner.submit_batch(
            [request], group_id=run.card_id + SHEET_GROUP_SUFFIX, notes=notes
        )
        run.cell_job_ids = [record.job_id for record in records]
        self._runs[run.card_id] = run
        self._paint_queue(run)
        run.task = asyncio.create_task(self._run(run))
        return run

    def _published_sizes(self, engine_id: str) -> tuple[Any, ...]:
        """The sizes the engine publishes, as the registry says them."""

        for spec in self._registry.public_specs():
            for capability in spec.capabilities:
                for engine in capability.engines:
                    if str(getattr(engine, "id", "")) != str(engine_id):
                        continue
                    return tuple(getattr(engine, "size_table", ()) or ())
        return ()

    def _source_name(self, source: ReferenceInput) -> str:
        """The name of the picture a card is made from, when it has one."""

        if source is not None and source.asset_id:
            asset = self._assets.get(source.asset_id)
            if asset is not None:
                return str(getattr(asset, "display_name", "") or "").strip()
        return ""

    def _build_pose_requests(
        self,
        source: ReferenceInput,
        poses: Sequence[tuple[ReferenceInput, str]],
        speed_lora: bool,
        connector_id: str = "",
        offbox_consent: bool = False,
    ) -> list[JobSubmitRequest]:
        """The pose requests of a card made from pose pictures.

        The picture of the person comes first, so that the person is
        image 1, and the pose picture comes second, so that the pose is
        image 2. The pose picture is read small: it only lends a body
        position, and the setting of the operator says how small.
        """

        connector_id, engine_id, cloud = self._connector(connector_id)
        prompt = (
            f"{POSE_CELL_PROMPT}. {IDENTITY_SENTENCE} {POSE_SENTENCE} "
            f"{DEFAULT_BACKGROUND}"
        ).strip()
        return [
            JobSubmitRequest(
                tool_id=TOOL_ID,
                connector_id=connector_id,
                capability="edit",
                prompt=prompt,
                engine_id=engine_id,
                references=[source, reference],
                speed_lora=speed_lora and not cloud,
                offbox_consent=offbox_consent,
            )
            for reference, _label in poses
        ]

    def _build_requests(
        self,
        source: ReferenceInput,
        standard: CardStandardRecord,
        speed_lora: bool,
        connector_id: str = "",
        offbox_consent: bool = False,
    ) -> list[JobSubmitRequest]:
        """The pose requests of a card, ready to be taken."""

        connector_id, engine_id, cloud = self._connector(connector_id)
        requests: list[JobSubmitRequest] = []
        if standard.mode == "single":
            parts = "; ".join(
                f"{cell.label}: {cell.prompt}" for cell in standard.cells
            )
            prompt = (
                f"A character reference sheet arranged as a {standard.layout} grid of "
                f"the same person: {parts}. {standard.background}"
            ).strip()
            requests.append(
                JobSubmitRequest(
                    tool_id=TOOL_ID,
                    connector_id=connector_id,
                    capability="edit",
                    prompt=prompt,
                    engine_id=engine_id,
                    references=[source],
                    speed_lora=speed_lora and not cloud,
                    offbox_consent=offbox_consent,
                )
            )
            return requests
        for cell in standard.cells:
            prompt = f"{cell.prompt}. {standard.background}".strip()
            requests.append(
                JobSubmitRequest(
                    tool_id=TOOL_ID,
                    connector_id=connector_id,
                    capability="edit",
                    prompt=prompt,
                    engine_id=engine_id,
                    references=[source],
                    speed_lora=speed_lora and not cloud,
                    offbox_consent=offbox_consent,
                )
            )
        return requests

    async def cancel(self, card_id: str) -> CardRun:
        """Ask a card to stop.

        Every pose stops: the ones that wait leave the queue at once, and
        the one that runs is stopped where it is.
        """

        run = self._runs.get(card_id)
        if run is None:
            raise StudioMacError(
                "not_found",
                f"That reference card is not known on {host.device_phrase()}.",
                status=404,
            )
        if run.state in FINISHED_CARD_STATES:
            raise StudioMacError(
                "invalid_state", friendly_message("invalid_state"), status=409
            )
        run.cancel_event.set()
        for job_id in run.cell_job_ids:
            try:
                await self._runner.cancel(job_id)
            except StudioMacError:
                pass
        return run

    def _paint_queue(self, run: CardRun) -> None:
        """The place of the card in the queue, and how long it may wait."""

        snapshot = self._jobs.queue_snapshot()
        first = run.cell_job_ids[0] if run.cell_job_ids else ""
        run.queue_position = snapshot.positions.get(first)
        run.eta_s = snapshot.etas.get(first)
        self._paint_estimate(run)

    def _paint_estimate(self, run: CardRun) -> None:
        """How long one pose takes, and how much of the card is left.

        A pose is an edit with one picture, so the estimate of this Mac for
        that kind of render is the estimate of a pose. A card made in one
        picture is an edit with two: the sheet of poses and the person.
        """

        pictures = 2 if run.mode == "sheet" else 1
        value = estimates.estimate(
            self._db,
            {
                "capability": "edit",
                "engine_id": "edit",
                "references": [{"job_id": "source"} for _ in range(pictures)],
                "speed_lora": run.speed_lora,
            },
        )
        run.per_pose_s = value["estimate_s"]
        run.remaining_s = max(0, run.total - run.done) * value["estimate_s"]

    # -- running one card --------------------------------------------------

    async def _run(self, run: CardRun) -> None:
        try:
            await self._await_jobs(run)
            if run.mode in ("single", "sheet"):
                run.done = 1
                run.job_id = run.cell_job_ids[0] if run.cell_job_ids else None
            else:
                run.state = "composing"
                run.job_id = self._compose(run)
            run.state = "completed"
        except CardCancelled:
            run.state = "cancelled"
        except asyncio.CancelledError:
            run.state = "cancelled"
            raise
        except StudioMacError as exc:
            run.state = "failed"
            run.error = ErrorBody(code=exc.code, message=exc.message)
        except Exception as exc:  # noqa: BLE001 - a card never breaks the product
            LOGGER.error("card failed: %s", sanitize_exception(exc))
            run.state = "failed"
            run.error = ErrorBody(
                code="internal_error", message=friendly_message("internal_error")
            )
        finally:
            run.current_job_id = None
        # A card that will never be put together stops the poses that are
        # still going: a pose of such a card is not worth paying for. The
        # product stopping is not that: the poses stay as they are, and
        # the card is found again after a restart.
        if run.state in ("failed", "cancelled"):
            await self._stop_poses(run)

    async def _stop_poses(self, run: CardRun) -> None:
        """A card that is over stops the poses that are still going: a pose
        of a card that will never be put together is not worth paying for."""

        for job_id in run.cell_job_ids:
            record = self._jobs.get(job_id)
            if record is None or record.state in (
                JobState.COMPLETED, JobState.FAILED, JobState.CANCELLED
            ):
                continue
            try:
                await self._runner.cancel(job_id)
            except StudioMacError:
                pass

    async def _await_jobs(self, run: CardRun) -> None:
        """Wait for every pose of the card to end, without blocking the loop."""

        while True:
            self._check_cancelled(run)
            done = 0
            for job_id in run.cell_job_ids:
                record = self._jobs.get(job_id)
                if record is None:
                    raise StudioMacError(
                        "job_not_found", friendly_message("job_not_found"), status=404
                    )
                if record.state is JobState.CANCELLED:
                    raise CardCancelled()
                if record.state is JobState.FAILED:
                    code = record.error_code or "internal_error"
                    raise StudioMacError(
                        code,
                        record.error_message or friendly_message(code),
                        status=409,
                    )
                if record.state is JobState.COMPLETED:
                    done += 1
                elif record.state in (JobState.SUBMITTED, JobState.RUNNING):
                    run.current_job_id = job_id
                    # The card is under way: a pose is being made.
                    run.state = "running"
            run.done = done
            self._paint_queue(run)
            if done >= len(run.cell_job_ids):
                return
            await asyncio.sleep(POLL_INTERVAL_S)

    async def restore(self) -> None:
        """Find the cards that were running when the product stopped.

        The poses of a card are found in the queue, under the id of the
        card. A card whose sheet was already laid out is left alone: the
        sheet is made once. A card made in one picture keeps its sheet
        in the group of the sheet, and it is found there.

        A card on a cloud service has no place in the queue, but its poses
        are found there too: they carry the id of the card they belong to
        and their place in it. A card that was not taken whole - this Mac
        stopped while it was being taken - is not taken again: the poses
        that were taken are stopped, and the ones that were not are never
        sent.
        """

        for group_id in self._jobs.list_queue_groups():
            if group_id.endswith(SHEET_GROUP_SUFFIX):
                self._restore_sheet(group_id)
                continue
            if group_id in self._runs:
                continue
            poses = self._jobs.list_queue_group(group_id)
            if not poses:
                continue
            if self._jobs.list_queue_group(group_id + SHEET_GROUP_SUFFIX):
                continue
            request = poses[0].request or {}
            standard_id = str(request.get("standard_id") or "")
            kind = str(request.get("kind") or "template")
            standard = (
                self._standards.get(standard_id) if standard_id else None
            )
            try:
                total = int(request.get("card_total") or 0)
            except (TypeError, ValueError):
                total = 0
            # A card that says how many poses it has was written by a
            # Mac that kept the way it was made: it is read from itself.
            written = total > 0
            if not written:
                # A card made before the way of making it was kept says
                # nothing about it: the standard of the card says.
                if kind not in ("poses", "sheet") and standard is None:
                    continue
                total = len(poses)
            ordered = _ordered_poses(poses)
            labels = [
                str((pose.request or {}).get("cell_label") or "") for pose in ordered
            ]
            layout = str(request.get("layout") or "")
            if kind != "poses" and standard is not None:
                layout = layout or standard.layout
                labels = labels or [cell.label for cell in standard.cells]
            mode = str(request.get("mode") or "")
            if not mode:
                mode = standard.mode if standard is not None else "per_pose"
            run = CardRun(
                card_id=group_id,
                standard_id=standard_id,
                total=total,
                layout=layout or "2x2",
                labels=labels,
                name=str(request.get("name") or ""),
                mode=mode,
                speed_lora=estimates.speed_lora_of(poses[0].request or {}),
                # The service that drew the poses draws the sheet too.
                connector_id=poses[0].connector_id,
            )
            run.cell_job_ids = [pose.job_id for pose in ordered]
            run.done = sum(
                1 for pose in ordered if pose.state is JobState.COMPLETED
            )
            self._runs[group_id] = run
            self._paint_queue(run)
            if written and not _membership_is_complete(ordered, total):
                # The card was not taken whole: the poses that were taken
                # are stopped, and the ones that were not are never sent.
                run.state = "failed"
                run.error = ErrorBody(
                    code="invalid_state",
                    message=(
                        "This Mac stopped before every pose of the card was sent."
                    ),
                )
                await self._stop_poses(run)
                continue
            run.task = asyncio.create_task(self._run(run))

    def _restore_sheet(self, group_id: str) -> None:
        """The card of a sheet that was running when the product stopped.

        A card made in one picture keeps its render in the group of the
        sheet: that render is the sheet of the card. The sheet of a card
        made of pose pictures is not found here: it says nothing about
        the way the card was made.
        """

        card_id = group_id[: -len(SHEET_GROUP_SUFFIX)]
        if card_id in self._runs:
            return
        sheets = self._jobs.list_queue_group(group_id)
        if not sheets:
            return
        request = sheets[0].request or {}
        if str(request.get("kind") or "") != "sheet":
            return
        if str(request.get("mode") or "") not in CARD_MODES:
            return
        run = CardRun(
            card_id=card_id,
            standard_id="",
            total=1,
            layout=str(request.get("layout") or SHEET_LAYOUT),
            labels=["Sheet"],
            name=str(request.get("name") or ""),
            mode="sheet",
            speed_lora=estimates.speed_lora_of(request),
        )
        run.cell_job_ids = [sheet.job_id for sheet in sheets]
        self._runs[card_id] = run
        self._paint_queue(run)
        run.task = asyncio.create_task(self._run(run))

    @staticmethod
    def _check_cancelled(run: CardRun) -> None:
        if run.cancel_event.is_set():
            raise CardCancelled()

    def default_engine(self) -> str:
        """The engine a card is drawn with on this Mac."""

        return self._local_or_fail()[1]

    @staticmethod
    def _is_cloud(spec: Any) -> bool:
        """Whether a service is off this box."""

        return spec.kind is not ConnectorKind.LOCAL

    def _local_connector(self) -> tuple[str, str, bool] | None:
        """This Mac's own picture service, when it has one that may edit."""

        for spec in self._registry.public_specs():
            if spec.kind is not ConnectorKind.LOCAL:
                continue
            # A service of this Mac that is off or not set up does not
            # stand in the way of a cloud service that can draw the card.
            if not (spec.enabled and spec.configured):
                continue
            for capability in canonical_capabilities(spec):
                if capability.id != "edit":
                    continue
                engine_id = "edit"
                for engine in capability.engines:
                    if engine.id == "edit":
                        engine_id = engine.id
                        break
                return spec.id, engine_id, self._is_cloud(spec)
        return None

    def _edit_engine(self, spec: Any, capability: Any) -> str | None:
        """The engine a card is drawn with on one service: "edit" when it
        has one, else its first engine the operator shows in Settings.
        None when Settings hides every engine of it."""

        engines = [engine.id for engine in capability.engines]
        shown = self._registry.visible_engines(spec.id)
        if shown is not None and engines:
            engines = [engine for engine in engines if engine in shown]
            if not engines:
                return None
        return "edit" if "edit" in engines or not engines else engines[0]

    def _local_or_fail(self) -> tuple[str, str, bool]:
        """This Mac's own picture service. It has to be there."""

        found = self._local_connector()
        if found is None:
            raise StudioMacError(
                "connector_not_configured",
                friendly_message("connector_not_configured"),
                status=409,
                field="connector_id",
            )
        return found

    def _connector(self, wanted: str = "") -> tuple[str, str, bool]:
        """The connector that draws the poses, the engine to use, and
        whether the service is off this box.

        A named one must be a service that is set up, on, and able to
        edit: this Mac's own picture service or a cloud service. With
        none named, this Mac's own picture service draws them; when this
        Mac has none, the first cloud service that may edit does.
        """

        wanted = str(wanted or "").strip()
        if wanted:
            for spec in self._registry.public_specs():
                if spec.id != wanted:
                    continue
                if not (spec.enabled and spec.configured):
                    break
                for capability in canonical_capabilities(spec):
                    if capability.id != "edit":
                        continue
                    engine_id = self._edit_engine(spec, capability)
                    if engine_id is None:
                        break
                    return spec.id, engine_id, self._is_cloud(spec)
                break
            raise StudioMacError(
                "invalid_request",
                "That service cannot draw a reference card.",
                status=422,
                field="connector_id",
            )
        local = self._local_connector()
        if local is not None:
            return local
        # This Mac has no picture service of its own: the first cloud
        # service that may edit draws the card.
        for spec in self._registry.public_specs():
            if not (spec.enabled and spec.configured):
                continue
            for capability in canonical_capabilities(spec):
                if capability.id != "edit":
                    continue
                engine_id = self._edit_engine(spec, capability)
                if engine_id is None:
                    continue
                return spec.id, engine_id, self._is_cloud(spec)
        raise StudioMacError(
            "connector_not_configured",
            friendly_message("connector_not_configured"),
            status=409,
            field="connector_id",
        )

    # -- the sheet ---------------------------------------------------------

    def _compose(
        self,
        run: CardRun,
    ) -> str:
        """Lay the poses out on one sheet and keep it as a gallery picture.

        The sheet is made once: a card that is picked up again after a
        restart finds the sheet it already has. The sheet says which
        card it is and how it was laid out, so that a sheet which is
        picked again later is cut the way it was made.
        """

        sheet_group = run.card_id + SHEET_GROUP_SUFFIX
        existing = self._jobs.list_queue_group(sheet_group)
        if existing:
            return existing[0].job_id

        poses: list[tuple[str, Path]] = []
        for index, job_id in enumerate(run.cell_job_ids):
            artifacts = self._artifacts.list_for_job(job_id)
            if not artifacts:
                raise StudioMacError(
                    "artifact_not_found",
                    friendly_message("artifact_not_found"),
                    status=404,
                )
            path = self._artifacts.resolve_read_path(artifacts[0])
            if not path.is_file():
                raise StudioMacError(
                    "artifact_not_found",
                    friendly_message("artifact_not_found"),
                    status=404,
                )
            label = run.labels[index] if index < len(run.labels) else ""
            poses.append((label, path))

        # The finished poses already recorded which service drew them.
        # Laying local files out needs no provider, so a later visibility
        # choice must not reject the restored card.
        connector_id = run.connector_id
        job_id = uuid.uuid4().hex
        job_dir = self._settings.artifacts_root / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        temporary = job_dir / ".incoming-card"
        _width, _height, cells = compose_grid(poses, run.layout, temporary)

        now = self._clock()
        record = JobRecord(
            job_id=job_id,
            tool_id=TOOL_ID,
            capability="edit",
            connector_id=connector_id,
            connector_kind=ConnectorKind.LOCAL,
            media_type=MediaType.IMAGE,
            state=JobState.COMPLETED,
            external_id=None,
            request={
                "tool": TOOL_ID,
                "standard_id": run.standard_id,
                "name": run.name,
                "layout": run.layout,
                # Where every pose stands on the sheet: a sheet that is
                # cut into poses again is cut where the poses were put.
                "cells": cells,
                "references": [{"job_id": cell_id} for cell_id in run.cell_job_ids],
            },
            result=None,
            created_at=now,
            updated_at=now,
            completed_at=now,
            error_code=None,
            error_message=None,
            parent_job_id=run.cell_job_ids[0] if run.cell_job_ids else None,
            hidden_private=(
                self._runner.private_carries_to_edits()
                and any(
                    cell is not None and cell.hidden_private
                    for cell in (self._jobs.get(cell_id) for cell_id in run.cell_job_ids)
                )
            ),
            privacy="private",
            offbox_consent_at=None,
            cancel_requested=False,
            queue_group_id=sheet_group,
            queue_group_order=0,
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
        return job_id


def compose_grid(
    poses: Sequence[tuple[str, Path]],
    layout: str,
    destination: Path,
) -> tuple[int, int, list[list[int]]]:
    """Lay the pose pictures out on a white sheet, with a label under each.

    Every pose is resized to the size of the first one, so the sheet is a
    tidy grid. The gap between two poses is GUTTER_PX pixels.

    The place of every pose on the sheet is given back with it: the
    cells of the sheet. A sheet that is cut into poses again is cut
    where its poses were put, so that no gutter and no label comes into
    a pose.
    """

    from PIL import Image, ImageDraw, ImageFont

    columns = columns_of(layout)
    rows = max(1, math.ceil(len(poses) / columns))
    pictures: list[tuple[str, Any]] = []
    for label, path in poses:
        with Image.open(path) as opened:
            pictures.append((label, opened.convert("RGB")))
    if not pictures:
        raise StudioMacError(
            "internal_error", "There was nothing to put on the card.", status=500
        )
    cell_width, cell_height = pictures[0][1].size
    # The label grows with the picture so it stays readable on a full-size card.
    label_height = max(LABEL_HEIGHT_PX, cell_height // 16)
    width = columns * cell_width + (columns - 1) * GUTTER_PX
    height = rows * (cell_height + label_height) + (rows - 1) * GUTTER_PX
    sheet = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=max(12, label_height * 3 // 5))
    cells: list[list[int]] = []
    for index, (label, picture) in enumerate(pictures):
        column = index % columns
        row = index // columns
        x = column * (cell_width + GUTTER_PX)
        y = row * (cell_height + label_height + GUTTER_PX)
        if picture.size != (cell_width, cell_height):
            picture = picture.resize((cell_width, cell_height))
        sheet.paste(picture, (x, y))
        draw.text((x + cell_width // 2, y + cell_height + label_height // 2), label,
                  fill="black", font=font, anchor="mm")
        cells.append([x, y, cell_width, cell_height])
    destination.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(destination, format="PNG")
    return width, height, cells


# --------------------------------------------------------------------------
# the application
# --------------------------------------------------------------------------


def ensure_card_state(app: Any) -> CardStandardsRepository:
    """The card state of this application: the standards and the cards."""

    if getattr(app.state, "standards", None) is None:
        app.state.standards = CardStandardsRepository(app.state.db)
    if getattr(app.state, "cards", None) is None:
        app.state.cards = {}
    return app.state.standards


def engine_for(app: Any) -> CardEngine:
    """The card engine of this application, made once."""

    standards = ensure_card_state(app)
    engine = getattr(app.state, "card_engine", None)
    if engine is None:
        engine = CardEngine(
            db=app.state.db,
            settings=app.state.settings,
            registry=app.state.registry,
            jobs=app.state.jobs,
            artifacts=app.state.artifacts,
            assets=app.state.assets,
            runner=app.state.runner,
            standards=standards,
            runs=app.state.cards,
        )
        app.state.card_engine = engine
    return engine


def source_reference(app: Any, source: Any) -> ReferenceInput:
    """The picture a card is made from: a gallery picture or a library one."""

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
        "Choose the picture the card is made from.",
        status=400,
        field="source",
    )
