"""Recipe runs and the runner guarantees they rely on."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Mapping

import pytest
from fastapi.testclient import TestClient

from studio_mac.app import create_app
from studio_mac.connectors.base import FetchResult, PollResult, SubmitContext, SubmitResult
from studio_mac.connectors.local_ffmpeg import _ffmpeg_spec
from studio_mac.db import connect, migrate
from studio_mac.models import (
    ConnectorKind,
    ConnectorState,
    JobInput,
    JobInputRole,
    JobInputSource,
    JobState,
    JobSubmitRequest,
    MediaType,
    Operation,
    PrivacyClass,
)
from studio_mac.registry import (
    CapabilitySpec,
    ConnectorRegistry,
    ConnectorSpec,
    EngineSpec,
    InputSlot,
)
from studio_mac.errors import StudioMacError
from studio_mac.models import RecipeCard
from studio_mac.recipe_driver import RecipeDriver
from studio_mac.repositories import (
    ArtifactsRepository,
    AssetsRepository,
    JobRecord,
    JobsRepository,
    RecipesRepository,
)
from studio_mac.runner import JobRunner
from tests.conftest import png_bytes


@dataclass
class RunnerParts:
    runner: JobRunner
    jobs: JobsRepository
    assets: AssetsRepository
    recipes: RecipesRepository
    driver: RecipeDriver
    connector: Any


@pytest.fixture
async def runner_parts(settings, specs, connector_factory) -> RunnerParts:
    conn = connect(settings)
    migrate(conn)
    jobs = JobsRepository(conn)
    artifacts = ArtifactsRepository(conn, artifacts_root=settings.artifacts_root)
    assets = AssetsRepository(conn, assets_root=settings.assets_root)
    recipes = RecipesRepository(conn)
    connector = connector_factory(specs["local"]())
    registry = ConnectorRegistry([connector], settings=settings)
    runner = JobRunner(
        settings=settings,
        registry=registry,
        jobs=jobs,
        artifacts=artifacts,
        assets=assets,
    )
    app = SimpleNamespace(
        state=SimpleNamespace(
            registry=registry, jobs=jobs, artifacts=artifacts, assets=assets
        )
    )
    driver = RecipeDriver(
        app=app,
        recipes=recipes,
        jobs=jobs,
        assets=assets,
        runner=runner,
        poll_interval_s=0.01,
    )
    await runner.start()
    yield RunnerParts(
        runner=runner,
        jobs=jobs,
        assets=assets,
        recipes=recipes,
        driver=driver,
        connector=connector,
    )
    await driver.shutdown()
    await runner.stop()
    conn.close()


def _picture_request(**changes: Any) -> JobSubmitRequest:
    fields: dict[str, Any] = {
        "tool_id": "recipe",
        "connector_id": "local_comfy",
        "capability": "t2i",
        "engine_id": "turbo",
        "width": 512,
        "height": 512,
    }
    fields.update(changes)
    return JobSubmitRequest(**fields)


async def _finished_picture(parts: RunnerParts) -> str:
    record = await parts.runner.submit(_picture_request())
    stored = None
    for _ in range(100):
        stored = parts.jobs.get(record.job_id)
        if stored is not None and stored.state is JobState.COMPLETED:
            break
        await asyncio.sleep(0.01)
    assert stored is not None and stored.state is JobState.COMPLETED
    return record.job_id


async def _wait_recipe(parts: RunnerParts, recipe_id: str) -> None:
    for _ in range(300):
        if not parts.driver.is_running(recipe_id):
            return
        await asyncio.sleep(0.01)
    raise AssertionError("recipe did not finish")


def _picture_card(card_id: str, **changes: Any) -> dict[str, Any]:
    card: dict[str, Any] = {
        "card_id": card_id,
        "type": "picture",
        "title": card_id,
        "request": _picture_request().model_dump(mode="json", exclude={"inputs"}),
        "inputs": [],
    }
    card.update(changes)
    return card


def _capability(
    operation: Operation,
    media_type: MediaType,
    *,
    required: tuple[JobInputRole, ...] = (),
    slots: tuple[InputSlot, ...] = (),
    max_images: int = 0,
    max_videos: int = 0,
) -> CapabilitySpec:
    count = max_images + max_videos
    return CapabilitySpec(
        id=operation.value,
        media_type=media_type,
        min_refs=len(required),
        max_refs=count,
        engines=(
            EngineSpec(
                id="fake",
                label="Fake",
                capabilities=frozenset({operation.value}),
                sizes=(),
                min_refs=len(required),
                max_refs=count,
            ),
        ),
        operation=operation,
        required_roles=frozenset(required),
        input_slots=slots,
        max_reference_images=max_images,
        max_reference_videos=max_videos,
        prompt_required=False,
        free=True,
    )


def _recording_spec(*, offbox: bool = False) -> ConnectorSpec:
    capabilities = (
        _capability(Operation.T2I, MediaType.IMAGE),
        _capability(
            Operation.EDIT,
            MediaType.IMAGE,
            required=(JobInputRole.REFERENCE_IMAGE,),
            slots=(InputSlot(JobInputRole.REFERENCE_IMAGE),),
            max_images=3,
        ),
        _capability(
            Operation.REFS,
            MediaType.VIDEO,
            required=(JobInputRole.REFERENCE_IMAGES,),
            slots=(InputSlot(JobInputRole.REFERENCE_IMAGES, max_count=7),),
            max_images=7,
        ),
        _capability(
            Operation.REPLACE,
            MediaType.VIDEO,
            required=(JobInputRole.SOURCE_VIDEO, JobInputRole.REFERENCE_IMAGES),
            slots=(
                InputSlot(JobInputRole.SOURCE_VIDEO),
                InputSlot(JobInputRole.REFERENCE_IMAGES, max_count=7),
            ),
            max_images=7,
            max_videos=1,
        ),
        _capability(
            Operation.FIRST_LAST,
            MediaType.VIDEO,
            required=(JobInputRole.START_FRAME, JobInputRole.END_FRAME),
            slots=(
                InputSlot(JobInputRole.START_FRAME),
                InputSlot(JobInputRole.END_FRAME),
            ),
            max_images=2,
        ),
    )
    return ConnectorSpec(
        id="recipe_fake",
        label="Off-Mac Recipe Service" if offbox else "Recipe fake",
        kind=ConnectorKind.API if offbox else ConnectorKind.LOCAL,
        privacy_class=(
            PrivacyClass.OFFBOX_MEDIA if offbox else PrivacyClass.LOCAL_ONLY
        ),
        capabilities=capabilities,
        configured=True,
        enabled=True,
        key_present=offbox,
        concurrency=1,
        poll_timeout_s=5.0,
        cost_hint=None,
        latency_hint=None,
        health=ConnectorState.ACTIVE,
    )


class RecordingConnector:
    """A fake service that records the exact requests it receives."""

    def __init__(self, spec: ConnectorSpec, events: list[str] | None = None) -> None:
        self.spec = spec
        self.events = events if events is not None else []
        self.contexts: list[SubmitContext] = []
        self.by_external: dict[str, SubmitContext] = {}
        self.admission_recipe_cards: list[str | None] = []
        self.jobs: JobsRepository | None = None
        self.hold = False
        self.cancelled: list[str] = []

    async def submit(self, context: SubmitContext) -> SubmitResult:
        self.contexts.append(context)
        self.events.append(str(context.request.capability))
        if self.jobs is not None:
            row = self.jobs.get(context.job_id)
            self.admission_recipe_cards.append(row.recipe_card if row else None)
        external_id = f"external-{context.job_id}"
        self.by_external[external_id] = context
        return SubmitResult(external_id=external_id)

    async def poll(self, external_id: str) -> PollResult:
        if self.hold:
            return PollResult(state=JobState.RUNNING, retry_after_s=0.01)
        return PollResult(state=JobState.COMPLETED, result={})

    async def fetch(
        self, external_id: str, result: Mapping[str, Any], destination: Path
    ) -> FetchResult:
        context = self.by_external[external_id]
        capability = self.spec.capabilities[
            next(
                index
                for index, item in enumerate(self.spec.capabilities)
                if item.id == str(context.request.capability)
            )
        ]
        destination.mkdir(parents=True, exist_ok=True)
        if capability.media_type is MediaType.IMAGE:
            path = destination / ".incoming-result.png"
            path.write_bytes(png_bytes())
            mime_type = "image/png"
        else:
            path = destination / ".incoming-result.mp4"
            path.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 16)
            mime_type = "video/mp4"
        return FetchResult(files=(path,), mime_types=(mime_type,), result={})

    async def cancel(self, external_id: str) -> None:
        self.cancelled.append(external_id)


@pytest.fixture
def recipe_client(settings):
    events: list[str] = []
    main = RecordingConnector(_recording_spec(), events)
    ffmpeg = RecordingConnector(_ffmpeg_spec(), events)
    app = create_app(settings=settings, connectors=[main, ffmpeg])
    with TestClient(app, headers={"X-Studio-Request": "1"}) as client:
        client.app.state.recipe_driver._poll_interval_s = 0.01
        main.jobs = client.app.state.jobs
        ffmpeg.jobs = client.app.state.jobs
        yield client, main, ffmpeg, events


def _wait_client_recipe(client: TestClient, recipe_id: str) -> dict[str, Any]:
    import time

    for _ in range(500):
        document = client.get(f"/api/recipes/{recipe_id}").json()
        if not document["running"]:
            return document
        time.sleep(0.01)
    raise AssertionError("recipe did not finish")


def _on_app_thread(client: TestClient, call: Callable[[], Any]) -> Any:
    """Do one piece of work on the thread that owns the app's database.

    The app and this test share one SQLite connection. SQLite does not let
    two threads use one connection at the same time, and it answers the
    second one with "bad parameter or other API misuse". The work is
    therefore asked of the app's own thread, where the app's own reads and
    writes happen.
    """

    return client.portal.call(call)


def _job_row(client: TestClient, job_id: str) -> JobRecord | None:
    """One job row, read on the app's own thread."""

    return _on_app_thread(client, lambda: client.app.state.jobs.get(job_id))


