"""A reference card cut into poses: the cut, the panels, and the poses
that come of them.

Nothing here reaches the network: the local connector is a fake that
answers with a small picture.
"""

from __future__ import annotations

import io
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from studio_mac import cards as cards_module
from studio_mac import pose_cards
from studio_mac import pose_maker
from studio_mac.app import create_app
from studio_mac.connectors.base import (
    FetchResult,
    PollResult,
    SubmitContext,
    SubmitResult,
)
from studio_mac.models import AssetKind, JobState
from studio_mac.repositories import JobRecord

#: The header every change carries.
HEAD = {"X-Studio-Request": "1"}

#: The colours of the blocks of the test pictures.
COLOURS: list[tuple[int, int, int]] = [
    (255, 0, 0),
    (0, 255, 0),
    (0, 0, 255),
    (255, 255, 0),
    (255, 0, 255),
    (0, 255, 255),
    (255, 255, 255),
    (0, 0, 0),
    (128, 128, 128),
]


def block_picture(columns: int, rows: int, cell: int = 8) -> bytes:
    """A picture of coloured blocks: one block for every cell of a cut."""

    from PIL import Image

    image = Image.new("RGB", (columns * cell, rows * cell), "white")
    for index in range(columns * rows):
        left = (index % columns) * cell
        top = (index // columns) * cell
        for x in range(left, left + cell):
            for y in range(top, top + cell):
                image.putpixel((x, y), COLOURS[index])
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def colour_picture(colour: tuple[int, int, int], size: int = 8) -> bytes:
    """A picture of one colour."""

    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (size, size), colour).save(out, format="PNG")
    return out.getvalue()


def colour_of(path: Path) -> tuple[int, int, int]:
    """The colour of a cut panel."""

    from PIL import Image

    with Image.open(path) as image:
        return image.convert("RGB").getpixel((0, 0))


def cut_of(tmp_path: Path, layout: str, columns: int, rows: int) -> list[Path]:
    """Cut a test picture into panels."""

    source = tmp_path / "card.png"
    source.write_bytes(block_picture(columns, rows))
    return pose_cards.cut_panels(source, layout, tmp_path / "panels")


class LocalConnector:
    """A local connector that answers without a network."""

    def __init__(self, spec: Any, *, slow: bool = False) -> None:
        self.spec = spec
        self.slow = slow
        self.submitted: list[str] = []

    async def submit(self, context: SubmitContext) -> SubmitResult:
        self.submitted.append(context.job_id)
        return SubmitResult(external_id=f"ext-{context.job_id}")

    async def poll(self, external_id: str) -> PollResult:
        if self.slow:
            return PollResult(state=JobState.RUNNING, retry_after_s=0.05)
        return PollResult(state=JobState.COMPLETED, result={"fake": True})

    async def fetch(
        self, external_id: str, result: Any, destination: Path
    ) -> FetchResult:
        destination.mkdir(parents=True, exist_ok=True)
        path = destination / f".incoming-{external_id}.png"
        path.write_bytes(block_picture(1, 1))
        return FetchResult(files=(path,), mime_types=("image/png",), result=result)

    async def cancel(self, external_id: str) -> None:
        return None


@pytest.fixture
def make_client(settings, specs):
    """A client with the routes of the cut and one local connector."""

    def build(*, slow: bool = False) -> TestClient:
        connector = LocalConnector(specs["local"](), slow=slow)
        app = create_app(settings=settings, connectors=[connector])
        return TestClient(app, headers=HEAD)

    return build


def import_source(client: TestClient, columns: int = 2, rows: int = 2) -> str:
    """Put a card in the gallery and return its job id."""

    response = client.post(
        "/api/jobs/import",
        content=block_picture(columns, rows),
        headers={"Content-Type": "image/png", "X-Studio-Tool": "gallery-upload"},
    )
    assert response.status_code == 201, response.text
    return response.json()["job_id"]


def library_picture(client: TestClient, name: str) -> str:
    """A library picture on this Mac, and its id."""

    record = client.app.state.assets.create_from_bytes(
        kind=AssetKind.CHARACTER,
        display_name=name,
        content=block_picture(2, 2),
        mime_type="image/png",
    )
    return record.asset_id


