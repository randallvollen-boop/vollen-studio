"""The pictures that stand for the things the operator keeps.

A prompt is a shelf of wording. The poses in words and the expressions
are libraries of wording too. Any of them may have a picture beside it,
so that the library can be read as a grid of pictures instead of a list
of names. The picture of a thing is its *cover*.

The rules of the tool live here, and nowhere else:

* the engine the picture is made with - the rule of the Make pose
  picture, taken to the picture that may be made from words: the Klein
  engine when its files are on this Mac, and the Turbo engine of the
  Qwen model otherwise. The operator may name an engine for one picture
  of their own; the sweep always rides the rule;
* the size of the picture - the small portrait for a prompt and for a
  pose in words, the small square for an expression;
* the words that go into the prompt - the operator's own words, as they
  are, with no Advisor in between and a seed this Mac picks at random;
* the sweep - one job at a time, only while the queue of the studio is
  empty, and never in front of a picture the operator asked for.

A cover picture is made by ONE job, and the job is tagged: when it
finishes, its picture becomes the cover of its thing. One job sets one
cover, and a cover that was set by hand is never replaced behind the
operator's back.

The sweep is low priority. It waits for the queue to be empty, it makes
one picture at a time, and it stops when every thing has a picture or
when the operator stops it. It comes back after a restart only when it
was running when the Mac stopped.

Every kind of thing is told apart by two names: the kind itself
(``prompt``, ``word_pose``, ``expression``) and the id of the thing
inside that kind. A target of the sweep is the two of them in one
string: the id of a saved prompt on its own, because that is how the
older sweeps wrote them down, and the kind and the id with a colon
between them for everything else.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Sequence

from studio_mac.db import transaction
from studio_mac.errors import StudioMacError, friendly_message, sanitize_exception
from studio_mac.logging_setup import get_logger
from studio_mac.models import JobState, JobSubmitRequest, MediaType
from studio_mac.pose_maker import (
    engine_by_id,
    engine_is_available,
    local_connector_id,
    mannequin_picture_prompt,
)
from studio_mac.sizes import size_of

LOGGER = get_logger("studio_mac.covers")

#: The kinds of thing that may have a picture. The order is the order
#: the sweep takes them in.
COVER_KIND_PROMPT = "prompt"
COVER_KIND_WORD_POSE = "word_pose"
COVER_KIND_EXPRESSION = "expression"

COVER_KINDS: tuple[str, ...] = (
    COVER_KIND_PROMPT,
    COVER_KIND_WORD_POSE,
    COVER_KIND_EXPRESSION,
)

#: The tool the picture service records a cover picture under. One tool
#: for every kind, so that the pictures of one kind are told apart from
#: the pictures of another, and so that they are all kept out of the
#: gallery.
COVER_TOOL_IDS: dict[str, str] = {
    COVER_KIND_PROMPT: "prompt-cover",
    COVER_KIND_WORD_POSE: "word-pose-cover",
    COVER_KIND_EXPRESSION: "expression-cover",
}

#: The tool of the saved prompts, the one the older builds wrote down.
PROMPT_COVER_TOOL_ID = COVER_TOOL_IDS[COVER_KIND_PROMPT]

#: The tool of the poses in words.
WORD_POSE_COVER_TOOL_ID = COVER_TOOL_IDS[COVER_KIND_WORD_POSE]

#: The tool of the expressions.
EXPRESSION_COVER_TOOL_ID = COVER_TOOL_IDS[COVER_KIND_EXPRESSION]

#: Every tool a cover picture may be made under.
COVER_TOOL_ID_SET: frozenset[str] = frozenset(COVER_TOOL_IDS.values())

#: The engine a cover picture rides when this Mac holds the Klein files.
COVER_ENGINE_KLEIN = "klein"

#: The engine a cover picture rides otherwise: the Turbo engine of the
#: Qwen model, the sibling of the engine that edits.
COVER_ENGINE_TURBO = "turbo"

#: The size of a prompt picture and of a pose picture: a small portrait,
#: always.
COVER_SIZE_SHAPE = "portrait"
COVER_SIZE_TIER = "small"

#: The size of an expression picture: the small square, the one of the
#: small tier that is closest to a square.
EXPRESSION_SIZE_SHAPE = "square"
EXPRESSION_SIZE_TIER = "small"

#: How long the sweep waits between two looks at the queue of the studio.
QUEUE_WAIT_S = 1.0

#: How long the sweep waits between two looks at the job it made.
JOB_WAIT_S = 1.0

#: The mark in the result of a job that says that its picture is the
#: cover of its thing.
COVER_SAVED_KEY = "cover_saved"

#: The states a sweep may be in.
RUN_STATES = ("running", "stopped", "finished")

#: The words that go into the picture of an expression: a plain clay
#: head, and the expression the operator wrote.
EXPRESSION_PICTURE_WORDS = (
    "A plain matte grey clay sculpture of a human head and shoulders, front "
    "view. No realistic skin, no hair colour, no identity. "
    "A plain light studio background, even soft light."
)


def utc_now() -> datetime:
    """The clock the sweep and the rows it writes share."""

    return datetime.now(timezone.utc)


def _stamp(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def _moment(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


# --------------------------------------------------------------------------
# the names of the things
# --------------------------------------------------------------------------


def encode_target(kind: str, item_id: str) -> str:
    """The one name a target of the sweep is written down under.

    The id of a saved prompt is the name on its own: that is how the
    older sweeps wrote it down, and those sweeps are still read. Every
    other kind carries its kind with it, so that two things of two
    kinds never share a name.
    """

    text = str(item_id or "")
    if kind == COVER_KIND_PROMPT:
        return text
    return f"{kind}:{text}"


def cover_kind_of(target: str) -> str:
    """The kind a target belongs to.

    A plain id is the id of a saved prompt: that is how the older
    sweeps wrote it down.
    """

    text = str(target or "")
    head, sep, _tail = text.partition(":")
    if sep and head in COVER_TOOL_IDS:
        return head
    return COVER_KIND_PROMPT


def cover_item_id(target: str) -> str:
    """The id of the thing a target names."""

    text = str(target or "")
    head, sep, tail = text.partition(":")
    if sep and head in COVER_TOOL_IDS:
        return tail
    return text


def run_kinds(targets: Sequence[str]) -> list[str]:
    """The kinds a sweep took on, in the order they were taken on."""

    found: list[str] = []
    for target in targets:
        kind = cover_kind_of(target)
        if kind not in found:
            found.append(kind)
    return found


# --------------------------------------------------------------------------
# the things themselves
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class CoverItem:
    """One thing that may have a picture.

    A saved prompt, a pose in words or an expression. The words are the
    operator's own, as they stand in the library.
    """

    kind: str
    item_id: str
    label: str
    words: str


def as_cover_item(item: Any) -> CoverItem:
    """One thing that may have a picture, whatever shape it comes in.

    A saved prompt is read from the row of the presets table; the other
    kinds are already a CoverItem.
    """

    if isinstance(item, CoverItem):
        return item
    return CoverItem(
        kind=COVER_KIND_PROMPT,
        item_id=str(getattr(item, "preset_id", "") or ""),
        label=str(getattr(item, "name", "") or ""),
        words=str(getattr(item, "prompt", "") or ""),
    )


def cover_words(item: Any) -> str:
    """The words that go into the picture of one thing."""

    if item is None:
        return ""
    if isinstance(item, CoverItem):
        return item.words
    return str(getattr(item, "prompt", "") or "")


def prompt_items(presets: Any) -> list[CoverItem]:
    """The saved prompts of this Mac, as things that may have a picture."""

    return [
        CoverItem(
            kind=COVER_KIND_PROMPT,
            item_id=str(record.preset_id),
            label=str(getattr(record, "name", "") or ""),
            words=str(getattr(record, "prompt", "") or ""),
        )
        for record in presets.list()
    ]


def prompt_item(presets: Any, item_id: str) -> CoverItem | None:
    """One saved prompt, as a thing that may have a picture."""

    record = presets.get(item_id)
    if record is None:
        return None
    return CoverItem(
        kind=COVER_KIND_PROMPT,
        item_id=str(record.preset_id),
        label=str(getattr(record, "name", "") or ""),
        words=str(getattr(record, "prompt", "") or ""),
    )


def word_library_items(kind: str, preferences: Any) -> list[CoverItem]:
    """The poses in words or the expressions of the operator.

    The two libraries live in the preferences, and the preferences are
    the only place they are kept.
    """

    if kind == COVER_KIND_WORD_POSE:
        stored = getattr(preferences, "word_poses", None)
    else:
        stored = getattr(preferences, "expressions", None)
    entries = getattr(stored, "items", None) or []
    return [
        CoverItem(
            kind=kind,
            item_id=str(entry.id),
            label=str(getattr(entry, "label", "") or ""),
            words=str(getattr(entry, "phrase", "") or ""),
        )
        for entry in entries
    ]


def word_library_item(kind: str, preferences: Any, item_id: str) -> CoverItem | None:
    """One pose in words or one expression of the operator."""

    for item in word_library_items(kind, preferences):
        if item.item_id == str(item_id):
            return item
    return None


# --------------------------------------------------------------------------
# where the pictures are kept
# --------------------------------------------------------------------------


class PresetCoverStore:
    """The pictures of the saved prompts.

    They are the two columns of the presets table: the job that made
    the picture, and the picture of that job. A picture that is taken
    away with its job takes the cover of the prompt with it.
    """

    def __init__(self, presets: Any) -> None:
        self._presets = presets

    def get(self, item_id: str) -> tuple[str | None, str | None] | None:
        """The picture that stands for this prompt, or None when there
        is no such prompt."""

        record = self._presets.get(item_id)
        if record is None:
            return None
        return (record.cover_job_id, record.cover_artifact_id)

    def set(self, item_id: str, *, job_id: str, artifact_id: str) -> bool:
        self._presets.set_cover(item_id, job_id=job_id, artifact_id=artifact_id)
        return True

    def compare_and_set(
        self,
        item_id: str,
        *,
        expected_job_id: str | None,
        expected_artifact_id: str | None,
        job_id: str,
        artifact_id: str,
    ) -> bool:
        return self._presets.compare_and_set_cover(
            item_id,
            expected_job_id=expected_job_id,
            expected_artifact_id=expected_artifact_id,
            job_id=job_id,
            artifact_id=artifact_id,
        )

    def clear(self, item_id: str) -> bool:
        return self._presets.clear_cover(item_id)

    def clear_for_job(self, job_id: str) -> int:
        return self._presets.clear_cover_for_job(job_id)


class LinkCoverStore:
    """The pictures of the things that live in the preferences.

    The poses in words and the expressions are not rows of a table: they
    are a list in the preferences. Their pictures are kept here, one row
    for each thing, and a thing that is not in the library any more has
    no picture.
    """

    def __init__(self, conn: sqlite3.Connection, kind: str, exists: Callable[[str], bool]) -> None:
        self._conn = conn
        self._kind = kind
        self._exists = exists

    def get(self, item_id: str) -> tuple[str | None, str | None] | None:
        """The picture that stands for this thing, or None when there is
        no such thing."""

        if not self._exists(str(item_id)):
            return None
        row = self._conn.execute(
            "SELECT job_id, artifact_id FROM cover_links "
            "WHERE kind = ? AND item_id = ?",
            (self._kind, str(item_id)),
        ).fetchone()
        if row is None:
            return (None, None)
        return (str(row["job_id"]), str(row["artifact_id"]))

    def set(self, item_id: str, *, job_id: str, artifact_id: str) -> bool:
        if not self._exists(str(item_id)):
            return False
        now = _stamp(utc_now())
        self._conn.execute(
            "INSERT INTO cover_links (kind, item_id, job_id, artifact_id,"
            " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(kind, item_id) DO UPDATE SET job_id = excluded.job_id,"
            " artifact_id = excluded.artifact_id, updated_at = excluded.updated_at",
            (
                self._kind,
                str(item_id),
                str(job_id),
                str(artifact_id),
                now,
                now,
            ),
        )
        return True

    def compare_and_set(
        self,
        item_id: str,
        *,
        expected_job_id: str | None,
        expected_artifact_id: str | None,
        job_id: str,
        artifact_id: str,
    ) -> bool:
        if not self._exists(str(item_id)):
            return False
        if expected_job_id is None and expected_artifact_id is None:
            # Nothing stands for it now: the picture takes its place, and
            # only while nothing else has taken it in the meantime.
            cursor = self._conn.execute(
                "UPDATE cover_links SET job_id = ?, artifact_id = ?, updated_at = ? "
                "WHERE kind = ? AND item_id = ? AND job_id IS NULL AND artifact_id IS NULL",
                (
                    str(job_id),
                    str(artifact_id),
                    _stamp(utc_now()),
                    self._kind,
                    str(item_id),
                ),
            )
            if cursor.rowcount > 0:
                return True
            # The thing had no row at all: the picture is written now, and
            # it does not replace a picture that another job set in the
            # meantime.
            now = _stamp(utc_now())
            cursor = self._conn.execute(
                "INSERT INTO cover_links (kind, item_id, job_id, artifact_id,"
                " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(kind, item_id) DO NOTHING",
                (
                    self._kind,
                    str(item_id),
                    str(job_id),
                    str(artifact_id),
                    now,
                    now,
                ),
            )
            return cursor.rowcount > 0
        cursor = self._conn.execute(
            "UPDATE cover_links SET job_id = ?, artifact_id = ?, updated_at = ? "
            "WHERE kind = ? AND item_id = ? AND job_id IS ? AND artifact_id IS ?",
            (
                str(job_id),
                str(artifact_id),
                _stamp(utc_now()),
                self._kind,
                str(item_id),
                expected_job_id,
                expected_artifact_id,
            ),
        )
        return cursor.rowcount > 0

    def clear(self, item_id: str) -> bool:
        cursor = self._conn.execute(
            "DELETE FROM cover_links WHERE kind = ? AND item_id = ?",
            (self._kind, str(item_id)),
        )
        return cursor.rowcount > 0

    def clear_for_job(self, job_id: str) -> int:
        cursor = self._conn.execute(
            "DELETE FROM cover_links WHERE job_id = ?", (str(job_id),)
        )
        return cursor.rowcount

    def clear_all(self) -> int:
        """Take away every picture of this kind (after a purge)."""

        cursor = self._conn.execute(
            "DELETE FROM cover_links WHERE kind = ?", (self._kind,)
        )
        return cursor.rowcount


def prune_cover_links(conn: sqlite3.Connection, kind: str, item_ids: Sequence[str]) -> int:
    """Take away the pictures of the things that are not in the library.

    A thing that is deleted has no picture any more, and a thing that
    keeps its id keeps its picture: the id is what the picture is
    written down under.
    """

    keep = [str(item) for item in item_ids]
    if keep:
        marks = ", ".join("?" for _ in keep)
        cursor = conn.execute(
            f"DELETE FROM cover_links WHERE kind = ? AND item_id NOT IN ({marks})",
            (kind, *keep),
        )
    else:
        cursor = conn.execute(
            "DELETE FROM cover_links WHERE kind = ?", (kind,)
        )
    return cursor.rowcount


# --------------------------------------------------------------------------
# the kinds of thing
# --------------------------------------------------------------------------


@dataclass
class CoverKind:
    """What one kind of thing is and where its pictures are kept."""

    kind: str
    tool_id: str
    store: Any
    #: Every thing of this kind, in the order of the library.
    items: Callable[[], list[CoverItem]]
    #: One thing of this kind, or None when there is no such thing.
    item: Callable[[str], CoverItem | None]
    #: The size of the pictures of this kind.
    size: tuple[int, int]
    #: The words that go into the picture of one thing.
    prompt_of: Callable[[CoverItem], str] = field(
        default=lambda item: item.words
    )


def default_kinds(presets: Any) -> dict[str, CoverKind]:
    """The kinds this Mac knows when nothing else is said.

    Only the saved prompts: the other kinds live in the preferences,
    and a Mac that does not know them simply has no pictures of them.
    """

    if presets is None:
        return {}
    return {
        COVER_KIND_PROMPT: CoverKind(
            kind=COVER_KIND_PROMPT,
            tool_id=COVER_TOOL_IDS[COVER_KIND_PROMPT],
            store=PresetCoverStore(presets),
            items=lambda: prompt_items(presets),
            item=lambda item_id: prompt_item(presets, item_id),
            size=cover_size(),
        )
    }


def build_kinds(
    *,
    presets: Any,
    conn: sqlite3.Connection,
    preferences: Callable[[], Any],
) -> dict[str, CoverKind]:
    """Every kind of thing this Mac keeps a picture for.

    The saved prompts keep their picture in the presets table; the poses
    in words and the expressions keep theirs in the links table, because
    they live in the preferences.
    """

    kinds = default_kinds(presets)

    def preferences_of() -> Any:
        try:
            return preferences()
        except Exception:  # noqa: BLE001 - the shipped list stands in
            return None

    def word_kind(kind: str, shape: str, tier: str, prompt_of) -> CoverKind:
        def exists(item_id: str) -> bool:
            return word_library_item(kind, preferences_of(), item_id) is not None

        return CoverKind(
            kind=kind,
            tool_id=COVER_TOOL_IDS[kind],
            store=LinkCoverStore(conn, kind, exists),
            items=lambda: word_library_items(kind, preferences_of()),
            item=lambda item_id: word_library_item(kind, preferences_of(), item_id),
            size=cover_size(shape, tier),
            prompt_of=prompt_of,
        )

    kinds[COVER_KIND_WORD_POSE] = word_kind(
        COVER_KIND_WORD_POSE,
        COVER_SIZE_SHAPE,
        COVER_SIZE_TIER,
        lambda item: mannequin_picture_prompt(item.words),
    )
    kinds[COVER_KIND_EXPRESSION] = word_kind(
        COVER_KIND_EXPRESSION,
        EXPRESSION_SIZE_SHAPE,
        EXPRESSION_SIZE_TIER,
        lambda item: (
            f"{EXPRESSION_PICTURE_WORDS} The expression is: {item.words}."
        ),
    )
    return kinds


# --------------------------------------------------------------------------
# the settings of the tool
# --------------------------------------------------------------------------


def cover_size(
    shape: str = COVER_SIZE_SHAPE, tier: str = COVER_SIZE_TIER
) -> tuple[int, int]:
    """The size of a cover picture.

    A cover picture stands for words on a shelf. It is small, because it
    is a sign and not a picture to keep.
    """

    size = size_of(shape, tier) or (448, 576)
    return int(size[0]), int(size[1])


def t2i_engines(registry: Any) -> list[Any]:
    """The local engines that may draw a picture from words.

    The registry is the only authority: an engine that is not published
    here is not on this Mac, and an engine that may not run here is not
    one this tool may use.
    """

    found: list[Any] = []
    try:
        spec = registry.spec(local_connector_id(registry))
    except StudioMacError:
        return found
    for capability in spec.capabilities:
        if capability.id != "t2i":
            continue
        found.extend(capability.engines)
    return found


def cover_engine(registry: Any) -> str | None:
    """The engine a cover picture is made with.

    The rule of the Make pose picture is the rule here too: the Klein
    engine when its files are on this Mac. A cover picture is a picture
    made from words, so it needs an engine that may draw from words: the
    Turbo engine of the Qwen model takes the place of the Klein engine
    when the Klein files are not here. No third engine is picked: the
    rule names these two.
    """

    ids = [
        str(getattr(engine, "id", ""))
        for engine in t2i_engines(registry)
        if engine_is_available(engine)
    ]
    if COVER_ENGINE_KLEIN in ids:
        return COVER_ENGINE_KLEIN
    if COVER_ENGINE_TURBO in ids:
        return COVER_ENGINE_TURBO
    return None


def chosen_cover_engine(registry: Any, engine_id: str | None) -> str:
    """The engine one cover picture is made with.

    Without a choice the rule of this Mac decides. A choice is checked
    against the engines this Mac really publishes: an engine that is not
    here is refused, and so is one that may not run here. A choice that
    is quietly ignored would be worse than a choice that is refused.
    """

    engines = t2i_engines(registry)
    if not engine_id:
        chosen = cover_engine(registry)
        if not chosen:
            raise StudioMacError(
                "connector_unavailable",
                "This Mac has no engine that may draw a picture from words.",
                status=409,
                field="engine_id",
            )
        return chosen
    known = engine_by_id(engines, engine_id)
    if known is None:
        raise StudioMacError(
            "not_proven",
            "That engine is not known on this Mac.",
            status=422,
            field="engine_id",
        )
    if not engine_is_available(known):
        reason = getattr(known, "unavailable_reason", None)
        raise StudioMacError(
            "not_proven",
            str(reason) if reason else friendly_message("not_proven"),
            status=422,
            field="engine_id",
        )
    return str(getattr(known, "id", ""))


def build_cover_request(
    *,
    preset: Any = None,
    item: Any = None,
    engine_id: str,
    connector_id: str,
    tool_id: str = PROMPT_COVER_TOOL_ID,
    size: tuple[int, int] | None = None,
    prompt: str | None = None,
) -> JobSubmitRequest:
    """The job that makes the picture of one thing.

    The words are the operator's own, as they stand in the library:
    nothing is put in and nothing is taken out. The seed is left to
    this Mac, so that every picture is a new one. The Advisor does not
    see the words: it is never asked, and the picture is made of the
    words the operator wrote.
    """

    subject = item if item is not None else preset
    words = prompt if prompt is not None else cover_words(subject)
    width, height = size or cover_size()
    return JobSubmitRequest(
        tool_id=tool_id,
        connector_id=connector_id,
        capability="t2i",
        prompt=words,
        engine_id=engine_id,
        width=width,
        height=height,
        seed=None,
        references=[],
        speed_lora=None,
        offbox_consent=False,
    )


# --------------------------------------------------------------------------
# the picture that lands on the shelf
# --------------------------------------------------------------------------


def save_cover(store: Any, artifacts: Any, record: Any) -> bool:
    """The picture of a finished cover job becomes the cover of its thing.

    The job carries the thing it belongs to, and the job is the parent
    of the cover: a picture that is taken away with its job takes the
    cover with it.

    One job sets one cover: a job whose picture is already the cover
    changes nothing. A cover that was set by hand is left alone: the
    choice of the operator is not replaced by a picture that arrives
    later.
    """

    if store is None or artifacts is None:
        return False
    request = getattr(record, "request", None) or {}
    item_id = str(request.get("cover_item_id") or request.get("preset_id") or "")
    if not item_id:
        return False
    current = store.get(item_id)
    if current is None:
        # The thing is gone: there is nothing to stand for.
        return False
    job_id, _artifact_id = current
    if job_id == record.job_id:
        # This job already put its picture on the shelf. Reconciliation
        # after a restart only needs to restore the job's saved marker.
        return True
    replace = request.get("replace_cover") is True
    if job_id and not replace:
        # The sweep never replaces a cover that was set by hand, or by
        # another job. A direct request explicitly replaces it.
        return False
    picture = None
    for item in artifacts.list_for_job(record.job_id):
        if item.media_type is MediaType.IMAGE:
            picture = item
            break
    if picture is None:
        return False
    if replace:
        return bool(
            store.compare_and_set(
                item_id,
                expected_job_id=request.get("prior_cover_job_id"),
                expected_artifact_id=request.get("prior_cover_artifact_id"),
                job_id=record.job_id,
                artifact_id=picture.artifact_id,
            )
        )
    store.set(item_id, job_id=record.job_id, artifact_id=picture.artifact_id)
    return True


def save_prompt_cover(presets: Any, artifacts: Any, record: Any) -> bool:
    """The picture of a finished cover job becomes the cover of its prompt.

    The saved prompts keep their picture in the presets table; this is
    the same rule as ``save_cover``, said in the words of a prompt.
    """

    return save_cover(PresetCoverStore(presets), artifacts, record)


# --------------------------------------------------------------------------
# the sweep
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CoverRunRecord:
    """One sweep of the pictures."""

    run_id: str
    state: str
    targets: tuple[str, ...]
    failed: tuple[str, ...]
    created_at: datetime
    updated_at: datetime


class CoverRunsRepository:
    """The cover_runs table: the sweep this Mac knows."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._conn = conn
        self._clock = clock

    def _row(self, row: sqlite3.Row) -> CoverRunRecord:
        return CoverRunRecord(
            run_id=str(row["run_id"]),
            state=str(row["state"]),
            targets=tuple(_read_ids(row["targets_json"])),
            failed=tuple(_read_ids(row["failed_json"])),
            created_at=_moment(row["created_at"]) or self._clock(),
            updated_at=_moment(row["updated_at"]) or self._clock(),
        )

    def current(self) -> CoverRunRecord | None:
        """The sweep this Mac knows: the last one that was started."""

        row = self._conn.execute(
            "SELECT * FROM cover_runs ORDER BY created_at DESC, rowid DESC LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        return self._row(row)

    def start(self, targets: Sequence[str]) -> CoverRunRecord:
        """A new sweep, over the things that have no picture yet.

        The older sweep is kept: the table holds the history of what
        this Mac was asked to make.
        """

        now = self._clock()
        record = CoverRunRecord(
            run_id=uuid.uuid4().hex,
            state="running",
            targets=tuple(str(item) for item in targets),
            failed=(),
            created_at=now,
            updated_at=now,
        )
        with transaction(self._conn):
            self._conn.execute(
                "INSERT INTO cover_runs (run_id, state, targets_json,"
                " failed_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    record.run_id,
                    record.state,
                    json.dumps(list(record.targets)),
                    json.dumps([]),
                    _stamp(now),
                    _stamp(now),
                ),
            )
        return record

    def set_state(self, run_id: str, state: str) -> CoverRunRecord | None:
        """The sweep moves to another state."""

        if state not in RUN_STATES:
            return None
        with transaction(self._conn):
            self._conn.execute(
                "UPDATE cover_runs SET state = ?, updated_at = ? WHERE run_id = ?",
                (state, _stamp(self._clock()), run_id),
            )
        return self.get(run_id)

    def mark_failed(self, run_id: str, target: str) -> CoverRunRecord | None:
        """A thing the sweep could not make a picture for.

        The thing is not tried again in this sweep: one broken thing
        must not hold the others up for ever.
        """

        current = self.get(run_id)
        if current is None:
            return None
        failed = list(current.failed)
        if target not in failed:
            failed.append(target)
        with transaction(self._conn):
            self._conn.execute(
                "UPDATE cover_runs SET failed_json = ?, updated_at = ? "
                "WHERE run_id = ?",
                (json.dumps(failed), _stamp(self._clock()), run_id),
            )
        return self.get(run_id)

    def get(self, run_id: str) -> CoverRunRecord | None:
        row = self._conn.execute(
            "SELECT * FROM cover_runs WHERE run_id = ?", (run_id,)
        ).fetchone()
        if row is None:
            return None
        return self._row(row)