def _seed_artifact(client: TestClient, *, media_type: MediaType) -> str:
    job_id = f"fixed-{media_type.value}-{len(_on_app_thread(client, client.app.state.jobs.list_recoverable))}"
    now = datetime.now(timezone.utc)
    _on_app_thread(
        client,
        lambda: client.app.state.jobs.create(
            JobRecord(
                job_id=job_id,
                tool_id="test",
                capability="t2i" if media_type is MediaType.IMAGE else "t2v",
                connector_id="recipe_fake",
                connector_kind=ConnectorKind.LOCAL,
                media_type=media_type,
                state=JobState.COMPLETED,
                external_id=None,
                request={},
                result={},
                created_at=now,
                updated_at=now,
                completed_at=now,
                error_code=None,
                error_message=None,
                parent_job_id=None,
                privacy="private",
                offbox_consent_at=None,
            )
        ),
    )
    suffix = ".png" if media_type is MediaType.IMAGE else ".mp4"
    temp = client.app.state.settings.data_root / "runtime" / f"{job_id}{suffix}"
    temp.parent.mkdir(parents=True, exist_ok=True)
    temp.write_bytes(
        png_bytes()
        if media_type is MediaType.IMAGE
        else b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 16
    )
    _on_app_thread(
        client,
        lambda: client.app.state.artifacts.create_owned_from_temp(
            job_id=job_id,
            temp_path=temp,
            mime_type="image/png" if media_type is MediaType.IMAGE else "video/mp4",
            media_type=media_type,
        ),
    )
    return job_id


