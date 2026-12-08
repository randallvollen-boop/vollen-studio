"""A reference card may be drawn on this Mac, on another picture service
or on a cloud service.

A cloud service makes one paid picture per pose, so a card that goes off
this box needs the agreement of the operator first.
"""

from __future__ import annotations

import asyncio
from concurrent.futures import CancelledError as FutureCancelledError
import dataclasses
from pathlib import Path
import subprocess
import textwrap
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from studio_mac import cards as cards_module
from studio_mac.app import create_app
from studio_mac.errors import StudioMacError
from studio_mac.models import ConnectorState, JobState, MediaType, ReferenceInput
from studio_mac.registry import CapabilitySpec, EngineSpec

from tests.unit.test_cards import CardConnector, import_source, wait_for_card, wait_for_job

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


def _client(settings, connectors) -> TestClient:
    app = create_app(settings=settings, connectors=list(connectors))
    return TestClient(app, headers={"X-Studio-Request": "1"})


def _two(specs):
    mac = CardConnector(specs["local"]())
    other = CardConnector(
        dataclasses.replace(specs["local"](), id="other_pictures", label="Pictures elsewhere")
    )
    return mac, other


def _card(client: TestClient, source: str, **extra):
    return client.post(
        "/api/cards",
        json={"source": {"job_id": source}, "standard_id": "std-2x2", "speed_lora": True, **extra},
    )


def _cloud_spec(specs, connector_id: str = "meta_muse", label: str = "Muse (Meta)"):
    """A paid cloud service that may edit a picture."""

    return dataclasses.replace(
        specs["meta_muse"](),
        id=connector_id,
        label=label,
        capabilities=(
            CapabilitySpec(
                id="edit",
                media_type=MediaType.IMAGE,
                min_refs=1,
                max_refs=16,
                engines=(
                    EngineSpec(
                        id="edit",
                        label="Edit",
                        capabilities=frozenset({"edit"}),
                        sizes=(),
                        min_refs=1,
                        max_refs=16,
                    ),
                ),
            ),
        ),
        configured=True,
        enabled=True,
        key_present=True,
        health=ConnectorState.ACTIVE,
        health_reason=None,
        cost_hint="$0.01 per picture",
    )


class CloudConnector(CardConnector):
    """A cloud service that answers without a network, and keeps the
    requests it was handed."""

    def __init__(self, spec: Any, **kwargs: Any) -> None:
        super().__init__(spec, **kwargs)
        self.requests: list[Any] = []

    async def submit(self, context: Any) -> Any:
        self.requests.append(context.request)
        return await super().submit(context)


def test_a_card_drawn_on_another_service_sends_every_pose_there(settings, specs, monkeypatch) -> None:
    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    mac, other = _two(specs)
    with _client(settings, [mac, other]) as client:
        source = import_source(client)
        mac.submitted.clear()
        started = _card(client, source, connector_id="other_pictures")
        assert started.status_code == 202, started.text
        finished = wait_for_card(client, started.json()["card_id"])
        assert finished["state"] == "completed"
        assert len(other.submitted) == 4
        assert mac.submitted == []


def test_no_choice_draws_on_this_mac(settings, specs, monkeypatch) -> None:
    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    mac, other = _two(specs)
    with _client(settings, [mac, other]) as client:
        source = import_source(client)
        mac.submitted.clear()
        started = _card(client, source)
        assert started.status_code == 202, started.text
        wait_for_card(client, started.json()["card_id"])
        assert len(mac.submitted) == 4
        assert other.submitted == []


def test_a_service_that_may_not_draw_a_card_is_refused(settings, specs) -> None:
    mac, other = _two(specs)
    with _client(settings, [mac, other]) as client:
        source = import_source(client)
        refused = _card(client, source, connector_id="meta_muse")
        assert refused.status_code == 422
        assert refused.json()["field"] == "connector_id"


def test_a_card_in_one_picture_stays_on_this_mac(settings, specs) -> None:
    mac, other = _two(specs)
    with _client(settings, [mac, other]) as client:
        source = import_source(client)
        refused = client.post(
            "/api/cards",
            json={
                "source": {"job_id": source},
                "sheet_asset_id": "any-sheet",
                "connector_id": "other_pictures",
            },
        )
        assert refused.status_code == 422
        assert refused.json()["field"] == "connector_id"


