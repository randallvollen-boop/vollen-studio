"""The pose sheets this Mac ships with: skeletons of a person, drawn here.

A pose sheet is a sheet of skeletons: five figures of the same person,
each in another angle, drawn the way a pose detector draws them - the
limbs in the colours of OpenPose, the joints as dots, on black. The sheet
is the guide a picture of a person is put into: the model reads the
skeleton and draws the person in it.

The rules of the tool live here, and nowhere else:

* the body: the eighteen points of the OpenPose model, and the limbs
  between them;
* the colours: the rainbow of OpenPose, one colour for each limb;
* the five angles: front, three-quarter right, side right, back and
  three-quarter left;
* and the two sheets: the whole body, and the head and shoulders alone.

Nothing here is asked of a model: the sheets are drawn by this Mac with
Pillow, and no render is made for them. The person in the skeleton is
nobody: it is a stand, and the operator's own picture is the one that is
drawn in it.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Sequence

#: The size of a sheet: five figures side by side, in a wide frame.
SHEET_SIZE = (1536, 1024)

#: The name of the sheet of the whole body, in the Pose library.
FULL_BODY_NAME = "Full-body turnaround (5 views)"

#: The name of the sheet of the head, in the Pose library.
HEAD_NAME = "Head turnaround (5 views)"

#: The name of the file each sheet is written to.
SHEET_FILES: dict[str, str] = {
    FULL_BODY_NAME: "full-body-turnaround.png",
    HEAD_NAME: "head-turnaround.png",
}

#: Stable internal marks on the two shipped library pictures. Their names
#: are presentation text and may change; these marks say that a pose really
#: is one of the five-view sheets.
SHEET_KEYS: dict[str, str] = {
    FULL_BODY_NAME: "studio-mac:pose-sheet:full-body:v1",
    HEAD_NAME: "studio-mac:pose-sheet:head:v1",
}

STOCK_SHEET_KEYS: frozenset[str] = frozenset(SHEET_KEYS.values())


def is_stock_sheet(asset: Any) -> bool:
    """Whether a library record is one of the two shipped five-view sheets."""

    return str(getattr(asset, "legacy_import_key", "") or "") in STOCK_SHEET_KEYS

#: The points of the OpenPose body model, in the order the model numbers
#: them. The right of the body is on the left of the picture, the way a
#: person faces the camera.
BODY_POINTS: tuple[str, ...] = (
    "nose",
    "neck",
    "right shoulder",
    "right elbow",
    "right wrist",
    "left shoulder",
    "left elbow",
    "left wrist",
    "right hip",
    "right knee",
    "right ankle",
    "left hip",
    "left knee",
    "left ankle",
    "right eye",
    "left eye",
    "right ear",
    "left ear",
)

#: The points of the head sheet: the head, the neck and the shoulders.
HEAD_POINTS: tuple[str, ...] = (
    "neck",
    "right shoulder",
    "left shoulder",
    "nose",
    "right eye",
    "left eye",
    "right ear",
    "left ear",
)

#: The points of the face. A figure that is seen from behind has no face:
#: a detector finds none there, and the sheet says so.
FACE_POINTS: frozenset[str] = frozenset(
    {"nose", "right eye", "left eye", "right ear", "left ear"}
)

#: The body, in its own measures: the body is one unit high, and the
#: depth of a point is a part of that. The x of a point is to the right of
#: the picture in the front view, the y is up, and the z is towards the
#: camera.
BODY: dict[str, tuple[float, float, float]] = {
    "nose": (0.0, 0.925, 0.045),
    "neck": (0.0, 0.845, 0.0),
    "right shoulder": (-0.115, 0.800, 0.0),
    "right elbow": (-0.135, 0.630, 0.010),
    "right wrist": (-0.140, 0.470, 0.020),
    "left shoulder": (0.115, 0.800, 0.0),
    "left elbow": (0.135, 0.630, 0.010),
    "left wrist": (0.140, 0.470, 0.020),
    "right hip": (-0.065, 0.500, 0.0),
    "right knee": (-0.060, 0.270, 0.010),
    "right ankle": (-0.050, 0.030, 0.0),
    "left hip": (0.065, 0.500, 0.0),
    "left knee": (0.060, 0.270, 0.010),
    "left ankle": (0.050, 0.030, 0.0),
    "right eye": (-0.024, 0.905, 0.038),
    "left eye": (0.024, 0.905, 0.038),
    "right ear": (-0.052, 0.905, 0.0),
    "left ear": (0.052, 0.905, 0.0),
}

#: The limbs of the body, and the colour of each one: the rainbow of
#: OpenPose, one colour for every limb.
LIMBS: tuple[tuple[str, str, tuple[int, int, int]], ...] = (
    ("neck", "right shoulder", (255, 0, 0)),
    ("neck", "left shoulder", (255, 85, 0)),
    ("right shoulder", "right elbow", (255, 170, 0)),
    ("right elbow", "right wrist", (255, 255, 0)),
    ("left shoulder", "left elbow", (170, 255, 0)),
    ("left elbow", "left wrist", (85, 255, 0)),
    ("neck", "right hip", (0, 255, 0)),
    ("right hip", "right knee", (0, 255, 85)),
    ("right knee", "right ankle", (0, 255, 170)),
    ("neck", "left hip", (0, 255, 255)),
    ("left hip", "left knee", (0, 170, 255)),
    ("left knee", "left ankle", (0, 85, 255)),
    ("nose", "neck", (0, 0, 255)),
    ("nose", "right eye", (85, 0, 255)),
    ("right eye", "right ear", (170, 0, 255)),
    ("nose", "left eye", (255, 0, 255)),
    ("left eye", "left ear", (255, 0, 170)),
)

#: The five angles of a sheet, and the turn of the body each one is.
#: The body turns the same way all the way: the right of the body comes
#: towards the camera first, and the left of it comes back at the end.
VIEWS: tuple[tuple[str, float], ...] = (
    ("front", 0.0),
    ("three-quarter right", 45.0),
    ("side right", 90.0),
    ("back", 180.0),
    ("three-quarter left", -45.0),
)

#: The height of the ankles above the ground: the feet of every figure
#: stand on one line.
FOOT_HEIGHT = 0.030

#: The height of the nose, the highest point of the body that is drawn.
TOP_HEIGHT = 0.925

#: The space at the side of the frame, in pixels.
MARGIN_X = 30

#: The line the feet stand on, in pixels from the top.
FOOT_LINE = 955

#: The height of a figure of the body sheet, in pixels.
BODY_HEIGHT = 840

#: The width a head may take of its own space, in parts of a hundred. The
#: shoulders run out of the space: a head sheet is a row of busts.
HEAD_FILL = 78

#: The width of the head of the body, from ear to ear.
HEAD_SPAN = 0.104


def turned(point: tuple[float, float, float], angle: float) -> tuple[float, float]:
    """One point of the body, turned by that angle and seen from the front.

    The body turns about its own axis: the depth of a point comes to the
    side, and the side of it comes to the depth. A figure that is seen
    from behind is the front view, mirrored.
    """

    x, y, z = point
    radians = math.radians(angle)
    cos = math.cos(radians)
    sin = math.sin(radians)
    return (x * cos + z * sin, y)


def _lighter(colour: tuple[int, int, int]) -> tuple[int, int, int]:
    """A colour a little brighter, for the dots of the joints."""

    return tuple(min(255, int(channel) + 70) for channel in colour)


def _limb(draw: Any, start: tuple[float, float], end: tuple[float, float],
          colour: tuple[int, int, int], width: int) -> None:
    """One limb: a thick line with round ends."""

    draw.line([start, end], fill=colour, width=width)
    radius = width / 2.0
    for point in (start, end):
        x, y = point
        draw.ellipse(
            [x - radius, y - radius, x + radius, y + radius], fill=colour
        )


def _joint(draw: Any, point: tuple[float, float],
           colour: tuple[int, int, int], width: int) -> None:
    """One joint: a dot of its own, a little brighter than its limb."""

    radius = max(2.0, width / 2.8)
    x, y = point
    draw.ellipse(
        [x - radius, y - radius, x + radius, y + radius],
        fill=_lighter(colour),
    )


def _figure(draw: Any, points: dict[str, tuple[float, float]],
            limbs: Sequence[tuple[str, str, tuple[int, int, int]]],
            width: int) -> None:
    """One figure: the limbs first, the joints of them on top."""

    for first, second, colour in limbs:
        if first not in points or second not in points:
            continue
        _limb(draw, points[first], points[second], colour, width)
    # Every point of the figure is a joint: the colour of the limb it
    # belongs to is the colour of its dot.
    colours: dict[str, tuple[int, int, int]] = {}
    for first, second, colour in limbs:
        if first in points:
            colours.setdefault(first, colour)
        if second in points:
            colours.setdefault(second, colour)
    for name, colour in colours.items():
        _joint(draw, points[name], colour, width)


def _points_of(sheet_points: Sequence[str], angle: float, scale: float,
               centre_x: float, foot_y: float) -> dict[str, tuple[float, float]]:
    """The points of one figure, in the pixels of the sheet.

    The figure stands on the line of the feet, and its middle is in the
    middle of its own space.
    """

    found: dict[str, tuple[float, float]] = {}
    for name in sheet_points:
        x, y = turned(BODY[name], angle)
        found[name] = (centre_x + x * scale, foot_y - (y - FOOT_HEIGHT) * scale)
    return found


def _head_points(sheet_points: Sequence[str], angle: float, scale: float,
                 centre_x: float, centre_y: float) -> dict[str, tuple[float, float]]:
    """The points of one head, in the pixels of the sheet.

    The head is in the middle of its own space, in the middle of the
    frame: it is the whole of the picture of this sheet.
    """

    heights = [BODY[name][1] for name in sheet_points]
    middle = (min(heights) + max(heights)) / 2.0
    found: dict[str, tuple[float, float]] = {}
    for name in sheet_points:
        x, y = turned(BODY[name], angle)
        found[name] = (centre_x + x * scale, centre_y - (y - middle) * scale)
    return found


def _limbs_of(sheet_points: Sequence[str]) -> tuple[tuple[str, str, tuple[int, int, int]], ...]:
    """The limbs of a sheet: the ones whose two ends are drawn."""

    drawn = set(sheet_points)
    return tuple(
        (first, second, colour)
        for first, second, colour in LIMBS
        if first in drawn and second in drawn
    )


def _without_face(
    points: dict[str, tuple[float, float]],
    limbs: Sequence[tuple[str, str, tuple[int, int, int]]],
) -> tuple[dict[str, tuple[float, float]], tuple[tuple[str, str, tuple[int, int, int]], ...]]:
    """A figure that is seen from behind: no face, and no limbs of a face.

    A detector finds no face of a person who turns away, and the sheet
    says the same: the points of the face are left out, and the limbs of
    the face go with them.
    """

    kept = {
        name: point for name, point in points.items() if name not in FACE_POINTS
    }
    kept_limbs = tuple(
        limb
        for limb in limbs
        if limb[0] not in FACE_POINTS and limb[1] not in FACE_POINTS
    )
    return kept, kept_limbs


def draw_sheet(name: str) -> Any:
    """The picture of a sheet, as a Pillow picture.

    Two sheets are known: the whole body and the head alone. The body
    stands on one line of feet, and the head fills its own space.
    """

    from PIL import Image, ImageDraw

    if name not in SHEET_FILES:
        raise KeyError(name)
    width, height = SHEET_SIZE
    picture = Image.new("RGB", SHEET_SIZE, "black")
    draw = ImageDraw.Draw(picture)
    space = (width - 2 * MARGIN_X) / len(VIEWS)

    if name == HEAD_NAME:
        points = HEAD_POINTS
        scale = space * HEAD_FILL / 100.0 / HEAD_SPAN
        limbs = _limbs_of(points)
        width_of_limb = max(4, int(round(scale * 0.012)))
        # Every head is drawn in its own space, so that the shoulders of
        # one head do not run into the head of the next one.
        edges = [
            int(round(MARGIN_X + space * index)) for index in range(len(VIEWS) + 1)
        ]
        edges[-1] = width - MARGIN_X
        for index, (label, angle) in enumerate(VIEWS):
            left = edges[index]
            cell_width = edges[index + 1] - left
            cell = Image.new("RGB", (cell_width, height), "black")
            cell_draw = ImageDraw.Draw(cell)
            found = _head_points(
                points, angle, scale, cell_width / 2.0, height / 2.0
            )
            if label == "back":
                found, figure_limbs = _without_face(found, limbs)
            else:
                figure_limbs = limbs
            _figure(cell_draw, found, figure_limbs, width_of_limb)
            picture.paste(cell, (left, 0))
        return picture

    points = BODY_POINTS
    scale = BODY_HEIGHT / (TOP_HEIGHT - FOOT_HEIGHT)
    limbs = _limbs_of(points)
    width_of_limb = max(4, int(round(scale * 0.025)))
    for index, (label, angle) in enumerate(VIEWS):
        centre_x = MARGIN_X + space * (index + 0.5)
        found = _points_of(points, angle, scale, centre_x, FOOT_LINE)
        if label == "back":
            found, figure_limbs = _without_face(found, limbs)
        else:
            figure_limbs = limbs
        _figure(draw, found, figure_limbs, width_of_limb)
    return picture


def sheet_bytes(name: str) -> bytes:
    """The picture of a sheet, as PNG bytes.

    The file that is shipped with this Mac is used when it is there: the
    sheets are the same pictures every time. A sheet whose file is not
    shipped is drawn here, so that the studio still has it.
    """

    path = sheet_path(name)
    if path.is_file():
        return path.read_bytes()
    import io

    buffer = io.BytesIO()
    draw_sheet(name).save(buffer, format="PNG")
    return buffer.getvalue()


def sheet_path(name: str) -> Path:
    """Where the picture of a sheet lives."""

    file_name = SHEET_FILES.get(name)
    if not file_name:
        raise KeyError(name)
    return sheets_directory() / file_name


def sheets_directory() -> Path:
    """The folder the pictures of the sheets live in."""

    return Path(__file__).with_name("web") / "img" / "pose-sheets"


def write_sheets(directory: Path | None = None) -> list[Path]:
    """Write every sheet of this Mac, and say where they went."""

    target = Path(directory) if directory is not None else sheets_directory()
    target.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name in SHEET_FILES:
        path = target / SHEET_FILES[name]
        draw_sheet(name).save(path, format="PNG")
        written.append(path)
    return written