async def test_recipe_card_is_in_the_admission_row(runner_parts: RunnerParts) -> None:
    record = await runner_parts.runner.submit(
        _picture_request(), recipe_card="recipe-one:picture"
    )
    stored = runner_parts.jobs.get(record.job_id)
    assert stored is not None
    assert stored.recipe_card == "recipe-one:picture"
    assert runner_parts.jobs.find_by_recipe_card("recipe-one:picture") == stored


async def test_private_admission_follows_job_and_library_inputs(
    runner_parts: RunnerParts, picture_bytes: bytes
) -> None:
    source_job_id = await _finished_picture(runner_parts)
    assert runner_parts.jobs.set_private(source_job_id, True)

    from_job = await runner_parts.runner.submit(
        _picture_request(
            capability="edit",
            engine_id="edit",
            inputs=[
                JobInput(
                    role=JobInputRole.REFERENCE_IMAGE,
                    source=JobInputSource.JOB_ARTIFACT,
                    id=source_job_id,
                )
            ],
        )
    )
    first_read = runner_parts.jobs.get(from_job.job_id)
    assert first_read is not None and first_read.hidden_private is True

    asset = runner_parts.assets.create_from_bytes(
        kind="character",
        display_name="Private source",
        content=picture_bytes,
        mime_type="image/png",
        source_job_id=source_job_id,
    )
    from_asset = await runner_parts.runner.submit(
        _picture_request(
            capability="edit",
            engine_id="edit",
            inputs=[
                JobInput(
                    role=JobInputRole.REFERENCE_IMAGE,
                    source=JobInputSource.LIBRARY_ASSET,
                    id=asset.asset_id,
                )
            ],
        )
    )
    asset_first_read = runner_parts.jobs.get(from_asset.job_id)
    assert asset_first_read is not None and asset_first_read.hidden_private is True


