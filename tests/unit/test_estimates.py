"""The estimator: how long a render takes on this Mac.

The estimate comes from the renders this Mac has finished. Until there are
enough of them, the measured typical is used, with a wider band around it.
"""

from __future__ import annotations

import asyncio
import inspect
import struct
import zlib
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from studio_mac import estimates
from studio_mac.app import create_app
from studio_mac.connectors.base import FetchResult, PollResult, SubmitResult
from studio_mac.db import connect, migrate
from studio_mac.models import ConnectorKind, JobState, MediaType
from studio_mac.repositories import JobsRepository, JobRecord


@pytest.fixture
def conn(settings):
    connection = connect(settings)
    migrate(connection)
    yield connection
    connection.close()


@pytest.fixture
def jobs(conn) -> JobsRepository:
    return JobsRepository(conn)


def turbo_request(**overrides: Any) -> dict:
    """A picture from words, on the fast engine."""

    request = {
        "capability": "t2i",
        "engine_id": "turbo",
        "references": [],
        "speed_lora": True,
    }
    request.update(overrides)
    return request


def edit_request(refs: int = 1, speed_lora: bool = True) -> dict:
    """An edit, with the pictures it carries."""

    return {
        "capability": "edit",
        "engine_id": "edit",
        "references": [{"job_id": "source-%d" % index} for index in range(refs)],
        "speed_lora": speed_lora,
    }


def finished_job(
    job_id: str, request: dict, seconds: float, *, index: int = 0
) -> JobRecord:
    """A render that finished on this Mac after so many seconds."""

    started = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(days=index)
    completed = started + timedelta(seconds=seconds)
    return JobRecord(
        job_id=job_id,
        tool_id="quick",
        capability=str(request.get("capability") or "t2i"),
        connector_id="local_comfy",
        connector_kind=ConnectorKind.LOCAL,
        media_type=MediaType.IMAGE,
        state=JobState.COMPLETED,
        external_id=None,
        request=request,
        result=None,
        created_at=started,
        updated_at=completed,
        completed_at=completed,
        error_code=None,
        error_message=None,
        parent_job_id=None,
        privacy="private",
        offbox_consent_at=None,
        started_at=started,
    )


def waiting_record(job_id: str, request: dict) -> JobRecord:
    """A job of this Mac, waiting for its turn."""

    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return JobRecord(
        job_id=job_id,
        tool_id="quick",
        capability=str(request.get("capability") or "t2i"),
        connector_id="local_comfy",
        connector_kind=ConnectorKind.LOCAL,
        media_type=MediaType.IMAGE,
        state=JobState.QUEUED,
        external_id=None,
        request=request,
        result=None,
        created_at=now,
        updated_at=now,
        completed_at=None,
        error_code=None,
        error_message=None,
        parent_job_id=None,
        privacy="private",
        offbox_consent_at=None,
    )


# --------------------------------------------------------------------------
# the key of a render
# --------------------------------------------------------------------------


def test_the_key_says_what_kind_of_render_it_is() -> None:
    assert estimates.key(turbo_request()) == ("turbo", 0, True, 1.0)
    assert estimates.key(edit_request(1, True)) == ("edit", 1, True, 1.0)
    assert estimates.key(edit_request(3, False)) == ("edit", 3, False, 1.0)
    standard = turbo_request(engine_id="standard", speed_lora=False)
    assert estimates.key(standard) == ("standard", 0, False, 1.0)


def test_the_source_picture_counts_as_a_reference() -> None:
    assert estimates.reference_count(edit_request(1)) == 1
    assert estimates.reference_count(edit_request(2)) == 2
    assert estimates.reference_count(edit_request(3)) == 3
    assert estimates.reference_count(turbo_request()) == 0


def test_the_pictures_of_a_job_are_counted_as_they_are() -> None:
    """A job that carries six pictures is counted as six.

    The limit of this moment says nothing about a render that was made
    with more, so a stored job is counted by the pictures it really has.
    """

    assert estimates.reference_count(edit_request(6)) == 6
    assert estimates.key(edit_request(6))[1] == 6