# -- the cloud -------------------------------------------------------------


def test_a_cloud_service_may_draw_a_card_when_it_is_named(
    settings, specs, monkeypatch
) -> None:
    """A cloud service with picture edits may draw a card."""

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    mac = CardConnector(specs["local"]())
    cloud = CloudConnector(_cloud_spec(specs))
    with _client(settings, [mac, cloud]) as client:
        source = import_source(client)
        mac.submitted.clear()
        started = _card(client, source, connector_id="meta_muse", offbox_consent=True)
        assert started.status_code == 202, started.text
        finished = wait_for_card(client, started.json()["card_id"])
        assert finished["state"] == "completed"
        assert len(cloud.submitted) == 4
        assert mac.submitted == []


def test_the_default_card_goes_to_the_cloud_when_this_mac_has_no_service(
    settings, specs, monkeypatch
) -> None:
    """Cloud might be the only option: then it is the one that draws."""

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    cloud = CloudConnector(_cloud_spec(specs))
    with _client(settings, [cloud]) as client:
        source = import_source(client)
        started = _card(client, source, offbox_consent=True)
        assert started.status_code == 202, started.text
        wait_for_card(client, started.json()["card_id"])
        assert len(cloud.submitted) == 4


def test_the_default_card_stays_on_this_mac_when_it_has_a_service(
    settings, specs, monkeypatch
) -> None:
    """A cloud service is never taken quietly: this Mac stays the default."""

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    mac = CardConnector(specs["local"]())
    cloud = CloudConnector(_cloud_spec(specs))
    with _client(settings, [mac, cloud]) as client:
        source = import_source(client)
        mac.submitted.clear()
        started = _card(client, source)
        assert started.status_code == 202, started.text
        wait_for_card(client, started.json()["card_id"])
        assert len(mac.submitted) == 4
        assert cloud.submitted == []


def test_a_cloud_card_without_the_ok_of_the_operator_is_refused(
    settings, specs
) -> None:
    """The pictures leave this Mac: the operator has to say yes first."""

    mac = CardConnector(specs["local"]())
    cloud = CloudConnector(_cloud_spec(specs))
    with _client(settings, [mac, cloud]) as client:
        source = import_source(client)
        cloud.submitted.clear()
        refused = _card(client, source, connector_id="meta_muse")
        assert refused.status_code == 422
        assert refused.json()["code"] == "offbox_consent_required"
        assert refused.json()["field"] == "offbox_consent"
        assert cloud.submitted == []


def test_one_ok_covers_the_whole_card(settings, specs, monkeypatch) -> None:
    """Every pose of a cloud card carries the agreement of the operator."""

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    mac = CardConnector(specs["local"]())
    cloud = CloudConnector(_cloud_spec(specs))
    with _client(settings, [mac, cloud]) as client:
        source = import_source(client)
        started = _card(client, source, connector_id="meta_muse", offbox_consent=True)
        assert started.status_code == 202, started.text
        wait_for_card(client, started.json()["card_id"])
        assert len(cloud.requests) == 4
        assert all(request.offbox_consent is True for request in cloud.requests)
        assert all(request.speed_lora is False for request in cloud.requests)


def test_a_card_in_one_picture_is_never_drawn_on_a_cloud_service(
    settings, specs
) -> None:
    """The sheet in one picture rides the LoRA of this Mac."""

    mac = CardConnector(specs["local"]())
    cloud = CloudConnector(_cloud_spec(specs))
    with _client(settings, [mac, cloud]) as client:
        source = import_source(client)
        refused = client.post(
            "/api/cards",
            json={
                "source": {"job_id": source},
                "sheet_asset_id": "any-sheet",
                "connector_id": "meta_muse",
            },
        )
        assert refused.status_code == 422
        assert refused.json()["field"] == "connector_id"
        assert cloud.submitted == []