def library_pose(client: TestClient, name: str) -> str:
    """A pose picture in the Pose library, and its id."""

    record = client.app.state.assets.create_from_bytes(
        kind=AssetKind.POSE,
        display_name=name,
        content=block_picture(1, 1),
        mime_type="image/png",
    )
    return record.asset_id


def wait_for_card(client: TestClient, card_id: str, timeout: float = 30.0) -> dict:
    """Wait until the card reaches a state that will not change."""

    deadline = time.monotonic() + timeout
    progress: dict = {}
    while time.monotonic() < deadline:
        response = client.get("/api/cards/" + card_id)
        assert response.status_code == 200, response.text
        progress = response.json()
        if progress["state"] in ("completed", "failed", "cancelled"):
            return progress
        time.sleep(0.02)
    raise AssertionError(f"the card did not finish: {progress}")


def wait_for_cut(client: TestClient, run_id: str, timeout: float = 30.0) -> dict:
    """Wait until the cut reaches a state that will not change."""

    deadline = time.monotonic() + timeout
    progress: dict = {}
    while time.monotonic() < deadline:
        response = client.get("/api/pose-cards/" + run_id)
        assert response.status_code == 200, response.text
        progress = response.json()
        if progress["state"] in ("completed", "failed", "cancelled"):
            return progress
        time.sleep(0.02)
    raise AssertionError(f"the cut did not finish: {progress}")


def poses_of(client: TestClient) -> list[dict]:
    """The pictures in the Pose library."""

    return client.get("/api/assets?kind=pose").json()["items"]


def jobs_of(client: TestClient, tool_id: str) -> list:
    """The jobs of one tool."""

    # The test thread reads through a connection of its own: the app's
    # connection belongs to the app's thread, which may be using it now.
    import sqlite3 as _sqlite3

    reader = _sqlite3.connect(str(client.app.state.settings.db_path), timeout=5)
    try:
        rows = reader.execute(
            "SELECT job_id FROM jobs WHERE tool_id = ? ORDER BY created_at ASC",
            (tool_id,),
        ).fetchall()
    finally:
        reader.close()
    from types import SimpleNamespace

    return [SimpleNamespace(job_id=str(row[0])) for row in rows]


# --------------------------------------------------------------------------
# the cut
# --------------------------------------------------------------------------


def test_a_cut_makes_equal_cells(tmp_path) -> None:
    """Every panel is the same size as every other one."""

    from PIL import Image

    panels = cut_of(tmp_path, "2x2", 2, 2)
    assert len(panels) == 4
    for panel in panels:
        with Image.open(panel) as image:
            assert image.size == (8, 8)


def test_the_panels_are_read_from_the_left_to_the_right_and_the_top_to_the_bottom(
    tmp_path,
) -> None:
    panels = cut_of(tmp_path, "2x2", 2, 2)
    assert [colour_of(panel) for panel in panels] == COLOURS[:4]

    panels = cut_of(tmp_path, "3x3", 3, 3)
    assert len(panels) == 9
    assert [colour_of(panel) for panel in panels] == COLOURS[:9]

    panels = cut_of(tmp_path, "4x1", 4, 1)
    assert len(panels) == 4
    assert [colour_of(panel) for panel in panels] == COLOURS[:4]

    panels = cut_of(tmp_path, "1x4", 1, 4)
    assert len(panels) == 4
    assert [colour_of(panel) for panel in panels] == COLOURS[:4]


def test_a_cut_that_is_not_known_is_refused(tmp_path) -> None:
    source = tmp_path / "card.png"
    source.write_bytes(block_picture(2, 2))
    with pytest.raises(Exception):
        pose_cards.cut_panels(source, "5x5", tmp_path / "panels")
    assert not (tmp_path / "panels").exists() or not any((tmp_path / "panels").iterdir())


def test_the_cut_that_is_suggested_follows_the_shape() -> None:
    """A tall picture is a column of four, a wide one a row of four."""

    assert pose_cards.preselect_layout(512, 512) == "2x2"
    assert pose_cards.preselect_layout(448, 576) == "1x4"
    assert pose_cards.preselect_layout(1216, 832) == "4x1"
    assert pose_cards.preselect_layout(1280, 720) == "4x1"