def test_the_count_is_held_to_the_biggest_family() -> None:
    """No model on this Mac takes more than sixteen pictures."""

    assert estimates.reference_count(edit_request(20)) == 16
    assert estimates.key(edit_request(20))[1] == 16


def test_an_edit_is_an_edit_whatever_engine_it_names() -> None:
    request = edit_request(1)
    request["engine_id"] = "something-else"
    assert estimates.key(request) == ("edit", 1, True, 1.0)


# --------------------------------------------------------------------------
# the size of the picture
# --------------------------------------------------------------------------


def test_a_picture_without_a_size_is_a_picture_of_a_megapixel() -> None:
    assert estimates.size_megapixels(turbo_request()) == 1.0
    assert estimates.size_bucket(turbo_request()) == 1.0


def test_the_size_is_a_bucket_of_its_own() -> None:
    small = turbo_request(width=512, height=512)
    assert estimates.size_megapixels(small) == pytest.approx(0.262144)
    assert estimates.size_bucket(small) == 0.25
    assert estimates.key(small) == ("turbo", 0, True, 0.25)


def test_the_three_proven_sizes_share_one_bucket() -> None:
    assert estimates.size_bucket(turbo_request(width=832, height=1216)) == 1.0
    assert estimates.size_bucket(turbo_request(width=1024, height=1024)) == 1.0
    assert estimates.size_bucket(turbo_request(width=1216, height=832)) == 1.0


def test_a_big_picture_has_a_bucket_of_its_own() -> None:
    big = turbo_request(width=1440, height=1440)
    assert estimates.size_bucket(big) == 2.0
    assert estimates.key(big) == ("turbo", 0, True, 2.0)


def test_the_typical_of_a_size_is_the_measured_one_times_its_weight() -> None:
    # A picture of a megapixel takes the measured time.
    assert estimates.scaled_typical(245, 1.0) == 245
    # A quarter of a megapixel takes about a fifth of it.
    assert estimates.scaled_typical(245, 0.25) == 46
    # Two megapixels take about twice and a half.
    assert estimates.scaled_typical(245, 2.0) == 563


def test_no_picture_is_believed_to_take_less_than_forty_seconds() -> None:
    assert estimates.scaled_typical(245, 0.25) >= estimates.MIN_TYPICAL_SECONDS
    assert estimates.scaled_typical(10, 0.25) == 40


def test_a_small_picture_is_estimated_from_the_small_pictures(conn, jobs) -> None:
    small = turbo_request(width=512, height=512)
    jobs.create(finished_job("job-1", small, 60.0, index=0))
    jobs.create(finished_job("job-2", small, 70.0, index=1))
    jobs.create(finished_job("job-3", small, 80.0, index=2))

    value = estimates.estimate(conn, small)

    assert value["basis"] == "history"
    assert value["estimate_s"] == 70


def test_a_small_picture_does_not_learn_from_a_big_one(conn, jobs) -> None:
    small = turbo_request(width=512, height=512)
    jobs.create(finished_job("job-1", turbo_request(), 200.0, index=0))
    jobs.create(finished_job("job-2", turbo_request(), 250.0, index=1))
    jobs.create(finished_job("job-3", turbo_request(), 300.0, index=2))

    value = estimates.estimate(conn, small)

    assert value["samples"] == 0
    assert value["basis"] == "typical"
    assert value["estimate_s"] == 46


def test_a_render_of_three_pictures_does_not_learn_from_one_of_six(
    conn, jobs
) -> None:
    """The number of pictures is part of the key.

    A render of three pictures is not a render of six: the two are
    counted apart, and each learns its own time.
    """

    for index in range(3):
        jobs.create(finished_job(f"six-{index}", edit_request(6), 300.0, index=index))

    value = estimates.estimate(conn, edit_request(3))

    assert value["samples"] == 0
    assert value["basis"] == "typical"
    assert value["estimate_s"] == 715