def test_a_cloud_card_cleans_up_poses_when_submission_fails(
    settings, specs, monkeypatch
) -> None:
    """A later refusal does not leave earlier paid poses untracked."""

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    cloud = CloudConnector(_cloud_spec(specs), slow=True)
    with _client(settings, [cloud]) as client:
        source = import_source(client)
        runner = client.app.state.runner
        original_submit = runner.submit
        calls = 0

        async def fail_the_third(request, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 3:
                raise StudioMacError("provider_unavailable", "Service unavailable", status=503)
            return await original_submit(request, **kwargs)

        monkeypatch.setattr(runner, "submit", fail_the_third)
        started = _card(client, source, connector_id="meta_muse", offbox_consent=True)
        assert started.status_code == 202, started.text
        progress = wait_for_card(client, started.json()["card_id"])
        assert progress["state"] == "failed"
        assert progress["error"]["code"] == "provider_unavailable"
        assert len(progress["cell_job_ids"]) == 2
        for job_id in progress["cell_job_ids"]:
            job = wait_for_job(client, job_id)
            assert job["state"] == "cancelled", job
            stored = client.app.state.jobs.get(job_id)
            assert stored is not None
            assert stored.request["card_id"] == started.json()["card_id"]


def test_the_sheet_is_not_offered_when_this_mac_has_no_service(
    settings, specs
) -> None:
    """A Mac with only a cloud service cannot draw a sheet: the screen is
    told so, and the route answers instead of failing."""

    cloud = CloudConnector(_cloud_spec(specs))
    with _client(settings, [cloud]) as client:
        answer = client.get("/api/cards/sheet")
        assert answer.status_code == 200, answer.text
        assert answer.json()["available"] is False
        assert answer.json()["default_asset_id"] == ""


# -- a card that comes back ------------------------------------------------


class WaitingCloud(CloudConnector):
    """A cloud service whose poses wait until it is let go.

    A pose that is held back keeps the card in the middle of being made,
    the way a Mac that stops keeps it.
    """

    def __init__(self, spec: Any, **kwargs: Any) -> None:
        super().__init__(spec, **kwargs)
        self.go = False
        self.done: set[str] = set()
        self.fail: set[str] = set()

    async def poll(self, external_id: str) -> Any:
        from studio_mac.connectors.base import PollResult
        from studio_mac.models import JobState

        if external_id in self.fail:
            return PollResult(
                state=JobState.FAILED,
                error_code="connector_declined",
                error_message="declined",
            )
        if external_id in self.done:
            return PollResult(state=JobState.COMPLETED, result={"fake": True})
        if not self.go:
            return PollResult(state=JobState.RUNNING, retry_after_s=0.05)
        return await super().poll(external_id)


def _wait_for_poses(client: TestClient, card_id: str, count: int, timeout: float = 30.0) -> list[str]:
    """Wait until the card has taken the poses it says it has."""

    deadline = time.monotonic() + timeout
    progress: dict = {}
    while time.monotonic() < deadline:
        response = client.get("/api/cards/" + card_id)
        assert response.status_code == 200, response.text
        progress = response.json()
        if len(progress["cell_job_ids"]) >= count:
            return list(progress["cell_job_ids"])
        time.sleep(0.02)
    raise AssertionError(f"the card did not take its poses: {progress}")


async def _wait_for_submissions(cloud: Any, count: int, timeout: float = 30.0) -> None:
    """Wait until the service has every pose of the card."""

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if len(cloud.submitted) >= count:
            return
        await asyncio.sleep(0.02)
    raise AssertionError("the service did not get every pose of the card")


async def _wait_for_state(jobs: Any, job_id: str, state: JobState, timeout: float = 30.0) -> Any:
    """Wait until a job reaches a state."""

    deadline = time.monotonic() + timeout
    record = None
    while time.monotonic() < deadline:
        record = jobs.get(job_id)
        if record is not None and record.state is state:
            return record
        await asyncio.sleep(0.02)
    raise AssertionError(f"the job {job_id} did not reach {state}: {record}")


def _fresh_engine(client: TestClient) -> Any:
    """The card engine of a Mac that has just started."""

    app = client.app
    return cards_module.CardEngine(
        db=app.state.db,
        settings=app.state.settings,
        registry=app.state.registry,
        jobs=app.state.jobs,
        artifacts=app.state.artifacts,
        assets=app.state.assets,
        runner=app.state.runner,
        standards=cards_module.ensure_card_state(app),
        runs={},
    )


def _stop_the_card(client: TestClient, card_id: str) -> None:
    """Stop the card where it is, the way a Mac that stops does.

    The poses of the card are not stopped: they are still with the
    service, and the card is found again after a restart.
    """

    run = cards_module.engine_for(client.app).run(card_id)
    assert run is not None and run.task is not None
    client.portal.call(run.task.cancel)
    for _ in range(500):
        if run.task.done():
            break
        time.sleep(0.01)
    assert run.task.done()


def test_a_cloud_card_is_written_with_the_card_it_belongs_to(
    settings, specs, monkeypatch
) -> None:
    """The poses of a cloud card say which card they are, and where they stand.

    They are written with the job, not after it: a card that is found
    again after a restart is found by what its poses carry.
    """

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    cloud = CloudConnector(_cloud_spec(specs))
    with _client(settings, [cloud]) as client:
        source = import_source(client)

        def refuse(job_id: str, notes: Any) -> Any:
            raise AssertionError("the notes of a pose are written with the job")

        monkeypatch.setattr(client.app.state.jobs, "set_request_notes", refuse)
        started = _card(client, source, connector_id="meta_muse", offbox_consent=True)
        assert started.status_code == 202, started.text
        card_id = started.json()["card_id"]
        progress = wait_for_card(client, card_id)
        assert progress["state"] == "completed", progress
        assert len(progress["cell_job_ids"]) == 4

        jobs = client.app.state.jobs
        for index, job_id in enumerate(progress["cell_job_ids"]):
            record = jobs.get(job_id)
            assert record is not None
            assert record.queue_group_id == card_id
            assert record.queue_group_order == index
            assert record.request["card_id"] == card_id
            assert record.request["cell_index"] == index
            assert record.request["card_total"] == 4
            assert record.request["cell_label"]
            assert record.request["layout"] == "2x2"
            assert record.request["kind"] == "template"
            assert record.request["mode"] == "per_pose"
            assert record.request["name"]


def test_a_cloud_card_takes_no_place_in_the_queue_of_this_mac(
    settings, specs, monkeypatch
) -> None:
    """The poses of a cloud card are not waiting in the queue of this Mac."""

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    cloud = CloudConnector(_cloud_spec(specs))
    with _client(settings, [cloud]) as client:
        source = import_source(client)
        started = _card(client, source, connector_id="meta_muse", offbox_consent=True)
        assert started.status_code == 202, started.text
        card_id = started.json()["card_id"]
        progress = wait_for_card(client, card_id)
        assert progress["state"] == "completed", progress

        for job_id in progress["cell_job_ids"]:
            assert client.app.state.jobs.get(job_id).queue_seq is None
        assert client.app.state.jobs.list_queued_local() == []
        queue = client.get("/api/queue").json()
        assert queue["waiting"] == 0
        assert queue["running"] == 0


def test_a_cloud_card_is_found_again_after_a_restart(
    settings, specs, monkeypatch
) -> None:
    """A card on a cloud service is found again, with the way it was made.

    The poses of the card are found by the group they carry, and the card
    goes on with them: one sheet is laid out, and every pose stays a
    picture of the gallery.
    """

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    cloud = WaitingCloud(dataclasses.replace(_cloud_spec(specs), concurrency=4))
    with _client(settings, [cloud]) as client:
        source = import_source(client)
        started = _card(client, source, connector_id="meta_muse", offbox_consent=True)
        assert started.status_code == 202, started.text
        card_id = started.json()["card_id"]
        cell_job_ids = _wait_for_poses(client, card_id, 4)
        client.portal.call(_wait_for_submissions, cloud, 4)
        # The first pose is made; the others are still with the service.
        cloud.done.add(f"ext-{cell_job_ids[0]}")
        assert wait_for_job(client, cell_job_ids[0])["state"] == "completed"
        original = cards_module.engine_for(client.app).run(card_id)
        assert original is not None
        name = original.name

        # The Mac stops: the card is not running any more, but its poses
        # are still with the service.
        _stop_the_card(client, card_id)

        # The Mac starts again: the card is found, as it was made.
        fresh = _fresh_engine(client)
        client.portal.call(fresh.restore)
        found = fresh.run(card_id)
        assert found is not None
        assert found.total == 4
        assert found.labels == ["Front", "Three-quarter", "Profile", "Back"]
        assert found.mode == "per_pose"
        assert found.connector_id == "meta_muse"
        assert found.name == name
        assert found.cell_job_ids == cell_job_ids

        # The poses go on: the sheet of the card is laid out once.
        cloud.go = True
        client.portal.call(asyncio.wait_for, found.task, 60.0)
        assert found.state == "completed", found.error
        sheets = client.app.state.jobs.list_queue_group(card_id + ":sheet")
        assert len(sheets) == 1, sheets
        assert found.job_id == sheets[0].job_id
        for job_id in found.cell_job_ids:
            record = client.app.state.jobs.get(job_id)
            assert record.state is JobState.COMPLETED
            assert client.app.state.artifacts.list_for_job(job_id)

        # The Mac starts once more: the card is not made again.
        client.portal.call(_fresh_engine(client).restore)
        assert len(client.app.state.jobs.list_queue_group(card_id + ":sheet")) == 1
        assert len(cloud.submitted) == 4


def test_a_card_that_was_not_taken_whole_is_not_taken_again(
    settings, specs, monkeypatch
) -> None:
    """A card that a stop cut in half is not taken again.

    The poses that were taken are stopped, and the ones that were not are
    never sent.
    """

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    cloud = WaitingCloud(dataclasses.replace(_cloud_spec(specs), concurrency=4))
    with _client(settings, [cloud]) as client:
        source = import_source(client)
        runner = client.app.state.runner
        original_submit = runner.submit
        calls = 0
        card_id = ""

        async def stop_after_two(request: Any, **kwargs: Any) -> Any:
            nonlocal calls, card_id
            calls += 1
            card_id = str((kwargs.get("request_notes") or {}).get("card_id") or "")
            if calls == 3:
                # The Mac stops while the card is being taken.
                raise asyncio.CancelledError()
            return await original_submit(request, **kwargs)

        monkeypatch.setattr(runner, "submit", stop_after_two)
        engine = cards_module.engine_for(client.app)
        standard = engine.standards.get("std-2x2")
        assert standard is not None
        with pytest.raises(FutureCancelledError):
            client.portal.call(
                lambda: engine.start(
                    source=ReferenceInput(job_id=source),
                    standard=standard,
                    speed_lora=True,
                    connector_id="meta_muse",
                    offbox_consent=True,
                )
            )
        assert calls == 3
        client.portal.call(_wait_for_submissions, cloud, 2)
        assert len(cloud.submitted) == 2

        # The Mac starts again: the card is found, and it is not whole.
        fresh = _fresh_engine(client)
        client.portal.call(fresh.restore)
        found = fresh.run(card_id)
        assert found is not None
        assert found.state == "failed"
        assert found.error is not None
        assert found.total == 4
        assert len(found.cell_job_ids) == 2
        for job_id in found.cell_job_ids:
            client.portal.call(
                _wait_for_state,
                client.app.state.jobs, job_id, JobState.CANCELLED
            )
        # The poses that were never taken are never sent.
        assert len(cloud.submitted) == 2


def test_a_card_that_comes_back_with_a_failed_pose_stops_the_others(
    settings, specs, monkeypatch
) -> None:
    """A card that comes back with a pose that failed stops the others."""

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    cloud = WaitingCloud(dataclasses.replace(_cloud_spec(specs), concurrency=4))
    with _client(settings, [cloud]) as client:
        source = import_source(client)
        started = _card(client, source, connector_id="meta_muse", offbox_consent=True)
        assert started.status_code == 202, started.text
        card_id = started.json()["card_id"]
        cell_job_ids = _wait_for_poses(client, card_id, 4)
        client.portal.call(_wait_for_submissions, cloud, 4)

        # The Mac stops, and starts again: the card is found.
        _stop_the_card(client, card_id)
        fresh = _fresh_engine(client)
        client.portal.call(fresh.restore)
        found = fresh.run(card_id)
        assert found is not None

        # One of the poses fails while the card is made again.
        cloud.fail.add(f"ext-{cell_job_ids[0]}")
        client.portal.call(asyncio.wait_for, found.task, 60.0)
        assert found.state == "failed", found.error
        for job_id in cell_job_ids[1:]:
            client.portal.call(
                _wait_for_state,
                client.app.state.jobs, job_id, JobState.CANCELLED
            )


def test_a_card_that_comes_back_with_a_stopped_pose_stops_the_others(
    settings, specs, monkeypatch
) -> None:
    """A card that comes back with a pose that was stopped stops the others."""

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    cloud = WaitingCloud(dataclasses.replace(_cloud_spec(specs), concurrency=4))
    with _client(settings, [cloud]) as client:
        source = import_source(client)
        started = _card(client, source, connector_id="meta_muse", offbox_consent=True)
        assert started.status_code == 202, started.text
        card_id = started.json()["card_id"]
        cell_job_ids = _wait_for_poses(client, card_id, 4)
        client.portal.call(_wait_for_submissions, cloud, 4)

        # The Mac stops, and starts again: the card is found.
        _stop_the_card(client, card_id)
        fresh = _fresh_engine(client)
        client.portal.call(fresh.restore)
        found = fresh.run(card_id)
        assert found is not None

        # One of the poses is stopped while the card is made again.
        client.portal.call(client.app.state.runner.cancel, cell_job_ids[0])
        client.portal.call(asyncio.wait_for, found.task, 60.0)
        assert found.state == "cancelled", found.error
        for job_id in cell_job_ids[1:]:
            client.portal.call(
                _wait_for_state,
                client.app.state.jobs, job_id, JobState.CANCELLED
            )


# -- the screen ------------------------------------------------------------


HARNESS = """
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const context = {window: {}};
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
vm.runInNewContext(fs.readFileSync(process.argv[2], 'utf8'), context);
vm.runInNewContext(fs.readFileSync(process.argv[3], 'utf8'), context);
const S = context.window.StudioMac;

const CLOUD = {
  id: 'meta_muse', label: 'Muse (Meta)', kind: 'api', state: 'active', configured: true,
  capabilities: [{id: 'edit', engines: [{id: 'muse_edit', label: 'Muse edit'}]}]
};
const LOCAL = {
  id: 'local_comfy', label: 'This Mac', kind: 'local', state: 'active', configured: true,
  capabilities: [{id: 'edit', engines: [{id: 'edit', label: 'Edit'}]}]
};
const OTHER = {
  id: 'other_pictures', label: 'Pictures elsewhere', kind: 'local', state: 'active', configured: true,
  capabilities: [{id: 'edit', engines: [{id: 'edit', label: 'Edit'}]}]
};

function publish(list) { S.state.data.bootstrap = {connectors: list}; }
"""


def run_node(body: str) -> None:
    """Load the screen with a fake studio, then run JavaScript assertions."""

    script = (
        HARNESS
        + "(async () => {\n"
        + textwrap.dedent(body)
        + "\nconsole.log('DONE');\n})().catch((e) => { console.error(e); process.exit(1); });"
    )
    result = subprocess.run(
        [
            "node",
            "-e",
            script,
            str(WEB / "state.js"),
            str(WEB / "components.js"),
            str(WEB / "ref-card.js"),
        ],
        text=True,
        capture_output=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_the_cloud_service_is_offered_when_it_is_the_only_one() -> None:
    """Cloud might be the only option: then it is the one that is offered."""

    run_node(
        """
        publish([CLOUD]);
        const choices = S.refCard.runOnChoices(S.state.eligible('edit'));
        assert.deepEqual(Array.from(choices, (one) => one.id), ['meta_muse']);
        assert.equal(S.refCard.runOnChoice(choices, '').id, 'meta_muse');
        """
    )


def test_this_mac_comes_first_when_it_is_published() -> None:
    """This Mac comes first; the other services follow."""

    run_node(
        """
        publish([CLOUD, LOCAL, OTHER]);
        const choices = S.refCard.runOnChoices(S.state.eligible('edit'));
        assert.equal(choices[0].id, 'local_comfy');
        assert.deepEqual(Array.from(choices, (one) => one.id).slice(1).sort(),
          ['meta_muse', 'other_pictures']);
        assert.equal(S.refCard.runOnChoice(choices, '').id, 'local_comfy');
        assert.equal(S.refCard.runOnChoice(choices, 'other_pictures').id, 'other_pictures');
        assert.equal(S.refCard.runOnChoice(choices, 'gone').id, 'local_comfy');
        assert.equal(S.refCard.runOnChoice([], 'other_pictures'), null);
        """
    )


def test_a_service_that_is_not_ready_is_not_offered() -> None:
    """A service that is down may not draw a card."""

    run_node(
        """
        publish([{id: 'meta_muse', label: 'Muse', kind: 'api', state: 'down',
          configured: true, capabilities: [{id: 'edit', engines: [{id: 'muse_edit'}]}]}]);
        const choices = S.refCard.runOnChoices(S.state.eligible('edit'));
        assert.deepEqual(Array.from(choices, (one) => one.id), []);
        """
    )


def test_the_cost_of_a_card_is_the_price_of_its_pictures() -> None:
    """One price per picture, and the card makes one picture per pose."""

    run_node(
        """
        const priced = {cost_hint: '$0.01 per picture · $0.18 per hour of sound'};
        assert.equal(S.refCard.cardCost(priced, 4), '4 pictures × $0.01 ≈ $0.04');
        assert.equal(S.refCard.cardCost({cost_hint: 'Paid provider'}, 4),
          '4 pictures × Unknown per picture');
        assert.equal(S.refCard.cardCost({}, 1), '1 pictures × Unknown per picture');
        """
    )


def test_a_service_that_says_image_generation_may_draw_a_card(
    settings, specs, monkeypatch
) -> None:
    """Muse publishes ``image_generation``; the registry calls it ``edit``
    for the screens, and the card takes it under that name too."""

    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    plain = _cloud_spec(specs)
    raw = dataclasses.replace(
        plain,
        capabilities=(dataclasses.replace(plain.capabilities[0], id="image_generation"),),
    )
    muse = CloudConnector(raw)
    with _client(settings, [muse]) as client:
        source = import_source(client)
        started = _card(client, source, connector_id="meta_muse", offbox_consent=True)
        assert started.status_code == 202, started.text


class FailFirstCloud(CloudConnector):
    """A cloud service whose first pose fails and whose others keep going."""

    def __init__(self, spec: Any, **kwargs: Any) -> None:
        super().__init__(spec, slow=True, **kwargs)
        self.first: str | None = None

    async def submit(self, context: Any) -> Any:
        if self.first is None:
            self.first = context.job_id
        return await super().submit(context)

    async def poll(self, external_id: str) -> Any:
        from studio_mac.connectors.base import PollResult
        from studio_mac.models import JobState

        if self.first and external_id == f"ext-{self.first}":
            return PollResult(
                state=JobState.FAILED, error_code="connector_declined",
                error_message="declined",
            )
        return await super().poll(external_id)


def test_a_failed_cloud_card_stops_its_other_poses(settings, specs, monkeypatch) -> None:
    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    cloud = FailFirstCloud(_cloud_spec(specs))
    with _client(settings, [cloud]) as client:
        source = import_source(client)
        started = _card(client, source, connector_id="meta_muse", offbox_consent=True)
        assert started.status_code == 202, started.text
        finished = wait_for_card(client, started.json()["card_id"])
        assert finished["state"] == "failed"
        # The three poses that were still going are stopped, not left
        # running (and paid for) under a card that will never be made.
        states = [
            wait_for_job(client, job_id)["state"]
            for job_id in finished["cell_job_ids"]
        ]
        assert states.count("failed") == 1, states
        assert states.count("cancelled") == 3, states


def test_a_switched_off_mac_service_does_not_block_the_cloud(settings, specs, monkeypatch) -> None:
    monkeypatch.setattr(cards_module, "POLL_INTERVAL_S", 0.01)
    mac = CardConnector(dataclasses.replace(specs["local"](), enabled=False))
    cloud = CloudConnector(_cloud_spec(specs))
    with _client(settings, [mac, cloud]) as client:
        source = import_source(client)
        started = _card(client, source, offbox_consent=True)
        assert started.status_code == 202, started.text
        wait_for_card(client, started.json()["card_id"])
        assert mac.submitted == []
        assert len(cloud.requests) == 4
