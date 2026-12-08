"""The repositories: the only code that talks to the database.

Each repository owns one table and returns frozen records. The records carry
the internal request of a job, which may hold a prompt; no record is ever
serialized straight to a client - the API projects them into the public
models instead.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Collection, Iterator, Literal
from zoneinfo import ZoneInfo

from studio_mac import estimates
from studio_mac.db import transaction
from studio_mac.errors import StudioMacError, friendly_message
from studio_mac.examples import PRESET_KINDS
from studio_mac.families import family_of
from studio_mac.models import (
    MAX_WAITING_LOCAL_JOBS,
    ArtifactStorage,
    AssetKind,
    ConnectorKind,
    JobState,
    MediaType,
    parse_gallery_picture_id,
)

#: A fetched artifact larger than this is refused rather than stored.
MAX_ARTIFACT_BYTES = 256 * 1024 * 1024

#: A capability that produces words, not media, and so is not a gallery item.
#: The cleaned voice is not a gallery item either: it is a sound and a
#: clip, and the gallery shows pictures and clips. Its results are shown
#: by the tool that made them and by the details of the job.
GALLERY_EXCLUDED_CAPABILITIES = ("describe", "voice_clean", "speech_to_text")

#: The states a local job is in while the local lane is busy with it.
LOCAL_INFLIGHT_STATES = ("submitted", "running", "fetching")

_MIME_EXTENSIONS = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/avif": ".avif",
    "image/heic": ".heic",
    "video/mp4": ".mp4",
    "video/quicktime": ".mov",
    "video/x-m4v": ".m4v",
    "video/webm": ".webm",
    "video/x-matroska": ".mkv",
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/webm": ".weba",
    "audio/ogg": ".ogg",
    "audio/mp4": ".m4a",
    "audio/aac": ".aac",
    "audio/flac": ".flac",
    "text/plain": ".txt",
}

_LEDGER_LOCKS: dict[int, threading.RLock] = {}
_LEDGER_LOCKS_GUARD = threading.Lock()


def _ledger_lock(conn: sqlite3.Connection) -> threading.RLock:
    """One in-process reservation lock for each SQLite connection."""

    key = id(conn)
    with _LEDGER_LOCKS_GUARD:
        lock = _LEDGER_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _LEDGER_LOCKS[key] = lock
        return lock


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def _moment(text: str | None) -> datetime | None:
    if not text:
        return None
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _json(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _unjson(text: str | None) -> dict[str, Any] | None:
    if not text:
        return None
    try:
        loaded = json.loads(text)
    except (TypeError, ValueError):
        return None
    if isinstance(loaded, dict):
        return loaded
    return None


def _extension_for(mime_type: str) -> str:
    return _MIME_EXTENSIONS.get((mime_type or "").split(";")[0].strip().lower(), ".bin")


def _prompt_of(record: JobRecord) -> str:
    """The words of a job, as they were asked for."""

    return str((record.request or {}).get("prompt") or "")


def _speed_lora_of(request: dict[str, Any]) -> bool:
    """Whether the speed LoRA rides this render.

    A request that does not say follows the engine: the engine of the
    family says whether it has a speed LoRA at all, and which one it
    rides by default. The Klein model is distilled and has no speed LoRA
    at all, so it never rides one.
    """

    value = (request or {}).get("speed_lora")
    if isinstance(value, bool):
        return value
    engine_id = str((request or {}).get("engine_id") or "")
    family = family_of(engine_id)
    engine = family.engine(engine_id) if family is not None else None
    if engine is None:
        return engine_id != "standard"
    if not engine.speed_lora_options:
        return False
    return bool(engine.default_speed_lora)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _ticks(value: Any) -> int | None:
    """A stored cost, as ticks.

    The column holds a base-ten whole number of ticks. A column that was
    written by an older build holds nothing at all, and stays empty.
    """

    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return int(text)
    except (TypeError, ValueError):
        return None


def _ticks_text(value: int | None) -> str | None:
    """Ticks, as the base-ten text a column holds.

    None stays empty: a job that has not been counted yet has no cost.
    """

    if value is None:
        return None
    return str(int(value))


@contextmanager
def _maybe_transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """A transaction, or the one that is already open.

    The reservation of the money is one immediate transaction, so that
    two jobs may never take the same room. When the caller has already
    opened one - the job row and its reservation are made together -
    this joins it instead of opening a second.
    """

    if conn.in_transaction:
        yield conn
        return
    with transaction(conn):
        yield conn


def _move(source: Path, destination: Path) -> None:
    """Move a file into place, atomically when the disk allows it."""

    try:
        os.replace(source, destination)
    except OSError:
        shutil.move(str(source), str(destination))


def _inside(root: Path, relative: str | None) -> Path | None:
    """The file behind a stored path, when it stays inside the folder.

    A stored path comes from this Mac, but a path is still checked: a
    job may only ever read a file from the folder of its own repository.
    """

    if not relative:
        return None
    try:
        base = Path(root).resolve()
        target = (base / relative).resolve()
    except OSError:
        return None
    if target == base or base not in target.parents:
        return None
    return target


def _image_dimensions(path: Path, media_type: MediaType) -> tuple[int | None, int | None]:
    """The width and height of an image, or nothing when it cannot be read."""

    if media_type is not MediaType.IMAGE:
        return None, None
    try:
        from PIL import Image
    except ImportError:
        return None, None
    try:
        with Image.open(path) as image:
            return int(image.width), int(image.height)
    except Exception as exc:  # noqa: BLE001 - any decode failure is the same
        raise StudioMacError(
            "connector_bad_response",
            "That service returned a file that could not be read as a picture.",
            status=502,
        ) from exc


# --------------------------------------------------------------------------
# records
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class JobRecord:
    job_id: str
    tool_id: str
    capability: str
    connector_id: str
    connector_kind: ConnectorKind
    media_type: MediaType
    state: JobState
    external_id: str | None
    request: dict[str, Any]
    result: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    error_code: str | None
    error_message: str | None
    parent_job_id: str | None
    privacy: Literal["private"]
    offbox_consent_at: datetime | None
    cancel_requested: bool = False
    queue_seq: int | None = None
    queue_group_id: str | None = None
    queue_group_order: int | None = None
    started_at: datetime | None = None
    #: Whether the operator marked the job Private: the gallery hides it
    #: unless asked to show it.
    hidden_private: bool = False
    #: The recipe card that admitted this job, when it came from a recipe.
    recipe_card: str | None = None
    #: What the job was estimated to cost, in ticks: a ten-billionth of a
    #: dollar. The money of this product is never a float.
    estimated_cost_ticks: int | None = None
    #: What the job really cost, in ticks, once it was settled.
    settled_cost_ticks: int | None = None
    #: The money the ticks are counted in.
    currency: str | None = None


@dataclass(frozen=True, slots=True)
class QueueItem:
    """One job of the local queue: the one that runs, or one that waits."""

    job_id: str
    tool_id: str
    state: JobState
    created_at: datetime
    started_at: datetime | None = None
    position: int | None = None
    eta_s: int | None = None
    prompt: str | None = None
    estimate_s: int | None = None
    low_s: int | None = None
    high_s: int | None = None


@dataclass(frozen=True, slots=True)
class QueueSnapshot:
    """The local queue as it stands right now.

    The places are 1-based and they close up as soon as a job leaves the
    queue. ``eta_s`` is the rough number of seconds until a job starts.
    """

    running: int
    waiting: int
    max_waiting: int
    items: tuple[QueueItem, ...]
    positions: dict[str, int]
    etas: dict[str, int]
    waits: dict[str, int]


@dataclass(frozen=True, slots=True)
class ArtifactRecord:
    artifact_id: str
    job_id: str
    media_type: MediaType
    mime_type: str
    byte_size: int
    width: int | None
    height: int | None
    duration_ms: int | None
    storage: ArtifactStorage
    relative_path: str | None
    legacy_path: str | None
    sha256: str | None
    ordinal: int


@dataclass(frozen=True, slots=True)
class AssetRecord:
    asset_id: str
    kind: AssetKind | None
    display_name: str
    relative_path: str
    mime_type: str
    byte_size: int
    sha256: str
    source_job_id: str | None
    #: A stable mark for a picture shipped or imported by this Mac. It is
    #: internal: the public library says what the mark means, not its value.
    legacy_import_key: str | None
    created_at: datetime
    updated_at: datetime
    #: The character whose other picture this one is, when it is one. The
    #: front of a character has none: it is the character itself.
    character_parent_id: str | None = None
    #: Where the picture stands in the set of its character. The front is
    #: the character itself, so the other views start at one.
    character_position: int = 0
    #: The words that say how the character looks. They are plain text and
    #: they go into the prompt of the picture.
    appearance_note: str = ""


@dataclass(frozen=True, slots=True)
class PresetRecord:
    preset_id: str
    name: str
    prompt: str
    created_at: datetime
    updated_at: datetime
    #: The job that made the picture of this prompt, and the picture of
    #: that job. Both are empty when the prompt has no picture yet.
    cover_job_id: str | None = None
    cover_artifact_id: str | None = None
    #: A short note about where the prompt came from, like "Old studio".
    #: It says nothing about the words themselves.
    note: str | None = None
    #: What this prompt makes: a picture or a clip. A prompt of the
    #: older build is a picture until it says otherwise.
    kind: str = "picture"
    #: Whether the prompt shows as a chip on the screens.
    show_chip: bool = True


@dataclass(frozen=True, slots=True)
class RecipeRecord:
    recipe_id: str
    name: str
    document: dict[str, Any]
    created_at: datetime
    updated_at: datetime


# --------------------------------------------------------------------------
# jobs
# --------------------------------------------------------------------------


#: The render lanes. Every service of this Mac shares one lane, so the
#: Mac makes one thing at a time.
MAC_LANE = "mac"


def lane_of(connector_id: str) -> str:
    """The lane a job of this service waits in."""

    return MAC_LANE


def _lane_where(lane: str | None) -> tuple[str, tuple[str, ...]]:
    if lane is None:
        return "", ()
    return "", ()


class JobsRepository:
    """The jobs table."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        clock: Callable[[], datetime] = utc_now,
        max_waiting: int = MAX_WAITING_LOCAL_JOBS,
    ) -> None:
        self._conn = conn
        self._clock = clock
        self._max_waiting = max(1, int(max_waiting))

    # -- reading -----------------------------------------------------------

    def _row(self, row: sqlite3.Row) -> JobRecord:
        return JobRecord(
            job_id=row["job_id"],
            tool_id=row["tool_id"],
            capability=row["capability"],
            connector_id=row["connector_id"],
            connector_kind=ConnectorKind(row["connector_kind"]),
            media_type=MediaType(row["media_type"]),
            state=JobState(row["state"]),
            external_id=row["external_id"],
            request=_unjson(row["request_json"]) or {},
            result=_unjson(row["result_json"]),
            created_at=_moment(row["created_at"]) or self._clock(),
            updated_at=_moment(row["updated_at"]) or self._clock(),
            completed_at=_moment(row["completed_at"]),
            error_code=row["error_code"],
            error_message=row["error_message"],
            parent_job_id=row["parent_job_id"],
            privacy="private",
            offbox_consent_at=_moment(row["offbox_consent_at"]),
            cancel_requested=bool(row["cancel_requested"]),
            queue_seq=row["queue_seq"],
            queue_group_id=row["queue_group_id"],
            queue_group_order=row["queue_group_order"],
            started_at=_moment(row["started_at"]),
            hidden_private=bool(row["hidden_private"]) if "hidden_private" in row.keys() else False,
            recipe_card=row["recipe_card"] if "recipe_card" in row.keys() else None,
            estimated_cost_ticks=_ticks(row["estimated_cost"]),
            settled_cost_ticks=_ticks(row["settled_cost"]),
            currency=row["currency"],
        )

    def get(self, job_id: str) -> JobRecord | None:
        row = self._conn.execute(
            "SELECT * FROM jobs WHERE job_id = ?", (job_id,)
        ).fetchone()
        if row is None:
            return None
        return self._row(row)

    def find_by_recipe_card(self, recipe_card: str) -> JobRecord | None:
        """The newest job admitted for one recipe card."""

        row = self._conn.execute(
            "SELECT * FROM jobs WHERE recipe_card = ? "
            "ORDER BY created_at DESC, job_id DESC LIMIT 1",
            (str(recipe_card),),
        ).fetchone()
        return self._row(row) if row is not None else None

    def _gallery_where(
        self,
        media_type: MediaType | None,
        states: tuple[str, ...] | None,
        exclude_states: tuple[str, ...],
        tool_ids: tuple[str, ...] = (),
        exclude_tool_ids: tuple[str, ...] = (),
        include_private: bool = True,
        include_internal: bool = False,
    ) -> tuple[list[str], list[Any]]:
        """The WHERE parts of the gallery, and what they ask for.

        The count and the list use the same parts, so that one answer
        about the number of pictures is true of the pictures that are
        shown.

        The tool says which job is meant: the pictures this Mac made for
        itself are left out of the gallery, and a filter that asks for
        them brings them back.
        """

        clauses = ["1 = 1"]
        params: list[Any] = []
        if not include_internal:
            clauses.append("capability NOT IN ({})".format(
                ", ".join("?" for _ in GALLERY_EXCLUDED_CAPABILITIES)
            ))
            params.extend(GALLERY_EXCLUDED_CAPABILITIES)
        if not include_private:
            clauses.append("hidden_private = 0")
        if media_type is not None:
            clauses.append("media_type = ?")
            params.append(media_type.value)
        if states:
            clauses.append("state IN ({})".format(", ".join("?" for _ in states)))
            params.extend(str(state) for state in states)
        if exclude_states:
            clauses.append(
                "state NOT IN ({})".format(", ".join("?" for _ in exclude_states))
            )
            params.extend(str(state) for state in exclude_states)
        if tool_ids:
            clauses.append("tool_id IN ({})".format(", ".join("?" for _ in tool_ids)))
            params.extend(str(tool) for tool in tool_ids)
        if exclude_tool_ids:
            clauses.append(
                "tool_id NOT IN ({})".format(
                    ", ".join("?" for _ in exclude_tool_ids)
                )
            )
            params.extend(str(tool) for tool in exclude_tool_ids)
        return clauses, params

    def list_gallery(
        self,
        *,
        limit: int,
        before: datetime | None,
        media_type: MediaType | None = None,
        offset: int = 0,
        states: tuple[str, ...] | None = None,
        exclude_states: tuple[str, ...] = (),
        tool_ids: tuple[str, ...] = (),
        exclude_tool_ids: tuple[str, ...] = (),
        include_private: bool = True,
        include_internal: bool = False,
    ) -> tuple[list[JobRecord], datetime | None]:
        """The newest jobs first, with the cursor of the next page.

        An offset skips the pictures that came before, so that the
        gallery can be read one page at a time. The states say which
        jobs the gallery holds: some of them, or all but some. The tool
        says which job is meant.
        """

        clauses, params = self._gallery_where(
            media_type, states, exclude_states, tool_ids, exclude_tool_ids,
            include_private, include_internal,
        )
        if before is not None:
            clauses.append("created_at < ?")
            params.append(_stamp(before))
        params.append(max(1, int(limit)) + 1)
        query = (
            "SELECT * FROM jobs WHERE {} ORDER BY created_at DESC, job_id DESC LIMIT ?".format(
                " AND ".join(clauses)
            )
        )
        if offset:
            query += " OFFSET ?"
            params.append(max(0, int(offset)))
        rows = self._conn.execute(query, params).fetchall()
        records = [self._row(row) for row in rows]
        has_more = len(records) > limit
        records = records[: max(1, int(limit))]
        cursor = records[-1].created_at if (has_more and records) else None
        return records, cursor

    def count_gallery(
        self,
        media_type: MediaType | None = None,
        states: tuple[str, ...] | None = None,
        exclude_states: tuple[str, ...] = (),
        tool_ids: tuple[str, ...] = (),
        exclude_tool_ids: tuple[str, ...] = (),
        include_private: bool = True,
        include_internal: bool = False,
    ) -> int:
        """How many jobs the gallery holds, with the same filters.

        It is the number behind the pages: it says how many pages there
        are, and it does not change while a page is read.
        """

        clauses, params = self._gallery_where(
            media_type, states, exclude_states, tool_ids, exclude_tool_ids,
            include_private, include_internal,
        )
        row = self._conn.execute(
            "SELECT COUNT(*) AS total FROM jobs WHERE {}".format(" AND ".join(clauses)),
            params,
        ).fetchone()
        return int(row["total"]) if row is not None else 0

    def set_private(self, job_id: str, private: bool) -> bool:
        """Mark a job Private, or not. False when there is no such job."""

        cursor = self._conn.execute(
            "UPDATE jobs SET hidden_private = ? WHERE job_id = ?",
            (1 if private else 0, str(job_id)),
        )
        return cursor.rowcount > 0

    def list_recoverable(self) -> list[JobRecord]:
        rows = self._conn.execute(
            "SELECT * FROM jobs WHERE state IN ('queued','submitted','running','fetching') "
            "ORDER BY created_at ASC"
        ).fetchall()
        return [self._row(row) for row in rows]

    def list_by_connector(self, connector_id: str) -> list[JobRecord]:
        rows = self._conn.execute(
            "SELECT * FROM jobs WHERE connector_id = ? ORDER BY created_at DESC",
            (connector_id,),
        ).fetchall()
        return [self._row(row) for row in rows]

    def list_finished_by_tool(self, tool_id: str) -> list[JobRecord]:
        """The finished jobs of one tool, oldest first.

        A finished job is not recovered - it is settled - so a tool that
        keeps a picture of a finished job has to look for it here.
        """

        rows = self._conn.execute(
            "SELECT * FROM jobs WHERE tool_id = ? AND state = 'completed' "
            "ORDER BY created_at ASC",
            (str(tool_id),),
        ).fetchall()
        return [self._row(row) for row in rows]

    def count_by_state(self) -> dict[str, int]:
        counts = {state.value: 0 for state in JobState}
        rows = self._conn.execute(
            "SELECT state, COUNT(*) AS total FROM jobs GROUP BY state"
        ).fetchall()
        for row in rows:
            counts[row["state"]] = int(row["total"])
        return counts

    def completed_counts(self) -> dict[str, int]:
        """How many finished pictures and videos this Mac holds."""

        counts = {
            MediaType.IMAGE.value: 0,
            MediaType.VIDEO.value: 0,
            MediaType.AUDIO.value: 0,
        }
        rows = self._conn.execute(
            "SELECT media_type, COUNT(*) AS total FROM jobs "
            "WHERE state = 'completed' AND capability NOT IN ({}) GROUP BY media_type".format(
                ", ".join("?" for _ in GALLERY_EXCLUDED_CAPABILITIES)
            ),
            list(GALLERY_EXCLUDED_CAPABILITIES),
        ).fetchall()
        for row in rows:
            counts[row["media_type"]] = int(row["total"])
        return counts

    def completed_generation_count(self) -> int:
        """Finished jobs that produced a picture or clip for the operator.

        Gallery/legacy imports, uploaded inputs, covers and card panels are
        excluded. Derived tools such as Crop and browser Upscale still count:
        they produced a new picture, even though their bytes enter through the
        browser-import persistence path.
        """

        excluded_tools = (
            "job-input",
            "prompt-cover",
            "word-pose-cover",
            "expression-cover",
            "pose-panel",
        )
        row = self._conn.execute(
            """
            SELECT COUNT(*) AS total
            FROM jobs AS job
            WHERE job.state = 'completed'
              AND job.media_type IN ('image', 'video')
              AND job.import_key IS NULL
              AND job.tool_id NOT IN ({tools})
              AND job.connector_id != 'legacy_import'
              AND NOT (
                  job.connector_id = 'browser_import'
                  AND job.tool_id = 'gallery'
              )
              AND EXISTS (
                  SELECT 1 FROM artifacts AS artifact
                  WHERE artifact.job_id = job.job_id
                    AND artifact.media_type = job.media_type
              )
            """.format(tools=", ".join("?" for _ in excluded_tools)),
            list(excluded_tools),
        ).fetchone()
        return int(row["total"]) if row is not None else 0

    def exists_import_key(self, import_key: str) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM jobs WHERE import_key = ?", (import_key,)
        ).fetchone()
        return row is not None

    # -- writing -----------------------------------------------------------

    def create(self, record: JobRecord, *, import_key: str | None = None) -> JobRecord:
        self._conn.execute(
            """
            INSERT INTO jobs (
                job_id, tool_id, capability, connector_id, connector_kind, media_type,
                state, external_id, request_json, result_json, created_at, updated_at,
                completed_at, error_code, error_message, parent_job_id, privacy,
                offbox_consent_at, cancel_requested, import_key,
                queue_seq, queue_group_id, queue_group_order, started_at,
                hidden_private, recipe_card, estimated_cost, settled_cost, currency
            ) VALUES (
                :job_id, :tool_id, :capability, :connector_id, :connector_kind, :media_type,
                :state, :external_id, :request_json, :result_json, :created_at, :updated_at,
                :completed_at, :error_code, :error_message, :parent_job_id, :privacy,
                :offbox_consent_at, :cancel_requested, :import_key,
                :queue_seq, :queue_group_id, :queue_group_order, :started_at,
                :hidden_private, :recipe_card, :estimated_cost, :settled_cost, :currency
            )
            """,
            {
                "job_id": record.job_id,
                "tool_id": record.tool_id,
                "capability": record.capability,
                "connector_id": record.connector_id,
                "connector_kind": str(record.connector_kind),
                "media_type": str(record.media_type),
                "state": str(record.state),
                "external_id": record.external_id,
                "request_json": _json(record.request) or "{}",
                "result_json": _json(record.result),
                "created_at": _stamp(record.created_at),
                "updated_at": _stamp(record.updated_at),
                "completed_at": _stamp(record.completed_at),
                "error_code": record.error_code,
                "error_message": record.error_message,
                "parent_job_id": record.parent_job_id,
                "privacy": "private",
                "offbox_consent_at": _stamp(record.offbox_consent_at),
                "cancel_requested": 1 if record.cancel_requested else 0,
                "import_key": import_key,
                "queue_seq": record.queue_seq,
                "queue_group_id": record.queue_group_id,
                "queue_group_order": record.queue_group_order,
                "started_at": _stamp(record.started_at),
                "hidden_private": 1 if record.hidden_private else 0,
                "recipe_card": record.recipe_card,
                "estimated_cost": _ticks_text(record.estimated_cost_ticks),
                "settled_cost": _ticks_text(record.settled_cost_ticks),
                "currency": record.currency,
            },
        )
        return record

    def set_cost(
        self,
        job_id: str,
        *,
        estimated_ticks: int | None = None,
        settled_ticks: int | None = None,
    ) -> JobRecord:
        """Write what a job cost, in ticks.

        The columns hold a base-ten whole number of ticks, and never a
        dollar value that was rounded on its way in.
        """

        current = self.get(job_id)
        if current is None:
            raise StudioMacError(
                "job_not_found", friendly_message("job_not_found"), status=404
            )
        self._conn.execute(
            "UPDATE jobs SET estimated_cost = ?, settled_cost = ?, currency = ?, "
            "updated_at = ? WHERE job_id = ?",
            (
                _ticks_text(
                    current.estimated_cost_ticks
                    if estimated_ticks is None
                    else estimated_ticks
                ),
                _ticks_text(
                    current.settled_cost_ticks
                    if settled_ticks is None
                    else settled_ticks
                ),
                current.currency or "USD",
                _stamp(self._clock()),
                job_id,
            ),
        )
        updated = self.get(job_id)
        assert updated is not None
        return updated

    # -- the local queue ----------------------------------------------------

    def enqueue_local_batch(
        self,
        records: Collection[JobRecord],
        *,
        max_waiting: int | None = None,
        group_id: str | None = None,
    ) -> list[JobRecord]:
        """Put local jobs in the queue: all of them, or none of them.

        The room check and the places are one immediate transaction, so two
        callers can never take the same room and a card that does not fit
        is not taken at all.
        """

        batch = list(records)
        if not batch:
            return []
        room = self._max_waiting if max_waiting is None else max(1, int(max_waiting))
        with transaction(self._conn):
            waiting = self._count_waiting_local()
            if waiting + len(batch) > room:
                raise StudioMacError(
                    "queue_full",
                    friendly_message("queue_full"),
                    status=429,
                )
            row = self._conn.execute(
                "SELECT MAX(queue_seq) FROM jobs WHERE connector_kind = 'local'"
            ).fetchone()
            first = int(row[0] or 0) + 1
            stored: list[JobRecord] = []
            for index, record in enumerate(batch):
                placed = replace(
                    record,
                    queue_seq=first + index,
                    queue_group_id=group_id,
                    queue_group_order=(index if group_id else None),
                )
                self.create(placed)
                stored.append(placed)
        return stored

    def _count_waiting_local(self) -> int:
        row = self._conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE connector_kind = 'local' AND state = 'queued'"
        ).fetchone()
        return int(row[0])

    def list_queued_local(self, lane: str | None = None) -> list[JobRecord]:
        """The local jobs that wait for their turn, in the order they wait."""

        extra, arguments = _lane_where(lane)
        where = "connector_kind = 'local' AND state = 'queued'" + extra
        rows = self._conn.execute(
            f"SELECT * FROM jobs WHERE {where} "
            "ORDER BY queue_seq IS NULL, queue_seq ASC, created_at ASC, job_id ASC",
            arguments,
        ).fetchall()
        return [self._row(row) for row in rows]

    def list_local_inflight(self, lane: str | None = None) -> list[JobRecord]:
        """The local jobs the lane is busy with."""

        placeholders = ", ".join("?" for _ in LOCAL_INFLIGHT_STATES)
        extra, lane_arguments = _lane_where(lane)
        where = f"connector_kind = 'local' AND state IN ({placeholders})" + extra
        arguments: tuple[Any, ...] = tuple(LOCAL_INFLIGHT_STATES) + lane_arguments
        rows = self._conn.execute(
            f"SELECT * FROM jobs WHERE {where} "
            "ORDER BY started_at ASC, created_at ASC, job_id ASC",
            arguments,
        ).fetchall()
        return [self._row(row) for row in rows]

    def list_queue_group(self, group_id: str) -> list[JobRecord]:
        """The jobs of one card block, in the order the poses stand."""

        rows = self._conn.execute(
            "SELECT * FROM jobs WHERE queue_group_id = ? "
            "ORDER BY queue_group_order ASC, job_id ASC",
            (group_id,),
        ).fetchall()
        return [self._row(row) for row in rows]

    def list_queue_groups(self) -> list[str]:
        """The card blocks this Mac knows."""

        rows = self._conn.execute(
            "SELECT DISTINCT queue_group_id FROM jobs "
            "WHERE queue_group_id IS NOT NULL ORDER BY queue_group_id ASC"
        ).fetchall()
        return [str(row[0]) for row in rows]

    def claim_next_queued_local(self, lane: str | None = None) -> JobRecord | None:
        """Take the next waiting local job, so that it may run.

        One immediate transaction: two callers never take the same job, and
        the moment the job started is stamped here.
        """

        with transaction(self._conn):
            extra, arguments = _lane_where(lane)
            where = "connector_kind = 'local' AND state = 'queued'" + extra
            row = self._conn.execute(
                f"SELECT job_id FROM jobs WHERE {where} "
                "ORDER BY queue_seq IS NULL, queue_seq ASC, created_at ASC, job_id ASC "
                "LIMIT 1",
                arguments,
            ).fetchone()
            if row is None:
                return None
            job_id = str(row[0])
            now = self._clock()
            self._conn.execute(
                "UPDATE jobs SET state = 'submitted', started_at = ?, updated_at = ? "
                "WHERE job_id = ? AND state = 'queued'",
                (_stamp(now), _stamp(now), job_id),
            )
            claimed = self.get(job_id)
            return claimed

    def cancel_queued(self, job_id: str) -> JobRecord | None:
        """Cancel a job that is still waiting. It is never submitted.

        One atomic statement: either this call takes the job out of the
        queue, or the local lane has already taken it.
        """

        with transaction(self._conn):
            now = self._clock()
            cursor = self._conn.execute(
                "UPDATE jobs SET state = 'cancelled', cancel_requested = 1, "
                "updated_at = ?, completed_at = ? "
                "WHERE job_id = ? AND state = 'queued'",
                (_stamp(now), _stamp(now), job_id),
            )
            if cursor.rowcount == 0:
                return None
            return self.get(job_id)

    def push_tool_to_back(self, tool_id: str, *, except_job_id: str | None = None) -> int:
        """The waiting jobs of a tool go to the back of the queue.

        A picture the operator asked for is made before a picture this
        Mac made for itself: the jobs of the tool wait their turn
        again, and they keep the order they had between them.

        It says how many jobs were moved. A job that the lane has
        already taken is not waiting any more, and it is left alone.
        The job named by ``except_job_id`` is left where it is too.
        """

        with transaction(self._conn):
            rows = self._conn.execute(
                "SELECT job_id FROM jobs WHERE connector_kind = 'local' "
                "AND state = 'queued' AND tool_id = ? "
                "ORDER BY queue_seq IS NULL, queue_seq ASC, created_at ASC, job_id ASC",
                (tool_id,),
            ).fetchall()
            if not rows:
                return 0
            row = self._conn.execute(
                "SELECT MAX(queue_seq) FROM jobs WHERE connector_kind = 'local'"
            ).fetchone()
            place = int(row[0] or 0)
            moved = 0
            for item in rows:
                job_id = str(item["job_id"])
                if except_job_id and job_id == except_job_id:
                    continue
                place += 1
                self._conn.execute(
                    "UPDATE jobs SET queue_seq = ? WHERE job_id = ?",
                    (place, job_id),
                )
                moved += 1
            return moved

    def requeue(self, job_id: str) -> JobRecord | None:
        """Put a job back in the queue, where it was before.

        A job that was taken by the lane but never reached its connector
        goes back to waiting: it must not be rendered twice.
        """
        with transaction(self._conn):
            now = self._clock()
            cursor = self._conn.execute(
                "UPDATE jobs SET state = 'queued', updated_at = ? "
                "WHERE job_id = ? AND state = 'submitted' AND external_id IS NULL",
                (_stamp(now), job_id),
            )
            if cursor.rowcount == 0:
                return None
            return self.get(job_id)

    def queue_snapshot(self) -> QueueSnapshot:
        """The local queue as it stands right now.

        The places are 1-based and they close up as soon as a job leaves the
        queue. ``eta_s`` is the rough number of seconds until a job starts.
        """

        running = self.list_local_inflight()
        waiting = self.list_queued_local()
        positions: dict[str, int] = {}
        etas: dict[str, int] = {}
        items: list[QueueItem] = []
        known: dict[tuple[Any, ...], Any] = {}

        # The time the running job still needs before the next one starts.
        remaining: dict[str, float] = {}
        for record in running:
            estimate = self._duration_estimate(record, known)
            elapsed = 0.0
            if record.started_at is not None:
                elapsed = (self._clock() - record.started_at).total_seconds()
            remaining[lane_of(record.connector_id)] = remaining.get(lane_of(record.connector_id), 0.0) + max(
                (estimate["estimate_s"] or 0) - elapsed, 30.0
            )

        for record in running:
            estimate = self._duration_estimate(record, known)
            items.append(
                QueueItem(
                    job_id=record.job_id,
                    tool_id=record.tool_id,
                    state=record.state,
                    created_at=record.created_at,
                    started_at=record.started_at,
                    position=None,
                    eta_s=None,
                    prompt=_prompt_of(record),
                    estimate_s=estimate["estimate_s"],
                    low_s=estimate["low_s"],
                    high_s=estimate["high_s"],
                )
            )

        ahead: dict[str, float] = {}
        lane_positions: dict[str, int] = {}
        for record in waiting:
            estimate = self._duration_estimate(record, known)
            connector_id = lane_of(record.connector_id)
            lane_positions[connector_id] = lane_positions.get(connector_id, 0) + 1
            position = lane_positions[connector_id]
            eta = int(round(remaining.get(connector_id, 0.0) + ahead.get(connector_id, 0.0)))
            positions[record.job_id] = position
            etas[record.job_id] = eta
            ahead[connector_id] = ahead.get(connector_id, 0.0) + (estimate["estimate_s"] or 0)
            items.append(
                QueueItem(
                    job_id=record.job_id,
                    tool_id=record.tool_id,
                    state=record.state,
                    created_at=record.created_at,
                    started_at=record.started_at,
                    position=position,
                    eta_s=eta,
                    prompt=_prompt_of(record),
                    estimate_s=estimate["estimate_s"],
                    low_s=estimate["low_s"],
                    high_s=estimate["high_s"],
                )
            )

        return QueueSnapshot(
            running=len(running),
            waiting=len(waiting),
            max_waiting=self._max_waiting,
            items=tuple(items),
            positions=positions,
            etas=etas,
            waits={lane: int(round(seconds + ahead.get(lane, 0.0)))
                   for lane, seconds in remaining.items()} | {
                lane: int(round(seconds)) for lane, seconds in ahead.items()
                if lane not in remaining
            },
        )

    def _duration_estimate(
        self,
        record: JobRecord,
        known: dict[tuple[Any, ...], Any] | None = None,
    ) -> dict[str, Any]:
        """How long this kind of render takes on this Mac, in seconds."""

        return estimates.job_estimate(
            self._conn,
            record.request,
            estimates.MAX_REFERENCE_PICTURES,
            connector_id=record.connector_id,
            job_id=record.job_id,
            known=known,
        )

    def transition(
        self,
        job_id: str,
        *,
        expected: Collection[JobState],
        state: JobState,
        external_id: str | None = None,
        result: dict[str, Any] | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        completed_at: datetime | None = None,
    ) -> JobRecord:
        current = self.get(job_id)
        if current is None:
            raise StudioMacError(
                "job_not_found", "That job is not known on this Mac.", status=404
            )
        if current.state not in set(expected):
            raise StudioMacError(
                "invalid_state",
                "That job has already moved on.",
                status=409,
            )
        now = self._clock()
        finished = completed_at
        if finished is None and state is JobState.COMPLETED:
            finished = now
        self._conn.execute(
            """
            UPDATE jobs
               SET state = :state,
                   updated_at = :updated_at,
                   external_id = COALESCE(:external_id, external_id),
                   result_json = COALESCE(:result_json, result_json),
                   error_code = COALESCE(:error_code, error_code),
                   error_message = COALESCE(:error_message, error_message),
                   completed_at = COALESCE(:completed_at, completed_at),
                   started_at = COALESCE(started_at, :started_at)
             WHERE job_id = :job_id
            """,
            {
                "job_id": job_id,
                "state": str(state),
                # A cloud job starts when it leaves the queue for its
                # connector; a local job already has the lane's stamp.
                "started_at": _stamp(now) if state is JobState.SUBMITTED else None,
                "updated_at": _stamp(now),
                "external_id": external_id,
                "result_json": _json(result),
                "error_code": error_code,
                "error_message": error_message,
                "completed_at": _stamp(finished),
            },
        )
        updated = self.get(job_id)
        assert updated is not None
        return updated

    def request_cancel(self, job_id: str) -> JobRecord:
        current = self.get(job_id)
        if current is None:
            raise StudioMacError(
                "job_not_found", "That job is not known on this Mac.", status=404
            )
        if current.state in {JobState.COMPLETED, JobState.FAILED, JobState.CANCELLED}:
            raise StudioMacError(
                "invalid_state",
                "That job has already finished.",
                status=409,
            )
        self._conn.execute(
            "UPDATE jobs SET cancel_requested = 1, updated_at = ? WHERE job_id = ?",
            (_stamp(self._clock()), job_id),
        )
        updated = self.get(job_id)
        assert updated is not None
        return updated

    def clear_failure(self, job_id: str) -> None:
        self._conn.execute(
            "UPDATE jobs SET error_code = NULL, error_message = NULL, "
            "completed_at = NULL WHERE job_id = ?",
            (job_id,),
        )

    def set_result(self, job_id: str, result: dict[str, Any]) -> JobRecord:
        self._conn.execute(
            "UPDATE jobs SET result_json = ?, updated_at = ? WHERE job_id = ?",
            (_json(result), _stamp(self._clock()), job_id),
        )
        updated = self.get(job_id)
        assert updated is not None
        return updated

    def set_request_notes(self, job_id: str, notes: dict[str, Any]) -> JobRecord:
        """Put a few more notes in the request of a job.

        The notes of a job say what it is part of: the cut it belongs to,
        the panel it is, and how that cut has ended. A job that keeps
        them may be found again after a restart.
        """

        current = self.get(job_id)
        if current is None:
            raise StudioMacError(
                "job_not_found", friendly_message("job_not_found"), status=404
            )
        request = dict(current.request or {})
        request.update(notes)
        self._conn.execute(
            "UPDATE jobs SET request_json = ?, updated_at = ? WHERE job_id = ?",
            (_json(request), _stamp(self._clock()), job_id),
        )
        updated = self.get(job_id)
        assert updated is not None
        return updated

    def delete(self, job_id: str) -> bool:
        cursor = self._conn.execute("DELETE FROM jobs WHERE job_id = ?", (job_id,))
        return cursor.rowcount > 0