def test_the_cut_of_a_card_follows_the_card() -> None:
    """A picture that came from a card is cut the way the card was."""

    assert pose_cards.preselect_layout(448, 576, "3x3") == "3x3"
    assert pose_cards.preselect_layout(448, 576, "2x2") == "2x2"
    assert pose_cards.preselect_layout(448, 576, "3x2") == "3x2"
    assert pose_cards.preselect_layout(448, 576, "2x1") == "2x1"
    # A card of a layout this Mac cannot cut falls back to the shape.
    assert pose_cards.preselect_layout(448, 576, "5x5") == "1x4"


def test_the_cut_that_is_suggested_for_a_card_picture(make_client) -> None:
    with make_client() as client:
        source = import_source(client, 2, 2)
        answer = client.get("/api/pose-cards/cut", params={"job_id": source})
        assert answer.status_code == 200, answer.text
        body = answer.json()
        assert body["layout"] == "2x2"
        assert body["panels"] == 4
        assert body["name"] == "Card"

        # A picture of the gallery that is the sheet of a card is cut the
        # way that card was laid out.
        client.app.state.db.execute(
            "UPDATE jobs SET request_json = ? WHERE job_id = ?",
            ('{"tool": "ref_card", "name": "Mara card", "layout": "3x3"}', source),
        )
        answer = client.get("/api/pose-cards/cut", params={"job_id": source})
        body = answer.json()
        assert body["layout"] == "3x3"
        assert body["panels"] == 9
        assert body["name"] == "Mara card"
        assert body["card_layout"] == "3x3"


def test_a_cut_without_a_picture_is_refused(make_client) -> None:
    with make_client() as client:
        answer = client.get("/api/pose-cards/cut", params={"job_id": "no-such-job"})
        assert answer.status_code == 404, answer.text


# --------------------------------------------------------------------------
# the poses of a cut
# --------------------------------------------------------------------------


def test_a_cut_makes_a_pose_picture_for_every_panel(
    make_client, monkeypatch
) -> None:
    monkeypatch.setattr(pose_cards, "POLL_INTERVAL_S", 0.01)
    with make_client() as client:
        source = import_source(client, 2, 2)
        started = client.post(
            "/api/pose-cards",
            json={"source": {"job_id": source}, "layout": "2x2", "render": True},
        )
        assert started.status_code == 202, started.text
        answer = started.json()
        assert answer["total"] == 4
        assert answer["layout"] == "2x2"

        progress = wait_for_cut(client, answer["run_id"])
        assert progress["state"] == "completed", progress
        assert progress["done"] == 4

        # One pose job for every panel.
        renders = jobs_of(client, pose_cards.POSE_CARD_TOOL_ID)
        assert len(renders) == 4

        # And one pose picture for every panel, in the library.
        items = poses_of(client)
        assert len(items) == 4
        assert sorted(item["display_name"] for item in items) == [
            "Card pose 1",
            "Card pose 2",
            "Card pose 3",
            "Card pose 4",
        ]
        # Every pose keeps the job that made it as its parent.
        for item in items:
            asset = client.app.state.assets.get(item["asset_id"])
            assert asset is not None
            assert asset.source_job_id


def test_a_card_of_mannequins_needs_no_render(make_client, monkeypatch) -> None:
    """The panels are saved as they are: no picture is made at all."""

    monkeypatch.setattr(pose_cards, "POLL_INTERVAL_S", 0.01)
    with make_client() as client:
        source = import_source(client, 2, 2)
        started = client.post(
            "/api/pose-cards",
            json={"source": {"job_id": source}, "layout": "2x2", "render": False},
        )
        assert started.status_code == 202, started.text

        progress = wait_for_cut(client, started.json()["run_id"])
        assert progress["state"] == "completed", progress
        assert progress["done"] == 4

        # No render was made.
        assert jobs_of(client, pose_cards.POSE_CARD_TOOL_ID) == []

        # The four panels are in the Pose library.
        items = poses_of(client)
        assert len(items) == 4
        assert sorted(item["display_name"] for item in items) == [
            "Card pose 1",
            "Card pose 2",
            "Card pose 3",
            "Card pose 4",
        ]


