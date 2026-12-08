"""The database: pragmas, migrations and transactions."""

from __future__ import annotations

import pytest

from studio_mac.db import MIGRATIONS, SCHEMA_VERSION, connect, migrate, transaction
from tests.conftest import migrate_to

TABLES = {
    "migrations",
    "jobs",
    "artifacts",
    "assets",
    "presets",
    "connector_health",
    "import_runs",
}


def test_connect_applies_the_pragmas(settings) -> None:
    conn = connect(settings)
    try:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert conn.execute("PRAGMA synchronous").fetchone()[0] == 1
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
    finally:
        conn.close()


def test_migrate_creates_every_table(settings) -> None:
    conn = connect(settings)
    try:
        migrate(conn)
        names = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        assert TABLES <= names
        row = conn.execute(
            "SELECT version, name FROM migrations ORDER BY version DESC LIMIT 1"
        ).fetchone()
        assert row[0] == SCHEMA_VERSION
        assert row[1]
    finally:
        conn.close()


def test_migrate_twice_changes_nothing(settings) -> None:
    conn = connect(settings)
    try:
        migrate(conn)
        migrate(conn)
        applied = conn.execute("SELECT COUNT(*) FROM migrations").fetchone()[0]
        assert applied == len(MIGRATIONS)
    finally:
        conn.close()


def test_migration_14_adds_kind_defaulting_to_picture(settings) -> None:
    conn = connect(settings)
    try:
        migrate_to(conn, 13)
        conn.execute(
            "INSERT INTO presets (preset_id, name, prompt, created_at, updated_at)"
            " VALUES ('p1', 'Old prompt', 'the same words',"
            " '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
        )

        migrate(conn)

        row = conn.execute(
            "SELECT name, prompt, kind FROM presets WHERE preset_id = 'p1'"
        ).fetchone()
        assert dict(row) == {
            "name": "Old prompt",
            "prompt": "the same words",
            "kind": "picture",
        }
        with pytest.raises(Exception):
            conn.execute("UPDATE presets SET kind = 'sound' WHERE preset_id = 'p1'")
    finally:
        conn.close()


def test_transaction_commits(settings) -> None:
    conn = connect(settings)
    try:
        migrate(conn)
        with transaction(conn):
            conn.execute(
                "INSERT INTO presets (preset_id, name, prompt, created_at, updated_at)"
                " VALUES ('p1', 'One', 'a prompt', '2026-01-01T00:00:00+00:00',"
                " '2026-01-01T00:00:00+00:00')"
            )
        assert conn.execute("SELECT COUNT(*) FROM presets").fetchone()[0] == 1
    finally:
        conn.close()