# --------------------------------------------------------------------------
# the requests of the providers, the money, and the events
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ProviderRequestRecord:
    """One request that was given to a provider."""

    request_id: str
    job_id: str
    provider: str
    operation: str
    model: str
    provider_request_id: str | None
    submitted_at: datetime
    last_polled_at: datetime | None
    completed_at: datetime | None
    status: str
    error_code: str | None


@dataclass(frozen=True, slots=True)
class CostLedgerRecord:
    """One reservation of money, and what it became."""

    ledger_id: str
    job_id: str
    provider: str
    operation: str
    month_key: str
    timezone: str
    estimated_ticks: int
    reserved_ticks: int
    settled_ticks: int | None
    state: str
    reserved_at: datetime
    updated_at: datetime
    settled_at: datetime | None


class ProviderRequestsRepository:
    """The provider_requests table: the requests that were given out."""

    def __init__(
        self, conn: sqlite3.Connection, *, clock: Callable[[], datetime] = utc_now
    ) -> None:
        self._conn = conn
        self._clock = clock

    def _row(self, row: sqlite3.Row) -> ProviderRequestRecord:
        return ProviderRequestRecord(
            request_id=row["request_id"],
            job_id=row["job_id"],
            provider=row["provider"],
            operation=row["operation"],
            model=row["model"],
            provider_request_id=row["provider_request_id"],
            submitted_at=_moment(row["submitted_at"]) or self._clock(),
            last_polled_at=_moment(row["last_polled_at"]),
            completed_at=_moment(row["completed_at"]),
            status=row["status"],
            error_code=row["error_code"],
        )

    def get(self, request_id: str) -> ProviderRequestRecord | None:
        row = self._conn.execute(
            "SELECT * FROM provider_requests WHERE request_id = ?", (request_id,)
        ).fetchone()
        if row is None:
            return None
        return self._row(row)

    def for_job(self, job_id: str) -> list[ProviderRequestRecord]:
        """The requests of one job, the oldest first."""

        rows = self._conn.execute(
            "SELECT * FROM provider_requests WHERE job_id = ? "
            "ORDER BY submitted_at ASC, request_id ASC",
            (job_id,),
        ).fetchall()
        return [self._row(row) for row in rows]

    def create_submitting(
        self,
        *,
        job_id: str,
        provider: str,
        operation: str,
        model: str,
    ) -> ProviderRequestRecord:
        """A request that is about to be given to a provider."""

        request_id = uuid.uuid4().hex
        now = self._clock()
        self._conn.execute(
            """
            INSERT INTO provider_requests (
                request_id, job_id, provider, operation, model,
                provider_request_id, submitted_at, last_polled_at,
                completed_at, status, error_code
            ) VALUES (?, ?, ?, ?, ?, NULL, ?, NULL, NULL, 'submitting', NULL)
            """,
            (request_id, job_id, str(provider), str(operation), str(model), _stamp(now)),
        )
        record = self.get(request_id)
        assert record is not None
        return record

    def mark_submitted(
        self, request_id: str, *, provider_request_id: str | None = None
    ) -> ProviderRequestRecord:
        """The provider has taken the request."""

        now = self._clock()
        self._conn.execute(
            "UPDATE provider_requests SET provider_request_id = ?, "
            "submitted_at = ?, status = 'submitted' WHERE request_id = ?",
            (provider_request_id, _stamp(now), request_id),
        )
        record = self.get(request_id)
        assert record is not None
        return record

    def mark_polled(
        self, request_id: str, *, status: str | None = None
    ) -> ProviderRequestRecord:
        """The request was asked about."""

        now = self._clock()
        if status is None:
            self._conn.execute(
                "UPDATE provider_requests SET last_polled_at = ? WHERE request_id = ?",
                (_stamp(now), request_id),
            )
        else:
            self._conn.execute(
                "UPDATE provider_requests SET last_polled_at = ?, status = ? "
                "WHERE request_id = ?",
                (_stamp(now), str(status), request_id),
            )
        record = self.get(request_id)
        assert record is not None
        return record

    def finish(
        self,
        request_id: str,
        *,
        status: str,
        error_code: str | None = None,
    ) -> ProviderRequestRecord:
        """The request is over."""

        now = self._clock()
        self._conn.execute(
            "UPDATE provider_requests SET status = ?, completed_at = ?, "
            "error_code = ?, last_polled_at = COALESCE(last_polled_at, ?) "
            "WHERE request_id = ?",
            (str(status), _stamp(now), error_code, _stamp(now), request_id),
        )
        record = self.get(request_id)
        assert record is not None
