"""The reference cards: the standards, and the cards themselves.

Nothing here reaches the network: the local connector is a fake that
answers with a small picture.
"""

from __future__ import annotations

import asyncio
import dataclasses
import io
import json
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from studio_mac import cards as cards_module
from studio_mac import db as db_module
from studio_mac.app import create_app
from studio_mac.connectors.base import (
    FetchResult,
    PollResult,
    SubmitContext,
    SubmitResult,
)
from studio_mac.models import JobState

#: The size of the picture the fake connector hands back.
PICTURE_SIZE = (8, 6)


from tests.conftest import png_bytes


class CardConnector:
    """A local connector that answers without a network."""

    def __init__(
        self,
        spec: Any,
        *,
        size: tuple[int, int] = PICTURE_SIZE,
        slow: bool = False,
    ) -> None:
        self.spec = spec
        self.size = size
        self.slow = slow
        self.polls = 0
        self.submitted: list[str] = []
        self.cancelled: list[str] = []

    async def submit(self, context: SubmitContext) -> SubmitResult:
        self.submitted.append(context.job_id)
        return SubmitResult(external_id=f"ext-{context.job_id}")

    async def poll(self, external_id: str) -> PollResult:
        self.polls += 1
        if self.slow:
            return PollResult(state=JobState.RUNNING, retry_after_s=0.05)
        return PollResult(state=JobState.COMPLETED, result={"fake": True})

    async def fetch(
        self, external_id: str, result: Any, destination: Path
    ) -> FetchResult:
        destination.mkdir(parents=True, exist_ok=True)
        path = destination / f".incoming-{external_id}.png"
        path.write_bytes(png_bytes(*self.size))
        return FetchResult(files=(path,), mime_types=("image/png",), result=result)

    async def cancel(self, external_id: str) -> None:
        self.cancelled.append(external_id)


@pytest.fixture
def make_client(settings, specs):
    """A client with the card routes and one local connector."""

    def build(connector: Any) -> TestClient:
        app = create_app(settings=settings, connectors=[connector])
        return TestClient(app, headers={"X-Studio-Request": "1"})

    return build