def test_the_measured_typicals_are_the_ones_of_this_mac() -> None:
    assert estimates.typical_seconds("turbo", 0, True) == 245
    assert estimates.typical_seconds("standard", 0, False) == 900
    assert estimates.typical_seconds("edit", 1, True) == 285
    assert estimates.typical_seconds("edit", 2, True) == 480
    assert estimates.typical_seconds("edit", 3, True) == 715
    assert estimates.typical_seconds("edit", 1, False) == 840
    assert estimates.typical_seconds("edit", 2, False) == 1000
    assert estimates.typical_seconds("edit", 3, False) == 1200


def test_an_unknown_kind_takes_the_nearest_known_one() -> None:
    # A Turbo without the speed LoRA is not in the table: it takes the time
    # of the Turbo that is.
    assert estimates.typical_seconds("turbo", 0, False) == 245
    # An engine this Mac has never seen falls back to a plain five minutes.
    assert estimates.typical_seconds("nonsense", 0, True) == 300


# --------------------------------------------------------------------------
# the estimate
# --------------------------------------------------------------------------


def test_the_typical_is_used_when_there_is_no_history(conn) -> None:
    value = estimates.estimate(conn, turbo_request())

    assert value["basis"] == "typical"
    assert value["estimate_s"] == 245
    assert value["low_s"] == 208
    assert value["high_s"] == 306
    assert value["samples"] == 0


def test_two_samples_are_not_enough_to_beat_the_typical(conn, jobs) -> None:
    jobs.create(finished_job("job-1", turbo_request(), 200.0, index=0))
    jobs.create(finished_job("job-2", turbo_request(), 300.0, index=1))

    value = estimates.estimate(conn, turbo_request())

    assert value["basis"] == "typical"
    assert value["estimate_s"] == 245
    assert value["samples"] == 2


def test_the_median_of_the_history_is_the_estimate(conn, jobs) -> None:
    jobs.create(finished_job("job-1", turbo_request(), 200.0, index=0))
    jobs.create(finished_job("job-2", turbo_request(), 250.0, index=1))
    jobs.create(finished_job("job-3", turbo_request(), 300.0, index=2))

    value = estimates.estimate(conn, turbo_request())

    assert value["basis"] == "history"
    assert value["estimate_s"] == 250
    assert value["samples"] == 3


def test_prompt_covers_are_not_used_as_estimate_history(conn, jobs) -> None:
    for index, seconds in enumerate((200.0, 250.0, 300.0)):
        record = finished_job(f"cover-{index}", turbo_request(), seconds, index=index)
        jobs.create(replace(record, tool_id="prompt-cover"))

    value = estimates.estimate(conn, turbo_request())

    assert value["basis"] == "typical"
    assert value["samples"] == 0


def test_the_band_always_holds_the_middle(conn, jobs) -> None:
    jobs.create(finished_job("job-1", turbo_request(), 200.0, index=0))
    jobs.create(finished_job("job-2", turbo_request(), 250.0, index=1))
    jobs.create(finished_job("job-3", turbo_request(), 300.0, index=2))

    value = estimates.estimate(conn, turbo_request())

    assert value["low_s"] <= 0.9 * value["estimate_s"]
    assert value["high_s"] >= 1.1 * value["estimate_s"]


def test_a_short_run_and_a_strange_one_are_left_out(conn, jobs) -> None:
    jobs.create(finished_job("job-1", turbo_request(), 200.0, index=0))
    jobs.create(finished_job("job-2", turbo_request(), 250.0, index=1))
    jobs.create(finished_job("job-3", turbo_request(), 300.0, index=2))
    # Under half a minute: that was not a render.
    jobs.create(finished_job("job-4", turbo_request(), 12.0, index=3))
    # More than four times the typical: that was something else.
    jobs.create(finished_job("job-5", turbo_request(), 3000.0, index=4))

    value = estimates.estimate(conn, turbo_request())

    assert value["samples"] == 3
    assert value["estimate_s"] == 250