class CostLedgerRepository:
    """The cost_ledger table: the money that was reserved, and what it became.

    The reservation is one immediate transaction: the room that is left
    is counted and taken in the same breath, so that two jobs made at
    the same moment may never both take the same room.
    """

    def __init__(
        self, conn: sqlite3.Connection, *, clock: Callable[[], datetime] = utc_now
    ) -> None:
        self._conn = conn
        self._clock = clock
        self._reserve_lock = _ledger_lock(conn)

    def _row(self, row: sqlite3.Row) -> CostLedgerRecord:
        return CostLedgerRecord(
            ledger_id=row["ledger_id"],
            job_id=row["job_id"],
            provider=row["provider"],
            operation=row["operation"],
            month_key=row["month_key"],
            timezone=row["timezone"],
            estimated_ticks=int(row["estimated_ticks"]),
            reserved_ticks=int(row["reserved_ticks"]),
            settled_ticks=(
                int(row["settled_ticks"]) if row["settled_ticks"] is not None else None
            ),
            state=row["state"],
            reserved_at=_moment(row["reserved_at"]) or self._clock(),
            updated_at=_moment(row["updated_at"]) or self._clock(),
            settled_at=_moment(row["settled_at"]),
        )

    def get(self, job_id: str) -> CostLedgerRecord | None:
        row = self._conn.execute(
            "SELECT * FROM cost_ledger WHERE job_id = ?", (job_id,)
        ).fetchone()
        if row is None:
            return None
        return self._row(row)

    def _used(self, month_key: str, provider: str | None) -> int:
        """What a month has already committed, in ticks.

        A reservation that was settled counts as what it was settled at;
        one that is still held counts as what it holds. A released one
        counts for nothing.
        """

        if provider is None:
            row = self._conn.execute(
                "SELECT COALESCE(SUM(CASE WHEN state = 'reconciled' "
                "THEN COALESCE(settled_ticks, 0) ELSE reserved_ticks END), 0) "
                "AS total FROM cost_ledger WHERE month_key = ? AND state != 'released'",
                (month_key,),
            ).fetchone()
        else:
            row = self._conn.execute(
                "SELECT COALESCE(SUM(CASE WHEN state = 'reconciled' "
                "THEN COALESCE(settled_ticks, 0) ELSE reserved_ticks END), 0) "
                "AS total FROM cost_ledger "
                "WHERE month_key = ? AND provider = ? AND state != 'released'",
                (month_key, provider),
            ).fetchone()
        return int(row["total"] or 0)

    def reserve(
        self,
        *,
        job_id: str,
        provider: str,
        operation: str,
        estimated_ticks: int,
        per_job_cap_ticks: int,
        provider_month_cap_ticks: int,
        global_month_cap_ticks: int,
        timezone_name: str,
    ) -> CostLedgerRecord:
        """Take the money of one job out of the room that is left.

        The estimate is taken before the job is sent, so that two jobs
        made at the same moment may never both take the same room. The
        caps are the ones the operator set: one job of this service, this
        service in this month, and the cloud in this month.
        """

        estimated = max(0, int(estimated_ticks))
        now = self._clock()
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        try:
            zone = ZoneInfo(str(timezone_name))
        except Exception:  # noqa: BLE001 - a zone the Mac does not know
            zone = ZoneInfo("UTC")
        month_key = now.astimezone(zone).strftime("%Y-%m")
        with self._reserve_lock, _maybe_transaction(self._conn):
            if self.get(job_id) is not None:
                raise StudioMacError(
                    "invalid_request",
                    "That job has already taken its money.",
                    status=409,
                    field="job_id",
                )
            if estimated > int(per_job_cap_ticks):
                raise StudioMacError(
                    "spend_limit_exceeded",
                    friendly_message("spend_limit_exceeded"),
                    status=422,
                    field="estimated_cost_ticks",
                )
            if self._used(month_key, str(provider)) + estimated > int(
                provider_month_cap_ticks
            ):
                raise StudioMacError(
                    "spend_limit_exceeded",
                    friendly_message("spend_limit_exceeded"),
                    status=422,
                    field="estimated_cost_ticks",
                )
            if self._used(month_key, None) + estimated > int(global_month_cap_ticks):
                raise StudioMacError(
                    "spend_limit_exceeded",
                    friendly_message("spend_limit_exceeded"),
                    status=422,
                    field="estimated_cost_ticks",
                )
            ledger_id = uuid.uuid4().hex
            self._conn.execute(
                """
                INSERT INTO cost_ledger (
                    ledger_id, job_id, provider, operation, month_key, timezone,
                    estimated_ticks, reserved_ticks, settled_ticks, state,
                    reserved_at, updated_at, settled_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, 'reserved', ?, ?, NULL)
                """,
                (
                    ledger_id,
                    job_id,
                    str(provider),
                    str(operation),
                    month_key,
                    str(timezone_name),
                    estimated,
                    estimated,
                    _stamp(now),
                    _stamp(now),
                ),
            )
            self._conn.execute(
                "UPDATE jobs SET estimated_cost = ?, currency = ?, updated_at = ? "
                "WHERE job_id = ?",
                (str(estimated), "USD", _stamp(now), job_id),
            )
        record = self.get(job_id)
        assert record is not None
        return record

    def reconcile(
        self,
        job_id: str,
        *,
        settled_ticks: int,
        state: Literal["reconciled", "released"],
    ) -> CostLedgerRecord:
        """Say what the job really cost, and let the reservation go.

        A job that was made is reconciled to what the provider charged.
        A job that never reached the provider is released: it cost
        nothing.
        """

        settled = max(0, int(settled_ticks))
        now = self._clock()
        with _maybe_transaction(self._conn):
            if self.get(job_id) is None:
                raise StudioMacError(
                    "not_found", friendly_message("not_found"), status=404
                )
            self._conn.execute(
                "UPDATE cost_ledger SET state = ?, settled_ticks = ?, "
                "settled_at = ?, updated_at = ? WHERE job_id = ?",
                (str(state), settled, _stamp(now), _stamp(now), job_id),
            )
            self._conn.execute(
                "UPDATE jobs SET settled_cost = ?, currency = ?, updated_at = ? "
                "WHERE job_id = ?",
                (str(settled), "USD", _stamp(now), job_id),
            )
        record = self.get(job_id)
        assert record is not None
        return record

    def spend_since(self, *, provider: str | None, month_key: str) -> int:
        """What a month has cost, in ticks.

        Only settled charges count as spend. Active reservations are used
        when enforcing caps, but are not reported as money already spent.
        """

        if provider is None:
            row = self._conn.execute(
                "SELECT COALESCE(SUM(settled_ticks), 0) AS total "
                "FROM cost_ledger WHERE month_key = ? AND state = 'reconciled'",
                (str(month_key),),
            ).fetchone()
        else:
            row = self._conn.execute(
                "SELECT COALESCE(SUM(settled_ticks), 0) AS total "
                "FROM cost_ledger WHERE month_key = ? AND provider = ? "
                "AND state = 'reconciled'",
                (str(month_key), str(provider)),
            ).fetchone()
        return int(row["total"] or 0)