def import_source(client: TestClient) -> str:
    """Put a picture in the gallery and return its job id."""

    response = client.post(
        "/api/jobs/import",
        content=png_bytes(*PICTURE_SIZE),
        headers={
            "Content-Type": "image/png",
            "X-Studio-Tool": "gallery-upload",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["job_id"]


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


def wait_for_job(client: TestClient, job_id: str, timeout: float = 30.0) -> dict:
    """Wait until the job reaches a state that will not change."""

    deadline = time.monotonic() + timeout
    job: dict = {}
    while time.monotonic() < deadline:
        response = client.get("/api/jobs/" + job_id)
        assert response.status_code == 200, response.text
        job = response.json()
        if job["state"] in ("completed", "failed", "cancelled"):
            return job
        time.sleep(0.02)
    raise AssertionError(f"the job did not finish: {job}")


def four_poses() -> list[dict[str, str]]:
    return [
        {"label": "Front", "prompt": "Full body, facing the camera"},
        {"label": "Left", "prompt": "Full body, turned to the left"},
        {"label": "Right", "prompt": "Full body, turned to the right"},
        {"label": "Back", "prompt": "Full body, seen from behind"},
    ]


# --------------------------------------------------------------------------
# the standards
# --------------------------------------------------------------------------


def test_a_fresh_database_has_the_two_standards(make_client, specs) -> None:
    with make_client(CardConnector(specs["local"]())) as client:
        response = client.get("/api/card-standards")
        assert response.status_code == 200, response.text
        items = response.json()["items"]
        assert [item["name"] for item in items] == ["Standard 2×2", "Standard 3×3"]

        two = items[0]
        assert two["layout"] == "2x2"
        assert two["mode"] == "per_pose"
        assert [cell["label"] for cell in two["cells"]] == [
            "Front",
            "Three-quarter",
            "Profile",
            "Back",
        ]
        assert two["cells"][0]["prompt"] == (
            "Full body, facing the camera, standing straight, arms relaxed"
        )
        assert two["background"].startswith("Plain light grey studio background")

        three = items[1]
        assert three["layout"] == "3x3"
        assert len(three["cells"]) == 9
        assert [cell["label"] for cell in three["cells"]][4:] == [
            "Three-quarter right",
            "Profile right",
            "Face close-up",
            "Sitting",
            "Walking",
        ]
        assert three["background"] == two["background"]


def test_a_standard_may_be_made_changed_copied_and_deleted(make_client, specs) -> None:
    with make_client(CardConnector(specs["local"]())) as client:
        created = client.post(
            "/api/card-standards",
            json={
                "name": "Mine",
                "layout": "2x2",
                "mode": "per_pose",
                "background": "Plain white background.",
                "cells": four_poses(),
            },
        )
        assert created.status_code == 201, created.text
        standard = created.json()
        assert standard["name"] == "Mine"
        assert len(standard["cells"]) == 4

        changed = client.patch(
            "/api/card-standards/" + standard["standard_id"], json={"name": "Mine, edited"}
        )
        assert changed.status_code == 200, changed.text
        assert changed.json()["name"] == "Mine, edited"
        assert changed.json()["cells"] == standard["cells"]

        copied = client.post(
            "/api/card-standards/" + standard["standard_id"] + "/copy"
        )
        assert copied.status_code == 201, copied.text
        assert copied.json()["standard_id"] != standard["standard_id"]
        assert copied.json()["name"] != "Mine, edited"
        assert copied.json()["cells"] == standard["cells"]

        removed = client.delete("/api/card-standards/" + standard["standard_id"])
        assert removed.status_code == 204
        again = client.delete("/api/card-standards/" + standard["standard_id"])
        assert again.status_code == 404
        assert again.json()["code"] == "not_found"


def test_a_standard_with_the_wrong_number_of_poses_is_refused(make_client, specs) -> None:
    with make_client(CardConnector(specs["local"]())) as client:
        response = client.post(
            "/api/card-standards",
            json={
                "name": "Broken",
                "layout": "2x2",
                "mode": "per_pose",
                "background": "",
                "cells": four_poses()[:3],
            },
        )
        assert response.status_code == 400, response.text
        body = response.json()
        assert body["code"] == "invalid_request"
        assert body["field"] == "cells"


def test_a_standard_with_an_unknown_layout_is_refused(make_client, specs) -> None:
    with make_client(CardConnector(specs["local"]())) as client:
        response = client.post(
            "/api/card-standards",
            json={
                "name": "Odd",
                "layout": "4x4",
                "mode": "per_pose",
                "background": "",
                "cells": four_poses(),
            },
        )
        assert response.status_code == 400, response.text
        assert response.json()["field"] == "layout"


def test_a_version_one_database_gains_the_card_standards(settings) -> None:
    conn = db_module.connect(settings)
    try:
        # the database the build wrote before the reference cards
        for statement in db_module.MIGRATIONS[0][2]:
            conn.execute(statement)
        conn.execute(
            "INSERT INTO migrations (version, name, applied_at) VALUES (1, ?, ?)",
            ("initial_schema", "2026-01-01T00:00:00+00:00"),
        )
        names = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        assert "card_standards" not in names

        db_module.migrate(conn)

        names = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        assert "card_standards" in names
        count = conn.execute("SELECT COUNT(*) FROM card_standards").fetchone()[0]
        assert count == 2
        versions = [
            row[0]
            for row in conn.execute("SELECT version FROM migrations ORDER BY version")
        ]
        assert versions == list(range(1, db_module.SCHEMA_VERSION + 1))
    finally:
        conn.close()


# --------------------------------------------------------------------------
# the cards
# --------------------------------------------------------------------------


def test_a_per_pose_card_makes_a_grid_in_the_gallery(
    make_client, specs, monkeypatch
) -> None:
    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    with make_client(CardConnector(specs["local"]())) as client:
        source = import_source(client)
        started = client.post(
            "/api/cards",
            json={
                "source": {"job_id": source},
                "standard_id": "std-2x2",
                "speed_lora": True,
            },
        )
        assert started.status_code == 202, started.text
        answer = started.json()
        assert set(answer) == {
            "card_id",
            "state",
            "total",
            "done",
            "queue_position",
            "eta_s",
            "per_pose_s",
            "remaining_s",
        }
        assert answer["total"] == 4
        assert answer["done"] == 0

        progress = wait_for_card(client, answer["card_id"])
        assert progress["state"] == "completed", progress
        assert progress["done"] == 4
        assert len(progress["cell_job_ids"]) == 4
        assert progress["error"] is None

        card_job = progress["job_id"]
        detail = client.get("/api/jobs/" + card_job)
        assert detail.status_code == 200, detail.text
        job = detail.json()
        assert job["tool_id"] == "ref_card"
        assert job["state"] == "completed"
        assert len(job["artifacts"]) == 1

        from PIL import Image

        picture = client.get(job["artifacts"][0]["url"])
        assert picture.status_code == 200
        with Image.open(io.BytesIO(picture.content)) as image:
            assert image.size == (
                2 * PICTURE_SIZE[0] + cards_module.GUTTER_PX,
                2 * (PICTURE_SIZE[1] + cards_module.LABEL_HEIGHT_PX)
                + cards_module.GUTTER_PX,
            )

        gallery = client.get("/api/jobs").json()["items"]
        gallery_ids = [item["job_id"] for item in gallery]
        assert card_job in gallery_ids
        for cell_job in progress["cell_job_ids"]:
            assert cell_job in gallery_ids


@pytest.mark.parametrize("private", [False, True])
def test_borrowed_gallery_source_keeps_final_card_privacy(make_client, specs, monkeypatch, private):
    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    with make_client(CardConnector(specs["local"]())) as client:
        source = import_source(client)
        client.app.state.jobs.set_private(source, private)
        artifact = client.app.state.artifacts.list_for_job(source)[0]
        pick = f"gallery:{source}:{artifact.artifact_id}"
        response = client.post("/api/cards", json={
            "source": {"asset_id": pick}, "standard_id": "std-2x2",
        })
        assert response.status_code == 202, response.text
        progress = wait_for_card(client, response.json()["card_id"])
        assert progress["state"] == "completed", progress
        sheet = client.app.state.jobs.get(progress["job_id"])
        assert sheet.hidden_private is private
        assert sheet.parent_job_id == progress["cell_job_ids"][0]
        assert sheet.request["references"] == [{"job_id": job_id} for job_id in progress["cell_job_ids"]]
        for job_id in progress["cell_job_ids"]:
            assert client.app.state.jobs.get(job_id).hidden_private is private
        sheet_artifact = client.app.state.artifacts.list_for_job(sheet.job_id)[0]
        sheet_pick = f"gallery:{sheet.job_id}:{sheet_artifact.artifact_id}"
        agent = client.get(f"/api/agent/library/{sheet_pick}")
        saved = client.post(f"/api/jobs/{sheet.job_id}/save-to-assets", json={"kind": "character", "name": "Sheet"})
        assert agent.status_code == (422 if private else 200), agent.text
        assert saved.status_code == (409 if private else 201), saved.text


def test_a_card_with_the_private_rule_off_keeps_no_mark(
    make_client, specs, monkeypatch
) -> None:
    """With the rule turned off, the poses and the sheet keep no mark."""

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    with make_client(CardConnector(specs["local"]())) as client:
        source = import_source(client)
        client.app.state.jobs.set_private(source, True)
        answer = client.patch(
            "/api/preferences",
            json={"private_carries_to_edits": False},
            headers={"X-Studio-Request": "1"},
        )
        assert answer.status_code == 200, answer.text
        artifact = client.app.state.artifacts.list_for_job(source)[0]
        pick = f"gallery:{source}:{artifact.artifact_id}"
        response = client.post("/api/cards", json={
            "source": {"asset_id": pick}, "standard_id": "std-2x2",
        })
        assert response.status_code == 202, response.text
        progress = wait_for_card(client, response.json()["card_id"])
        assert progress["state"] == "completed", progress
        sheet = client.app.state.jobs.get(progress["job_id"])
        assert sheet.hidden_private is False
        for job_id in progress["cell_job_ids"]:
            assert client.app.state.jobs.get(job_id).hidden_private is False


def test_a_sheet_made_with_the_private_rule_off_keeps_no_mark(
    make_client, specs, monkeypatch
) -> None:
    """The sheet is made by the rule of the moment, not of its poses."""

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    with make_client(CardConnector(specs["local"]())) as client:
        source = import_source(client)
        client.app.state.jobs.set_private(source, True)
        artifact = client.app.state.artifacts.list_for_job(source)[0]
        pick = f"gallery:{source}:{artifact.artifact_id}"
        response = client.post("/api/cards", json={
            "source": {"asset_id": pick}, "standard_id": "std-2x2",
        })
        assert response.status_code == 202, response.text
        card_id = response.json()["card_id"]
        progress = wait_for_card(client, card_id)
        assert progress["state"] == "completed", progress
        for job_id in progress["cell_job_ids"]:
            assert client.app.state.jobs.get(job_id).hidden_private is True

        # The rule is turned off, and the sheet of the same poses is
        # laid out again: the new sheet carries no mark.
        answer = client.patch(
            "/api/preferences",
            json={"private_carries_to_edits": False},
            headers={"X-Studio-Request": "1"},
        )
        assert answer.status_code == 200, answer.text
        engine = cards_module.engine_for(client.app)
        run = engine.run(card_id)
        assert run is not None
        again = dataclasses.replace(run, card_id=card_id + "-again")
        sheet_id = engine._compose(again)
        sheet = client.app.state.jobs.get(sheet_id)
        assert sheet.hidden_private is False


def test_a_fast_standard_makes_one_picture(make_client, specs, monkeypatch) -> None:
    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    with make_client(CardConnector(specs["local"]())) as client:
        created = client.post(
            "/api/card-standards",
            json={
                "name": "Fast",
                "layout": "2x2",
                "mode": "single",
                "background": "Plain white background.",
                "cells": four_poses(),
            },
        )
        assert created.status_code == 201, created.text
        standard_id = created.json()["standard_id"]

        source = import_source(client)
        started = client.post(
            "/api/cards",
            json={"source": {"job_id": source}, "standard_id": standard_id},
        )
        assert started.status_code == 202, started.text
        assert started.json()["total"] == 1

        progress = wait_for_card(client, started.json()["card_id"])
        assert progress["state"] == "completed", progress
        assert len(progress["cell_job_ids"]) == 1
        assert progress["job_id"] == progress["cell_job_ids"][0]


def test_a_second_card_while_one_runs_waits_in_the_queue(
    make_client, specs, monkeypatch
) -> None:
    """A card is a block of the queue: a second one waits its turn."""

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    with make_client(CardConnector(specs["local"](), slow=True)) as client:
        source = import_source(client)
        first = client.post(
            "/api/cards",
            json={"source": {"job_id": source}, "standard_id": "std-2x2"},
        )
        assert first.status_code == 202, first.text

        second = client.post(
            "/api/cards",
            json={"source": {"job_id": source}, "standard_id": "std-2x2"},
        )
        assert second.status_code == 202, second.text
        assert second.json()["card_id"] != first.json()["card_id"]

        queue = client.get("/api/queue")
        assert queue.status_code == 200, queue.text
        body = queue.json()
        assert body["max_waiting"] == 12
        # Four poses of the first card, four of the second: none of them
        # is made while the other waits.
        assert body["waiting"] + body["running"] == 8


def test_a_card_can_be_stopped(make_client, specs, monkeypatch) -> None:
    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    with make_client(CardConnector(specs["local"](), slow=True)) as client:
        source = import_source(client)
        started = client.post(
            "/api/cards",
            json={"source": {"job_id": source}, "standard_id": "std-2x2"},
        )
        assert started.status_code == 202, started.text
        card_id = started.json()["card_id"]

        stopped = client.post("/api/cards/" + card_id + "/cancel")
        assert stopped.status_code == 200, stopped.text

        progress = wait_for_card(client, card_id)
        assert progress["state"] == "cancelled", progress


def test_a_card_without_a_picture_is_refused(make_client, specs) -> None:
    with make_client(CardConnector(specs["local"]())) as client:
        response = client.post(
            "/api/cards",
            json={"source": {"job_id": "no-such-job"}, "standard_id": "std-2x2"},
        )
        assert response.status_code == 404, response.text
        assert response.json()["code"] == "job_not_found"


def test_a_card_with_an_unknown_standard_is_refused(make_client, specs) -> None:
    with make_client(CardConnector(specs["local"]())) as client:
        source = import_source(client)
        response = client.post(
            "/api/cards",
            json={"source": {"job_id": source}, "standard_id": "no-such-standard"},
        )
        assert response.status_code == 404, response.text
        assert response.json()["code"] == "not_found"


def test_a_card_is_not_interleaved_by_other_work(
    make_client, specs, monkeypatch, local_submit
) -> None:
    """The poses of a card are one block: nothing slips in between them."""

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    connector = CardConnector(specs["local"]())
    with make_client(connector) as client:
        source = import_source(client)

        first = client.post("/api/jobs", json=local_submit)
        assert first.status_code == 202, first.text
        started = client.post(
            "/api/cards",
            json={"source": {"job_id": source}, "standard_id": "std-2x2"},
        )
        assert started.status_code == 202, started.text
        second = client.post("/api/jobs", json=local_submit)
        assert second.status_code == 202, second.text

        progress = wait_for_card(client, started.json()["card_id"])
        assert progress["state"] == "completed", progress
        wait_for_job(client, second.json()["job_id"])

        assert connector.submitted == (
            [first.json()["job_id"]]
            + list(progress["cell_job_ids"])
            + [second.json()["job_id"]]
        )


def test_a_stopped_card_cancels_every_pose(make_client, specs, monkeypatch) -> None:
    """Cancelling a card leaves no pose waiting in the queue."""

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    with make_client(CardConnector(specs["local"](), slow=True)) as client:
        source = import_source(client)
        started = client.post(
            "/api/cards",
            json={"source": {"job_id": source}, "standard_id": "std-2x2"},
        )
        assert started.status_code == 202, started.text
        card_id = started.json()["card_id"]

        stopped = client.post("/api/cards/" + card_id + "/cancel")
        assert stopped.status_code == 200, stopped.text

        progress = wait_for_card(client, card_id)
        assert progress["state"] == "cancelled", progress
        for job_id in progress["cell_job_ids"]:
            job = wait_for_job(client, job_id)
            assert job["state"] == "cancelled", job

        queue = client.get("/api/queue").json()
        assert queue["waiting"] == 0


def test_a_card_that_does_not_fit_is_not_started(
    make_client, specs, monkeypatch, local_submit
) -> None:
    """A block is taken whole, or not at all."""

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    with make_client(CardConnector(specs["local"](), slow=True)) as client:
        source = import_source(client)
        for _ in range(10):
            started = client.post("/api/jobs", json=local_submit)
            assert started.status_code == 202, started.text

        refused = client.post(
            "/api/cards",
            json={"source": {"job_id": source}, "standard_id": "std-2x2"},
        )
        assert refused.status_code == 429, refused.text
        assert refused.json()["code"] == "queue_full"

        queue = client.get("/api/queue").json()
        assert queue["waiting"] + queue["running"] == 10


def test_a_finished_card_is_not_laid_out_twice(make_client, specs, monkeypatch) -> None:
    """The sheet of a card is made once, even after a restart."""

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    with make_client(CardConnector(specs["local"]())) as client:
        source = import_source(client)
        started = client.post(
            "/api/cards",
            json={"source": {"job_id": source}, "standard_id": "std-2x2"},
        )
        assert started.status_code == 202, started.text
        card_id = started.json()["card_id"]
        progress = wait_for_card(client, card_id)
        assert progress["state"] == "completed", progress
        sheet = progress["job_id"]

        # The product is started again: the card is found, and its sheet
        # is not laid out a second time.
        engine = cards_module.engine_for(client.app)
        asyncio.run(engine.restore())

        sheets = client.app.state.jobs.list_queue_group(card_id + ":sheet")
        assert len(sheets) == 1
        assert sheets[0].job_id == sheet
        assert client.get("/api/jobs/" + sheet).json()["state"] == "completed"


async def test_a_card_that_is_laid_out_again_keeps_its_name(
    make_client, specs, monkeypatch
) -> None:
    """A card that is laid out again after a restart keeps its name."""

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    with make_client(CardConnector(specs["local"]())) as client:
        source = import_source(client)
        started = client.post(
            "/api/cards",
            json={"source": {"job_id": source}, "standard_id": "std-2x2"},
        )
        card_id = started.json()["card_id"]
        progress = wait_for_card(client, card_id)
        assert progress["state"] == "completed", progress
        name = client.app.state.jobs.get(progress["job_id"]).request["name"]
        assert name

        # The sheet is taken away: the card is laid out again when the
        # Mac starts.
        client.app.state.jobs.delete(progress["job_id"])
        engine = cards_module.engine_for(client.app)
        client.app.state.cards.clear()
        await engine.restore()
        found = engine.run(card_id)
        assert found is not None
        assert found.name == name
        await found.task

        sheets = client.app.state.jobs.list_queue_group(card_id + ":sheet")
        assert len(sheets) == 1
        assert sheets[0].request["name"] == name


async def test_a_restored_local_card_composes_after_its_engine_is_hidden(
    make_client, specs, monkeypatch
) -> None:
    """Already-finished local poses need no visible engine to make a sheet."""

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    connector = CardConnector(specs["local"]())
    with make_client(connector) as client:
        source = import_source(client)
        started = client.post(
            "/api/cards",
            json={"source": {"job_id": source}, "standard_id": "std-2x2"},
        )
        card_id = started.json()["card_id"]
        progress = wait_for_card(client, card_id)
        assert progress["state"] == "completed", progress

        # The poses are local and done, but their sheet was not persisted.
        client.app.state.jobs.delete(progress["job_id"])
        connector.submitted.clear()
        engine = cards_module.engine_for(client.app)
        monkeypatch.setattr(engine._registry, "visible_engines", lambda _id: set())
        client.app.state.cards.clear()
        await engine.restore()
        found = engine.run(card_id)
        assert found is not None
        await found.task

        assert found.state == "completed", found.error
        assert connector.submitted == [], "composing the sheet submits no provider work"


async def test_a_card_that_is_found_again_does_not_need_its_standard(
    make_client, specs, monkeypatch
) -> None:
    """A card that was written with the way it was made is found again.

    The standard of the card may be gone: the card keeps the way it was
    made, and it is laid out again the same way.
    """

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    with make_client(CardConnector(specs["local"]())) as client:
        source = import_source(client)
        started = client.post(
            "/api/cards",
            json={"source": {"job_id": source}, "standard_id": "std-2x2"},
        )
        assert started.status_code == 202, started.text
        card_id = started.json()["card_id"]
        progress = wait_for_card(client, card_id)
        assert progress["state"] == "completed", progress
        name = client.app.state.jobs.get(progress["job_id"]).request["name"]
        assert name

        # The standard of the card is gone, and so is its sheet.
        forgotten = client.delete("/api/card-standards/std-2x2")
        assert forgotten.status_code == 204, forgotten.text
        client.app.state.jobs.delete(progress["job_id"])

        # The Mac starts again: the card is found, with the way it was
        # made, and without its standard.
        engine = cards_module.engine_for(client.app)
        client.app.state.cards.clear()
        await engine.restore()
        found = engine.run(card_id)
        assert found is not None
        assert found.name == name
        assert found.labels == ["Front", "Three-quarter", "Profile", "Back"]
        assert found.layout == "2x2"
        assert found.mode == "per_pose"
        await found.task
        assert found.state == "completed", found.error

        sheets = client.app.state.jobs.list_queue_group(card_id + ":sheet")
        assert len(sheets) == 1
        assert sheets[0].request["name"] == name


async def test_a_card_that_comes_back_keeps_the_way_it_was_made(
    make_client, specs, monkeypatch
) -> None:
    """A card made in one render is not laid out again after a restart."""

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    with make_client(CardConnector(specs["local"]())) as client:
        created = client.post(
            "/api/card-standards",
            json={
                "name": "Fast",
                "layout": "2x2",
                "mode": "single",
                "background": "Plain white background.",
                "cells": four_poses(),
            },
        )
        assert created.status_code == 201, created.text
        standard_id = created.json()["standard_id"]

        source = import_source(client)
        started = client.post(
            "/api/cards",
            json={"source": {"job_id": source}, "standard_id": standard_id},
        )
        card_id = started.json()["card_id"]
        progress = wait_for_card(client, card_id)
        assert progress["state"] == "completed", progress
        cell_job = progress["cell_job_ids"][0]

        # A card made before the way of making it was kept says nothing
        # about it: the standard of the card says.
        request = dict(client.app.state.jobs.get(cell_job).request)
        request.pop("mode", None)
        client.app.state.db.execute(
            "UPDATE jobs SET request_json = ? WHERE job_id = ?",
            (json.dumps(request), cell_job),
        )

        engine = cards_module.engine_for(client.app)
        client.app.state.cards.clear()
        await engine.restore()
        found = engine.run(card_id)
        assert found is not None
        assert found.mode == "single"
        await found.task

        # The card is the one render it was: no sheet is laid out.
        assert found.job_id == cell_job
        assert client.app.state.jobs.list_queue_group(card_id + ":sheet") == []