def test_only_the_renders_of_the_same_kind_count(conn, jobs) -> None:
    jobs.create(finished_job("job-1", turbo_request(), 200.0, index=0))
    jobs.create(finished_job("job-2", turbo_request(), 250.0, index=1))
    jobs.create(finished_job("job-3", edit_request(1, True), 300.0, index=2))

    value = estimates.estimate(conn, turbo_request())

    assert value["samples"] == 2
    assert value["basis"] == "typical"


def test_a_picture_that_did_not_come_from_a_render_is_not_counted(
    conn, jobs
) -> None:
    for index in range(3):
        imported = finished_job(
            "job-%d" % index, turbo_request(), 100.0, index=index
        )
        jobs.create(
            replace(
                imported,
                connector_id="browser_import",
                connector_kind=ConnectorKind.BROWSER,
            )
        )

    value = estimates.estimate(conn, turbo_request())

    assert value["samples"] == 0
    assert value["basis"] == "typical"


# --------------------------------------------------------------------------
# the work that has no time to speak of
# --------------------------------------------------------------------------


@pytest.mark.parametrize("capability", ["restyle", "t2v"])
def test_a_work_that_this_mac_cannot_draw_has_no_time(conn, capability) -> None:
    """The Mac draws pictures only: a clip of it has no time to speak of."""

    value = estimates.estimate(
        conn,
        {"capability": capability, "engine_id": "turbo"},
        connector_id="local_comfy",
    )

    assert value["estimate_s"] is None
    assert value["low_s"] is None
    assert value["high_s"] is None
    assert value["samples"] == 0
    assert value["basis"] == "none"


def test_a_service_that_is_not_known_has_no_time(conn) -> None:
    """A service the estimator does not know has no time to speak of."""

    value = estimates.estimate(
        conn, turbo_request(), connector_id="somewhere_else"
    )

    assert value["estimate_s"] is None
    assert value["basis"] == "none"


def test_a_cached_answer_is_never_given_for_a_work_that_has_no_time(conn) -> None:
    """The answer of a picture is not told for a work that has no time."""

    known: dict[tuple[Any, ...], Any] = {}
    picture = estimates.job_estimate(
        conn, turbo_request(), connector_id="local_comfy", known=known
    )
    assert picture["estimate_s"] == 245

    clip = estimates.job_estimate(
        conn,
        {"capability": "restyle", "engine_id": "turbo"},
        connector_id="local_comfy",
        known=known,
    )
    assert clip["estimate_s"] is None
    assert clip["basis"] == "none"

    # The picture that comes after it keeps its own answer.
    again = estimates.job_estimate(
        conn, turbo_request(), connector_id="local_comfy", known=known
    )
    assert again["estimate_s"] == 245


# --------------------------------------------------------------------------
# the queue
# --------------------------------------------------------------------------


def test_the_queue_waits_for_the_estimates(conn, jobs) -> None:
    jobs.enqueue_local_batch(
        [
            waiting_record("job-1", turbo_request()),
            waiting_record("job-2", turbo_request()),
        ]
    )

    snapshot = jobs.queue_snapshot()

    assert snapshot.etas["job-1"] == 0
    assert snapshot.etas["job-2"] == 245
    assert snapshot.waits["mac"] == 490
    items = {item.job_id: item for item in snapshot.items}
    assert items["job-1"].estimate_s == 245
    assert items["job-2"].low_s == 208
    assert items["job-2"].high_s == 306


@pytest.mark.parametrize("running", [False, True])
def test_the_queue_keeps_jobs_without_an_estimate(client: TestClient, running) -> None:
    jobs = client.app.state.jobs
    unknown = waiting_record("unknown-time", {"capability": "restyle"})
    if running:
        unknown = replace(
            unknown, state=JobState.RUNNING, started_at=datetime.now(timezone.utc)
        )
    jobs.create(unknown)
    jobs.create(waiting_record("picture-after", turbo_request()))

    answer = client.get("/api/queue")
    assert answer.status_code == 200, answer.text
    items = {item["job_id"]: item for item in answer.json()["items"]}
    assert items["unknown-time"]["estimate_s"] is None
    assert items["unknown-time"]["low_s"] is None
    assert items["unknown-time"]["high_s"] is None
    assert items["picture-after"]["estimate_s"] == 245

    preview = client.get("/api/estimate", params={"capability": "restyle"})
    assert preview.status_code == 200, preview.text
    assert preview.json()["estimate_s"] is None
    assert preview.json()["basis"] == "none"
    assert preview.json()["queue_wait_s"] == (275 if running else 245)


