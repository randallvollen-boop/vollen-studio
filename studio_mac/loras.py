"""The LoRA library: the operator's own LoRAs, kept for this Mac.

A LoRA is a safetensors file the operator uploads: a small set of weights
that rides the model of a family and nudges it towards one look. The file
goes into ComfyUI's own ``models/loras`` folder, under the ``studio-mac``
subfolder, so that ComfyUI can read it like any other LoRA.

Only the header of the file is read, and only the header: the first eight
bytes (the length of the header) and the header itself. No tensor is loaded,
nothing is ever unpickled, and a file that is not a safetensors file is
refused with a sentence the operator can act on. The header is held to the
shape of a real one: every tensor says what it is and where its bytes are,
the tensors sit next to one another, and the last one ends where the file
ends.

The header also says which family the LoRA belongs to. A Qwen-Image LoRA
carries ``transformer_blocks`` together with the ``img_mlp``/``txt_mlp`` (or
``img_mod``/``txt_mod``) keys of the Qwen transformer; a FLUX.2 LoRA
carries ``double_blocks`` or ``single_blocks`` (a diffusers file says
``single_transformer_blocks``). The names that say it live in the spec of
the family itself, so a new family says what its LoRAs look like. A header
that says neither leaves the family to the operator, who is asked which
model the LoRA is for. What the file says always wins: a family that was
asked for and contradicts the file is ignored, and the answer says so.

The row of a LoRA lives in its own table. The file lives in the folder
ComfyUI reads. Deleting a LoRA takes away the row and that one file, and
never any other file.

When the picture service is on another machine, that folder is not the one
the renders read. A LoRA is then installed on that machine instead, and
the routes here refuse to put one in or take one away
(``studio_mac/api/loras.py``).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

from studio_mac.db import transaction
from studio_mac.errors import StudioMacError, friendly_message
from studio_mac.families import (
    family_by_id,
    families,
    lora_family_of,
)
from studio_mac.limits import ABSOLUTE_MAX_LORAS

#: The most LoRAs one picture may carry.
MAX_LORAS = ABSOLUTE_MAX_LORAS

#: The biggest LoRA this Mac keeps: two gigabytes.
MAX_LORA_BYTES = 2 * 1024 * 1024 * 1024

#: The only file type a LoRA may be. A .ckpt, a .pt or a .bin is refused:
#: they are not read here, and this Mac never unpickles anything.
LORA_SUFFIX = ".safetensors"

#: The folder of ComfyUI that holds the LoRAs.
LORAS_FOLDER = "loras"

#: The subfolder of it that holds the LoRAs of this product. ComfyUI
#: names a LoRA by its path inside ``models/loras``, so the LoRA of this
#: studio is known as ``studio-mac/<file>``.
LORA_SUBFOLDER = "studio-mac"

#: The families a LoRA may belong to. They are the families that draw on
#: this Mac and take a LoRA; the family says so in its own spec.
LORA_FAMILIES: tuple[str, ...] = tuple(
    family.id
    for family in families()
    if family.accepts_loras and not family.placeholder
)

#: The strength of a LoRA: how hard it pushes. Zero is off, two is twice
#: as hard as the file asks for.
MIN_STRENGTH = 0.0
MAX_STRENGTH = 2.0
DEFAULT_STRENGTH = 1.0

#: The longest a display name may be.
MAX_NAME_CHARS = 60

#: The longest the trigger words may be.
MAX_TRIGGER_CHARS = 200

#: The biggest header this Mac reads. A LoRA with more keys than this is
#: not a file this product accepts.
MAX_HEADER_BYTES = 64 * 1024 * 1024

#: The key of the one entry of a header that is not a tensor.
METADATA_KEY = "__metadata__"

#: The dtypes a safetensors file may hold. A header that says anything
#: else is not a header this product reads.
SAFETENSORS_DTYPES: frozenset[str] = frozenset(
    {
        "F64",
        "F32",
        "F16",
        "BF16",
        "I64",
        "I32",
        "I16",
        "I8",
        "U8",
        "BOOL",
        "F8_E4M3",
        "F8_E5M2",
    }
)

#: The key of the Qwen-Image LoRA: the transformer blocks of the model.
#: The keys that name a family live in the spec of that family: the
#: Qwen blocks with their evidence, and the FLUX blocks without.

#: How many names a file may try before the Mac gives up.
MAX_NAME_ATTEMPTS = 1000

#: What the operator is told when a file is not a safetensors file.
NOT_SAFETENSORS_MESSAGE = (
    "That file is not a safetensors LoRA. Only .safetensors files are read."
)

#: What the operator is told when the header is not the shape of one.
BAD_HEADER_MESSAGE = (
    "That file is not a safetensors LoRA. Its header does not describe its "
    "bytes."
)

#: What the operator is told when the family of a LoRA cannot be guessed.
FAMILY_UNKNOWN_MESSAGE = (
    "This Mac could not tell which model that LoRA is for. Choose the family."
)

#: What the answer says when the file says which model it is for and the
#: family that was asked for says another one.
FAMILY_MISMATCH_NOTE = (
    "The file says it is a {family} LoRA, so that is what it was kept as. "
    "The family that was asked for was not used."
)

#: Every run of characters that is not safe in a file name.
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")

#: A name that already carries a number: ``thing-2``.
_NUMBERED = re.compile(r"^(?P<stem>.+)-(?P<number>\d+)$")


def utc_now() -> datetime:
    """The clock this repository shares with the rest of the product."""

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
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


@dataclass(frozen=True, slots=True)
class LoraRecord:
    """One LoRA of the library."""

    lora_id: str
    name: str
    file_name: str
    family_id: str
    size_bytes: int
    sha256: str
    trigger_words: str | None
    default_strength: float
    created_at: datetime
    #: What the answer said about the upload, when it had something to
    #: say. It is not kept: it is about the upload, not about the LoRA.
    note: str | None = None

    @property
    def comfy_name(self) -> str:
        """The name ComfyUI knows this LoRA by."""

        return f"{LORA_SUBFOLDER}/{self.file_name}"


@dataclass(frozen=True, slots=True)
class ResolvedLora:
    """One LoRA of a request, ready for the graph.

    ``comfy_name`` is the name ComfyUI knows the file by. ``label`` is the
    name the recipe carries: the name the operator gave a LoRA of this
    Mac.
    """

    comfy_name: str
    strength: float = 1.0
    label: str | None = None
    #: The family the LoRA belongs to.
    family_id: str = ""


def family_label(family_id: str | None) -> str:
    """The name of a family, said in words."""

    wanted = str(family_id or "").strip()
    family = family_by_id.get(wanted)
    if family is not None:
        return family.label
    return wanted or "Unknown"


def known_family(family_id: str | None) -> str | None:
    """The family of a LoRA, when this Mac knows it."""

    wanted = str(family_id or "").strip()
    return wanted if wanted in LORA_FAMILIES else None


def _not_safetensors() -> StudioMacError:
    """The refusal of a file that is not a safetensors file."""

    return StudioMacError(
        "unsupported_media_type", NOT_SAFETENSORS_MESSAGE, status=415
    )


def _bad_header() -> StudioMacError:
    """The refusal of a header that is not the shape of one."""

    return StudioMacError(
        "unsupported_media_type", BAD_HEADER_MESSAGE, status=415
    )


def validate_header(
    header: dict[str, Any], *, header_len: int, file_size: int | None = None
) -> None:
    """The header of a safetensors file, held to the shape of one.

    Every entry but ``__metadata__`` must be a tensor: a dtype this
    product knows, a shape of whole numbers that are not negative, and
    the two places in the file where its bytes are. The tensors sit next
    to one another, from the first byte of the file, and the last one
    ends where the file ends.

    ``file_size`` is the size of the whole file. When it is not known -
    the header alone was read - the bytes of the tensors are not held to
    the size of the file.

    Nothing but the header is read: the bytes of the tensors are never
    looked at.
    """

    offsets: list[tuple[int, int]] = []
    for name, entry in header.items():
        if name == METADATA_KEY:
            continue
        if not isinstance(entry, dict):
            raise _bad_header()
        dtype = entry.get("dtype")
        if not isinstance(dtype, str) or dtype not in SAFETENSORS_DTYPES:
            raise _bad_header()
        shape = entry.get("shape")
        if not isinstance(shape, list) or not all(
            _is_whole(item) and item >= 0 for item in shape
        ):
            raise _bad_header()
        span = entry.get("data_offsets")
        if (
            not isinstance(span, list)
            or len(span) != 2
            or not all(_is_whole(item) for item in span)
        ):
            raise _bad_header()
        start, end = int(span[0]), int(span[1])
        if not 0 <= start <= end:
            raise _bad_header()
        offsets.append((start, end))
    # The tensors sit next to one another, from the first byte of them.
    end_of_previous = 0
    for start, end in sorted(offsets):
        if start != end_of_previous:
            raise _bad_header()
        end_of_previous = end
    if file_size is not None:
        # The last tensor ends where the file ends.
        if end_of_previous + 8 + int(header_len) != int(file_size):
            raise _bad_header()


def _is_whole(value: Any) -> bool:
    """Whether a value is a whole number, and not a yes or a no."""

    return isinstance(value, int) and not isinstance(value, bool)


def parse_safetensors_header(data: bytes, *, file_size: int | None = None) -> dict[str, Any]:
    """The header of a safetensors file, from its first bytes.

    The first eight bytes say how long the header is; the header itself
    is JSON. A file that is not a safetensors file - a pickle, a text
    file, a picture - is refused with a sentence the operator can act on.
    Nothing is ever unpickled, and the header is held to the shape of
    one.
    """

    raw = bytes(data or b"")
    if len(raw) < 8:
        raise _not_safetensors()
    length = int.from_bytes(raw[:8], "little", signed=False)
    if length <= 0 or length > MAX_HEADER_BYTES:
        raise _not_safetensors()
    body = raw[8 : 8 + length]
    if len(body) < length:
        raise _not_safetensors()
    try:
        header = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise _not_safetensors() from exc
    if not isinstance(header, dict):
        raise _not_safetensors()
    validate_header(header, header_len=length, file_size=file_size)
    return header


def read_safetensors_header(path: Path) -> dict[str, Any]:
    """The header of a safetensors file: the names of its tensors.

    Only the header is read. A file that is not a safetensors file is
    refused with a sentence the operator can act on.
    """

    try:
        with Path(path).open("rb") as handle:
            raw = handle.read(8)
            if len(raw) < 8:
                raise _not_safetensors()
            length = int.from_bytes(raw, "little", signed=False)
            if length <= 0 or length > MAX_HEADER_BYTES:
                raise _not_safetensors()
            data = handle.read(length)
        size = Path(path).stat().st_size
    except OSError as exc:
        raise StudioMacError(
            "invalid_request", "That file could not be read.", status=400
        ) from exc
    return parse_safetensors_header(raw + data, file_size=size)


def header_keys(header: dict[str, Any]) -> list[str]:
    """The names of the tensors in a header."""

    return [str(key) for key in header.keys()]


def guess_family(header: dict[str, Any]) -> str | None:
    """The family a LoRA belongs to, guessed from the names in its header.

    The names are read as one text, and the family that names itself
    strongest wins: the FLUX keys are read before the Qwen ones, because
    the diffusers name of the single blocks
    (``single_transformer_blocks``) carries the Qwen name inside it.

    A Qwen-Image LoRA carries the blocks of the Qwen transformer and the
    keys that only that transformer has. The blocks alone are not enough:
    other models have blocks of their own, so a header that says only
    ``transformer_blocks`` leaves the family to the operator.

    None when the header says neither: the operator is then asked which
    model the LoRA is for.
    """

    joined = "\n".join(header_keys(header))
    return lora_family_of(joined)


def safe_file_name(name: str) -> str:
    """The file name a LoRA is kept under.

    The name the file came with, with every run of characters that is not
    safe in a file name turned into a dash. The extension is always
    ``.safetensors``.
    """

    stem = Path(str(name or "").strip()).name
    stem = _UNSAFE.sub("-", stem).strip("-._")
    if not stem:
        stem = "lora"
    if not stem.lower().endswith(LORA_SUFFIX):
        stem += LORA_SUFFIX
    # The name is cut short, never its ending: the file always ends in
    # .safetensors.
    if len(stem) > 120:
        stem = stem[: 120 - len(LORA_SUFFIX)] + LORA_SUFFIX
    return stem


def _stem_of(file_name: str) -> str:
    """The name of a file without its ending."""

    name = str(file_name or "")
    if name.lower().endswith(LORA_SUFFIX):
        return name[: -len(LORA_SUFFIX)]
    return name


def _names_beside(file_name: str) -> Iterator[str]:
    """The names beside a name that is taken: ``-2``, ``-3`` and so on.

    A name that already carries a number carries on from it: ``thing-2``
    becomes ``thing-3``, not ``thing-2-2``.
    """

    stem = _stem_of(file_name)
    number = 2
    match = _NUMBERED.match(stem)
    if match is not None:
        stem = match.group("stem")
        number = int(match.group("number")) + 1
    while True:
        yield f"{stem}-{number}{LORA_SUFFIX}"
        number += 1


def publish_file(folder: Path, source: Path, file_name: str) -> tuple[str, Path]:
    """Give a file its real name in a folder, without ever replacing one.

    The file is linked, not moved over the top of another one: a name
    that another upload has taken in the meantime gets a number beside
    it, and nothing that is already there is ever touched.

    A folder that cannot link (a network share, a card that is not
    NTFS) gets a copy instead: the copy is made under a name of its
    own, and it never goes over a file that is already there either.

    The source is taken away once the file has its name: it was the
    temporary file of the upload.
    """

    folder = Path(folder)
    source = Path(source)
    names = _names_beside(file_name)
    candidate = file_name
    for _attempt in range(MAX_NAME_ATTEMPTS):
        destination = folder / candidate
        try:
            os.link(source, destination)
        except FileExistsError:
            candidate = next(names)
            continue
        except OSError as exc:
            copied = _copy_onto(source, destination)
            if copied is None:
                candidate = next(names)
                continue
            if copied is False:
                raise StudioMacError(
                    "lora_write_failed",
                    friendly_message("lora_write_failed"),
                    status=500,
                ) from exc
            try:
                source.unlink()
            except OSError:
                pass
            return candidate, destination
        try:
            source.unlink()
        except OSError:
            pass
        return candidate, destination
    raise StudioMacError(
        "lora_write_failed",
        friendly_message("lora_write_failed"),
        status=500,
    )


def _copy_onto(source: Path, destination: Path) -> bool | None:
    """Copy a file under a name of its own, when the folder cannot link.

    None means the name was taken in the meantime and another one must
    be tried. False means the copy could not be made at all.
    """

    try:
        handle = os.open(str(destination), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return None
    except OSError:
        return False
    try:
        with os.fdopen(handle, "wb") as target, open(source, "rb") as origin:
            shutil.copyfileobj(origin, target)
    except OSError:
        try:
            destination.unlink()
        except OSError:
            pass
        return False
    return True


def sha256_of(path: Path) -> str:
    """The hash of a file, read in pieces."""

    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def clamp_strength(value: Any) -> float:
    """The strength of a LoRA, inside the bounds this Mac allows."""

    try:
        strength = float(value)
    except (TypeError, ValueError):
        return DEFAULT_STRENGTH
    if strength != strength:  # NaN
        return DEFAULT_STRENGTH
    return max(MIN_STRENGTH, min(MAX_STRENGTH, strength))


def _lora_entry(item: Any) -> tuple[Any, Any]:
    """The id and the strength of one entry of a list of LoRAs.

    An entry may be a pair of words, a mapping, or the model of the API.
    """

    if isinstance(item, Mapping):
        return item.get("lora_id"), item.get("strength")
    if isinstance(item, str):
        return item, None
    return getattr(item, "lora_id", None), getattr(item, "strength", None)


def normalise_loras(
    loras: Any = None,
    *,
    lora_id: str | None = None,
    lora_strength: float | None = None,
) -> list[dict[str, Any]]:
    """The LoRAs of a request, as one list.

    A client that knows one LoRA sends ``lora_id`` and ``lora_strength``:
    they become the one entry of the list. A client that knows several
    sends ``loras``. The old pair is a fallback for a request without a
    list; when the list is present it is authoritative. That keeps a
    mixed-version client from adding a fifth LoRA after the request's
    four-entry limit has already been checked.

    This is the one place the LoRAs of a request are read: the render,
    the recipe and the picture all work on the list this returns. A
    strength that is not given stays empty here, and the strength the
    LoRA was saved with is used instead.
    """

    entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in loras or []:
        raw_id, raw_strength = _lora_entry(item)
        key = str(raw_id or "").strip()
        if not key or key in seen:
            continue
        seen.add(key)
        entries.append({"lora_id": key, "strength": raw_strength})
    wanted = str(lora_id or "").strip()
    if not entries and wanted:
        entries.append({"lora_id": wanted, "strength": lora_strength})
    return entries


def loras_of_request(request: Any) -> list[dict[str, Any]]:
    """The LoRAs a request names, as one list.

    The list of the request is read first. The old pair of fields is used
    only when the request has no list.
    """

    return normalise_loras(
        getattr(request, "loras", None),
        lora_id=getattr(request, "lora_id", None),
        lora_strength=getattr(request, "lora_strength", None),
    )


def clean_trigger_words(value: Any) -> str | None:
    """The trigger words of a LoRA: one line, or nothing."""

    words = str(value or "").strip()
    words = " ".join(words.split())
    if not words:
        return None
    return words[:MAX_TRIGGER_CHARS]


def trigger_sentence(trigger_words: str | None) -> str:
    """The sentence the trigger words make, ready to be put in a prompt."""

    words = clean_trigger_words(trigger_words)
    if not words:
        return ""
    if words.endswith("."):
        return words
    return f"{words}."


def _folded(text: Any) -> str:
    """Text as it is compared: the case is folded, the spaces are one."""

    return " ".join(str(text or "").split()).casefold()


def prompt_with_trigger(prompt: str, trigger_words: str | None) -> str:
    """The prompt with the trigger words of a LoRA in front of it.

    The words are put there once: a prompt that already carries them is
    left exactly as it is. The comparison is made the way a person reads
    it: the case of the words does not matter, and neither does the
    number of spaces.
    """

    return prompt_with_triggers(prompt, [trigger_words])


def prompt_with_triggers(prompt: str, trigger_words: Sequence[str | None]) -> str:
    """The prompt with the trigger words of every LoRA in front of it.

    The words go in the order the LoRAs were chosen, and they are put
    there once: a prompt that already carries them is left exactly as it
    is. The comparison is made the way a person reads it: the case of
    the words does not matter, and neither does the number of spaces.
    """

    body = str(prompt or "")
    folded_body = _folded(body)
    wanted: list[str] = []
    for words in trigger_words or []:
        clean = clean_trigger_words(words)
        if not clean:
            continue
        folded = _folded(clean)
        if not folded or folded in folded_body:
            continue
        if any(folded == _folded(one) for one in wanted):
            continue
        wanted.append(clean)
    if not wanted:
        return body
    sentence = " ".join(trigger_sentence(word) for word in wanted)
    if not body.strip():
        return sentence
    return f"{sentence} {body.strip()}"


class LoraRepository:
    """The loras table: the operator's own LoRAs, and the files they name."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        models_root: Path,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._conn = conn
        self._models_root = Path(models_root)
        self._clock = clock

    # -- the folder ---------------------------------------------------------

    @property
    def folder(self) -> Path:
        """The folder the LoRAs of this product live in."""

        return self._models_root / LORAS_FOLDER / LORA_SUBFOLDER

    def path_of(self, record: LoraRecord) -> Path:
        """Where the bytes of one LoRA live."""

        return self.folder / record.file_name

    def _may_delete(self, path: Path) -> bool:
        """Whether a file may be deleted: only one inside the LoRA folder."""

        try:
            root = self.folder.resolve()
            target = Path(path).resolve()
        except OSError:
            return False
        return target != root and root in target.parents

    # -- the rows -----------------------------------------------------------

    def _row(self, row: sqlite3.Row) -> LoraRecord:
        return LoraRecord(
            lora_id=row["lora_id"],
            name=row["name"],
            file_name=row["file_name"],
            family_id=row["family_id"],
            size_bytes=int(row["size_bytes"]),
            sha256=row["sha256"],
            trigger_words=row["trigger_words"],
            default_strength=float(row["default_strength"]),
            created_at=_moment(row["created_at"]) or self._clock(),
        )

    def get(self, lora_id: str) -> LoraRecord | None:
        row = self._conn.execute(
            "SELECT * FROM loras WHERE lora_id = ?", (str(lora_id),)
        ).fetchone()
        if row is None:
            return None
        return self._row(row)

    def list(self, *, family_id: str | None = None) -> list[LoraRecord]:
        if family_id:
            rows = self._conn.execute(
                "SELECT * FROM loras WHERE family_id = ? "
                "ORDER BY name COLLATE NOCASE ASC",
                (str(family_id),),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM loras ORDER BY family_id ASC, name COLLATE NOCASE ASC"
            ).fetchall()
        return [self._row(row) for row in rows]

    def count(self) -> int:
        return int(self._conn.execute("SELECT COUNT(*) FROM loras").fetchone()[0])

    # -- the writing --------------------------------------------------------

    def create_from_path(
        self,
        *,
        name: str,
        file_name: str,
        source: Path,
        family_id: str | None = None,
        trigger_words: str | None = None,
        default_strength: float = DEFAULT_STRENGTH,
    ) -> LoraRecord:
        """Keep a LoRA that was written to a temporary file.

        The file is checked (it must be a safetensors file), the family is
        taken from the file itself, and the family the operator asked for
        is used only when the file says nothing. The file is published
        under a name nothing else has: it is linked into place, never
        moved over the top of another one. The row is written last: a
        LoRA without a row is a file nobody may use.
        """

        display = str(name or "").strip()
        if not 1 <= len(display) <= MAX_NAME_CHARS:
            raise StudioMacError(
                "invalid_request",
                "The name must be between 1 and 60 characters.",
                status=400,
                field="name",
            )
        source = Path(source)
        header = read_safetensors_header(source)
        chosen, note = _chosen_family(header, family_id)
        folder = self.folder
        folder.mkdir(parents=True, exist_ok=True)
        published_name, destination = publish_file(
            folder, source, safe_file_name(file_name)
        )
        try:
            size_bytes = destination.stat().st_size
            sha256 = sha256_of(destination)
        except OSError as exc:
            destination.unlink(missing_ok=True)
            raise StudioMacError(
                "lora_write_failed",
                friendly_message("lora_write_failed"),
                status=500,
            ) from exc
        record = LoraRecord(
            lora_id=uuid.uuid4().hex,
            name=display,
            file_name=published_name,
            family_id=chosen,
            size_bytes=size_bytes,
            sha256=sha256,
            trigger_words=clean_trigger_words(trigger_words),
            default_strength=clamp_strength(default_strength),
            created_at=self._clock(),
            note=note,
        )
        try:
            self._conn.execute(
                """
                INSERT INTO loras (
                    lora_id, name, file_name, family_id, size_bytes, sha256,
                    trigger_words, default_strength, created_at
                ) VALUES (
                    :lora_id, :name, :file_name, :family_id, :size_bytes, :sha256,
                    :trigger_words, :default_strength, :created_at
                )
                """,
                {
                    "lora_id": record.lora_id,
                    "name": record.name,
                    "file_name": record.file_name,
                    "family_id": record.family_id,
                    "size_bytes": record.size_bytes,
                    "sha256": record.sha256,
                    "trigger_words": record.trigger_words,
                    "default_strength": record.default_strength,
                    "created_at": _stamp(record.created_at),
                },
            )
        except sqlite3.IntegrityError as exc:
            # Only the file this request published is taken away.
            destination.unlink(missing_ok=True)
            raise StudioMacError(
                "duplicate_name", "That name is already used.", status=409
            ) from exc
        except sqlite3.Error as exc:
            destination.unlink(missing_ok=True)
            raise StudioMacError(
                "internal_error",
                friendly_message("internal_error"),
                status=500,
            ) from exc
        return record

    def update(
        self,
        lora_id: str,
        *,
        name: str | None = None,
        trigger_words: str | None = None,
        default_strength: float | None = None,
    ) -> LoraRecord | None:
        """Change the name, the trigger words or the strength of a LoRA."""

        record = self.get(lora_id)
        if record is None:
            return None
        new_name = record.name
        if name is not None:
            new_name = str(name).strip()
            if not 1 <= len(new_name) <= MAX_NAME_CHARS:
                raise StudioMacError(
                    "invalid_request",
                    "The name must be between 1 and 60 characters.",
                    status=400,
                    field="name",
                )
        new_words = record.trigger_words
        if trigger_words is not None:
            new_words = clean_trigger_words(trigger_words)
        new_strength = record.default_strength
        if default_strength is not None:
            new_strength = clamp_strength(default_strength)
        self._conn.execute(
            "UPDATE loras SET name = ?, trigger_words = ?, default_strength = ?"
            " WHERE lora_id = ?",
            (new_name, new_words, new_strength, record.lora_id),
        )
        return self.get(record.lora_id)

    def delete(self, lora_id: str) -> bool:
        """Take a LoRA away: the row, and that one file.

        The file goes first: a file that cannot be taken away leaves the
        row where it is, so that the library never names a file that is
        not there.
        """

        record = self.get(lora_id)
        if record is None:
            return False
        path = self.path_of(record)
        if self._may_delete(path):
            try:
                path.unlink()
            except FileNotFoundError:
                pass  # the file is already gone: the row may go too
            except OSError as exc:
                raise StudioMacError(
                    "lora_delete_failed",
                    friendly_message("lora_delete_failed"),
                    status=500,
                ) from exc
        with transaction(self._conn):
            self._conn.execute(
                "DELETE FROM loras WHERE lora_id = ?", (record.lora_id,)
            )
        return True


def _chosen_family(
    header: dict[str, Any], family_id: str | None
) -> tuple[str, str | None]:
    """The family of a LoRA, and what the answer says about it.

    What the file says wins. The family the operator asked for is used
    only when the file says nothing; a family that contradicts the file
    is ignored, and the answer says so.
    """

    detected = guess_family(header)
    asked = known_family(family_id)
    if detected:
        note = None
        if asked and asked != detected:
            note = FAMILY_MISMATCH_NOTE.format(family=family_label(detected))
        return detected, note
    if not asked:
        raise StudioMacError(
            "lora_family_unknown", FAMILY_UNKNOWN_MESSAGE, status=422,
            field="family",
        )
    return asked, None


def family_of_choices() -> list[dict[str, str]]:
    """The families a LoRA may belong to, for the operator to pick from."""

    return [
        {"id": family.id, "label": family.label}
        for family in family_by_id.values()
        if family.id in LORA_FAMILIES
    ]