def test_the_audio_migration_keeps_every_row_and_takes_a_sound(settings) -> None:
    """The third kind of media: a sound of its own.

    The jobs table and the artifacts table are built again, because
    SQLite cannot widen the CHECK of a table that is already there. Every
    row is carried over, and a sound may be a job and an artifact from
    then on.
    """

    conn = connect(settings)
    try:
        migrate_to(conn, 14)
        conn.execute(
            "INSERT INTO jobs (job_id, tool_id, capability, connector_id,"
            " connector_kind, media_type, state, request_json, created_at,"
            " updated_at, cancel_requested)"
            " VALUES ('j1', 'quick', 't2i', 'local_comfy', 'local', 'image',"
            " 'completed', '{}', '2026-01-01T00:00:00+00:00',"
            " '2026-01-01T00:00:00+00:00', 0)"
        )
        conn.execute(
            "INSERT INTO artifacts (artifact_id, job_id, media_type, mime_type,"
            " byte_size, storage, relative_path, created_at, ordinal)"
            " VALUES ('a1', 'j1', 'image', 'image/png', 10, 'owned',"
            " 'j1/a1.png', '2026-01-01T00:00:00+00:00', 0)"
        )
        conn.execute(
            "INSERT INTO jobs (job_id, tool_id, capability, connector_id,"
            " connector_kind, media_type, state, request_json, result_json,"
            " created_at, updated_at, completed_at, parent_job_id,"
            " offbox_consent_at, estimated_cost, settled_cost, currency,"
            " cancel_requested, import_key, queue_seq, queue_group_id,"
            " queue_group_order, started_at)"
            " VALUES ('j-child', 'animate', 'i2v', 'local_comfy', 'local',"
            " 'video', 'completed', '{\"prompt\":\"move\"}', '{\"ok\":true}',"
            " '2026-01-02T00:00:00+00:00', '2026-01-03T00:00:00+00:00',"
            " '2026-01-03T00:00:00+00:00', 'j1',"
            " '2026-01-02T00:00:00+00:00', '0.10', '0.08', 'USD', 0,"
            " 'import-child', 7, 'group-1', 2, '2026-01-02T01:00:00+00:00')"
        )
        conn.execute(
            "INSERT INTO artifacts (artifact_id, job_id, media_type, mime_type,"
            " byte_size, width, height, duration_ms, storage, legacy_path,"
            " sha256, created_at, ordinal)"
            " VALUES ('a-child', 'j-child', 'video', 'video/mp4', 22, 640, 360,"
            " 1200, 'legacy_reference', '/old/clip.mp4', 'sha-child',"
            " '2026-01-03T00:00:00+00:00', 0)"
        )
        conn.execute(
            "INSERT INTO assets (asset_id, kind, display_name, relative_path,"
            " mime_type, byte_size, sha256, source_job_id, created_at, updated_at)"
            " VALUES ('library-row', 'character', 'Ada', 'character/ada.png',"
            " 'image/png', 10, 'sha-library', 'j-child',"
            " '2026-01-03T00:00:00+00:00', '2026-01-03T00:00:00+00:00')"
        )
        jobs_before = [
            tuple(row)
            for row in conn.execute("SELECT * FROM jobs ORDER BY job_id")
        ]
        artifacts_before = [
            tuple(row)
            for row in conn.execute("SELECT * FROM artifacts ORDER BY artifact_id")
        ]

        migrate(conn)

        jobs_after = [
            tuple(row)
            for row in conn.execute("SELECT * FROM jobs ORDER BY job_id")
        ]
        artifacts_after = [
            tuple(row)
            for row in conn.execute("SELECT * FROM artifacts ORDER BY artifact_id")
        ]
        # Later migrations may add columns at the end (Private, from 17;
        # the recipe card link, from 19): every old value is kept, and a new
        # column holds its default.
        width = len(jobs_before[0])
        assert [row[:width] for row in jobs_after] == jobs_before
        assert all(row[width:] == (0, None) for row in jobs_after)
        assert artifacts_after == artifacts_before
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []

        # A sound is a kind of media of its own from now on.
        conn.execute(
            "INSERT INTO jobs (job_id, tool_id, capability, connector_id,"
            " connector_kind, media_type, state, request_json, created_at,"
            " updated_at, cancel_requested)"
            " VALUES ('j2', 'clean-voice', 'voice_clean', 'local_voice', 'local',"
            " 'audio', 'completed', '{}', '2026-01-01T00:00:00+00:00',"
            " '2026-01-01T00:00:00+00:00', 0)"
        )
        conn.execute(
            "INSERT INTO artifacts (artifact_id, job_id, media_type, mime_type,"
            " byte_size, storage, relative_path, created_at, ordinal)"
            " VALUES ('a2', 'j2', 'audio', 'audio/wav', 10, 'owned',"
            " 'j2/a2.wav', '2026-01-01T00:00:00+00:00', 0)"
        )
        # The keys are whole again: every row points at a row that is there.
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        conn.close()


