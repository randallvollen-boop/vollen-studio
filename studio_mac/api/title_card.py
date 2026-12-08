"""The frames of a title card: a ZIP of pictures, made into a clip.

The browser draws a title card on a canvas and posts the pictures of it
here, as one ZIP. This Mac checks the frames, makes them into a clip with
ffmpeg, keeps that clip as the file of a job, and says the id that the
job needs.

The file that rides the job is a real clip, so that everything that reads
clips - a poster, a length, the gallery - reads a clip and not a ZIP.

The body is read by this studio and not by FastAPI: the parts of a
multipart body are found here, so that the studio needs nothing that is
not already there.
"""

from __future__ import annotations

import io
import re
import shutil
import struct
import uuid
import zipfile
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from studio_mac import advisor
from studio_mac import custom_chat
from studio_mac import provider_models
from studio_mac.api.advisor import _allowed_services, _enabled_services, _lock
from studio_mac.api.jobs import INPUT_TOOL_ID, import_input_path
from studio_mac.api.preferences import read_preferences
from studio_mac.api.uploads import read_body_limited
from studio_mac.errors import StudioMacError, friendly_message
from studio_mac.ffmpeg_tools import (
    FFMPEG_TIMEOUT_S,
    ffmpeg_binary,
    inside_root,
    run_ffmpeg,
)
from studio_mac.logging_setup import get_logger
from studio_mac.models import MediaType
from studio_mac.repositories import JobRecord

router = APIRouter()

#: The most the body of one title card may weigh. The frames are packed
#: into a ZIP, so this is the weight of the card, not of its pictures.
MAX_TITLE_CARD_UPLOAD_BYTES = 600 * 1024 * 1024

#: The most the frames of one title card may weigh once they are unpacked.
MAX_TITLE_CARD_BYTES = 600 * 1024 * 1024

#: The most frames one title card may carry.
MAX_TITLE_CARD_FRAMES = 600

#: The sizes a title card may be made at.
TITLE_CARD_SIZES = frozenset({(1280, 720), (1080, 1920)})

#: The rate every title card is made in.
TITLE_CARD_FPS = 30

#: The name every frame of a title card must have.
TITLE_CARD_FRAME_NAME = re.compile(r"^frame_(\d{5})\.png$")

#: The type the frames are kept as. This studio keeps every file that
#: rides a job as a picture, a clip or a sound, and the frames of a title
#: card are the source of the clip that is made of them: they are made
#: into a clip here, and that clip is the one that rides the job.
FRAMES_MIME_TYPE = "video/mp4"

#: The role a job uses for the frames of a title card.
FRAMES_ROLE = "source_video"


@router.post("/api/title-card/frames", status_code=201)
async def upload_title_card_frames(request: Request) -> dict[str, Any]:
    """Keep the frames of a title card, and say the job that will use them."""

    app = request.app
    content_type = str(request.headers.get("content-type") or "")
    if content_type.split(";")[0].strip().lower() != "multipart/form-data":
        raise StudioMacError(
            "invalid_request",
            "That request was not accepted.",
            status=400,
            public=True,
        )
    boundary = _boundary(content_type)
    if boundary is None:
        raise StudioMacError(
            "invalid_request",
            "That request was not accepted.",
            status=400,
            public=True,
        )
    body = await read_body_limited(
        request,
        MAX_TITLE_CARD_UPLOAD_BYTES,
        "That file is too large.",
        public=True,
    )
    parts = _parts(body, boundary)
    frames = parts.get("frames")
    if not frames:
        raise StudioMacError(
            "invalid_request",
            "The frames of the title card are missing.",
            status=400,
            field="frames",
            public=True,
        )
    width = _number(parts.get("width"), "width")
    height = _number(parts.get("height"), "height")
    fps = _number(parts.get("fps"), "fps")
    if (width, height) not in TITLE_CARD_SIZES:
        raise StudioMacError(
            "invalid_request",
            "A title card is 1280 by 720 or 1080 by 1920 pixels.",
            status=422,
            field="width",
            public=True,
        )
    if fps != TITLE_CARD_FPS:
        raise StudioMacError(
            "invalid_request",
            "A title card is made at 30 pictures a second.",
            status=422,
            field="fps",
            public=True,
        )
    try:
        with zipfile.ZipFile(io.BytesIO(frames)) as archive:
            count, size = title_card_frames(archive)
    except StudioMacError:
        raise
    except (zipfile.BadZipFile, OSError, ValueError):
        raise StudioMacError(
            "invalid_request",
            "That file is not a ZIP of pictures.",
            status=422,
            field="frames",
            public=True,
        ) from None
    if size != (width, height):
        raise StudioMacError(
            "invalid_request",
            f"Every frame must be {width} by {height} pixels.",
            status=422,
            field="frames",
            public=True,
        )
    record = await _keep_frames(app, frames, fps=fps)
    return {
        "job_id": record.job_id,
        "source": "upload",
        "role": FRAMES_ROLE,
        "frames": count,
        "width": width,
        "height": height,
        "fps": fps,
    }


