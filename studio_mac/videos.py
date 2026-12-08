"""The reference videos: the motion clips kept on this Mac.

A reference video is a short clip of a movement the operator wants to copy
later. It is not a gallery item: it lives in its own folder, in its own
table, and no video engine reads it yet. The animation guide says so, and
the library says where the clips are kept.

The bytes are checked before they are kept. The type must be one this Mac
knows (MP4, MOV, WebM), the size must be under 200 MB and the clip must be
under two minutes. The length, the width and the height are read with
ffprobe when the Mac has it, and a poster frame is made with ffmpeg. A Mac
without those tools keeps the clip and records no measurements: the clip
still plays, it just shows a film icon instead of a poster.
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urljoin, urlsplit

from studio_mac.errors import StudioMacError
from studio_mac.ffmpeg_tools import make_poster, probe_video
from studio_mac.logging_setup import get_logger

LOGGER = get_logger("videos")

#: The biggest clip this Mac keeps.
MAX_VIDEO_BYTES = 200 * 1024 * 1024

#: The longest clip this Mac keeps: two minutes.
MAX_VIDEO_MS = 120 * 1000

#: The video types this Mac reads, and the file name each one gets.
ACCEPTED_MIME: dict[str, str] = {
    "video/mp4": ".mp4",
    "video/quicktime": ".mov",
    "video/webm": ".webm",
}

#: The longest a name may be.
MAX_NAME_CHARS = 60

#: The candidates one page may offer.
MAX_CANDIDATES = 30

#: The id of a video: 32 hexadecimal characters.
ID_PATTERN = re.compile(r"[0-9a-f]{32}")

#: The Matroska header, which a WebM file starts with.
_MATROSKA = b"\x1a\x45\xdf\xa3"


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


# --------------------------------------------------------------------------
# the file names
# --------------------------------------------------------------------------


def extension_for(mime_type: str) -> str | None:
    """The file name a video type gets, or None when the type is unknown."""

    return ACCEPTED_MIME.get((mime_type or "").split(";")[0].strip().lower())


def mime_for_url(url: str) -> str | None:
    """The video type an address names, when the name says so."""

    path = urlsplit(url or "").path.lower()
    for mime, extension in ACCEPTED_MIME.items():
        if path.endswith(extension):
            return mime
    return None


#: The atoms an MP4 or a QuickTime file may start with.
_MP4_ATOMS = (b"ftyp", b"moov", b"mdat", b"free", b"skip", b"wide", b"pnot")


def looks_like_video(content: bytes) -> bool:
    """Whether the first bytes are a container this Mac can read.

    A quick look at the header, so that a picture or a text file named
    .mp4 is refused before any tool is asked about it.
    """

    if content[:4] == _MATROSKA:
        return True
    if len(content) >= 12 and content[4:8] in _MP4_ATOMS:
        return True
    return False


def valid_id(video_id: str) -> bool:
    """Whether a string is a video id."""

    return bool(ID_PATTERN.fullmatch(video_id or ""))


def inside(root: Path, relative: str) -> Path | None:
    """The file behind a stored path, when it stays inside the folder.

    A stored path comes from this Mac, but a path is still checked: a
    video may only ever read a file from its own folder.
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


# --------------------------------------------------------------------------
# the tools on this Mac
# --------------------------------------------------------------------------
#
# The tools live in ``studio_mac.ffmpeg_tools``: the ffmpeg the operator
# named in ``STUDIO_MAC_FFMPEG`` and the ffprobe beside it are found
# there, and nowhere else.


# --------------------------------------------------------------------------
# the videos on a page
# --------------------------------------------------------------------------


def name_for_url(url: str) -> str:
    """A readable name for a video address."""

    path = urlsplit(url or "").path.rsplit("/", 1)[-1]
    stem = path.rsplit(".", 1)[0] if "." in path else path
    words = re.sub(r"[^\w\s-]", " ", stem).replace("-", " ").replace("_", " ").split()
    return " ".join(words)[:MAX_NAME_CHARS] or "Reference video"