def test_a_running_render_leaves_at_least_half_a_minute(conn, jobs) -> None:
    jobs.enqueue_local_batch(
        [
            waiting_record("job-1", turbo_request()),
            waiting_record("job-2", turbo_request()),
        ]
    )
    # The first one runs, and has run for longer than it should.
    started = datetime.now(timezone.utc) - timedelta(seconds=600)
    conn.execute(
        "UPDATE jobs SET state = 'running', started_at = ? WHERE job_id = 'job-1'",
        (started.isoformat(),),
    )

    snapshot = jobs.queue_snapshot()

    # The one that waits is told the time the running one still needs, and
    # that is never less than half a minute.
    assert snapshot.etas["job-2"] == 30
    assert snapshot.waits["mac"] == 275


def test_the_length_of_the_source_is_a_named_argument() -> None:
    """The length of the source is told by its name: the other arguments
    of the estimator keep their places."""

    signature = inspect.signature(estimates.estimate)

    assert list(signature.parameters)[:3] == [
        "conn",
        "request",
        "max_references",
    ]
    assert (
        signature.parameters["source_duration_s"].kind
        is inspect.Parameter.KEYWORD_ONLY
    )
    assert (
        signature.parameters["connector_id"].kind
        is inspect.Parameter.KEYWORD_ONLY
    )


# --------------------------------------------------------------------------
# the API
# --------------------------------------------------------------------------


def test_the_endpoint_answers_with_the_estimate(client: TestClient) -> None:
    answer = client.get(
        "/api/estimate",
        params={
            "engine_id": "turbo",
            "refs": 0,
            "speed_lora": "true",
            "capability": "t2i",
        },
    )

    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert set(body) == {"estimate_s", "low_s", "high_s", "samples", "basis", "queue_wait_s"}
    assert body["queue_wait_s"] == 0
    assert body["estimate_s"] == 245
    assert body["low_s"] == 208
    assert body["high_s"] == 306
    assert body["samples"] == 0
    assert body["basis"] == "typical"


def test_the_endpoint_knows_an_edit(client: TestClient) -> None:
    answer = client.get(
        "/api/estimate",
        params={
            "engine_id": "edit",
            "refs": 3,
            "speed_lora": "true",
            "capability": "edit",
        },
    )

    assert answer.status_code == 200, answer.text
    assert answer.json()["estimate_s"] == 715


def test_the_endpoint_knows_a_small_picture(client: TestClient) -> None:
    answer = client.get(
        "/api/estimate",
        params={
            "engine_id": "turbo",
            "refs": 0,
            "speed_lora": "true",
            "capability": "t2i",
            "width": 512,
            "height": 512,
        },
    )

    assert answer.status_code == 200, answer.text
    assert answer.json()["estimate_s"] == 46


def test_the_endpoint_has_no_answer_for_a_work_it_cannot_count(
    client: TestClient,
) -> None:
    """A service it does not know, and a work it cannot do, have no time."""

    unknown = client.get(
        "/api/estimate", params={"connector_id": "somewhere_else"}
    )
    assert unknown.status_code == 200, unknown.text
    assert unknown.json()["estimate_s"] is None
    assert unknown.json()["low_s"] is None
    assert unknown.json()["high_s"] is None
    assert unknown.json()["samples"] == 0
    assert unknown.json()["basis"] == "none"
    assert unknown.json()["queue_wait_s"] == 0

    local_clip = client.get("/api/estimate", params={
        "connector_id": "local_comfy", "capability": "restyle",
        "engine_id": "turbo",
    })
    assert local_clip.status_code == 200, local_clip.text
    assert local_clip.json()["estimate_s"] is None
    assert local_clip.json()["basis"] == "none"

    another_work = client.get("/api/estimate", params={
        "connector_id": "local_ffmpeg", "capability": "join",
        "engine_id": "ffmpeg",
    })
    assert another_work.status_code == 200, another_work.text
    assert another_work.json()["estimate_s"] is None
    assert another_work.json()["basis"] == "none"