def test_the_poses_of_a_cut_are_named_after_the_card(
    make_client, monkeypatch
) -> None:
    """A card made from a picture called Mara gives the Mara card poses."""

    monkeypatch.setattr(pose_cards, "POLL_INTERVAL_S", 0.01)
    with make_client() as client:
        source = library_picture(client, "Mara")
        started = client.post(
            "/api/pose-cards",
            json={"source": {"asset_id": source}, "layout": "2x2", "render": False},
        )
        assert started.status_code == 202, started.text
        assert started.json()["name"] == "Mara card"

        progress = wait_for_cut(client, started.json()["run_id"])
        assert progress["state"] == "completed", progress

        items = poses_of(client)
        assert sorted(item["display_name"] for item in items) == [
            "Mara card pose 1",
            "Mara card pose 2",
            "Mara card pose 3",
            "Mara card pose 4",
        ]


def test_a_pose_of_a_cut_is_saved_once(make_client, monkeypatch) -> None:
    """The same job never makes two entries of the library."""

    monkeypatch.setattr(pose_cards, "POLL_INTERVAL_S", 0.01)
    with make_client() as client:
        source = import_source(client, 2, 2)
        started = client.post(
            "/api/pose-cards",
            json={"source": {"job_id": source}, "layout": "2x2", "render": False},
        )
        progress = wait_for_cut(client, started.json()["run_id"])
        assert progress["state"] == "completed", progress
        items = poses_of(client)
        assert len(items) == 4

        # The pose of the last panel is put in the library again, the way
        # a restart does it: the entry of the job is the one that is kept.
        asset = client.app.state.assets.get(items[-1]["asset_id"])
        assert asset is not None
        again = pose_maker.save_pose_picture(
            client.app.state.artifacts,
            client.app.state.assets,
            client.app.state.jobs.get(asset.source_job_id),
            name=items[-1]["display_name"],
        )
        assert again is not None
        assert again.asset_id == items[-1]["asset_id"]
        assert len(poses_of(client)) == 4


async def test_a_cut_comes_back_after_a_restart(make_client, monkeypatch) -> None:
    """A cut that was running when the Mac stopped goes on."""

    monkeypatch.setattr(pose_cards, "POLL_INTERVAL_S", 0.01)
    with make_client() as client:
        source = import_source(client, 2, 2)
        started = client.post(
            "/api/pose-cards",
            json={"source": {"job_id": source}, "layout": "2x2", "render": False},
        )
        run_id = started.json()["run_id"]
        progress = wait_for_cut(client, run_id)
        assert progress["state"] == "completed", progress

        # The Mac stopped before the last pose was put in the library.
        items = poses_of(client)
        assert len(items) == 4
        client.app.state.assets.delete(items[-1]["asset_id"])
        assert len(poses_of(client)) == 3

        # The Mac starts again: the cut is found by the panels it left
        # behind, and it goes on.
        engine = pose_cards.engine_for(client.app)
        client.app.state.pose_cards.clear()
        await engine.restore()
        found = engine.run(run_id)
        assert found is not None
        assert found.layout == "2x2"
        assert found.total == 4
        await found.task
        assert found.state == "completed"
        # The pose is back, and the other three are not made twice.
        assert len(poses_of(client)) == 4


def test_a_cut_may_be_stopped(make_client, monkeypatch) -> None:
    monkeypatch.setattr(pose_cards, "POLL_INTERVAL_S", 0.01)
    with make_client(slow=True) as client:
        source = import_source(client, 2, 2)
        started = client.post(
            "/api/pose-cards",
            json={"source": {"job_id": source}, "layout": "2x2", "render": True},
        )
        run_id = started.json()["run_id"]
        stopped = client.post("/api/pose-cards/" + run_id + "/cancel")
        assert stopped.status_code == 200, stopped.text

        progress = wait_for_cut(client, run_id)
        assert progress["state"] == "cancelled", progress
        assert progress["done"] == 0


def test_a_cut_of_a_layout_that_is_not_known_is_refused(make_client) -> None:
    with make_client() as client:
        source = import_source(client, 2, 2)
        answer = client.post(
            "/api/pose-cards",
            json={"source": {"job_id": source}, "layout": "5x5"},
        )
        assert answer.status_code == 400, answer.text
        assert answer.json()["field"] == "layout"