async def test_worked_example_picture_then_save(runner_parts: RunnerParts) -> None:
    recipe = runner_parts.recipes.create(
        name="Worked",
        cards=[
            _picture_card("picture"),
            {
                "card_id": "save",
                "type": "save",
                "title": "Save Raven",
                "request": {},
                "inputs": [{"role": "reference_image", "from_card": "picture"}],
                "library_kind": "character",
                "library_name": "Raven",
            },
        ],
    )
    await runner_parts.driver.start(recipe.recipe_id)
    await _wait_recipe(runner_parts, recipe.recipe_id)
    cards = runner_parts.recipes.get(recipe.recipe_id).document["cards"]
    assert [card["status"] for card in cards] == ["done", "done"]
    asset = runner_parts.assets.get(cards[1]["output"]["asset_id"])
    assert asset is not None and asset.display_name == "Raven"


async def test_failing_card_stops_and_private_save_can_rerun(
    runner_parts: RunnerParts,
) -> None:
    source_job_id = await _finished_picture(runner_parts)
    assert runner_parts.jobs.set_private(source_job_id, True)
    recipe = runner_parts.recipes.create(
        name="Private save",
        cards=[
            _picture_card(
                "source",
                status="done",
                job_id=source_job_id,
                output={"job_id": source_job_id},
            ),
            {
                "card_id": "save",
                "type": "save",
                "title": "Save Raven",
                "request": {},
                "inputs": [{"role": "reference_image", "from_card": "source"}],
                "library_kind": "character",
                "library_name": "Raven",
            },
            _picture_card("later"),
        ],
    )
    await runner_parts.driver.start(recipe.recipe_id, "save")
    await _wait_recipe(runner_parts, recipe.recipe_id)
    cards = runner_parts.recipes.get(recipe.recipe_id).document["cards"]
    assert cards[1]["status"] == "failed"
    assert cards[1]["error"] == "A Private picture cannot go to the library."
    assert cards[2]["status"] == "waiting"
    assert runner_parts.assets.list() == []

    assert runner_parts.jobs.set_private(source_job_id, False)
    await runner_parts.driver.start(recipe.recipe_id, "save")
    await _wait_recipe(runner_parts, recipe.recipe_id)
    cards = runner_parts.recipes.get(recipe.recipe_id).document["cards"]
    assert [card["status"] for card in cards] == ["done", "done", "done"]


async def test_reconcile_finds_a_terminal_job_by_recipe_card(
    runner_parts: RunnerParts,
) -> None:
    recipe = runner_parts.recipes.create(
        name="Interrupted",
        cards=[_picture_card(
            "picture", status="making", started_at=runner_parts.runner.now().isoformat()
        )],
    )
    job = await runner_parts.runner.submit(
        _picture_request(), recipe_card=f"{recipe.recipe_id}:picture"
    )
    for _ in range(100):
        stored = runner_parts.jobs.get(job.job_id)
        if stored is not None and stored.state is JobState.COMPLETED:
            break
        await asyncio.sleep(0.01)
    await runner_parts.driver.reconcile()
    document = runner_parts.recipes.get(recipe.recipe_id).document
    assert document["paused_after_restart"] is True
    assert document["cards"][0]["status"] == "done"
    assert document["cards"][0]["job_id"] == job.job_id


