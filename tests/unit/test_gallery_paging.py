"""The gallery in pages: the numbers, the views and the page size.

The gallery is read one page at a time. A page says how many pictures
there are and how many pages they take, and the jobs that did not finish
are read on their own.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from studio_mac.db import utc_now
from studio_mac.models import ConnectorKind, JobState, MediaType
from studio_mac.repositories import JobRecord

#: The header every change carries.
HEAD = {"X-Studio-Request": "1"}


def make_job(job_id: str, **overrides) -> JobRecord:
    """A job of the gallery, with a moment of its own, so that the order
    of the pages is certain."""

    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    fields = dict(
        job_id=job_id,
        tool_id="quick",
        capability="t2i",
        connector_id="local_comfy",
        connector_kind=ConnectorKind.LOCAL,
        media_type=MediaType.IMAGE,
        state=JobState.COMPLETED,
        external_id=None,
        request={"prompt": "a quiet portrait"},
        result=None,
        created_at=now,
        updated_at=now,
        completed_at=now,
        error_code=None,
        error_message=None,
        parent_job_id=None,
        privacy="private",
        offbox_consent_at=None,
    )
    fields.update(overrides)
    return JobRecord(**fields)


@pytest.fixture
def gallery(client: TestClient) -> list[str]:
    """Seven finished pictures, the newest last."""

    jobs = client.app.state.jobs
    made = []
    for index in range(7):
        moment = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=index)
        jobs.create(make_job(f"job-{index}", created_at=moment, updated_at=moment))
        made.append(f"job-{index}")
    return made


def test_a_page_says_how_many_pictures_there_are(
    client: TestClient, gallery: list[str]
) -> None:
    answer = client.get("/api/jobs?view=pictures&limit=3&page=1").json()
    assert answer["total"] == 7
    assert answer["page"] == 1
    assert answer["pages"] == 3
    assert len(answer["items"]) == 3


def test_the_first_page_holds_the_newest_pictures(
    client: TestClient, gallery: list[str]
) -> None:
    answer = client.get("/api/jobs?view=pictures&limit=3&page=1").json()
    assert [item["job_id"] for item in answer["items"]] == [
        "job-6", "job-5", "job-4"]


def test_the_second_page_holds_the_next_pictures(
    client: TestClient, gallery: list[str]
) -> None:
    answer = client.get("/api/jobs?view=pictures&limit=3&page=2").json()
    assert [item["job_id"] for item in answer["items"]] == [
        "job-3", "job-2", "job-1"]
    assert answer["page"] == 2
    assert answer["pages"] == 3


def test_the_last_page_holds_what_is_left(
    client: TestClient, gallery: list[str]
) -> None:
    answer = client.get("/api/jobs?view=pictures&limit=3&page=3").json()
    assert [item["job_id"] for item in answer["items"]] == ["job-0"]
    assert answer["total"] == 7
    assert answer["pages"] == 3


def test_a_page_beyond_the_end_is_empty_and_says_the_total(
    client: TestClient, gallery: list[str]
) -> None:
    answer = client.get("/api/jobs?view=pictures&limit=3&page=9").json()
    assert answer["items"] == []
    assert answer["total"] == 7
    assert answer["pages"] == 3


def test_a_page_of_thirty_holds_thirty_pictures(
    client: TestClient, gallery: list[str]
) -> None:
    answer = client.get("/api/jobs?view=pictures&limit=30&page=1").json()
    assert len(answer["items"]) == 7
    assert answer["pages"] == 1


def test_the_limit_is_still_clamped(client: TestClient, gallery: list[str]) -> None:
    answer = client.get("/api/jobs?view=pictures&limit=500&page=1").json()
    assert len(answer["items"]) == 7
    answer = client.get("/api/jobs?view=pictures&limit=0&page=1").json()
    assert len(answer["items"]) == 1


def test_without_a_page_the_answer_is_the_old_one(
    client: TestClient, gallery: list[str]
) -> None:
    answer = client.get("/api/jobs").json()
    assert answer["total"] is None and answer["page"] is None and answer["pages"] is None
    assert len(answer["items"]) == 7
    assert answer["next"] is None


def test_without_a_page_the_cursor_still_walks(
    client: TestClient, gallery: list[str]
) -> None:
    first = client.get("/api/jobs", params={"limit": 3}).json()
    assert first["next"] is not None
    second = client.get(
        "/api/jobs", params={"limit": 3, "before": first["next"]}
    ).json()
    assert [item["job_id"] for item in second["items"]] == [
        "job-3", "job-2", "job-1"]


def test_the_pictures_view_leaves_out_the_jobs_that_did_not_finish(
    client: TestClient,
) -> None:
    jobs = client.app.state.jobs
    jobs.create(make_job("job-ok"))
    jobs.create(make_job("job-bad", state=JobState.FAILED))
    jobs.create(make_job("job-stopped", state=JobState.CANCELLED))
    answer = client.get("/api/jobs?view=pictures&limit=10&page=1").json()
    assert [item["job_id"] for item in answer["items"]] == ["job-ok"]
    assert answer["total"] == 1
    assert answer["pages"] == 1


def test_the_unfinished_view_holds_only_those_jobs(client: TestClient) -> None:
    jobs = client.app.state.jobs
    jobs.create(make_job("job-ok"))
    jobs.create(make_job("job-bad", state=JobState.FAILED))
    jobs.create(make_job("job-stopped", state=JobState.CANCELLED))
    answer = client.get("/api/jobs?view=unfinished&limit=10&page=1").json()
    assert sorted(item["job_id"] for item in answer["items"]) == [
        "job-bad", "job-stopped"]
    assert answer["total"] == 2


def test_the_unfinished_view_hides_prompt_covers_unless_requested(
    client: TestClient,
) -> None:
    jobs = client.app.state.jobs
    jobs.create(make_job("ordinary", state=JobState.FAILED))
    jobs.create(
        make_job("cover", tool_id="prompt-cover", state=JobState.FAILED)
    )

    unfiltered = client.get("/api/jobs?view=unfinished").json()["items"]
    filtered = client.get(
        "/api/jobs?view=unfinished&tool_id=prompt-cover"
    ).json()["items"]

    assert [item["job_id"] for item in unfiltered] == ["ordinary"]
    assert [item["job_id"] for item in filtered] == ["cover"]


def test_a_view_that_is_not_known_is_refused(client: TestClient) -> None:
    response = client.get("/api/jobs?view=everything&page=1")
    assert response.status_code == 400
    assert response.json()["code"] == "invalid_request"


def test_the_gallery_counts_only_the_jobs_that_are_asked_for(
    client: TestClient,
) -> None:
    jobs = client.app.state.jobs
    jobs.create(make_job("job-ok"))
    jobs.create(make_job("job-bad", state=JobState.FAILED))
    assert jobs.count_gallery() == 2
    assert jobs.count_gallery(states=("failed",)) == 1
    assert jobs.count_gallery(exclude_states=("failed",)) == 1


def test_the_gallery_skips_the_pictures_that_came_before(
    client: TestClient, gallery: list[str]
) -> None:
    jobs = client.app.state.jobs
    records, cursor = jobs.list_gallery(limit=2, before=None, offset=2)
    assert [record.job_id for record in records] == ["job-4", "job-3"]
    assert cursor is not None


def test_the_gallery_keeps_its_cursor_when_no_page_is_asked(
    client: TestClient, gallery: list[str]
) -> None:
    jobs = client.app.state.jobs
    records, cursor = jobs.list_gallery(limit=2, before=None)
    assert [record.job_id for record in records] == ["job-6", "job-5"]
    assert cursor is not None
    records, cursor = jobs.list_gallery(limit=2, before=cursor)
    assert [record.job_id for record in records] == ["job-4", "job-3"]
    assert cursor is not None


def test_the_page_size_starts_at_thirty(client: TestClient) -> None:
    assert client.get("/api/preferences").json()["gallery"]["page_size"] == 30


def test_the_page_size_is_not_a_choice_any_more(client: TestClient) -> None:
    """An old client may still send the page size: it is accepted and
    ignored, and the gallery keeps its thirty pictures."""

    answer = client.patch(
        "/api/preferences", json={"gallery": {"page_size": 60}}, headers=HEAD
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["gallery"]["page_size"] == 30
    assert client.get("/api/preferences").json()["gallery"]["page_size"] == 30


def test_a_patch_may_change_the_defaults_alone(client: TestClient) -> None:
    client.patch("/api/preferences", json={"defaults": {"width": 1024}}, headers=HEAD)
    client.patch("/api/preferences", json={"gallery": {"page_size": 100}}, headers=HEAD)
    body = client.get("/api/preferences").json()
    assert body["gallery"]["page_size"] == 30
    assert body["defaults"]["width"] == 1024
    assert body["advisor"]["enabled"] is True


def test_the_old_put_still_replaces_a_part(client: TestClient) -> None:
    answer = client.put(
        "/api/preferences", json={"gallery": {"page_size": 15}}, headers=HEAD
    ).json()
    assert answer["gallery"]["page_size"] == 30
    assert answer["defaults"]["width"] == 832


def test_a_page_size_that_is_not_allowed_is_refused(client: TestClient) -> None:
    response = client.patch(
        "/api/preferences", json={"gallery": {"page_size": 42}}, headers=HEAD
    )
    assert response.status_code in (400, 422)


def test_a_damaged_page_size_falls_back_to_the_default(client: TestClient) -> None:
    conn = client.app.state.db
    conn.execute(
        "INSERT OR REPLACE INTO preferences (key, value_json, updated_at) "
        "VALUES ('gallery', ?, ?)",
        (json.dumps({"page_size": 42}), utc_now().isoformat()),
    )
    body = client.get("/api/preferences").json()
    assert body["gallery"]["page_size"] == 30