async def _keep_frames(app, frames: bytes, *, fps: int) -> JobRecord:
    """Keep the pictures of a title card as the file of a job.

    The pictures are made into a clip here, on this Mac, and that clip is
    the file that rides the job: everything that reads clips then reads a
    clip. The pictures are written to a folder of their own, and that
    folder is always taken away again.
    """

    binary = ffmpeg_binary()
    if binary is None:
        raise StudioMacError(
            "invalid_request",
            "A title card needs ffmpeg on this Mac.",
            status=503,
            public=True,
        )
    job_id = uuid.uuid4().hex
    job_dir = app.state.settings.artifacts_root / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    folder = job_dir / "frames"
    incoming = job_dir / ".incoming-input.mp4"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        _unpack(frames, folder)
        code = await run_ffmpeg(
            _frames_arguments(binary, folder, incoming, fps=fps, root=job_dir),
            timeout_s=FFMPEG_TIMEOUT_S,
        )
        if code != 0:
            raise StudioMacError(
                "video_failed",
                "That title card could not be made.",
                status=422,
                public=True,
            )
        return import_input_path(
            app,
            incoming,
            FRAMES_MIME_TYPE,
            MediaType.VIDEO,
            job_id=job_id,
            max_bytes=MAX_TITLE_CARD_UPLOAD_BYTES,
            source_tool=INPUT_TOOL_ID,
        )
    except Exception:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _unpack(frames: bytes, folder: Path) -> None:
    """The pictures of a title card, taken out of their ZIP file.

    The names were checked already: every picture is written under the
    name ffmpeg looks for, and no picture may name a folder.
    """

    with zipfile.ZipFile(io.BytesIO(frames)) as archive:
        for entry in archive.infolist():
            if TITLE_CARD_FRAME_NAME.fullmatch(entry.filename) is None:
                raise _frames_error(
                    "The frames must be named frame_00001.png and the like."
                )
            with archive.open(entry) as handle:
                (folder / entry.filename).write_bytes(handle.read())


def _frames_arguments(
    binary: str, folder: Path, target: Path, *, fps: int, root: Path
) -> list[str]:
    """The ffmpeg call that makes the pictures of a title card into a clip.

    The clip is lossless: it is the source of the clip that is made of it
    later, and nothing may be lost on the way. It is never handed to a
    shell: it is a list of arguments, and every path in it is a file of
    the job's own folder.
    """

    frames_path = inside_root(root, folder)
    target_path = inside_root(root, target)
    return [
        str(Path(binary).resolve()),
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-framerate",
        str(fps),
        "-start_number",
        "1",
        "-i",
        str(frames_path / "frame_%05d.png"),
        "-c:v",
        "libx264",
        "-qp",
        "0",
        "-pix_fmt",
        "yuv444p",
        "-an",
        str(target_path),
    ]