async def test_save_rerun_reuses_then_numbers_the_asset(
    runner_parts: RunnerParts,
) -> None:
    first_job = await _finished_picture(runner_parts)
    recipe = runner_parts.recipes.create(
        name="Rerun",
        cards=[
            _picture_card(
                "source",
                status="done",
                job_id=first_job,
                output={"job_id": first_job},
            ),
            {
                "card_id": "save",
                "type": "save",
                "title": "Save Raven",
                "request": {},
                "inputs": [{"role": "reference_image", "from_card": "source"}],
                "library_kind": "character",
                "library_name": "Raven",
            },
            _picture_card(
                "downstream",
                request=_picture_request(
                    capability="edit", engine_id="edit"
                ).model_dump(mode="json", exclude={"inputs"}),
                inputs=[{"role": "reference_image", "from_card": "save"}],
            ),
        ],
    )
    await runner_parts.driver.start(recipe.recipe_id, "save")
    await _wait_recipe(runner_parts, recipe.recipe_id)
    first_output = runner_parts.recipes.get(recipe.recipe_id).document["cards"][1]["output"]

    await runner_parts.driver.start(recipe.recipe_id, "save")
    await _wait_recipe(runner_parts, recipe.recipe_id)
    reused = runner_parts.recipes.get(recipe.recipe_id).document["cards"][1]["output"]
    assert reused == first_output

    second_job = await _finished_picture(runner_parts)
    runner_parts.recipes.set_card_runtime(
        recipe.recipe_id,
        "source",
        status="done",
        job_id=second_job,
        output={"job_id": second_job},
        error=None,
    )
    await runner_parts.driver.start(recipe.recipe_id, "save")
    await _wait_recipe(runner_parts, recipe.recipe_id)
    second_output = runner_parts.recipes.get(recipe.recipe_id).document["cards"][1]["output"]
    assert second_output["asset_id"] != first_output["asset_id"]
    assert [asset.display_name for asset in runner_parts.assets.list()] == ["Raven", "Raven 2"]
    downstream = runner_parts.recipes.get(recipe.recipe_id).document["cards"][2]
    downstream_job = runner_parts.jobs.get(downstream["job_id"])
    assert downstream_job is not None
    assert downstream_job.request["inputs"][0]["id"] == second_output["asset_id"]