def test_the_panels_of_a_cut_are_not_gallery_pictures(make_client, monkeypatch) -> None:
    """A panel is a piece of a card, not a picture of the gallery.

    A panel is never a gallery picture, not even when the filter names
    the tool of the panel.
    """

    monkeypatch.setattr(pose_cards, "POLL_INTERVAL_S", 0.01)
    with make_client() as client:
        source = import_source(client, 2, 2)
        started = client.post(
            "/api/pose-cards",
            json={"source": {"job_id": source}, "layout": "2x2", "render": False},
        )
        wait_for_cut(client, started.json()["run_id"])

        gallery = client.get("/api/jobs").json()["items"]
        shown = [item["job_id"] for item in gallery]
        assert source in shown
        panels = jobs_of(client, pose_cards.PANEL_TOOL_ID)
        assert panels
        for panel in panels:
            assert panel.job_id not in shown

        # A filter that names the tool of the panel does not bring them
        # back either.
        filtered = client.get(
            "/api/jobs", params={"tool_id": pose_cards.PANEL_TOOL_ID}
        ).json()["items"]
        assert filtered == []


def test_the_panels_of_a_cut_keep_the_mark_of_their_source(
    make_client, monkeypatch
) -> None:
    """A panel is a piece of a Private picture: it carries its mark."""

    monkeypatch.setattr(pose_cards, "POLL_INTERVAL_S", 0.01)
    with make_client() as client:
        source = import_source(client, 2, 2)
        client.app.state.jobs.set_private(source, True)
        started = client.post(
            "/api/pose-cards",
            json={"source": {"job_id": source}, "layout": "2x2", "render": False},
        )
        assert started.status_code == 202, started.text
        wait_for_cut(client, started.json()["run_id"])
        panels = jobs_of(client, pose_cards.PANEL_TOOL_ID)
        assert panels
        for panel in panels:
            assert client.app.state.jobs.get(panel.job_id).hidden_private is True


def test_the_panels_of_a_cut_keep_no_mark_with_the_rule_off(
    make_client, monkeypatch
) -> None:
    """With the rule turned off, a panel carries no mark."""

    monkeypatch.setattr(pose_cards, "POLL_INTERVAL_S", 0.01)
    with make_client() as client:
        source = import_source(client, 2, 2)
        client.app.state.jobs.set_private(source, True)
        answer = client.patch(
            "/api/preferences",
            json={"private_carries_to_edits": False},
            headers=HEAD,
        )
        assert answer.status_code == 200, answer.text
        started = client.post(
            "/api/pose-cards",
            json={"source": {"job_id": source}, "layout": "2x2", "render": False},
        )
        assert started.status_code == 202, started.text
        wait_for_cut(client, started.json()["run_id"])
        panels = jobs_of(client, pose_cards.PANEL_TOOL_ID)
        assert panels
        for panel in panels:
            assert client.app.state.jobs.get(panel.job_id).hidden_private is False


def test_a_card_is_cut_back_into_the_poses_it_was_made_of(
    make_client, monkeypatch
) -> None:
    """Every layout a card may have is cut back into the poses it holds."""

    monkeypatch.setattr(pose_cards, "POLL_INTERVAL_S", 0.01)
    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    for count, layout in ((2, "2x1"), (4, "2x2"), (6, "3x2"), (9, "3x3")):
        with make_client() as client:
            person = library_picture(client, f"Mara {layout}")
            poses = [
                library_pose(client, f"{layout} pose {index}")
                for index in range(count)
            ]
            started = client.post(
                "/api/cards",
                json={
                    "source": {"asset_id": person},
                    "pose_references": [{"asset_id": item} for item in poses],
                },
            )
            assert started.status_code == 202, started.text
            card = wait_for_card(client, started.json()["card_id"])
            assert card["state"] == "completed", card
            sheet = client.app.state.jobs.get(card["job_id"])
            assert sheet.request["layout"] == layout

            cut = client.post(
                "/api/pose-cards",
                json={"source": {"job_id": card["job_id"]}, "render": False},
            )
            assert cut.status_code == 202, cut.text
            assert cut.json()["layout"] == layout
            assert cut.json()["total"] == count

            progress = wait_for_cut(client, cut.json()["run_id"])
            assert progress["state"] == "completed", progress
            assert progress["done"] == count
            names = sorted(
                item["display_name"]
                for item in poses_of(client)
                if item["display_name"].startswith(f"Mara {layout} card pose")
            )
            assert names == [
                f"Mara {layout} card pose {index}"
                for index in range(1, count + 1)
            ]