def title_card_frames(archive: zipfile.ZipFile) -> tuple[int, tuple[int, int]]:
    """The frames of a title card in a ZIP file, checked one by one.

    Every frame must be named ``frame_00001.png`` and the like, the names
    must run from the first to the last without a gap, and every frame
    must be a picture of the size of the first one. The answer is the
    number of frames and that size.
    """

    entries = archive.infolist()
    if not entries:
        raise _frames_error("A title card needs at least one frame.")
    if len(entries) > MAX_TITLE_CARD_FRAMES:
        raise _frames_error(
            f"A title card may have {MAX_TITLE_CARD_FRAMES} frames at most."
        )
    numbers: list[int] = []
    total = 0
    for entry in entries:
        name = entry.filename
        if "/" in name or "\\" in name or ".." in name:
            raise _frames_error("A frame may not name a folder.")
        match = TITLE_CARD_FRAME_NAME.fullmatch(name)
        if match is None:
            raise _frames_error(
                "The frames must be named frame_00001.png and the like."
            )
        if entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise _frames_error("The frames may only be stored or packed.")
        total += int(entry.file_size)
        if total > MAX_TITLE_CARD_BYTES:
            raise _frames_error("The frames may weigh 600 MB at most.")
        numbers.append(int(match.group(1)))
    if sorted(numbers) != list(range(1, len(numbers) + 1)):
        raise _frames_error(
            "The frames must run from the first to the last without a gap."
        )
    size: tuple[int, int] | None = None
    for entry in entries:
        with archive.open(entry) as handle:
            head = handle.read(32)
        frame_size = png_size(head)
        if frame_size is None:
            raise _frames_error("Every frame must be a PNG picture.")
        if size is None:
            size = frame_size
        elif frame_size != size:
            raise _frames_error("Every frame must be the same size.")
    return len(entries), size or (0, 0)


def png_size(data: bytes) -> tuple[int, int] | None:
    """The size of a PNG picture, read from its header.

    The picture is never decoded here: its header says the size on its
    own. None when the bytes are not a PNG picture.
    """

    if len(data) < 24 or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return None
    width, height = struct.unpack(">II", data[16:24])
    return int(width), int(height)


def _frames_error(message: str) -> StudioMacError:
    """The one refusal of frames that may not be made into a title card."""

    return StudioMacError(
        "invalid_request",
        message,
        status=422,
        field="frames",
        public=True,
    )


def _boundary(content_type: str) -> bytes | None:
    """The boundary of a multipart body, when it has one."""

    for part in content_type.split(";")[1:]:
        name, _, value = part.strip().partition("=")
        if name.strip().lower() != "boundary":
            continue
        text = _unquoted(value)
        return text.encode("latin-1") if text else None
    return None


def _parts(body: bytes, boundary: bytes) -> dict[str, bytes]:
    """The fields of a multipart body, by the name of the field."""

    marker = b"--" + boundary
    found: dict[str, bytes] = {}
    for chunk in body.split(marker):
        if not chunk or chunk in (b"--", b"--\r\n", b"\r\n"):
            continue
        if chunk.startswith(b"\r\n"):
            chunk = chunk[2:]
        if chunk.endswith(b"\r\n"):
            chunk = chunk[:-2]
        head, separator, content = chunk.partition(b"\r\n\r\n")
        if not separator:
            continue
        name = _disposition(head, "name")
        if name is None or name in found:
            continue
        found[name] = content
    return found


def _disposition(head: bytes, key: str) -> str | None:
    """One value of the content disposition of a part."""

    for line in head.split(b"\r\n"):
        text = line.decode("latin-1")
        if not text.lower().startswith("content-disposition:"):
            continue
        for part in text.split(";")[1:]:
            name, _, value = part.strip().partition("=")
            if name.strip().lower() != key:
                continue
            return _unquoted(value)
    return None


def _unquoted(value: str) -> str:
    """A value of a header, without the quotes it may be written in."""

    text = value.strip()
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        return text[1:-1]
    return text


def _number(value: bytes | None, field: str) -> int:
    """A number the browser sent, or the refusal of a field that is not one."""

    text = (value or b"").decode("latin-1").strip()
    if not text:
        raise StudioMacError(
            "invalid_request",
            f"The {field} of the title card is missing.",
            status=422,
            field=field,
            public=True,
        )
    try:
        return int(text)
    except ValueError:
        raise StudioMacError(
            "invalid_request",
            f"The {field} of the title card is not a number.",
            status=422,
            field=field,
            public=True,
        ) from None


# --------------------------------------------------------------------------
# the writer
# --------------------------------------------------------------------------


LOGGER = get_logger("studio_mac.title_card")