def test_the_text_migration_keeps_artifacts_and_takes_words(settings) -> None:
    """A transcript becomes a text artifact without losing older files."""

    conn = connect(settings)
    try:
        migrate_to(conn, 15)
        conn.execute(
            "INSERT INTO jobs (job_id, tool_id, capability, connector_id,"
            " connector_kind, media_type, state, request_json, created_at,"
            " updated_at, cancel_requested)"
            " VALUES ('j1', 'clean-voice', 'voice_clean', 'local_voice', 'local',"
            " 'audio', 'completed', '{}', '2026-01-01T00:00:00+00:00',"
            " '2026-01-01T00:00:00+00:00', 0)"
        )
        conn.execute(
            "INSERT INTO artifacts (artifact_id, job_id, media_type, mime_type,"
            " byte_size, storage, relative_path, created_at, ordinal)"
            " VALUES ('a1', 'j1', 'audio', 'audio/wav', 10, 'owned',"
            " 'j1/a1.wav', '2026-01-01T00:00:00+00:00', 0)"
        )

        migrate(conn)

        assert dict(
            conn.execute(
                "SELECT artifact_id, media_type, mime_type, relative_path"
                " FROM artifacts WHERE artifact_id = 'a1'"
            ).fetchone()
        ) == {
            "artifact_id": "a1",
            "media_type": "audio",
            "mime_type": "audio/wav",
            "relative_path": "j1/a1.wav",
        }
        conn.execute(
            "INSERT INTO artifacts (artifact_id, job_id, media_type, mime_type,"
            " byte_size, storage, relative_path, created_at, ordinal)"
            " VALUES ('words', 'j1', 'text', 'text/plain', 5, 'owned',"
            " 'j1/words.txt', '2026-01-01T00:00:00+00:00', 1)"
        )
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        conn.close()

def test_transaction_rolls_back(settings) -> None:
    conn = connect(settings)
    try:
        migrate(conn)
        with pytest.raises(RuntimeError):
            with transaction(conn):
                conn.execute(
                    "INSERT INTO presets (preset_id, name, prompt, created_at, updated_at)"
                    " VALUES ('p1', 'One', 'a prompt', '2026-01-01T00:00:00+00:00',"
                    " '2026-01-01T00:00:00+00:00')"
                )
                raise RuntimeError("no")
        assert conn.execute("SELECT COUNT(*) FROM presets").fetchone()[0] == 0
    finally:
        conn.close()


def test_a_job_must_be_private(settings) -> None:
    conn = connect(settings)
    try:
        migrate(conn)
        with pytest.raises(Exception):
            conn.execute(
                "INSERT INTO jobs (job_id, tool_id, capability, connector_id,"
                " connector_kind, media_type, state, request_json, created_at,"
                " updated_at, privacy)"
                " VALUES ('j1', 'quick', 't2i', 'local_comfy', 'local', 'image',"
                " 'queued', '{}', '2026-01-01T00:00:00+00:00',"
                " '2026-01-01T00:00:00+00:00', 'public')"
            )
    finally:
        conn.close()


# --------------------------------------------------------------------------
# the fourth library
# --------------------------------------------------------------------------


def test_the_location_migration_keeps_every_asset_row(settings) -> None:
    conn = connect(settings)
    try:
        migrate_to(conn, 5)
        conn.execute(
            "INSERT INTO assets (asset_id, kind, display_name, relative_path,"
            " mime_type, byte_size, sha256, source_job_id, legacy_import_key,"
            " created_at, updated_at)"
            " VALUES ('a1', 'character', 'Ada', 'character/ada.png',"
            " 'image/png', 12, 'sha-1', NULL, 'legacy-1',"
            " '2026-01-01T00:00:00+00:00', '2026-01-02T00:00:00+00:00')"
        )
        conn.execute(
            "INSERT INTO assets (asset_id, kind, display_name, relative_path,"
            " mime_type, byte_size, sha256, source_job_id, legacy_import_key,"
            " created_at, updated_at)"
            " VALUES ('a2', 'outfit', 'Blue coat', 'outfit/blue-coat.png',"
            " 'image/jpeg', 34, 'sha-2', NULL, NULL,"
            " '2026-01-03T00:00:00+00:00', '2026-01-04T00:00:00+00:00')"
        )
        before = [
            dict(row)
            for row in conn.execute("SELECT * FROM assets ORDER BY asset_id")
        ]

        migrate(conn)

        after = [
            {key: row[key] for key in before[0]}
            for row in conn.execute("SELECT * FROM assets ORDER BY asset_id")
        ]
        assert after == before
    finally:
        conn.close()