def test_worked_example_submits_every_input_in_order(recipe_client) -> None:
    client, main, ffmpeg, events = recipe_client
    upload_job_id = _seed_artifact(client, media_type=MediaType.VIDEO)
    end = _on_app_thread(
        client,
        lambda: client.app.state.assets.create_from_bytes(
            kind="location",
            display_name="Ending",
            content=png_bytes(),
            mime_type="image/png",
        ),
    )
    cards = [
        {
            "card_id": "picture",
            "type": "picture",
            "title": "Picture",
            "request": {
                "connector_id": "recipe_fake",
                "capability": "t2i",
                "engine_id": "fake",
                "prompt": "Raven",
            },
            "inputs": [],
        },
        {
            "card_id": "save",
            "type": "save",
            "title": "Save",
            "request": {},
            "library_kind": "character",
            "library_name": "Raven",
            "inputs": [{"role": "reference_image", "from_card": "picture"}],
        },
        {
            "card_id": "refs",
            "type": "clip",
            "title": "Refs",
            "request": {
                "connector_id": "recipe_fake",
                "capability": "refs",
                "engine_id": "fake",
            },
            "inputs": [{"role": "reference_images", "from_card": "save"}],
        },
        {
            "card_id": "replace",
            "type": "clip",
            "title": "Replace",
            "request": {
                "connector_id": "recipe_fake",
                "capability": "replace",
                "engine_id": "fake",
            },
            "inputs": [
                {"role": "source_video", "source": "upload", "id": upload_job_id},
                {"role": "reference_images", "from_card": "picture"},
            ],
        },
        {
            "card_id": "frame",
            "type": "frame",
            "title": "Last frame",
            "request": {},
            "at_seconds": None,
            "inputs": [{"role": "source_video", "from_card": "replace"}],
        },
        {
            "card_id": "first-last",
            "type": "clip",
            "title": "First last",
            "request": {
                "connector_id": "recipe_fake",
                "capability": "first_last",
                "engine_id": "fake",
            },
            "inputs": [
                {"role": "start_frame", "from_card": "frame"},
                {"role": "end_frame", "source": "library_asset", "id": end.asset_id},
            ],
        },
        {
            "card_id": "join",
            "type": "join",
            "title": "Join",
            "request": {},
            "inputs": [
                {"role": "source_video", "from_card": "refs"},
                {"role": "source_video", "from_card": "replace"},
                {"role": "source_video", "from_card": "first-last"},
            ],
        },
    ]
    created = client.post("/api/recipes", json={"name": "Worked", "cards": cards})
    assert created.status_code == 201, created.text
    recipe_id = created.json()["recipe_id"]
    started = client.post(f"/api/recipes/{recipe_id}/run", json={})
    assert started.status_code == 200, started.text
    finished = _wait_client_recipe(client, recipe_id)
    assert [card["status"] for card in finished["cards"]] == ["done"] * 7
    assert events == ["t2i", "refs", "replace", "frame", "first_last", "join"]

    by_card = {card["card_id"]: card for card in finished["cards"]}
    contexts = {
        str(context.request.capability): context for context in main.contexts + ffmpeg.contexts
    }

    def inputs(capability: str) -> list[tuple[str, str, str]]:
        return [
            (item.role.value, item.source.value, item.id)
            for item in contexts[capability].request.inputs
        ]

    assert inputs("t2i") == []
    assert inputs("refs") == [
        ("reference_images", "library_asset", by_card["save"]["output"]["asset_id"])
    ]
    assert inputs("replace") == [
        ("source_video", "upload", upload_job_id),
        ("reference_images", "job_artifact", by_card["picture"]["job_id"]),
    ]
    assert inputs("frame") == [
        ("source_video", "job_artifact", by_card["replace"]["job_id"])
    ]
    assert contexts["frame"].request.at_seconds is None
    assert inputs("first_last") == [
        ("start_frame", "job_artifact", by_card["frame"]["job_id"]),
        ("end_frame", "library_asset", end.asset_id),
    ]
    assert inputs("join") == [
        ("source_video", "job_artifact", by_card["refs"]["job_id"]),
        ("source_video", "job_artifact", by_card["replace"]["job_id"]),
        ("source_video", "job_artifact", by_card["first-last"]["job_id"]),
    ]


def test_running_recipe_refuses_second_start_put_and_delete(recipe_client) -> None:
    import time

    client, main, _ffmpeg, _events = recipe_client
    main.hold = True
    payload = {
        "name": "Slow",
        "cards": [
            {
                "card_id": "picture",
                "type": "picture",
                "title": "Picture",
                "request": {
                    "connector_id": "recipe_fake",
                    "capability": "t2i",
                    "engine_id": "fake",
                },
                "inputs": [],
            }
        ],
    }
    created = client.post("/api/recipes", json=payload).json()
    recipe_id = created["recipe_id"]
    assert client.post(f"/api/recipes/{recipe_id}/run", json={}).status_code == 200
    for _ in range(200):
        if main.contexts:
            break
        time.sleep(0.01)
    second = client.post(f"/api/recipes/{recipe_id}/run", json={})
    assert second.status_code == 409
    assert second.json()["code"] == "recipe_running"
    update = client.put(
        f"/api/recipes/{recipe_id}",
        json={"name": "Changed", "revision": 1, "cards": created["cards"]},
    )
    assert update.status_code == 409
    assert update.json()["code"] == "recipe_running"
    deleted = client.delete(f"/api/recipes/{recipe_id}")
    assert deleted.status_code == 409
    assert deleted.json()["code"] == "recipe_running"
    main.hold = False
    assert _wait_client_recipe(client, recipe_id)["cards"][0]["status"] == "done"