class _VideoLinks(HTMLParser):
    """The video addresses on a page.

    A video tag, a source tag inside one, the open graph video tags and
    the links that end in a video file name.
    """

    def __init__(self, base: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base = base
        self.found: list[tuple[str, str]] = []
        self._in_video = False

    def _add(self, src: str | None, name: str | None = "") -> None:
        if not src or src.startswith("data:"):
            return
        self.found.append((urljoin(self.base, src.strip()), (name or "").strip()))

    def handle_starttag(self, tag, attrs):
        values = {key: (value or "") for key, value in attrs}
        if tag == "video":
            self._in_video = True
            self._add(values.get("src"), values.get("title") or values.get("aria-label"))
        elif tag == "source":
            kind = (values.get("type") or "").strip().lower()
            if self._in_video or kind.startswith("video/"):
                self._add(values.get("src"), values.get("title"))
        elif tag == "meta":
            name = (values.get("property") or values.get("name") or "").strip().lower()
            if name in ("og:video", "og:video:url", "og:video:secure_url"):
                self._add(values.get("content"), values.get("title"))
        elif tag == "a":
            if re.search(r"\.(mp4|webm|mov)(\?|$)", values.get("href", ""), re.I):
                self._add(values.get("href"), "")

    def handle_endtag(self, tag):
        if tag == "video":
            self._in_video = False


#: RedGifs pages name the copy without sound (``Name-silent.mp4``); the
#: same address without ``-silent`` is the copy with sound.
SOUNDLESS_HOSTS = frozenset({"media.redgifs.com"})
SOUNDLESS_SUFFIX = "-silent.mp4"


def with_sound(url: str) -> str:
    """The copy with sound of a RedGifs clip; any other address as it is."""

    parts = urlsplit(url)
    if (parts.hostname or "").lower() not in SOUNDLESS_HOSTS:
        return url
    if not parts.path.endswith(SOUNDLESS_SUFFIX):
        return url
    path = parts.path[: -len(SOUNDLESS_SUFFIX)] + ".mp4"
    return parts._replace(path=path).geturl()


def page_videos(raw: str, base: str, *, sound: bool = False) -> list[dict]:
    """The video candidates on a page: absolute addresses, deduped.

    With ``sound`` a RedGifs clip without sound is swapped for its copy
    with sound before the duplicates are taken out.
    """

    parser = _VideoLinks(base)
    parser.feed(raw)
    parser.close()
    seen: set[str] = set()
    found: list[dict] = []
    for src, title in parser.found:
        if urlsplit(src).scheme not in ("http", "https"):
            continue
        if sound:
            src = with_sound(src)
        if src in seen:
            continue
        seen.add(src)
        found.append({"url": src, "name": (title or name_for_url(src))[:MAX_NAME_CHARS]})
        if len(found) >= MAX_CANDIDATES:
            break
    return found


# --------------------------------------------------------------------------
# the records
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class VideoRecord:
    """One reference video, as the database holds it."""

    video_id: str
    display_name: str
    relative_path: str
    poster_path: str | None
    mime_type: str
    byte_size: int
    sha256: str
    duration_ms: int | None
    width: int | None
    height: int | None
    source_url: str | None
    created_at: datetime
    updated_at: datetime


class ReferenceVideosRepository:
    """The reference_videos table and the clips behind it."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        videos_root: Path,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._conn = conn
        self._videos_root = Path(videos_root)
        self._clock = clock

    # -- reading -----------------------------------------------------------

    def _row(self, row: sqlite3.Row) -> VideoRecord:
        return VideoRecord(
            video_id=row["video_id"],
            display_name=row["display_name"],
            relative_path=row["relative_path"],
            poster_path=row["poster_path"],
            mime_type=row["mime_type"],
            byte_size=int(row["byte_size"]),
            sha256=row["sha256"],
            duration_ms=row["duration_ms"],
            width=row["width"],
            height=row["height"],
            source_url=row["source_url"],
            created_at=_moment(row["created_at"]) or self._clock(),
            updated_at=_moment(row["updated_at"]) or self._clock(),
        )

    def get(self, video_id: str) -> VideoRecord | None:
        row = self._conn.execute(
            "SELECT * FROM reference_videos WHERE video_id = ?", (video_id,)
        ).fetchone()
        if row is None:
            return None
        return self._row(row)

    def list(self) -> list[VideoRecord]:
        """The clips, the newest first."""

        rows = self._conn.execute(
            "SELECT * FROM reference_videos ORDER BY created_at DESC, video_id DESC"
        ).fetchall()
        return [self._row(row) for row in rows]

    def newest(self, *, limit: int = 3) -> list[VideoRecord]:
        """The newest clips of this Mac, and no more than that many.

        The card of the Videos library shows a few of them: the rest are
        not read at all.
        """

        rows = self._conn.execute(
            "SELECT * FROM reference_videos ORDER BY created_at DESC, video_id DESC LIMIT ?",
            (max(0, int(limit)),),
        ).fetchall()
        return [self._row(row) for row in rows]

    def count(self) -> int:
        row = self._conn.execute(
            "SELECT COUNT(*) AS total FROM reference_videos"
        ).fetchone()
        return int(row["total"])

    def resolve_read_path(self, record: VideoRecord) -> Path:
        """Where the bytes of a clip live."""

        return self._videos_root / record.relative_path

    def resolve_poster_path(self, record: VideoRecord) -> Path | None:
        """Where the poster of a clip lives, when it has one."""

        if not record.poster_path:
            return None
        return self._videos_root / record.poster_path

    def safe_read_path(self, record: VideoRecord) -> Path | None:
        """The bytes of a clip, when the path stays inside the folder."""

        return inside(self._videos_root, record.relative_path)

    def safe_poster_path(self, record: VideoRecord) -> Path | None:
        """The poster of a clip, when the path stays inside the folder."""

        if not record.poster_path:
            return None
        return inside(self._videos_root, record.poster_path)

    # -- writing -----------------------------------------------------------

    async def create_from_bytes(
        self,
        *,
        display_name: str,
        content: bytes,
        mime_type: str,
        source_url: str | None = None,
    ) -> VideoRecord:
        """Keep a clip, with its poster and its measurements."""

        name = (display_name or "").strip()
        if not 1 <= len(name) <= MAX_NAME_CHARS:
            raise StudioMacError(
                "invalid_request",
                "The name must be between 1 and 60 characters.",
                status=400,
                field="name",
            )
        mime = (mime_type or "").split(";")[0].strip().lower()
        extension = extension_for(mime)
        if extension is None:
            raise StudioMacError(
                "unsupported_media_type",
                "That file type is not supported.",
                status=415,
            )
        if not content:
            raise StudioMacError("invalid_request", "The file was empty.", status=400)
        if len(content) > MAX_VIDEO_BYTES:
            raise StudioMacError(
                "payload_too_large", "That file is too large.", status=413
            )
        if not looks_like_video(content):
            raise StudioMacError(
                "unsupported_media_type",
                "That file could not be read as a video.",
                status=415,
            )

        video_id = uuid.uuid4().hex
        relative_path = f"{video_id}{extension}"
        poster_relative = f"{video_id}.jpg"
        self._videos_root.mkdir(parents=True, exist_ok=True)
        final_path = self._videos_root / relative_path
        poster_path = self._videos_root / poster_relative
        temp_path = self._videos_root / f".incoming-{video_id}{extension}"

        try:
            temp_path.write_bytes(content)
            probe = await probe_video(temp_path)
            if probe is not None and not probe.has_video:
                raise StudioMacError(
                    "unsupported_media_type",
                    "That file could not be read as a video.",
                    status=415,
                )
            duration_ms = probe.duration_ms if probe is not None else None
            if duration_ms is not None and duration_ms > MAX_VIDEO_MS:
                raise StudioMacError(
                    "invalid_request",
                    "That clip is longer than two minutes.",
                    status=400,
                )
            has_poster = await make_poster(temp_path, poster_path, duration_ms)
            temp_path.replace(final_path)
        except BaseException:
            _remove(temp_path)
            _remove(poster_path)
            raise

        now = self._clock()
        record = VideoRecord(
            video_id=video_id,
            display_name=name,
            relative_path=relative_path,
            poster_path=poster_relative if has_poster else None,
            mime_type=mime,
            byte_size=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            duration_ms=duration_ms,
            width=probe.width if probe is not None else None,
            height=probe.height if probe is not None else None,
            source_url=source_url,
            created_at=now,
            updated_at=now,
        )
        try:
            self._conn.execute(
                """
                INSERT INTO reference_videos (
                    video_id, display_name, relative_path, poster_path, mime_type,
                    byte_size, sha256, duration_ms, width, height, source_url,
                    created_at, updated_at
                ) VALUES (
                    :video_id, :display_name, :relative_path, :poster_path, :mime_type,
                    :byte_size, :sha256, :duration_ms, :width, :height, :source_url,
                    :created_at, :updated_at
                )
                """,
                {
                    "video_id": record.video_id,
                    "display_name": record.display_name,
                    "relative_path": record.relative_path,
                    "poster_path": record.poster_path,
                    "mime_type": record.mime_type,
                    "byte_size": record.byte_size,
                    "sha256": record.sha256,
                    "duration_ms": record.duration_ms,
                    "width": record.width,
                    "height": record.height,
                    "source_url": record.source_url,
                    "created_at": _stamp(now),
                    "updated_at": _stamp(now),
                },
            )
        except sqlite3.IntegrityError as exc:
            _remove(final_path)
            _remove(poster_path)
            raise StudioMacError(
                "duplicate_name", "That name is already used.", status=409
            ) from exc
        return record

    def rename(self, video_id: str, display_name: str) -> VideoRecord:
        """Give a clip another name."""

        name = (display_name or "").strip()
        if not 1 <= len(name) <= MAX_NAME_CHARS:
            raise StudioMacError(
                "invalid_request",
                "The name must be between 1 and 60 characters.",
                status=400,
                field="display_name",
            )
        if self.get(video_id) is None:
            raise StudioMacError("not_found", "That was not found.", status=404)
        self._conn.execute(
            "UPDATE reference_videos SET display_name = ?, updated_at = ? "
            "WHERE video_id = ?",
            (name, _stamp(self._clock()), video_id),
        )
        updated = self.get(video_id)
        assert updated is not None
        return updated

    def delete(self, video_id: str) -> bool:
        """Take a clip and its poster away for good."""

        record = self.get(video_id)
        if record is None:
            return False
        self._conn.execute(
            "DELETE FROM reference_videos WHERE video_id = ?", (video_id,)
        )
        _remove(self.resolve_read_path(record))
        if record.poster_path:
            _remove(self.resolve_poster_path(record))
        return True


def _remove(path: Path | None) -> None:
    """Take a file away, and never mind a file that is not there."""

    if path is None:
        return
    try:
        Path(path).unlink()
    except OSError:
        pass


def video_public(record: VideoRecord) -> dict[str, Any]:
    """The public view of a clip. It carries no stored file name."""

    return {
        "video_id": record.video_id,
        "display_name": record.display_name,
        "mime_type": record.mime_type,
        "byte_size": record.byte_size,
        "duration_ms": record.duration_ms,
        "width": record.width,
        "height": record.height,
        "has_poster": bool(record.poster_path),
        "created_at": record.created_at,
        "content_url": f"/api/videos/{record.video_id}/content",
        "poster_url": (
            f"/api/videos/{record.video_id}/poster" if record.poster_path else None
        ),
    }
