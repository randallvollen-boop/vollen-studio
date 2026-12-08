"""The repositories: what they record, and what they refuse."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from studio_mac.db import connect, migrate
from studio_mac.errors import StudioMacError
from studio_mac.models import (
    ArtifactStorage,
    AssetKind,
    ConnectorKind,
    JobState,
    MediaType,
)
from studio_mac.repositories import (
    ArtifactsRepository,
    AssetsRepository,
    JobsRepository,
    JobRecord,
    PresetsRepository,
)


@pytest.fixture
def conn(settings):
    connection = connect(settings)
    migrate(connection)
    yield connection
    connection.close()


@pytest.fixture
def jobs(conn) -> JobsRepository:
    return JobsRepository(conn)


@pytest.fixture
def artifacts(conn, settings) -> ArtifactsRepository:
    return ArtifactsRepository(conn, artifacts_root=settings.artifacts_root)


@pytest.fixture
def assets(conn, settings) -> AssetsRepository:
    return AssetsRepository(conn, assets_root=settings.assets_root)


@pytest.fixture
def presets(conn) -> PresetsRepository:
    return PresetsRepository(conn)


def make_job(job_id: str = "job-1", **overrides) -> JobRecord:
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    fields = dict(
        job_id=job_id,
        tool_id="quick",
        capability="t2i",
        connector_id="local_comfy",
        connector_kind=ConnectorKind.LOCAL,
        media_type=MediaType.IMAGE,
        state=JobState.QUEUED,
        external_id=None,
        request={"prompt": "a quiet portrait"},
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
    fields.update(overrides)
    return JobRecord(**fields)


def test_a_job_is_stored_and_read_back(jobs: JobsRepository) -> None:
    stored = jobs.create(make_job())
    found = jobs.get(stored.job_id)
    assert found is not None
    assert found.state is JobState.QUEUED
    assert found.privacy == "private"
    assert found.request["prompt"] == "a quiet portrait"
    assert found.cancel_requested is False


def test_a_transition_moves_the_job(jobs: JobsRepository) -> None:
    jobs.create(make_job())
    moved = jobs.transition(
        "job-1",
        expected={JobState.QUEUED},
        state=JobState.SUBMITTED,
        external_id="ext-1",
    )
    assert moved.state is JobState.SUBMITTED
    assert moved.external_id == "ext-1"


def test_a_cloud_job_is_stamped_started_when_it_is_submitted(
    jobs: JobsRepository,
) -> None:
    jobs.create(make_job(connector_id="openai", connector_kind=ConnectorKind.API))
    assert jobs.get("job-1").started_at is None
    moved = jobs.transition(
        "job-1", expected={JobState.QUEUED}, state=JobState.SUBMITTED
    )
    assert moved.started_at is not None
    first = moved.started_at
    again = jobs.transition(
        "job-1",
        expected={JobState.SUBMITTED},
        state=JobState.SUBMITTED,
        external_id="ext-1",
    )
    assert again.started_at == first
    done = jobs.transition(
        "job-1", expected={JobState.SUBMITTED}, state=JobState.COMPLETED
    )
    assert done.started_at == first


def test_a_local_job_keeps_the_lane_stamp(jobs: JobsRepository) -> None:
    lane = datetime(2025, 12, 31, tzinfo=timezone.utc)
    jobs.create(make_job(started_at=lane))
    moved = jobs.transition(
        "job-1", expected={JobState.QUEUED}, state=JobState.SUBMITTED
    )
    assert moved.started_at == lane


def test_a_transition_refuses_the_wrong_state(jobs: JobsRepository) -> None:
    jobs.create(make_job())
    with pytest.raises(StudioMacError) as caught:
        jobs.transition(
            "job-1",
            expected={JobState.RUNNING},
            state=JobState.COMPLETED,
        )
    assert caught.value.code == "invalid_state"
    assert caught.value.status == 409


def test_a_transition_of_an_unknown_job_is_refused(jobs: JobsRepository) -> None:
    with pytest.raises(StudioMacError) as caught:
        jobs.transition(
            "nope", expected={JobState.QUEUED}, state=JobState.SUBMITTED
        )
    assert caught.value.code == "job_not_found"


def test_the_gallery_is_newest_first_and_pages(jobs: JobsRepository) -> None:
    for index in range(3):
        moment = datetime(2026, 1, 1 + index, tzinfo=timezone.utc)
        jobs.create(make_job(f"job-{index}", created_at=moment, updated_at=moment))
    records, cursor = jobs.list_gallery(limit=2, before=None)
    assert [record.job_id for record in records] == ["job-2", "job-1"]
    assert cursor is not None
    records, cursor = jobs.list_gallery(limit=2, before=cursor)
    assert [record.job_id for record in records] == ["job-0"]
    assert cursor is None


def test_the_gallery_can_filter_by_media(jobs: JobsRepository) -> None:
    jobs.create(make_job("job-image"))
    jobs.create(
        make_job(
            "job-video",
            media_type=MediaType.VIDEO,
            capability="video_generation",
        )
    )
    records, _ = jobs.list_gallery(limit=10, before=None, media_type=MediaType.VIDEO)
    assert [record.job_id for record in records] == ["job-video"]


def test_a_cancel_is_remembered(jobs: JobsRepository) -> None:
    jobs.create(make_job())
    updated = jobs.request_cancel("job-1")
    assert updated.cancel_requested is True


def test_a_finished_job_cannot_be_cancelled(jobs: JobsRepository) -> None:
    jobs.create(make_job(state=JobState.COMPLETED))
    with pytest.raises(StudioMacError) as caught:
        jobs.request_cancel("job-1")
    assert caught.value.code == "invalid_state"


def test_counting_by_state(jobs: JobsRepository) -> None:
    jobs.create(make_job("job-1"))
    jobs.create(make_job("job-2", state=JobState.COMPLETED))
    counts = jobs.count_by_state()
    assert counts["queued"] == 1
    assert counts["completed"] == 1


def test_an_import_key_is_remembered(jobs: JobsRepository) -> None:
    assert jobs.exists_import_key("legacy-1") is False
    jobs.create(make_job(), import_key="legacy-1")
    assert jobs.exists_import_key("legacy-1") is True


def test_an_owned_artifact_moves_the_file(
    artifacts: ArtifactsRepository,
    jobs: JobsRepository,
    settings,
    picture_bytes: bytes,
) -> None:
    jobs.create(make_job())
    incoming = settings.artifacts_root / "job-1" / ".incoming-one"
    incoming.parent.mkdir(parents=True, exist_ok=True)
    incoming.write_bytes(picture_bytes)
    record = artifacts.create_owned_from_temp(
        job_id="job-1",
        temp_path=incoming,
        mime_type="image/png",
        media_type=MediaType.IMAGE,
    )
    assert record.storage is ArtifactStorage.OWNED
    assert record.relative_path is not None
    assert record.legacy_path is None
    assert not incoming.exists()
    stored = artifacts.resolve_read_path(record)
    assert stored.is_file()
    assert stored.read_bytes() == picture_bytes


def test_restarting_ingest_reuses_the_artifact_at_the_same_ordinal(
    artifacts: ArtifactsRepository,
    jobs: JobsRepository,
    settings,
    picture_bytes: bytes,
) -> None:
    jobs.create(make_job())
    first = settings.artifacts_root / "job-1" / ".incoming-first"
    second = settings.artifacts_root / "job-1" / ".incoming-second"
    first.parent.mkdir(parents=True, exist_ok=True)
    first.write_bytes(picture_bytes)
    second.write_bytes(picture_bytes)
    created = artifacts.create_owned_from_temp(
        job_id="job-1", temp_path=first, mime_type="image/png",
        media_type=MediaType.IMAGE, ordinal=0,
    )
    repeated = artifacts.create_owned_from_temp(
        job_id="job-1", temp_path=second, mime_type="image/png",
        media_type=MediaType.IMAGE, ordinal=0,
    )
    assert repeated.artifact_id == created.artifact_id
    assert not second.exists()
    assert len(artifacts.list_for_job("job-1")) == 1


def test_a_legacy_reference_never_moves_the_file(
    artifacts: ArtifactsRepository, jobs: JobsRepository, tmp_path: Path
) -> None:
    jobs.create(make_job())
    outside = tmp_path / "legacy-picture.png"
    outside.write_bytes(b"legacy bytes")
    record = artifacts.create_legacy_reference(
        job_id="job-1",
        path=outside,
        mime_type="image/png",
        media_type=MediaType.IMAGE,
    )
    assert record.storage is ArtifactStorage.LEGACY_REFERENCE
    assert record.relative_path is None
    assert record.legacy_path == str(outside)
    assert outside.is_file()


def test_deleting_a_job_leaves_the_legacy_file_alone(
    artifacts: ArtifactsRepository, jobs: JobsRepository, tmp_path: Path
) -> None:
    jobs.create(make_job())
    outside = tmp_path / "legacy-picture.png"
    outside.write_bytes(b"legacy bytes")
    artifacts.create_legacy_reference(
        job_id="job-1",
        path=outside,
        mime_type="image/png",
        media_type=MediaType.IMAGE,
    )
    artifacts.delete_owned_for_job("job-1")
    assert outside.is_file()
    assert artifacts.list_for_job("job-1") == []


def test_an_empty_file_is_refused(
    artifacts: ArtifactsRepository, jobs: JobsRepository, settings
) -> None:
    jobs.create(make_job())
    incoming = settings.artifacts_root / "job-1" / ".incoming-empty"
    incoming.parent.mkdir(parents=True, exist_ok=True)
    incoming.write_bytes(b"")
    with pytest.raises(StudioMacError) as caught:
        artifacts.create_owned_from_temp(
            job_id="job-1",
            temp_path=incoming,
            mime_type="image/png",
            media_type=MediaType.IMAGE,
        )
    assert caught.value.code == "connector_bad_response"


def test_an_asset_is_written_and_counted(assets: AssetsRepository) -> None:
    record = assets.create_from_bytes(
        kind=AssetKind.CHARACTER,
        display_name="Ada",
        content=b"picture bytes",
        mime_type="image/png",
    )
    assert record.display_name == "Ada"
    assert record.byte_size == len(b"picture bytes")
    assert assets.resolve_read_path(record).is_file()
    assert assets.counts()[AssetKind.CHARACTER] == 1


def test_a_second_asset_may_not_take_the_same_name(
    assets: AssetsRepository,
) -> None:
    assets.create_from_bytes(
        kind=AssetKind.POSE,
        display_name="Standing",
        content=b"one",
        mime_type="image/png",
    )
    with pytest.raises(StudioMacError) as caught:
        assets.create_from_bytes(
            kind=AssetKind.POSE,
            display_name="standing",
            content=b"two",
            mime_type="image/png",
        )
    assert caught.value.code == "duplicate_name"


def test_an_asset_is_deleted_with_its_file(assets: AssetsRepository) -> None:
    record = assets.create_from_bytes(
        kind=AssetKind.OUTFIT,
        display_name="Coat",
        content=b"bytes",
        mime_type="image/png",
    )
    path = assets.resolve_read_path(record)
    assert assets.delete(record.asset_id) is True
    assert not path.exists()
    assert assets.get(record.asset_id) is None


def test_a_preset_is_created_and_changed(presets: PresetsRepository) -> None:
    record = presets.create(name="Quiet", prompt="a quiet portrait")
    assert record.name == "Quiet"
    assert presets.count() == 1
    changed = presets.update(record.preset_id, name="Quiet light", prompt="new")
    assert changed.name == "Quiet light"
    assert changed.prompt == "new"
    assert presets.delete(record.preset_id) is True
    assert presets.count() == 0


def test_a_preset_name_may_not_be_used_twice(presets: PresetsRepository) -> None:
    presets.create(name="Quiet", prompt="one")
    with pytest.raises(StudioMacError) as caught:
        presets.create(name="quiet", prompt="two")
    assert caught.value.code == "duplicate_name"


def test_an_unknown_preset_is_refused(presets: PresetsRepository) -> None:
    with pytest.raises(StudioMacError) as caught:
        presets.update("nope", name="x", prompt="y")
    assert caught.value.code == "preset_not_found"