#: The words the writer is given. They are ours: the program of a card is
#: written here and nowhere else.
WRITER_SYSTEM_PROMPT = """You write the small JavaScript program that draws one title card.

The program is plain JavaScript for an HTML canvas. It runs on its own, in a
frame that has no way out, so it may only draw.

It must define two things:

const DURATION = 4;
function draw(ctx, t, w, h) { ... }

DURATION is a number of seconds, from 2 to 10.

draw is called once for every picture of the card. It is given the drawing
context, the time in seconds since the card began, and the width and the
height of the canvas in pixels. It must draw the whole picture again from
nothing every time: the card is one picture after another, not one picture
that is changed.

Use let for any value that changes between frames; never reassign a const. draw must not keep state between calls: compute everything from t.

The card must be what the operator described: the words of it, the look of
it, and the way it moves. Use the fonts of the computer only. Keep the words
clear and big enough to read, and keep them away from the edges so that
nothing is cut off. Size every line of words from the canvas: measure it with
ctx.measureText and make the font smaller until the line is no wider than
0.85 * w. Move gently: things may come in, hold and go out again, and the
ease of the movement must be gentle at both ends. The card must end on a held
frame, so that the last picture of it is the card at rest, fully shown and
at full brightness, not fading out.

Draw, and nothing else. The program may not:

- reach the network, or open a connection of any kind
- read or write anything outside the canvas
- use the page, the window or the document
- load a picture, a font or a sound
- wait for anything, or bring in another program

Answer with the code only: no words before it, no words after it, and no
fence of marks around it.
"""

#: How many words the writer may use in one answer. A card is a small
#: program, and this is room enough for one.
MAX_WRITER_TOKENS = 4000

#: The most the program of a card may weigh.
MAX_WRITER_CODE_CHARS = 20000

#: The shortest card and the longest card, in seconds.
MIN_CARD_SECONDS = 2
MAX_CARD_SECONDS = 10

#: The words a program of a card may not carry. The frame the card plays
#: in is the real guard: this is only a quick look at the answer.
FORBIDDEN_WORDS = (
    "fetch(",
    "xmlhttprequest",
    "websocket",
    "importscripts",
    "import(",
)

#: What the operator is told when the answer of the writer cannot be used.
UNUSABLE_ANSWER = "The writer's answer could not be used. Try again."

#: The size of a card, by the shape it is made in.
CARD_SIZES = {
    "landscape": (1280, 720),
    "portrait": (1080, 1920),
}


class TitleCardWriteRequest(BaseModel):
    """What the operator asks the writer for.

    The words of the operator leave this Mac, so the request says so. The
    page asks the operator once, and the answer of that goes with the
    request.

    A request that carries the program of a card and a change is a remix:
    the writer is asked for the whole program again, with the change in it.
    """

    model_config = ConfigDict(extra="forbid")

    description: str = Field(min_length=1, max_length=1500)
    previous_code: str | None = Field(default=None, max_length=20000)
    change: str | None = Field(default=None, max_length=1000)
    shape: Literal["landscape", "portrait"] = "landscape"
    offbox_consent: StrictBool = True


class TitleCardWriteResponse(BaseModel):
    """The program of the card, and who wrote it."""

    code: str
    duration: float
    provider: str
    model: str


@router.post("/api/title-card/write", response_model=TitleCardWriteResponse)
async def write_title_card(
    payload: TitleCardWriteRequest, request: Request
) -> TitleCardWriteResponse:
    """Ask the chat service to write the program of a title card.

    The chat service is the one the Advisor uses: the provider and the
    model the operator chose, and the same refusals when that service is
    off or has no key.
    """

    if not payload.offbox_consent:
        raise StudioMacError(
            "offbox_consent_required",
            friendly_message("offbox_consent_required"),
            status=400,
        )
    preferences = read_preferences(request.app.state.db)
    settings = preferences.advisor
    if not settings.enabled:
        raise StudioMacError(
            "advisor_off", friendly_message("advisor_off"), status=409
        )
    visible = provider_models.visible_chat_map(
        provider_models.service_models_map(preferences)
    )
    chat = custom_chat.chat_of(preferences)
    chosen, model = advisor.effective_choice(
        settings.provider,
        settings.model,
        visible,
        chat,
        _enabled_services(request),
        _allowed_services(request),
    )
    if not advisor.usable(chosen) or not model:
        raise StudioMacError(
            "advisor_not_configured",
            advisor.not_configured_message(chosen),
            status=503,
        )
    lock = _lock(request)
    if lock.locked():
        raise StudioMacError(
            "advisor_busy", friendly_message("advisor_busy"), status=409
        )
    async with lock:
        answer = await advisor.call_model(
            client=request.app.state.client,
            provider=chosen,
            model=model,
            system_prompt=WRITER_SYSTEM_PROMPT,
            content=advisor.build_prompt_content(
                chosen, _writer_prompt(payload), ()
            ),
            max_tokens=MAX_WRITER_TOKENS,
        )
    code, seconds = _card_of(answer)
    # The words of the operator and the program of the card are never
    # written down: only how long they are.
    LOGGER.info(
        "title card written: provider=%s model=%s shape=%s seconds=%.2f "
        "code_chars=%d",
        chosen.id,
        model,
        payload.shape,
        seconds,
        len(code),
    )
    return TitleCardWriteResponse(
        code=code, duration=seconds, provider=chosen.id, model=model
    )