def test_the_location_migration_accepts_a_location_row(settings) -> None:
    conn = connect(settings)
    try:
        migrate_to(conn, 5)
        with pytest.raises(Exception):
            conn.execute(
                "INSERT INTO assets (asset_id, kind, display_name, relative_path,"
                " mime_type, byte_size, sha256, created_at, updated_at)"
                " VALUES ('a3', 'location', 'Beach', 'location/beach.png',"
                " 'image/png', 10, 'sha-3', '2026-01-01T00:00:00+00:00',"
                " '2026-01-01T00:00:00+00:00')"
            )

        migrate(conn)

        conn.execute(
            "INSERT INTO assets (asset_id, kind, display_name, relative_path,"
            " mime_type, byte_size, sha256, created_at, updated_at)"
            " VALUES ('a3', 'location', 'Beach', 'location/beach.png',"
            " 'image/png', 10, 'sha-3', '2026-01-01T00:00:00+00:00',"
            " '2026-01-01T00:00:00+00:00')"
        )
        row = conn.execute(
            "SELECT kind, display_name FROM assets WHERE asset_id = 'a3'"
        ).fetchone()
        assert row["kind"] == "location"
        assert row["display_name"] == "Beach"
    finally:
        conn.close()


def test_migration_from_schema_v10_creates_slice_two_tables(settings) -> None:
    conn = connect(settings)
    try:
        migrate_to(conn, 10)
        before = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        assert "cost_ledger" not in before
        migrate(conn)
        after = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        assert {"provider_requests", "cost_ledger"} <= after
        assert "audit_events" not in after
        triggers = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'")
        }
        assert "audit_events_no_update" not in triggers
        assert "audit_events_no_delete" not in triggers
        row = conn.execute("SELECT name FROM migrations WHERE version = 11").fetchone()
        assert row[0] == "typed_video_cost_audit"
        row = conn.execute("SELECT name FROM migrations WHERE version = 12").fetchone()
        assert row[0] == "audit_log_opt_in"
    finally:
        conn.close()


def test_migration_20_drops_retired_audit_data(settings) -> None:
    conn = connect(settings)
    try:
        migrate_to(conn, 19)
        conn.execute(
            "INSERT INTO preferences (key, value_json, updated_at) VALUES (?, '{}', ?)",
            ("audit_log", "2026-01-01T00:00:00+00:00"),
        )
        conn.execute(
            "INSERT INTO preferences (key, value_json, updated_at) VALUES (?, '{}', ?)",
            ("generation_milestones", "2026-01-01T00:00:00+00:00"),
        )

        migrate(conn)

        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        assert "audit_events" not in tables
        keys = {
            row[0]
            for row in conn.execute(
                "SELECT key FROM preferences WHERE key IN (?, ?)",
                ("audit_log", "generation_milestones"),
            )
        }
        assert keys == set()
    finally:
        conn.close()


def test_the_location_migration_keeps_the_asset_index(settings) -> None:
    conn = connect(settings)
    try:
        migrate_to(conn, 5)
        migrate(conn)
        names = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index'"
                " AND tbl_name = 'assets'"
            )
        }
        assert "assets_kind_name_idx" in names
        columns = [
            row[2]
            for row in conn.execute("PRAGMA index_info('assets_kind_name_idx')")
        ]
        assert columns == ["kind", "display_name"]
    finally:
        conn.close()


def test_the_location_migration_keeps_every_column(settings) -> None:
    conn = connect(settings)
    try:
        migrate_to(conn, 5)
        migrate(conn)
        columns = [row[1] for row in conn.execute("PRAGMA table_info(assets)")]
        assert columns == [
            "asset_id",
            "kind",
            "display_name",
            "relative_path",
            "mime_type",
            "byte_size",
            "sha256",
            "source_job_id",
            "legacy_import_key",
            "created_at",
            "updated_at",
            "character_parent_id",
            "character_position",
            "appearance_note",
        ]
    finally:
        conn.close()