#: The name the older builds gave the table of the sweep. The sweep now
#: holds every kind of thing, and the table is named after it.
PromptCoverRunsRepository = CoverRunsRepository


def _read_ids(text: str | None) -> list[str]:
    if not text:
        return []
    try:
        value = json.loads(text)
    except ValueError:
        return []
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


@dataclass
class CoverRunner:
    """Makes the pictures of the things that have none.

    The sweep is low priority: it waits for the queue of the studio to
    be empty, it makes one picture at a time, and it never stands in
    front of a picture the operator asked for. It stops when every
    thing has a picture, or when the operator stops it, and it comes
    back after a restart only when it was running when the Mac stopped.
    """

    registry: Any
    jobs: Any
    artifacts: Any
    runner: Any
    runs: Any
    presets: Any = None
    kinds: dict[str, CoverKind] | None = None
    clock: Callable[[], datetime] = utc_now
    task: asyncio.Task[None] | None = None
    current_job_id: str | None = None
    _stopping: bool = False

    def __post_init__(self) -> None:
        if self.kinds is None:
            self.kinds = default_kinds(self.presets)

    # -- the kinds ----------------------------------------------------------

    def kind_of(self, target: str) -> CoverKind | None:
        """What a target is: the kind of thing, and where it is kept."""

        kinds = self.kinds or {}
        return kinds.get(cover_kind_of(target))

    def kind_names(self) -> list[str]:
        """The kinds this Mac keeps a picture for, in the order of the
        sweep."""

        kinds = self.kinds or {}
        return [kind for kind in COVER_KINDS if kind in kinds]

    # -- the state of the sweep --------------------------------------------

    def state(self) -> dict[str, Any]:
        """How far the sweep has come.

        ``done`` is the number of pictures that have been made, ``total``
        the number of things the sweep took on.
        """

        run = self.runs.current()
        if run is None:
            return {"running": False, "done": 0, "total": 0, "kinds": []}
        done = 0
        for target in run.targets:
            spec = self.kind_of(target)
            if spec is None:
                continue
            if self._has_picture(spec, cover_item_id(target)):
                done += 1
        return {
            "running": run.state == "running" and not self._stopping,
            "done": done,
            "total": len(run.targets),
            "kinds": run_kinds(run.targets),
        }

    # -- starting and stopping ---------------------------------------------

    async def start(self, kinds: Sequence[str] | None = None) -> dict[str, Any]:
        """Make a picture for every thing that has none.

        The sweep takes on the things that have no picture at this
        moment, in the order of the kinds it was asked for. It runs in
        the background: the answer is at once.
        """

        current = self.runs.current()
        if current is not None and current.state == "running":
            return self.state()
        wanted = self._wanted_kinds(kinds)
        targets = self._targets(wanted)
        self._stopping = False
        run = self.runs.start(targets)
        if not targets:
            self.runs.set_state(run.run_id, "finished")
            return self.state()
        self._work(run.run_id)
        return self.state()

    async def stop(self) -> dict[str, Any]:
        """Stop the sweep.

        The picture that is being made is stopped with it: the operator
        asked for no more pictures, and the queue is not held by one
        this Mac made for itself.
        """

        self._stopping = True
        run = self.runs.current()
        if run is not None:
            self.runs.set_state(run.run_id, "stopped")
        job_id = self.current_job_id
        self.current_job_id = None
        task = self.task
        self.task = None
        if task is not None:
            task.cancel()
        if job_id:
            try:
                await self.runner.cancel(job_id)
            except Exception as exc:  # noqa: BLE001 - a stop is never a failure
                LOGGER.warning(
                    "the picture could not be stopped: %s", sanitize_exception(exc)
                )
        return self.state()

    async def shutdown(self) -> None:
        """The Mac is stopping.

        The sweep keeps its place: it is still running, and it comes
        back when the Mac starts again.
        """

        task = self.task
        self.task = None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def restore(self) -> dict[str, Any]:
        """Take the sweep up again, when it was running.

        A sweep that was stopped by the operator stays stopped: only a
        sweep that was running when the Mac stopped comes back.
        """

        run = self.runs.current()
        if run is None or run.state != "running":
            return self.state()
        self._stopping = False
        self._work(run.run_id)
        return self.state()

    # -- one picture --------------------------------------------------------

    async def make_one(self, target: str, engine_id: str | None = None) -> Any:
        """Make the picture of one thing, now.

        The operator asked for this one: it is made like any other
        picture they ask for, and it does not wait for the sweep.

        The engine may be named by the operator. Without a name the rule
        of this Mac decides, and a name that this Mac cannot honour is
        refused rather than ignored.
        """

        spec = self.kind_of(target)
        if spec is None:
            raise StudioMacError(
                "not_found", friendly_message("not_found"), status=404
            )
        item = spec.item(cover_item_id(target))
        if item is None:
            raise StudioMacError(
                "not_found", friendly_message("not_found"), status=404
            )
        record = await self._submit(item, replace=True, engine_id=engine_id)
        # The picture the operator asked for comes before the ones this
        # Mac made for itself.
        self.jobs.push_tool_to_back(spec.tool_id, except_job_id=record.job_id)
        return record

    async def _submit(
        self, item: Any, *, replace: bool = False, engine_id: str | None = None
    ) -> Any:
        subject = as_cover_item(item)
        spec = self.kind_of(encode_target(subject.kind, subject.item_id))
        if spec is None:
            raise StudioMacError(
                "not_found", friendly_message("not_found"), status=404
            )
        chosen = chosen_cover_engine(self.registry, engine_id)
        request = build_cover_request(
            item=subject,
            engine_id=chosen,
            connector_id=local_connector_id(self.registry),
            tool_id=spec.tool_id,
            size=spec.size,
            prompt=spec.prompt_of(subject),
        )
        current = spec.store.get(subject.item_id) or (None, None)
        records = await self.runner.submit_batch(
            [request],
            notes=[
                {
                    "cover_kind": subject.kind,
                    "cover_item_id": subject.item_id,
                    "replace_cover": replace,
                    "prior_cover_job_id": current[0],
                    "prior_cover_artifact_id": current[1],
                }
            ],
        )
        return records[0]

    # -- the sweep ----------------------------------------------------------

    def _wanted_kinds(self, kinds: Sequence[str] | None) -> list[str]:
        """The kinds this sweep takes on, in the order of the sweep."""

        known = self.kinds or {}
        if kinds is None:
            return self.kind_names()
        wanted: list[str] = []
        for kind in kinds:
            name = str(kind)
            if name in known and name not in wanted:
                wanted.append(name)
        return wanted

    def _has_picture(self, spec: CoverKind, item_id: str, heal: bool = False) -> bool:
        """Whether the thing has a picture that is still there.

        A cover whose job or picture was deleted is no picture at all.
        With ``heal`` the dead link is taken away, so the data mends
        itself and the thing is left without a cover.
        """

        current = spec.store.get(item_id)
        if current is None or not current[0]:
            return False
        job_id, artifact_id = str(current[0]), str(current[1] or "")
        alive = self.jobs.get(job_id) is not None and bool(artifact_id) and (
            self.artifacts.get(job_id, artifact_id) is not None
        )
        if not alive and heal:
            spec.store.clear(item_id)
        return alive

    def _targets(self, kinds: Sequence[str]) -> list[str]:
        """The things of these kinds that have no picture yet."""

        targets: list[str] = []
        for kind in kinds:
            spec = (self.kinds or {}).get(kind)
            if spec is None:
                continue
            for item in spec.items():
                if spec.store.get(item.item_id) is None:
                    continue
                if self._has_picture(spec, item.item_id, heal=True):
                    continue
                targets.append(encode_target(kind, item.item_id))
        return targets

    def _work(self, run_id: str) -> None:
        """The sweep, in the background."""

        if self.task is not None:
            self.task.cancel()
        self.task = asyncio.create_task(self._sweep(run_id))

    async def _sweep(self, run_id: str) -> None:
        """Make one picture at a time, while the studio is quiet."""

        try:
            while not self._stopping:
                run = self.runs.get(run_id)
                if run is None or run.state != "running":
                    return
                target = self._next_target(run)
                if target is None:
                    self.runs.set_state(run_id, "finished")
                    return
                if not self._queue_is_empty():
                    # The studio is busy: the sweep waits its turn.
                    await asyncio.sleep(QUEUE_WAIT_S)
                    continue
                try:
                    await self._make(run, target)
                except StudioMacError as exc:
                    LOGGER.warning(
                        "a picture could not be made: %s", sanitize_exception(exc)
                    )
                    self.runs.mark_failed(run_id, target)
                except Exception as exc:  # noqa: BLE001 - one thing never stops the sweep
                    LOGGER.error(
                        "a picture could not be made: %s", sanitize_exception(exc)
                    )
                    self.runs.mark_failed(run_id, target)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - the sweep never breaks the product
            LOGGER.error("the sweep of the pictures stopped: %s", sanitize_exception(exc))

    def _next_target(self, run: CoverRunRecord) -> str | None:
        """The next thing of the sweep that has no picture yet."""

        for target in run.targets:
            if target in run.failed:
                continue
            spec = self.kind_of(target)
            if spec is None:
                continue
            item_id = cover_item_id(target)
            if spec.store.get(item_id) is None:
                continue
            if self._has_picture(spec, item_id, heal=True):
                continue
            return target
        return None

    def _queue_is_empty(self) -> bool:
        """Whether the studio has nothing to do.

        The sweep is low priority: it only makes a picture while the
        queue is empty, so that it never stands in front of a picture
        the operator asked for.
        """

        if self.jobs.list_local_inflight():
            return False
        return not self.jobs.list_queued_local()

    async def _make(self, run: CoverRunRecord, target: str) -> None:
        """Make one picture and wait for it."""

        spec = self.kind_of(target)
        if spec is None:
            return
        item = spec.item(cover_item_id(target))
        if item is None:
            return
        record = await self._submit(item)
        self.current_job_id = record.job_id
        try:
            await self._await_job(record.job_id)
        finally:
            if self.current_job_id == record.job_id:
                self.current_job_id = None
        # A thing that has no picture when its job ends is not tried
        # again in this sweep: one broken thing must not hold the
        # others up for ever.
        if not await self._cover_appears(target):
            self.runs.mark_failed(run.run_id, target)

    async def _cover_appears(self, target: str, timeout: float = 2.0) -> bool:
        """Wait for the picture of the job to become the cover.

        A job ends a moment before its picture is put on the shelf: the
        shelf must not be read too early, or a picture that was made
        would be taken for one that was not.
        """

        spec = self.kind_of(target)
        item_id = cover_item_id(target)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if spec is None or spec.store.get(item_id) is None:
                return False
            if self._has_picture(spec, item_id):
                return True
            await asyncio.sleep(0.05)
        return False

    async def _await_job(self, job_id: str) -> None:
        """Wait for one job to end, without blocking the loop."""

        while True:
            record = self.jobs.get(job_id)
            if record is None:
                return
            if record.state in (
                JobState.COMPLETED,
                JobState.FAILED,
                JobState.CANCELLED,
            ):
                return
            await asyncio.sleep(JOB_WAIT_S)

    # -- the pictures that are taken away -----------------------------------

    def links_of(self, kind: str) -> list[dict[str, str]]:
        """The pictures that stand for the things of one kind.

        The saved prompts carry their own picture in the list of the
        prompts; the poses in words and the expressions carry theirs
        here.
        """

        spec = (self.kinds or {}).get(kind)
        if spec is None:
            return []
        found: list[dict[str, str]] = []
        for item in spec.items():
            current = spec.store.get(item.item_id)
            if current is None or not current[0]:
                continue
            found.append(
                {
                    "kind": kind,
                    "item_id": item.item_id,
                    "job_id": str(current[0]),
                    "artifact_id": str(current[1] or ""),
                }
            )
        return found

    def clear_for_job(self, job_id: str) -> int:
        """Take the pictures of a job away from the things they stood for.

        A picture that is deleted with its job leaves no broken image
        behind: the thing is left without a picture, and the sweep may
        make it a new one.
        """

        cleared = 0
        for spec in (self.kinds or {}).values():
            cleared += int(spec.store.clear_for_job(job_id))
        return cleared