def test_stop_cancels_the_current_job_and_marks_the_card(recipe_client) -> None:
    import time

    client, main, _ffmpeg, _events = recipe_client
    main.hold = True
    recipe_id = client.post(
        "/api/recipes",
        json={
            "name": "Stop",
            "cards": [
                {
                    "card_id": "picture",
                    "type": "picture",
                    "title": "Picture",
                    "request": {
                        "connector_id": "recipe_fake",
                        "capability": "t2i",
                        "engine_id": "fake",
                    },
                    "inputs": [],
                }
            ],
        },
    ).json()["recipe_id"]
    client.post(f"/api/recipes/{recipe_id}/run", json={})
    external_id = None
    for _ in range(2000):
        if main.contexts:
            row = _job_row(client, main.contexts[0].job_id)
            external_id = row.external_id if row is not None else None
        if external_id:
            break
        time.sleep(0.01)
    assert external_id is not None, "recipe job was not submitted to the connector"
    stopped = client.post(f"/api/recipes/{recipe_id}/stop")
    assert stopped.status_code == 200
    assert stopped.json()["running"] is False
    card = stopped.json()["cards"][0]
    assert card["status"] == "failed"
    assert card["error"] == "Stopped."
    state = None
    for _ in range(2000):
        row = _job_row(client, card["job_id"])
        state = row.state if row is not None else None
        if state is JobState.CANCELLED:
            break
        time.sleep(0.01)
    assert state is JobState.CANCELLED
    assert main.cancelled == [external_id]


def test_crash_reconcile_watches_link_without_submitting_next(recipe_client) -> None:
    import time

    client, main, _ffmpeg, _events = recipe_client
    main.hold = True
    cards = [
        {
            "card_id": card_id,
            "type": "picture",
            "title": card_id,
            "request": {
                "connector_id": "recipe_fake",
                "capability": "t2i",
                "engine_id": "fake",
            },
            "inputs": [],
        }
        for card_id in ("first", "next")
    ]
    recipe_id = client.post(
        "/api/recipes", json={"name": "Restart", "cards": cards}
    ).json()["recipe_id"]
    assert client.post(f"/api/recipes/{recipe_id}/run", json={}).status_code == 200
    for _ in range(200):
        if main.contexts:
            break
        time.sleep(0.01)
    assert main.admission_recipe_cards == [f"{recipe_id}:first"]
    job_id = main.contexts[0].job_id

    task = client.app.state.recipe_driver._tasks[recipe_id]
    client.portal.call(task.cancel)
    for _ in range(100):
        if not client.app.state.recipe_driver.is_running(recipe_id):
            break
        time.sleep(0.01)
    _on_app_thread(
        client,
        lambda: client.app.state.recipes.set_card_runtime(
            recipe_id,
            "first",
            status="making",
            job_id=None,
            output=None,
            error=None,
        ),
    )
    client.portal.call(client.app.state.recipe_driver.reconcile)
    assert len(main.contexts) == 1
    assert client.app.state.recipe_driver.is_running(recipe_id)

    main.hold = False
    watched = _wait_client_recipe(client, recipe_id)
    assert watched["paused_after_restart"] is True
    assert [card["status"] for card in watched["cards"]] == ["done", "waiting"]
    assert watched["cards"][0]["job_id"] == job_id
    assert len(main.contexts) == 1

    continued = client.post(f"/api/recipes/{recipe_id}/run", json={})
    assert continued.status_code == 200
    assert continued.json()["paused_after_restart"] is False
    finished = _wait_client_recipe(client, recipe_id)
    assert [card["status"] for card in finished["cards"]] == ["done", "done"]
    assert len(main.contexts) == 2


def test_offbox_recipe_requires_request_consent(settings) -> None:
    connector = RecordingConnector(_recording_spec(offbox=True))
    app = create_app(settings=settings, connectors=[connector])
    with TestClient(app, headers={"X-Studio-Request": "1"}) as client:
        client.app.state.recipe_driver._poll_interval_s = 0.01
        connector.jobs = client.app.state.jobs
        recipe_id = client.post(
            "/api/recipes",
            json={
                "name": "Off Mac",
                "cards": [
                    {
                        "card_id": "picture",
                        "type": "picture",
                        "title": "Picture",
                        "request": {
                            "connector_id": "recipe_fake",
                            "capability": "t2i",
                            "engine_id": "fake",
                        },
                        "inputs": [],
                    }
                ],
            },
        ).json()["recipe_id"]
        refused = client.post(f"/api/recipes/{recipe_id}/run", json={})
        assert refused.status_code == 409
        assert refused.json()["code"] == "recipe_needs_consent"
        assert "Off-Mac Recipe Service" in refused.json()["message"]
        assert connector.contexts == []
        accepted = client.post(
            f"/api/recipes/{recipe_id}/run", json={"consent": True}
        )
        assert accepted.status_code == 200, accepted.text
        assert _wait_client_recipe(client, recipe_id)["cards"][0]["status"] == "done"