def test_a_sheet_that_came_from_elsewhere_is_cut_into_equal_parts(
    make_client, monkeypatch
) -> None:
    """A sheet this Mac did not lay out is cut the way its shape asks."""

    monkeypatch.setattr(pose_cards, "POLL_INTERVAL_S", 0.01)
    with make_client() as client:
        source = import_source(client, 4, 1)
        for layout, panels in (("1x4", 4), ("4x1", 4)):
            started = client.post(
                "/api/pose-cards",
                json={"source": {"job_id": source}, "layout": layout,
                      "render": False},
            )
            assert started.status_code == 202, started.text
            progress = wait_for_cut(client, started.json()["run_id"])
            assert progress["state"] == "completed", progress
            assert progress["total"] == panels


def test_the_cut_of_a_card_takes_the_picture_and_not_the_gutter(
    tmp_path,
) -> None:
    """A panel is the pose itself: no gutter and no label comes with it."""

    from PIL import Image

    poses = []
    for index, colour in enumerate(COLOURS[:4]):
        path = tmp_path / f"pose-{index}.png"
        path.write_bytes(colour_picture(colour))
        poses.append((f"Pose {index}", path))
    sheet = tmp_path / "card.png"
    width, height, cells = cards_module.compose_grid(poses, "2x2", sheet)
    # The sheet holds the poses with a gutter between them and a label
    # under each.
    assert width == 2 * 8 + cards_module.GUTTER_PX
    assert height == 2 * (8 + cards_module.LABEL_HEIGHT_PX) + cards_module.GUTTER_PX
    # An equal division of the sheet would not give the poses back.
    assert pose_cards.equal_rects(width, height, 2, 2)[0] != (0, 0, 8, 8)

    panels = pose_cards.cut_panels(
        sheet,
        "2x2",
        tmp_path / "panels",
        cells=pose_cards.cell_rects_of({"cells": cells}),
    )
    assert len(panels) == 4
    for index, panel in enumerate(panels):
        with Image.open(panel) as image:
            assert image.size == (8, 8)
            assert image.convert("RGB").getcolors() == [(64, COLOURS[index])]


def test_the_poses_of_a_cut_are_admitted_together(make_client, monkeypatch) -> None:
    """The renders of a cut are taken into the queue all at once, or not at all."""

    monkeypatch.setattr(pose_cards, "POLL_INTERVAL_S", 0.01)
    with make_client(slow=True) as client:
        # The queue is full: there is no room for the block of the cut.
        payload = {
            "tool_id": "quick",
            "connector_id": "local_comfy",
            "capability": "t2i",
            "prompt": "a quiet portrait in window light",
            "engine_id": "turbo",
            "width": 1024,
            "height": 1024,
            "seed": 1234,
            "references": [],
            "speed_lora": True,
            "offbox_consent": False,
        }
        for index in range(12):
            answer = client.post("/api/jobs", json=payload)
            assert answer.status_code == 202, answer.text

        source = import_source(client, 2, 2)
        started = client.post(
            "/api/pose-cards",
            json={"source": {"job_id": source}, "layout": "2x2", "render": True},
        )
        assert started.status_code == 202, started.text
        progress = wait_for_cut(client, started.json()["run_id"])
        assert progress["state"] == "failed", progress
        assert progress["error"]["code"] == "queue_full"
        # Not one pose was made: the block was refused as a whole.
        assert jobs_of(client, pose_cards.POSE_CARD_TOOL_ID) == []