# --------------------------------------------------------------------------
# artifacts
# --------------------------------------------------------------------------


class ArtifactsRepository:
    """The artifacts table and the files behind it."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        artifacts_root: Path,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._conn = conn
        self._artifacts_root = Path(artifacts_root)
        self._clock = clock

    def _row(self, row: sqlite3.Row) -> ArtifactRecord:
        return ArtifactRecord(
            artifact_id=row["artifact_id"],
            job_id=row["job_id"],
            media_type=MediaType(row["media_type"]),
            mime_type=row["mime_type"],
            byte_size=int(row["byte_size"]),
            width=row["width"],
            height=row["height"],
            duration_ms=row["duration_ms"],
            storage=ArtifactStorage(row["storage"]),
            relative_path=row["relative_path"],
            legacy_path=row["legacy_path"],
            sha256=row["sha256"],
            ordinal=int(row["ordinal"]),
        )

    def get(self, job_id: str, artifact_id: str) -> ArtifactRecord | None:
        row = self._conn.execute(
            "SELECT * FROM artifacts WHERE job_id = ? AND artifact_id = ?",
            (job_id, artifact_id),
        ).fetchone()
        if row is None:
            return None
        return self._row(row)

    def list_for_job(self, job_id: str) -> list[ArtifactRecord]:
        rows = self._conn.execute(
            "SELECT * FROM artifacts WHERE job_id = ? ORDER BY ordinal ASC, artifact_id ASC",
            (job_id,),
        ).fetchall()
        return [self._row(row) for row in rows]

    def resolve_read_path(self, artifact: ArtifactRecord) -> Path:
        if artifact.storage is ArtifactStorage.OWNED:
            return self._artifacts_root / (artifact.relative_path or "")
        return Path(artifact.legacy_path or "")

    def safe_read_path(self, artifact: ArtifactRecord) -> Path | None:
        """Where the bytes of an artifact live, when they stay inside the folder.

        None when the file is not there, or when its path would leave the
        folder of this Mac.
        """

        if artifact.storage is ArtifactStorage.OWNED:
            return _inside(self._artifacts_root, artifact.relative_path)
        path = Path(artifact.legacy_path or "")
        try:
            return path if path.is_file() else None
        except OSError:
            return None

    def create_owned_from_temp(
        self,
        *,
        job_id: str,
        temp_path: Path,
        mime_type: str,
        media_type: MediaType,
        ordinal: int = 0,
        max_bytes: int | None = None,
        duration_ms: int | None = None,
        video_size: tuple[int | None, int | None] | None = None,
    ) -> ArtifactRecord:
        """Validate a fetched file, move it into place and record it.

        A clip carries the length and size its probe measured, when it was
        probed.
        """

        existing = self._conn.execute(
            "SELECT * FROM artifacts WHERE job_id = ? AND ordinal = ?",
            (job_id, ordinal),
        ).fetchone()
        if existing is not None:
            try:
                Path(temp_path).unlink()
            except OSError:
                pass
            return self._row(existing)

        source = Path(temp_path)
        if not source.is_file():
            raise StudioMacError(
                "connector_bad_response",
                "That service did not return a file.",
                status=502,
            )
        size = source.stat().st_size
        if size <= 0:
            raise StudioMacError(
                "connector_bad_response",
                "That service returned an empty file.",
                status=502,
            )
        limit = MAX_ARTIFACT_BYTES if max_bytes is None else int(max_bytes)
        if size > limit:
            raise StudioMacError(
                "payload_too_large", "That file is too large.", status=413
            )
        if not (mime_type or "").lower().startswith(
            ("image/", "video/", "audio/", "text/plain")
        ):
            raise StudioMacError(
                "unsupported_media_type",
                "That file type is not supported.",
                status=415,
            )
        width, height = _image_dimensions(source, media_type)
        if video_size is not None and width is None and height is None:
            width, height = video_size

        artifact_id = uuid.uuid4().hex
        job_dir = self._artifacts_root / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        extension = _extension_for(mime_type)
        relative_path = f"{job_id}/{artifact_id}{extension}"
        final_path = self._artifacts_root / relative_path
        _move(source, final_path)

        record = ArtifactRecord(
            artifact_id=artifact_id,
            job_id=job_id,
            media_type=media_type,
            mime_type=mime_type,
            byte_size=size,
            width=width,
            height=height,
            duration_ms=duration_ms,
            storage=ArtifactStorage.OWNED,
            relative_path=relative_path,
            legacy_path=None,
            sha256=_sha256(final_path),
            ordinal=ordinal,
        )
        try:
            self._conn.execute(
                """
                INSERT INTO artifacts (
                artifact_id, job_id, media_type, mime_type, byte_size, width, height,
                duration_ms, storage, relative_path, legacy_path, sha256, created_at,
                ordinal
                ) VALUES (
                :artifact_id, :job_id, :media_type, :mime_type, :byte_size, :width,
                :height, :duration_ms, :storage, :relative_path, :legacy_path, :sha256,
                :created_at, :ordinal
                )
                """,
                {
                "artifact_id": record.artifact_id,
                "job_id": record.job_id,
                "media_type": str(record.media_type),
                "mime_type": record.mime_type,
                "byte_size": record.byte_size,
                "width": record.width,
                "height": record.height,
                "duration_ms": record.duration_ms,
                "storage": str(record.storage),
                "relative_path": record.relative_path,
                "legacy_path": record.legacy_path,
                "sha256": record.sha256,
                "created_at": _stamp(self._clock()),
                "ordinal": record.ordinal,
                },
            )
        except Exception:
            try:
                final_path.unlink()
            except OSError:
                pass
            raise
        return record

    def set_video_facts(
        self,
        artifact_id: str,
        *,
        duration_ms: int | None,
        width: int | None,
        height: int | None,
    ) -> None:
        """Keep the length and size a probe measured for a clip that had none."""

        self._conn.execute(
            "UPDATE artifacts SET duration_ms = COALESCE(duration_ms, ?),"
            " width = COALESCE(width, ?), height = COALESCE(height, ?)"
            " WHERE artifact_id = ?",
            (duration_ms, width, height, artifact_id),
        )
    def create_legacy_reference(
        self,
        *,
        job_id: str,
        path: Path,
        mime_type: str,
        media_type: MediaType,
        ordinal: int = 0,
    ) -> ArtifactRecord:
        """Point at a file that already exists elsewhere. Nothing is moved."""

        target = Path(path)
        size = target.stat().st_size if target.is_file() else 0
        record = ArtifactRecord(
            artifact_id=uuid.uuid4().hex,
            job_id=job_id,
            media_type=media_type,
            mime_type=mime_type,
            byte_size=size,
            width=None,
            height=None,
            duration_ms=None,
            storage=ArtifactStorage.LEGACY_REFERENCE,
            relative_path=None,
            legacy_path=str(target),
            sha256=None,
            ordinal=ordinal,
        )
        self._conn.execute(
            """
            INSERT INTO artifacts (
                artifact_id, job_id, media_type, mime_type, byte_size, width, height,
                duration_ms, storage, relative_path, legacy_path, sha256, created_at,
                ordinal
            ) VALUES (
                :artifact_id, :job_id, :media_type, :mime_type, :byte_size, :width,
                :height, :duration_ms, :storage, :relative_path, :legacy_path, :sha256,
                :created_at, :ordinal
            )
            """,
            {
                "artifact_id": record.artifact_id,
                "job_id": record.job_id,
                "media_type": str(record.media_type),
                "mime_type": record.mime_type,
                "byte_size": record.byte_size,
                "width": record.width,
                "height": record.height,
                "duration_ms": record.duration_ms,
                "storage": str(record.storage),
                "relative_path": None,
                "legacy_path": record.legacy_path,
                "sha256": record.sha256,
                "created_at": _stamp(self._clock()),
                "ordinal": record.ordinal,
            },
        )
        return record

    def delete_owned_for_job(self, job_id: str) -> None:
        """Remove the artifacts of a job.

        An owned file is unlinked. A legacy reference only loses its row:
        the file it points at belongs to the old profile and is never touched.
        """

        for record in self.list_for_job(job_id):
            if record.storage is ArtifactStorage.OWNED:
                path = self.resolve_read_path(record)
                try:
                    path.unlink()
                except OSError:
                    pass
            self._conn.execute(
                "DELETE FROM artifacts WHERE artifact_id = ?", (record.artifact_id,)
            )
        job_dir = self._artifacts_root / job_id
        try:
            if job_dir.is_dir() and not any(job_dir.iterdir()):
                job_dir.rmdir()
        except OSError:
            pass


# --------------------------------------------------------------------------
# assets
# --------------------------------------------------------------------------


class AssetsRepository:
    """The assets table: the character, pose, outfit and location library."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        assets_root: Path,
        clock: Callable[[], datetime] = utc_now,
        artifacts: ArtifactsRepository | None = None,
    ) -> None:
        self._conn = conn
        self._assets_root = Path(assets_root)
        self._clock = clock
        self._artifacts = artifacts

    def _row(self, row: sqlite3.Row) -> AssetRecord:
        keys = row.keys()
        return AssetRecord(
            asset_id=row["asset_id"],
            kind=AssetKind(row["kind"]),
            display_name=row["display_name"],
            relative_path=row["relative_path"],
            mime_type=row["mime_type"],
            byte_size=int(row["byte_size"]),
            sha256=row["sha256"],
            source_job_id=row["source_job_id"],
            legacy_import_key=row["legacy_import_key"],
            created_at=_moment(row["created_at"]) or self._clock(),
            updated_at=_moment(row["updated_at"]) or self._clock(),
            # A row of the older build has no column of its own: it is the
            # front of a character with no other view.
            character_parent_id=(
                row["character_parent_id"]
                if "character_parent_id" in keys
                else None
            ),
            character_position=(
                int(row["character_position"]) if "character_position" in keys else 0
            ),
            appearance_note=(
                (row["appearance_note"] or "")
                if "appearance_note" in keys
                else ""
            ),
        )

    def _gallery_picture(self, asset_id: str, *, allow_private: bool = True) -> tuple[JobRecord, ArtifactRecord, Path]:
        """A gallery pick names existing bytes, never a new library row."""

        picture = parse_gallery_picture_id(asset_id)
        job = JobsRepository(self._conn).get(picture[0]) if picture else None
        if job is not None and job.hidden_private and not allow_private:
            raise StudioMacError(
                "invalid_request", "The Agent cannot use a Private picture.",
                status=422, field="asset_id", public=True,
            )
        artifact = None
        if (job is not None and picture is not None and job.state is JobState.COMPLETED
                and self._artifacts is not None):
            artifact = next((item for item in self._artifacts.list_for_job(job.job_id)
                             if item.artifact_id == picture[1]), None)
        path = self._artifacts.safe_read_path(artifact) if artifact is not None else None
        if (artifact is None or artifact.media_type is not MediaType.IMAGE
                or not artifact.mime_type.startswith("image/")
                or path is None or not path.is_file()):
            raise StudioMacError(
                "invalid_request", "That gallery picture is no longer available.",
                status=422, field="asset_id", public=True,
            )
        return job, artifact, path

    def metadata(self, asset_id: str) -> AssetRecord | None:
        """Historical descriptions survive a borrowed picture being removed."""

        try:
            return self.get(asset_id)
        except StudioMacError as exc:
            if asset_id.startswith("gallery:") and exc.status == 422:
                return None
            raise

    @staticmethod
    def require_library_item(asset_id: str) -> None:
        if asset_id.startswith("gallery:"):
            raise StudioMacError(
                "invalid_request", "That is a Gallery picture, not a library item.",
                status=400, field="asset_id", public=True,
            )

    def get(self, asset_id: str, *, allow_private: bool = True) -> AssetRecord | None:
        if isinstance(asset_id, str) and asset_id.startswith("gallery:"):
            job, artifact, _ = self._gallery_picture(asset_id, allow_private=allow_private)
            return AssetRecord(
                asset_id=asset_id, kind=None, display_name=job.created_at.isoformat(),
                relative_path=artifact.relative_path or "", mime_type=artifact.mime_type,
                byte_size=artifact.byte_size, sha256=artifact.sha256 or "",
                source_job_id=job.job_id, legacy_import_key=None,
                created_at=job.created_at, updated_at=job.created_at,
            )
        row = self._conn.execute(
            "SELECT * FROM assets WHERE asset_id = ?", (asset_id,)
        ).fetchone()
        if row is None:
            return None
        return self._row(row)

    def list(self, *, kind: AssetKind | None = None) -> list[AssetRecord]:
        """The library items. The other pictures of a character are not
        library items of their own: they belong to the character they
        are a view of."""

        if kind is None:
            rows = self._conn.execute(
                "SELECT * FROM assets WHERE character_parent_id IS NULL "
                "ORDER BY kind ASC, display_name COLLATE NOCASE ASC"
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM assets WHERE kind = ? AND character_parent_id IS NULL "
                "ORDER BY display_name COLLATE NOCASE ASC",
                (str(kind),),
            ).fetchall()
        return [self._row(row) for row in rows]

    def list_all(self) -> list[AssetRecord]:
        """Every row of the table: the library items and the other views
        of the characters."""

        rows = self._conn.execute(
            "SELECT * FROM assets "
            "ORDER BY kind ASC, display_name COLLATE NOCASE ASC, asset_id ASC"
        ).fetchall()
        return [self._row(row) for row in rows]

    def counts(self) -> dict[AssetKind, int]:
        counts = {kind: 0 for kind in AssetKind}
        rows = self._conn.execute(
            "SELECT kind, COUNT(*) AS total FROM assets "
            "WHERE character_parent_id IS NULL GROUP BY kind"
        ).fetchall()
        for row in rows:
            counts[AssetKind(row["kind"])] = int(row["total"])
        return counts

    def newest(self, *, kind: AssetKind, limit: int = 3) -> list[AssetRecord]:
        """The newest pictures of one library.

        The cards of the libraries show a few of the newest pictures of
        each one, so that a library may be recognised by them.
        """

        rows = self._conn.execute(
            "SELECT * FROM assets WHERE kind = ? AND character_parent_id IS NULL "
            "ORDER BY created_at DESC, asset_id DESC LIMIT ?",
            (str(kind), max(0, int(limit))),
        ).fetchall()
        return [self._row(row) for row in rows]

    def find_by_name(self, kind: AssetKind, display_name: str) -> AssetRecord | None:
        row = self._conn.execute(
            "SELECT * FROM assets WHERE kind = ? AND character_parent_id IS NULL "
            "AND display_name = ? COLLATE NOCASE",
            (str(kind), display_name),
        ).fetchone()
        if row is None:
            return None
        return self._row(row)

    def find_by_source_job(
        self, kind: AssetKind, job_id: str
    ) -> AssetRecord | None:
        """The library entry that a job made, when there is one.

        One job makes one entry of a library: the entry is found by the
        job that made it, so that the same job never makes it twice.
        """

        row = self._conn.execute(
            "SELECT * FROM assets WHERE kind = ? AND source_job_id = ? "
            "ORDER BY created_at ASC LIMIT 1",
            (str(kind), str(job_id)),
        ).fetchone()
        if row is None:
            return None
        return self._row(row)

    def find_by_legacy_import_key(self, key: str) -> AssetRecord | None:
        """The shipped or imported library picture with this stable mark."""

        row = self._conn.execute(
            "SELECT * FROM assets WHERE legacy_import_key = ?", (str(key),)
        ).fetchone()
        if row is None:
            return None
        return self._row(row)

    def resolve_read_path(self, asset: AssetRecord) -> Path:
        """Where the bytes of an asset live."""

        if asset.asset_id.startswith("gallery:"):
            return self._gallery_picture(asset.asset_id)[2]
        return self._assets_root / asset.relative_path

    def safe_read_path(self, asset: AssetRecord) -> Path | None:
        """Where the bytes of an asset live, when they stay inside the folder."""

        if asset.asset_id.startswith("gallery:"):
            return self._gallery_picture(asset.asset_id)[2]
        return _inside(self._assets_root, asset.relative_path)

    def create_from_bytes(
        self,
        *,
        kind: AssetKind,
        display_name: str,
        content: bytes,
        mime_type: str,
        source_job_id: str | None = None,
        legacy_import_key: str | None = None,
    ) -> AssetRecord:
        name = (display_name or "").strip()
        if not 1 <= len(name) <= 60:
            raise StudioMacError(
                "invalid_request",
                "The name must be between 1 and 60 characters.",
                status=400,
                field="name",
            )
        if not content:
            raise StudioMacError(
                "invalid_request", "The file was empty.", status=400
            )
        if not (mime_type or "").lower().startswith("image/"):
            raise StudioMacError(
                "unsupported_media_type",
                "That file type is not supported.",
                status=415,
            )
        if self.find_by_name(kind, name) is not None:
            raise StudioMacError(
                "duplicate_name", "That name is already used.", status=409
            )

        asset_id = uuid.uuid4().hex
        relative_path = f"{str(kind)}/{asset_id}{_extension_for(mime_type)}"
        destination = self._assets_root / relative_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)

        now = self._clock()
        record = AssetRecord(
            asset_id=asset_id,
            kind=kind,
            display_name=name,
            relative_path=relative_path,
            mime_type=mime_type,
            byte_size=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            source_job_id=source_job_id,
            legacy_import_key=legacy_import_key,
            created_at=now,
            updated_at=now,
        )
        try:
            self._conn.execute(
                """
                INSERT INTO assets (
                    asset_id, kind, display_name, relative_path, mime_type, byte_size,
                    sha256, source_job_id, legacy_import_key, created_at, updated_at
                ) VALUES (
                    :asset_id, :kind, :display_name, :relative_path, :mime_type,
                    :byte_size, :sha256, :source_job_id, :legacy_import_key,
                    :created_at, :updated_at
                )
                """,
                {
                    "asset_id": record.asset_id,
                    "kind": str(record.kind),
                    "display_name": record.display_name,
                    "relative_path": record.relative_path,
                    "mime_type": record.mime_type,
                    "byte_size": record.byte_size,
                    "sha256": record.sha256,
                    "source_job_id": record.source_job_id,
                    "legacy_import_key": legacy_import_key,
                    "created_at": _stamp(now),
                    "updated_at": _stamp(now),
                },
            )
        except sqlite3.IntegrityError as exc:
            destination.unlink(missing_ok=True)
            if "source_job_id" in str(exc):
                # The same job made this library once already.
                raise StudioMacError(
                    "invalid_request",
                    "That picture is already in the library.",
                    status=409,
                    field="source_job_id",
                ) from exc
            raise StudioMacError(
                "duplicate_name", "That name is already used.", status=409
            ) from exc
        return record

    def rename(self, asset_id: str, display_name: str) -> AssetRecord:
        """Give a library item another name.

        A character keeps one name: the other views of it are renamed
        with it, so that the labels of the jobs stay the same.
        """

        self.require_library_item(asset_id)
        name = (display_name or "").strip()
        if not 1 <= len(name) <= 60:
            raise StudioMacError(
                "invalid_request",
                "The name must be between 1 and 60 characters.",
                status=400,
                field="display_name",
            )
        record = self.get(asset_id)
        if record is None:
            raise StudioMacError(
                "asset_not_found", "That library item was not found.", status=404
            )
        stamp = _stamp(self._clock())
        self._conn.execute(
            "UPDATE assets SET display_name = ?, updated_at = ? WHERE asset_id = ?",
            (name, stamp, asset_id),
        )
        if record.character_parent_id is None:
            self._conn.execute(
                "UPDATE assets SET display_name = ?, updated_at = ? "
                "WHERE character_parent_id = ?",
                (name, stamp, asset_id),
            )
        updated = self.get(asset_id)
        assert updated is not None
        return updated

    # ---- the pictures of a character ----

    def character_set(self, root_id: str) -> list[AssetRecord]:
        """The pictures of a character, the front one first.

        The front of a character is the character itself, so the id of a
        character always stands for its front picture. The other views
        are rows of their own, hidden from the libraries.
        """

        root = self.get(root_id)
        if root is None:
            return []
        rows = self._conn.execute(
            "SELECT * FROM assets WHERE character_parent_id = ? "
            "ORDER BY character_position ASC, asset_id ASC",
            (str(root_id),),
        ).fetchall()
        return [root] + [self._row(row) for row in rows]

    def append_character_picture(
        self, root_id: str, *, content: bytes, mime_type: str
    ) -> AssetRecord:
        """Add one more picture to a character: the last of its set."""

        self.require_library_item(root_id)
        root = self.get(root_id)
        if root is None:
            raise StudioMacError(
                "asset_not_found", "That library item was not found.", status=404
            )
        if root.kind is not AssetKind.CHARACTER or root.character_parent_id is not None:
            raise StudioMacError(
                "invalid_request",
                "That is not a character.",
                status=400,
                field="asset_id",
            )
        if not content:
            raise StudioMacError(
                "invalid_request", "The file was empty.", status=400
            )
        if not (mime_type or "").lower().startswith("image/"):
            raise StudioMacError(
                "unsupported_media_type",
                "That file type is not supported.",
                status=415,
            )
        members = self.character_set(root_id)
        asset_id = uuid.uuid4().hex
        relative_path = f"{str(root.kind)}/{asset_id}{_extension_for(mime_type)}"
        destination = self._assets_root / relative_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
        now = self._clock()
        try:
            self._conn.execute(
                """
                INSERT INTO assets (
                    asset_id, kind, display_name, relative_path, mime_type, byte_size,
                    sha256, source_job_id, legacy_import_key, created_at, updated_at,
                    character_parent_id, character_position
                ) VALUES (
                    :asset_id, :kind, :display_name, :relative_path, :mime_type,
                    :byte_size, :sha256, NULL, NULL, :created_at, :updated_at,
                    :character_parent_id, :character_position
                )
                """,
                {
                    "asset_id": asset_id,
                    "kind": str(root.kind),
                    "display_name": root.display_name,
                    "relative_path": relative_path,
                    "mime_type": mime_type,
                    "byte_size": len(content),
                    "sha256": hashlib.sha256(content).hexdigest(),
                    "created_at": _stamp(now),
                    "updated_at": _stamp(now),
                    "character_parent_id": root.asset_id,
                    "character_position": len(members),
                },
            )
        except sqlite3.IntegrityError as exc:
            destination.unlink(missing_ok=True)
            raise StudioMacError(
                "invalid_request",
                "That picture could not be added to the character.",
                status=400,
            ) from exc
        added = self.get(asset_id)
        assert added is not None
        return added

    def _give_pictures(
        self,
        rows: list[AssetRecord],
        pictures: list[tuple[str, str, int, str, str | None]],
    ) -> None:
        """Give each row the picture of another row, in the order asked.

        A path belongs to one row only, so every row takes a spare path
        first and the real one after: the swap never leaves a path twice.
        A picture brings its own origin with it: the job that made it is
        the origin of the picture, not of the row that holds it.
        """

        stamp = _stamp(self._clock())
        for row in rows:
            self._conn.execute(
                "UPDATE assets SET relative_path = ?, updated_at = ? WHERE asset_id = ?",
                (
                    f"{str(row.kind)}/.swap-{uuid.uuid4().hex}.tmp",
                    stamp,
                    row.asset_id,
                ),
            )
        for row, picture in zip(rows, pictures):
            path, mime, size, sha, source_job_id = picture
            self._conn.execute(
                "UPDATE assets SET relative_path = ?, mime_type = ?, byte_size = ?, "
                "sha256 = ?, source_job_id = ?, updated_at = ? WHERE asset_id = ?",
                (path, mime, size, sha, source_job_id, stamp, row.asset_id),
            )

    def _number_pictures(self, rows: list[AssetRecord]) -> None:
        """Number the other pictures of a character from one, in order."""

        stamp = _stamp(self._clock())
        for position, row in enumerate(rows[1:], start=1):
            self._conn.execute(
                "UPDATE assets SET character_position = ?, updated_at = ? "
                "WHERE asset_id = ?",
                (position, stamp, row.asset_id),
            )

    def update_character(
        self,
        asset_id: str,
        *,
        display_name: str | None = None,
        appearance_note: str | None = None,
        reference_asset_ids: list[str] | None = None,
    ) -> AssetRecord:
        """Change a character: its name, its note, or the order of its
        pictures.

        Nothing changes when the order asked for is not the set of
        pictures the character has: a picture of another character is
        never taken in.
        """

        self.require_library_item(asset_id)
        root = self.get(asset_id)
        if root is None:
            raise StudioMacError(
                "asset_not_found", "That library item was not found.", status=404
            )
        if root.kind is not AssetKind.CHARACTER or root.character_parent_id is not None:
            raise StudioMacError(
                "invalid_request",
                "That is not a character.",
                status=400,
                field="asset_id",
            )
        members = self.character_set(asset_id)
        wanted: list[str] | None = None
        if reference_asset_ids is not None:
            wanted = [str(item) for item in reference_asset_ids]
            known = {row.asset_id for row in members}
            if (
                not wanted
                or len(wanted) != len(members)
                or len(set(wanted)) != len(wanted)
                or set(wanted) != known
            ):
                raise StudioMacError(
                    "invalid_request",
                    "The pictures of a character are the ones it already has.",
                    status=400,
                    field="reference_asset_ids",
                )
        with transaction(self._conn):
            if display_name is not None:
                self.rename(asset_id, display_name)
            if appearance_note is not None:
                self._conn.execute(
                    "UPDATE assets SET appearance_note = ?, updated_at = ? "
                    "WHERE asset_id = ?",
                    (appearance_note.strip(), _stamp(self._clock()), asset_id),
                )
            if wanted is not None:
                by_id = {row.asset_id: row for row in members}
                self._give_pictures(
                    members,
                    [
                        (
                            by_id[item].relative_path,
                            by_id[item].mime_type,
                            by_id[item].byte_size,
                            by_id[item].sha256,
                            by_id[item].source_job_id,
                        )
                        for item in wanted
                    ],
                )
        updated = self.get(asset_id)
        assert updated is not None
        return updated

    def remove_character_picture(
        self, root_id: str, reference_id: str
    ) -> AssetRecord:
        """Take one picture out of a character.

        The front picture is replaced by the next one, so the character
        keeps its name and its id. A character keeps at least one
        picture.
        """

        self.require_library_item(root_id)
        self.require_library_item(reference_id)
        members = self.character_set(root_id)
        if not members:
            raise StudioMacError(
                "asset_not_found", "That library item was not found.", status=404
            )
        if len(members) == 1:
            raise StudioMacError(
                "invalid_request",
                "A character keeps at least one picture.",
                status=400,
                field="reference_id",
            )
        index = next(
            (i for i, row in enumerate(members) if row.asset_id == reference_id), -1
        )
        if index < 0:
            raise StudioMacError(
                "asset_not_found", "That library item was not found.", status=404
            )
        removed = members[index]
        # The row that goes: the row of the picture that is taken out,
        # or - when the front is taken out - the row of the picture that
        # takes its place.
        dropped = members[index] if index > 0 else members[1]
        staying = [members[0]] + [
            row for row in members[1:] if row.asset_id != dropped.asset_id
        ]
        pictures = [
            (
                row.relative_path,
                row.mime_type,
                row.byte_size,
                row.sha256,
                row.source_job_id,
            )
            for row in members
            if row.asset_id != removed.asset_id
        ]
        gone = self._assets_root / removed.relative_path
        with transaction(self._conn):
            # The row that goes goes first: its path is free then, and the
            # picture that takes its place may take it. The whole is one
            # transaction: a failure leaves the character as it was.
            self._conn.execute(
                "DELETE FROM assets WHERE asset_id = ?", (dropped.asset_id,)
            )
            self._give_pictures(staying, pictures)
            self._number_pictures(staying)
        try:
            gone.unlink()
        except OSError:
            pass
        updated = self.get(root_id)
        assert updated is not None
        return updated

    def delete(self, asset_id: str) -> bool:
        """Remove a library item for good.

        A character takes all of its pictures with it: the files of the
        other views of it go too.
        """

        self.require_library_item(asset_id)
        record = self.get(asset_id)
        if record is None:
            return False
        if record.character_parent_id is None:
            members = self.character_set(asset_id)
        else:
            members = [record]
        paths = [self._assets_root / row.relative_path for row in members]
        for row in members[1:]:
            self._conn.execute(
                "DELETE FROM assets WHERE asset_id = ?", (row.asset_id,)
            )
        self._conn.execute("DELETE FROM assets WHERE asset_id = ?", (asset_id,))
        for path in paths:
            try:
                path.unlink()
            except OSError:
                pass
        if record.character_parent_id is not None:
            # The other pictures of the character move up.
            self._number_pictures(self.character_set(record.character_parent_id))
        return True