def _writer_prompt(payload: TitleCardWriteRequest) -> str:
    """What the writer is asked for.

    A card that is a remix carries the program as it stands and the change
    the operator asks for: the writer is asked for the whole program again.
    """

    width, height = CARD_SIZES[payload.shape]
    parts = [
        "The operator wants a title card.",
        "",
        "The shape of the card: {0}, {1} by {2} pixels.".format(
            payload.shape, width, height
        ),
        "",
        "What the card should be:",
        "",
        str(payload.description),
    ]
    if payload.previous_code:
        parts.extend([
            "",
            "The program of the card as it stands:",
            "",
            payload.previous_code,
        ])
    if payload.change:
        parts.extend([
            "",
            "The change the operator asks for:",
            "",
            str(payload.change),
        ])
    if payload.previous_code:
        parts.extend([
            "",
            (
                "Write the whole program again, with the change in it."
                if payload.change
                else "Write the whole program again, as it stands."
            ),
        ])
    else:
        parts.extend(["", "Write the program."])
    return "\n".join(parts)


#: The declaration of how long a card is.
_DURATION_RE = re.compile(
    r"\b(?:const|let|var)\s+DURATION\s*=\s*(\d+(?:\.\d+)?)\s*;?(?![,).\w])"
)

#: A block of code the model put between fences.
_FENCE_RE = re.compile(r"```[a-zA-Z]*[ \t]*\r?\n?(.*?)```", re.DOTALL)

#: The drawing function of a card.
_DRAW_RE = re.compile(
    r"\b(?:function\s+draw\s*\(|(?:const|let|var)\s+draw\s*=\s*(?:function\b|\())"
)


def _card_of(answer: str) -> tuple[str, float]:
    """The program of the card, and how long it is.

    The frame the card plays in is the real guard: this only looks at the
    answer, so that a program that cannot work is refused at once.
    """

    code = _strip_fences(answer)
    if not code or len(code) > MAX_WRITER_CODE_CHARS:
        raise _unusable()
    lowered = code.lower()
    if any(word in lowered for word in FORBIDDEN_WORDS):
        raise _unusable()
    match = _DURATION_RE.search(code)
    if match is None:
        raise _unusable()
    if not _DRAW_RE.search(code):
        raise _unusable()
    seconds = float(match.group(1))
    seconds = min(MAX_CARD_SECONDS, max(MIN_CARD_SECONDS, seconds))
    # The card must be as long as it says: the length in the program and
    # the length that is reported are the same.
    code = _DURATION_RE.sub(
        "const DURATION = {0};".format(_seconds_text(seconds)),
        code,
        count=1,
    )
    return code, seconds


def _strip_fences(text: str) -> str:
    """The answer without the fence of marks the model may have put round it.

    The whole answer may be one fence, or the program may sit in one
    fence with a few words around it: the program is what is wanted.
    """

    cleaned = str(text or "").strip()
    found = _FENCE_RE.search(cleaned)
    if found:
        return found.group(1).strip()
    if cleaned.startswith("```"):
        # A fence that was never closed: the program is what is left.
        return re.sub(r"^```[a-zA-Z]*[ \t]*\r?\n?", "", cleaned).strip()
    return cleaned


def _seconds_text(seconds: float) -> str:
    """How the length of a card is written in the program."""

    if float(seconds).is_integer():
        return str(int(seconds))
    return ("%.3f" % seconds).rstrip("0").rstrip(".")


def _unusable() -> StudioMacError:
    """The refusal of an answer that cannot be used."""

    return StudioMacError(
        "connector_bad_response",
        UNUSABLE_ANSWER,
        status=502,
        public=True,
    )