async def test_a_cut_that_was_stopped_does_not_come_back(
    make_client, monkeypatch
) -> None:
    """A cut that was stopped stays stopped when the Mac starts again."""

    monkeypatch.setattr(pose_cards, "POLL_INTERVAL_S", 0.01)
    with make_client(slow=True) as client:
        source = import_source(client, 2, 2)
        started = client.post(
            "/api/pose-cards",
            json={"source": {"job_id": source}, "layout": "2x2", "render": True},
        )
        run_id = started.json()["run_id"]
        # The cut is under way: its panels are cut.
        deadline = time.monotonic() + 20.0
        while time.monotonic() < deadline:
            if jobs_of(client, pose_cards.PANEL_TOOL_ID):
                break
            time.sleep(0.02)
        assert jobs_of(client, pose_cards.PANEL_TOOL_ID)

        stopped = client.post("/api/pose-cards/" + run_id + "/cancel")
        assert stopped.status_code == 200, stopped.text
        progress = wait_for_cut(client, run_id)
        assert progress["state"] == "cancelled", progress

        # The Mac starts again: the cut that was stopped is not made
        # again, and no pose of it comes to the library.
        engine = pose_cards.engine_for(client.app)
        client.app.state.pose_cards.clear()
        await engine.restore()
        found = engine.run(run_id)
        assert found is not None
        assert found.state == "cancelled"
        assert found.task is None
        assert poses_of(client) == []


async def test_a_cut_that_is_done_is_found_after_a_restart(
    make_client, monkeypatch
) -> None:
    """A cut that is over is still found: the browser may ask how far it came."""

    monkeypatch.setattr(pose_cards, "POLL_INTERVAL_S", 0.01)
    with make_client() as client:
        source = import_source(client, 2, 2)
        started = client.post(
            "/api/pose-cards",
            json={"source": {"job_id": source}, "layout": "2x2", "render": False},
        )
        run_id = started.json()["run_id"]
        progress = wait_for_cut(client, run_id)
        assert progress["state"] == "completed", progress
        poses = [item["asset_id"] for item in poses_of(client)]
        assert len(poses) == 4

        # The Mac starts again: the cut is found, and it is done.
        engine = pose_cards.engine_for(client.app)
        client.app.state.pose_cards.clear()
        await engine.restore()
        found = engine.run(run_id)
        assert found is not None
        assert found.state == "completed"
        assert found.done == 4
        assert sorted(found.pose_asset_ids) == sorted(poses)

        answer = client.get("/api/pose-cards/" + run_id)
        assert answer.status_code == 200, answer.text
        assert answer.json()["state"] == "completed"
        assert sorted(answer.json()["pose_asset_ids"]) == sorted(poses)


def test_the_poses_of_a_long_card_get_names_of_their_own(
    make_client, monkeypatch
) -> None:
    """A long name keeps its room for the number of the pose."""

    monkeypatch.setattr(pose_cards, "POLL_INTERVAL_S", 0.01)
    with make_client() as client:
        source = library_picture(client, "M" * 60)
        started = client.post(
            "/api/pose-cards",
            json={"source": {"asset_id": source}, "layout": "2x2",
                  "render": False},
        )
        assert started.status_code == 202, started.text
        progress = wait_for_cut(client, started.json()["run_id"])
        assert progress["state"] == "completed", progress

        items = poses_of(client)
        assert len(items) == 4
        names = [item["display_name"] for item in items]
        assert len(set(names)) == 4
        for name in names:
            assert len(name) <= 60


def test_a_cut_leaves_no_second_copy_of_the_card(make_client, monkeypatch) -> None:
    """The panels are cut into their own jobs: no copy of the card is left."""

    monkeypatch.setattr(pose_cards, "POLL_INTERVAL_S", 0.01)
    with make_client() as client:
        source = import_source(client, 2, 2)
        started = client.post(
            "/api/pose-cards",
            json={"source": {"job_id": source}, "layout": "2x2", "render": False},
        )
        run_id = started.json()["run_id"]
        wait_for_cut(client, run_id)

        artifacts_root = client.app.state.settings.artifacts_root
        assert not (artifacts_root / run_id).exists()
        panels = jobs_of(client, pose_cards.PANEL_TOOL_ID)
        assert panels
        for panel in panels:
            assert (artifacts_root / panel.job_id).is_dir()
