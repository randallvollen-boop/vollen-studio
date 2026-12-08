"""The gallery shows all, only photos or only videos, alongside Private."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from studio_mac.models import ConnectorKind, JobState, MediaType
from studio_mac.repositories import JobRecord

from tests.unit.test_gallery_private_and_running import WEB, run_node


def _job(client, job_id: str, media: MediaType, minutes: int) -> None:
    now = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    client.app.state.jobs.create(
        JobRecord(
            job_id=job_id,
            tool_id="create",
            capability="t2i",
            connector_id="local_comfy",
            connector_kind=ConnectorKind.LOCAL,
            media_type=media,
            state=JobState.COMPLETED,
            external_id=None,
            request={"prompt": "a fox"},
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
    )


def _ids(client, query: str) -> list[str]:
    return [item["job_id"] for item in client.get(query).json()["items"]]


def test_photos_and_videos_filter_and_combine_with_private(client) -> None:
    _job(client, "pic-1", MediaType.IMAGE, 4)
    _job(client, "vid-1", MediaType.VIDEO, 3)
    _job(client, "vid-hush", MediaType.VIDEO, 2)
    assert client.patch("/api/jobs/vid-hush", json={"private": True}).status_code == 200

    base = "/api/jobs?view=pictures&limit=10&page=1"
    assert _ids(client, base) == ["vid-1", "pic-1"]
    assert _ids(client, base + "&media_type=image") == ["pic-1"]
    assert _ids(client, base + "&media_type=video") == ["vid-1"]
    assert _ids(client, base + "&media_type=video&show_private=1") == ["vid-hush", "vid-1"]
    assert client.get(base + "&media_type=video").json()["total"] == 1


def test_the_gallery_asks_for_one_kind_only_when_chosen() -> None:
    run_node(
        WEB / "gallery.js",
        """
        const w = S.galleryWords;
        const q = '/api/jobs?page=1';
        assert.equal(w.withMedia(q, 'all'), q);
        assert.equal(w.withMedia(q, 'image'), q + '&media_type=image');
        assert.equal(w.withMedia(q, 'video'), q + '&media_type=video');
        assert.equal(w.withMedia(q, 'nonsense'), q);
        assert.equal(w.withPrivate(w.withMedia(q, 'video'), true),
          q + '&media_type=video&show_private=1');
        """,
    )