# --------------------------------------------------------------------------
# presets
# --------------------------------------------------------------------------


def _clean_kind(kind: str) -> str:
    clean = str(kind or "").strip().lower()
    if clean not in PRESET_KINDS:
        raise StudioMacError(
            "invalid_request",
            "A saved prompt must make a picture or a video.",
            status=400,
            field="kind",
        )
    return clean


class PresetsRepository:
    """The presets table: the saved prompts."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._conn = conn
        self._clock = clock

    def _row(self, row: sqlite3.Row) -> PresetRecord:
        return PresetRecord(
            preset_id=row["preset_id"],
            name=row["name"],
            prompt=row["prompt"],
            created_at=_moment(row["created_at"]) or self._clock(),
            updated_at=_moment(row["updated_at"]) or self._clock(),
            cover_job_id=row["cover_job_id"],
            cover_artifact_id=row["cover_artifact_id"],
            note=row["note"],
            # A row of the older build has no column of its own: it is a
            # picture until it says otherwise.
            kind=str(row["kind"]) if "kind" in row.keys() else "picture",
            show_chip=bool(row["show_chip"]) if "show_chip" in row.keys() else True,
        )

    def get(self, preset_id: str) -> PresetRecord | None:
        row = self._conn.execute(
            "SELECT * FROM presets WHERE preset_id = ?", (preset_id,)
        ).fetchone()
        if row is None:
            return None
        return self._row(row)

    def list(self) -> list[PresetRecord]:
        rows = self._conn.execute(
            "SELECT * FROM presets ORDER BY name COLLATE NOCASE ASC"
        ).fetchall()
        return [self._row(row) for row in rows]

    def count(self) -> int:
        row = self._conn.execute("SELECT COUNT(*) AS total FROM presets").fetchone()
        return int(row["total"])

    def newest_covers(self, limit: int = 3) -> list[PresetRecord]:
        """The prompts that stand for a picture, the newest first.

        Only the prompts that have a picture are of use here: a card
        shows pictures, and a prompt without one shows nothing. The
        order is the moment the prompt was saved, so that the newest
        words are the ones a card shows.
        """

        rows = self._conn.execute(
            "SELECT * FROM presets "
            "WHERE cover_job_id IS NOT NULL AND cover_artifact_id IS NOT NULL "
            "ORDER BY created_at DESC, name COLLATE NOCASE ASC LIMIT ?",
            (max(0, int(limit)),),
        ).fetchall()
        return [self._row(row) for row in rows]

    def create(
        self,
        *,
        name: str,
        prompt: str,
        legacy_import_key: str | None = None,
        note: str | None = None,
        kind: str = "picture",
    ) -> PresetRecord:
        clean_name = (name or "").strip()
        if not 1 <= len(clean_name) <= 120:
            raise StudioMacError(
                "invalid_request",
                "The name must be between 1 and 120 characters.",
                status=400,
                field="name",
            )
        if len(prompt or "") > 6000:
            raise StudioMacError(
                "invalid_request",
                "The prompt is too long.",
                status=400,
                field="prompt",
            )
        clean_note = (note or "").strip() or None
        if clean_note is not None and len(clean_note) > 120:
            raise StudioMacError(
                "invalid_request",
                "The note must be 120 characters at most.",
                status=400,
                field="note",
            )
        clean_kind = _clean_kind(kind)
        now = self._clock()
        record = PresetRecord(
            preset_id=uuid.uuid4().hex,
            name=clean_name,
            prompt=prompt or "",
            created_at=now,
            updated_at=now,
            note=clean_note,
            kind=clean_kind,
        )
        try:
            self._conn.execute(
                """
                INSERT INTO presets (
                    preset_id, name, prompt, created_at, updated_at,
                    legacy_import_key, note, kind
                ) VALUES (
                    :preset_id, :name, :prompt, :created_at, :updated_at,
                    :legacy_import_key, :note, :kind
                )
                """,
                {
                    "preset_id": record.preset_id,
                    "name": record.name,
                    "prompt": record.prompt,
                    "created_at": _stamp(now),
                    "updated_at": _stamp(now),
                    "legacy_import_key": legacy_import_key,
                    "note": clean_note,
                    "kind": clean_kind,
                },
            )
        except sqlite3.IntegrityError as exc:
            raise StudioMacError(
                "duplicate_name", "That name is already used.", status=409
            ) from exc
        return record

    def update(
        self,
        preset_id: str,
        *,
        name: str,
        prompt: str,
        kind: str | None = None,
        show_chip: bool | None = None,
    ) -> PresetRecord:
        current = self.get(preset_id)
        if current is None:
            raise StudioMacError(
                "preset_not_found", "That saved prompt is not known on this Mac.", status=404
            )
        clean_name = (name or "").strip()
        if not 1 <= len(clean_name) <= 120:
            raise StudioMacError(
                "invalid_request",
                "The name must be between 1 and 120 characters.",
                status=400,
                field="name",
            )
        if len(prompt or "") > 6000:
            raise StudioMacError(
                "invalid_request",
                "The prompt is too long.",
                status=400,
                field="prompt",
            )
        # A kind that is not named keeps the one the prompt has.
        clean_kind = current.kind if kind is None else _clean_kind(kind)
        chip = current.show_chip if show_chip is None else bool(show_chip)
        try:
            self._conn.execute(
                "UPDATE presets SET name = ?, prompt = ?, kind = ?, show_chip = ?,"
                " updated_at = ? WHERE preset_id = ?",
                (
                    clean_name,
                    prompt or "",
                    clean_kind,
                    1 if chip else 0,
                    _stamp(self._clock()),
                    preset_id,
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise StudioMacError(
                "duplicate_name", "That name is already used.", status=409
            ) from exc
        updated = self.get(preset_id)
        assert updated is not None
        return updated

    def set_kind(self, preset_id: str, *, kind: str) -> PresetRecord:
        """Say what this prompt makes, without touching its words.

        The name and the words of a prompt are never written over by
        this: only the kind is said, and the moment of the last change
        stays as it was.
        """

        current = self.get(preset_id)
        if current is None:
            raise StudioMacError(
                "preset_not_found", "That saved prompt is not known on this Mac.", status=404
            )
        clean_kind = _clean_kind(kind)
        self._conn.execute(
            "UPDATE presets SET kind = ? WHERE preset_id = ?",
            (clean_kind, preset_id),
        )
        updated = self.get(preset_id)
        assert updated is not None
        return updated

    def delete(self, preset_id: str) -> bool:
        cursor = self._conn.execute(
            "DELETE FROM presets WHERE preset_id = ?", (preset_id,)
        )
        return cursor.rowcount > 0

    # -- the picture that stands for a prompt --------------------------------

    def set_cover(self, preset_id: str, *, job_id: str, artifact_id: str) -> PresetRecord:
        """The picture that stands for this prompt from now on.

        The job that made it is kept with it: a picture that is taken
        away with its job takes the cover of the prompt with it.
        """

        current = self.get(preset_id)
        if current is None:
            raise StudioMacError(
                "preset_not_found",
                "That saved prompt is not known on this Mac.",
                status=404,
            )
        self._conn.execute(
            "UPDATE presets SET cover_job_id = ?, cover_artifact_id = ? "
            "WHERE preset_id = ?",
            (job_id, artifact_id, preset_id),
        )
        updated = self.get(preset_id)
        assert updated is not None
        return updated

    def compare_and_set_cover(
        self,
        preset_id: str,
        *,
        expected_job_id: str | None,
        expected_artifact_id: str | None,
        job_id: str,
        artifact_id: str,
    ) -> bool:
        """Set a cover only while it is still the cover the caller saw."""

        cursor = self._conn.execute(
            "UPDATE presets SET cover_job_id = ?, cover_artifact_id = ? "
            "WHERE preset_id = ? AND cover_job_id IS ? AND cover_artifact_id IS ?",
            (job_id, artifact_id, preset_id, expected_job_id, expected_artifact_id),
        )
        return cursor.rowcount > 0

    def clear_cover(self, preset_id: str) -> bool:
        """Take the picture away from this prompt.

        It says whether there was one: a prompt that never had a picture
        is left as it was.
        """

        cursor = self._conn.execute(
            "UPDATE presets SET cover_job_id = NULL, cover_artifact_id = NULL "
            "WHERE preset_id = ? AND cover_job_id IS NOT NULL",
            (preset_id,),
        )
        return cursor.rowcount > 0

    def clear_cover_for_job(self, job_id: str) -> int:
        """Take the picture away from every prompt that pointed at a job.

        A picture that is deleted with its job leaves no broken image
        behind: the prompt is left without a picture, and the sweep may
        make it a new one.
        """

        cursor = self._conn.execute(
            "UPDATE presets SET cover_job_id = NULL, cover_artifact_id = NULL "
            "WHERE cover_job_id = ?",
            (job_id,),
        )
        return cursor.rowcount

    def list_without_cover(self) -> list[PresetRecord]:
        """The prompts that have no picture yet.

        These are the prompts the sweep of the prompt pictures takes on.
        """

        rows = self._conn.execute(
            "SELECT * FROM presets WHERE cover_job_id IS NULL "
            "ORDER BY name COLLATE NOCASE ASC"
        ).fetchall()
        return [self._row(row) for row in rows]

    def clear_all_covers(self) -> int:
        """Every prompt is left without a picture.

        The pictures of the covers are gone with the jobs that made
        them: no prompt is left pointing at a picture that is not there.
        """

        cursor = self._conn.execute(
            "UPDATE presets SET cover_job_id = NULL, cover_artifact_id = NULL "
            "WHERE cover_job_id IS NOT NULL"
        )
        return cursor.rowcount


# --------------------------------------------------------------------------
# recipes
# --------------------------------------------------------------------------


class RecipesRepository:
    """The recipes table: one ordered card document per recipe."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._conn = conn
        self._clock = clock

    def _row(self, row: sqlite3.Row) -> RecipeRecord:
        document = _unjson(row["document_json"])
        if document is None:
            raise StudioMacError("internal_error", "That recipe could not be read.", status=500)
        return RecipeRecord(
            recipe_id=row["recipe_id"],
            name=row["name"],
            document=document,
            created_at=_moment(row["created_at"]) or self._clock(),
            updated_at=_moment(row["updated_at"]) or self._clock(),
        )

    def create(self, *, name: str, cards: list[dict[str, Any]]) -> RecipeRecord:
        now = self._clock()
        record = RecipeRecord(
            recipe_id=uuid.uuid4().hex,
            name=name,
            document={
                "revision": 1,
                "cards": cards,
                "paused_after_card_id": None,
            },
            created_at=now,
            updated_at=now,
        )
        self._conn.execute(
            "INSERT INTO recipes (recipe_id, name, document_json, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                record.recipe_id,
                record.name,
                _json(record.document),
                _stamp(record.created_at),
                _stamp(record.updated_at),
            ),
        )
        return record

    def get(self, recipe_id: str) -> RecipeRecord | None:
        row = self._conn.execute(
            "SELECT * FROM recipes WHERE recipe_id = ?", (recipe_id,)
        ).fetchone()
        return self._row(row) if row is not None else None

    def list(self) -> list[RecipeRecord]:
        rows = self._conn.execute(
            "SELECT * FROM recipes ORDER BY updated_at DESC, recipe_id DESC"
        ).fetchall()
        return [self._row(row) for row in rows]

    def update(
        self,
        recipe_id: str,
        *,
        name: str,
        cards: list[dict[str, Any]],
        expected_revision: int,
        paused_after_card_id: str | None = None,
    ) -> RecipeRecord:
        current = self.get(recipe_id)
        if current is None:
            raise StudioMacError(
                "recipe_not_found", "That recipe is not known on this Mac.", status=404
            )
        revision = int(current.document.get("revision") or 0)
        if revision != expected_revision:
            raise StudioMacError(
                "recipe_revision_conflict",
                "That recipe changed. Load it again before saving.",
                status=409,
            )
        now = self._clock()
        document = dict(current.document)
        # The take history is the server's own: whatever a client sends for it
        # is dropped, and the history of a card that is still here is kept.
        previous = {
            str(card.get("card_id")): card
            for card in document.get("cards") or []
            if isinstance(card, dict)
        }
        merged: list[dict[str, Any]] = []
        for card in cards:
            data = dict(card)
            old = previous.get(str(card.get("card_id")))
            if old is not None:
                data["takes"] = self.preserved_takes(old)
            merged.append(data)
        document.update(
            revision=revision + 1,
            cards=merged,
            paused_after_card_id=paused_after_card_id,
        )
        cursor = self._conn.execute(
            "UPDATE recipes SET name = ?, document_json = ?, updated_at = ? "
            "WHERE recipe_id = ? AND document_json = ?",
            (
                name,
                _json(document),
                _stamp(now),
                recipe_id,
                _json(current.document),
            ),
        )
        if cursor.rowcount != 1:
            raise StudioMacError(
                "recipe_revision_conflict",
                "That recipe changed. Load it again before saving.",
                status=409,
            )
        updated = self.get(recipe_id)
        assert updated is not None
        return updated

    def set_card_runtime(
        self, recipe_id: str, card_id: str, **fields: Any
    ) -> RecipeRecord:
        """Change only the server-owned state of one card."""

        allowed = {"status", "job_id", "output", "error", "started_at"}
        if not fields or set(fields) - allowed:
            raise ValueError("only recipe card runtime fields may be changed")
        current = self.get(recipe_id)
        if current is None:
            raise StudioMacError(
                "recipe_not_found", "That recipe is not known on this Mac.", status=404
            )
        document = dict(current.document)
        cards = [dict(card) for card in document.get("cards") or []]
        changed = False
        for card in cards:
            if card.get("card_id") == card_id:
                card.update(fields)
                changed = True
                break
        if not changed:
            raise StudioMacError(
                "recipe_invalid", f"Card {card_id}: is not in this recipe", status=422
            )
        document["cards"] = cards
        now = self._clock()
        self._conn.execute(
            "UPDATE recipes SET document_json = ?, updated_at = ? WHERE recipe_id = ?",
            (_json(document), _stamp(now), recipe_id),
        )
        updated = self.get(recipe_id)
        assert updated is not None
        return updated

    def set_paused_after_restart(
        self, recipe_id: str, paused: bool
    ) -> RecipeRecord:
        """Keep whether an interrupted recipe awaits the operator."""

        current = self.get(recipe_id)
        if current is None:
            raise StudioMacError(
                "recipe_not_found", "That recipe is not known on this Mac.", status=404
            )
        document = dict(current.document)
        document["paused_after_restart"] = bool(paused)
        now = self._clock()
        self._conn.execute(
            "UPDATE recipes SET document_json = ?, updated_at = ? WHERE recipe_id = ?",
            (_json(document), _stamp(now), recipe_id),
        )
        updated = self.get(recipe_id)
        assert updated is not None
        return updated

    def delete(self, recipe_id: str) -> bool:
        cursor = self._conn.execute("DELETE FROM recipes WHERE recipe_id = ?", (recipe_id,))
        return cursor.rowcount > 0

    # -- the results a card made, and the one that is chosen ----------------

    def _write_document(self, recipe_id: str, document: dict[str, Any]) -> RecipeRecord:
        """Write the whole document of a recipe in one statement."""

        now = self._clock()
        self._conn.execute(
            "UPDATE recipes SET document_json = ?, updated_at = ? WHERE recipe_id = ?",
            (_json(document), _stamp(now), recipe_id),
        )
        updated = self.get(recipe_id)
        assert updated is not None
        return updated

    def _legacy_take(self, card: dict[str, Any]) -> dict[str, Any] | None:
        """The result of a card that was made before takes were kept.

        A card that was done before this feature has no take of its own: its
        job (or its library picture) is the take it always had.
        """

        output = card.get("output")
        if not isinstance(output, dict) or not output:
            return None
        asset_id = output.get("asset_id")
        job_id = output.get("job_id")
        if asset_id:
            take_id, take_job = str(asset_id), None
        elif job_id:
            take_id, take_job = str(job_id), str(job_id)
        else:
            return None
        stamp = card.get("started_at")
        moment: datetime | None = None
        if isinstance(stamp, datetime):
            moment = stamp
        elif isinstance(stamp, str) and stamp:
            try:
                moment = datetime.fromisoformat(stamp)
            except ValueError:
                moment = None
        if moment is None:
            moment = self._clock()
        return {
            "take_id": take_id,
            "job_id": take_job,
            "output": dict(output),
            "completed_at": _stamp(moment),
        }

    def preserved_takes(self, card: dict[str, Any]) -> list[dict[str, Any]]:
        """The take history of one card, with its current result kept as one.

        The history is never shortened: a result that was made and is not in
        the list yet is added, so that no result is ever lost.
        """

        takes: list[dict[str, Any]] = []
        known: set[str] = set()
        for take in card.get("takes") or []:
            if not isinstance(take, dict):
                continue
            takes.append(dict(take))
            known.add(str(take.get("take_id")))
        legacy = self._legacy_take(card)
        if legacy is not None and legacy["take_id"] not in known:
            takes.append(legacy)
        return takes

    def reset_cards(self, recipe_id: str, card_ids: Collection[str]) -> RecipeRecord:
        """Send these cards back to waiting, keeping their take history."""

        current = self.get(recipe_id)
        if current is None:
            raise StudioMacError(
                "recipe_not_found", "That recipe is not known on this Mac.", status=404
            )
        wanted = {str(card_id) for card_id in card_ids}
        document = dict(current.document)
        cards = [dict(card) for card in document.get("cards") or []]
        for card in cards:
            if str(card.get("card_id")) not in wanted:
                continue
            card["takes"] = self.preserved_takes(card)
            card.update(
                status="waiting",
                job_id=None,
                output=None,
                error=None,
                started_at=None,
                selected_take_id=None,
            )
        document["cards"] = cards
        return self._write_document(recipe_id, document)

    def record_card_take(
        self,
        recipe_id: str,
        card_id: str,
        take: dict[str, Any],
        *,
        pause: bool = False,
    ) -> RecipeRecord:
        """Record one finished result as a take, choose it, and maybe wait.

        The result, the choice and the wait are written together, so that a
        reader never sees half of a result. A result that comes again changes
        nothing: the choice the operator made stays.
        """

        current = self.get(recipe_id)
        if current is None:
            raise StudioMacError(
                "recipe_not_found", "That recipe is not known on this Mac.", status=404
            )
        document = dict(current.document)
        cards = [dict(card) for card in document.get("cards") or []]
        take_id = str(take.get("take_id"))
        for card in cards:
            if str(card.get("card_id")) != card_id:
                continue
            takes = [
                dict(item)
                for item in (card.get("takes") or [])
                if isinstance(item, dict)
            ]
            known = next(
                (item for item in takes if str(item.get("take_id")) == take_id), None
            )
            if known is None:
                takes.append(dict(take))
                chosen: dict[str, Any] | None = dict(take)
            elif card.get("status") == "done" and card.get("selected_take_id"):
                # The same result came again: the choice stays as it is.
                chosen = None
            else:
                chosen = known
            if chosen is not None:
                card["takes"] = takes
                card.update(
                    status="done",
                    job_id=chosen.get("job_id"),
                    output=chosen.get("output"),
                    error=None,
                    selected_take_id=take_id,
                )
            if pause:
                document["paused_after_card_id"] = card_id
            break
        else:
            raise StudioMacError(
                "recipe_invalid", f"Card {card_id}: is not in this recipe", status=422
            )
        document["cards"] = cards
        return self._write_document(recipe_id, document)

    def select_card_take(
        self, recipe_id: str, card_id: str, take_id: str
    ) -> RecipeRecord:
        """Choose one result of a card; the cards after it go back to waiting.

        Their histories stay: a result that was made is still there to choose.
        """

        current = self.get(recipe_id)
        if current is None:
            raise StudioMacError(
                "recipe_not_found", "That recipe is not known on this Mac.", status=404
            )
        document = dict(current.document)
        cards = [dict(card) for card in document.get("cards") or []]
        index = next(
            (
                number
                for number, card in enumerate(cards)
                if str(card.get("card_id")) == str(card_id)
            ),
            None,
        )
        if index is None:
            raise StudioMacError(
                "recipe_invalid",
                f"Card {card_id}: is not in this recipe",
                status=422,
                public=True,
            )
        card = cards[index]
        chosen = next(
            (
                item
                for item in (card.get("takes") or [])
                if isinstance(item, dict)
                and str(item.get("take_id")) == str(take_id)
            ),
            None,
        )
        if chosen is None:
            raise StudioMacError(
                "recipe_invalid",
                f"Card {card_id}: has no result {take_id}",
                status=422,
                public=True,
            )
        if str(card.get("selected_take_id")) == str(take_id):
            return current
        card.update(
            status="done",
            job_id=chosen.get("job_id"),
            output=chosen.get("output"),
            error=None,
            selected_take_id=str(take_id),
        )
        for later in cards[index + 1 :]:
            later["takes"] = self.preserved_takes(later)
            later.update(
                status="waiting",
                job_id=None,
                output=None,
                error=None,
                started_at=None,
                selected_take_id=None,
            )
        cursor = document.get("paused_after_card_id")
        if cursor:
            cursor_index = next(
                (
                    number
                    for number, item in enumerate(cards)
                    if str(item.get("card_id")) == str(cursor)
                ),
                None,
            )
            if cursor_index is None or cursor_index > index:
                # The choice was made at an earlier card: the recipe waits
                # where the choice was made, not further on.
                document["paused_after_card_id"] = None
        document["cards"] = cards
        return self._write_document(recipe_id, document)

    def set_recipe_pause(self, recipe_id: str, card_id: str | None) -> RecipeRecord:
        """Remember (or forget) the card the recipe waits at."""

        current = self.get(recipe_id)
        if current is None:
            raise StudioMacError(
                "recipe_not_found", "That recipe is not known on this Mac.", status=404
            )
        document = dict(current.document)
        document["paused_after_card_id"] = card_id
        return self._write_document(recipe_id, document)