async def test_reconcile_never_takes_an_earlier_run_of_the_same_card(
    runner_parts: RunnerParts,
) -> None:
    # A job of an earlier run, linked to the same card, already finished.
    old = await runner_parts.runner.submit(
        _picture_request(), recipe_card="r-placeholder"
    )
    recipe = runner_parts.recipes.create(name="Again", cards=[_picture_card("picture")])
    runner_parts.jobs._conn.execute(
        "UPDATE jobs SET recipe_card = ? WHERE job_id = ?",
        (f"{recipe.recipe_id}:picture", old.job_id),
    )
    for _ in range(100):
        stored = runner_parts.jobs.get(old.job_id)
        if stored is not None and stored.state is JobState.COMPLETED:
            break
        await asyncio.sleep(0.01)
    # This run marked the card making, then crashed before its job existed.
    later = (runner_parts.runner.now()).isoformat()
    runner_parts.recipes.set_card_runtime(
        recipe.recipe_id, "picture", status="making", job_id=None, started_at=later
    )
    stamp = datetime.fromisoformat(later)
    runner_parts.jobs._conn.execute(
        "UPDATE jobs SET created_at = ? WHERE job_id = ?",
        ((stamp.replace(year=stamp.year - 1)).isoformat(), old.job_id),
    )
    await runner_parts.driver.reconcile()
    card = runner_parts.recipes.get(recipe.recipe_id).document["cards"][0]
    assert card["status"] == "waiting", "an older run's job is never this run's result"
    assert card["job_id"] is None


async def test_a_picture_with_a_library_character_in_an_earlier_place_is_an_edit(
    runner_parts: RunnerParts,
) -> None:
    place_job = await _finished_picture(runner_parts)
    recipe = runner_parts.recipes.create(
        name="Mixed",
        cards=[
            _picture_card("place", status="done", job_id=place_job, output={"job_id": place_job}),
            _picture_card(
                "scene",
                inputs=[
                    {"role": "reference_image", "source": "library_asset", "id": "raven"},
                    {"role": "reference_image", "from_card": "place"},
                ],
            ),
        ],
    )
    card = RecipeCard.model_validate(
        runner_parts.recipes.get(recipe.recipe_id).document["cards"][1]
    )
    request = runner_parts.driver._job_request(recipe.recipe_id, card, consent=False)
    assert str(request.capability) == "edit", "a t2i card with pictures is sent as an edit"
    assert [(str(item.source), item.id) for item in request.inputs] == [
        ("library_asset", "raven"),
        ("job_artifact", place_job),
    ], "the compose order is kept"


async def test_a_bad_setting_that_slipped_in_fails_its_card_in_plain_words(
    runner_parts: RunnerParts,
) -> None:
    # Written straight to the store, as an older draft could be.
    recipe = runner_parts.recipes.create(
        name="Typo",
        cards=[_picture_card("picture", request=dict(
            _picture_request().model_dump(mode="json", exclude={"inputs"}), video_duration=5))],
    )
    card = RecipeCard.model_validate(runner_parts.recipes.get(recipe.recipe_id).document["cards"][0])
    try:
        runner_parts.driver._job_request(recipe.recipe_id, card, consent=False)
    except StudioMacError as exc:
        assert exc.public and exc.message == "Card picture: video_duration is not a setting of this card"
    else:
        raise AssertionError("a bad setting was accepted")
    try:
        await runner_parts.driver.start(recipe.recipe_id)
    except StudioMacError as exc:
        assert "Card picture: video_duration is not a setting of this card" in exc.message
    else:
        raise AssertionError("the run preflight let a bad setting through")