def test_the_endpoint_refuses_a_length_of_nothing(client: TestClient) -> None:
    answer = client.get(
        "/api/estimate",
        params={
            "connector_id": "local_comfy",
            "capability": "t2i",
            "engine_id": "turbo",
            "source_duration_ms": 0,
        },
    )

    assert answer.status_code == 422


def test_the_endpoint_refuses_a_sharpness_it_does_not_know(
    client: TestClient,
) -> None:
    answer = client.get(
        "/api/estimate",
        params={
            "connector_id": "local_comfy",
            "capability": "t2i",
            "engine_id": "turbo",
            "video_resolution": "1080p",
        },
    )

    assert answer.status_code == 422


def test_a_local_job_carries_its_estimate(
    client: TestClient, local_submit: dict
) -> None:
    answer = client.post("/api/jobs", json=local_submit)

    assert answer.status_code == 202, answer.text
    body = answer.json()
    assert body["estimate_s"] == 245
    assert body["low_s"] == 208
    assert body["high_s"] == 306


def test_a_picture_that_came_from_the_browser_has_no_estimate(
    client: TestClient, picture_bytes: bytes
) -> None:
    answer = client.post(
        "/api/jobs/import",
        content=picture_bytes,
        headers={"content-type": "image/png", "x-studio-tool": "gallery-upload"},
    )

    assert answer.status_code == 201, answer.text
    body = answer.json()
    assert body["estimate_s"] is None
    assert body["low_s"] is None
    assert body["high_s"] is None


def png_bytes(width: int = 2, height: int = 2) -> bytes:
    """A small valid picture, built without any library."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    raw = b"".join(b"\x00" + b"\x0c\x22\x38" * width for _ in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk("IHDR", header)
        + chunk("IDAT", zlib.compress(raw))
        + chunk("IEND", b"")
    )


class WaitingConnector:
    """A local connector whose renders never finish."""

    def __init__(self, spec: Any) -> None:
        self.spec = spec

    async def submit(self, context: Any) -> SubmitResult:
        return SubmitResult(external_id="ext-" + context.job_id)

    async def poll(self, external_id: str) -> PollResult:
        await asyncio.sleep(0.02)
        return PollResult(state=JobState.RUNNING, retry_after_s=0.02)

    async def fetch(
        self, external_id: str, result: Any, destination: Path
    ) -> FetchResult:
        destination.mkdir(parents=True, exist_ok=True)
        path = destination / f".incoming-{external_id}.png"
        path.write_bytes(png_bytes())
        return FetchResult(files=(path,), mime_types=("image/png",), result=result)

    async def cancel(self, external_id: str) -> None:
        return None


def test_the_queue_publishes_the_estimate(settings, specs, local_submit) -> None:
    with TestClient(
        create_app(settings=settings, connectors=[WaitingConnector(specs["local"]())]),
        headers={"X-Studio-Request": "1"},
    ) as client:
        answer = client.post("/api/jobs", json=local_submit)
        assert answer.status_code == 202, answer.text

        items = client.get("/api/queue").json()["items"]
        assert items
        assert items[0]["estimate_s"] == 245
        assert items[0]["low_s"] == 208
        assert items[0]["high_s"] == 306


def test_a_mac_slower_than_the_typical_is_believed(conn, jobs) -> None:
    # Every edit on this Mac takes about seven minutes, far over the
    # shipped typical: those times are the truth, not outliers.
    for index, seconds in enumerate((430.0, 445.0, 450.0, 460.0)):
        jobs.create(finished_job(f"slow-{index}", edit_request(), seconds, index=index))

    value = estimates.estimate(conn, edit_request())

    assert value["samples"] == 4
    assert 430 <= value["estimate_s"] <= 460
