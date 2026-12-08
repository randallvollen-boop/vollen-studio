"""The SQLite database: connection, pragmas, migrations and transactions.

The schema below is migration 1 and is fixed by the build contract. Every
statement is kept verbatim so that a database written by this product can be
read by the next one without a translation step.

Migration 2 adds the reference card standards and migration 4 the reference
videos. Every migration is applied once, in order: a database written by an
older build gains the new tables the next time the product starts.

Migration 5 adds the queue: the FIFO place of every waiting local job, the
card block a job belongs to, and the moment the local lane started it.

Migration 6 adds the fourth library: the places and backgrounds. SQLite
cannot widen the CHECK of a table, so the assets table is built again with
the same columns and one more kind in the list. Every row is carried over.

Migration 7 adds the LoRA library: the operator's own LoRAs, the files
ComfyUI reads and the words that switch one on. The files live in
ComfyUI's own folder, not in this product's: only the row lives here.

Migration 8 makes a pose picture unique: one pose job has one entry in
the Pose library, never two. The rows that were made twice by the older
build keep their picture, but the older one of the pair keeps the job as
its parent.

Migration 9 gives a saved prompt a picture: the job that made it and the
picture of that job. Both are empty until a picture is made. The same
migration holds the sweep of the prompt pictures: the prompts it is
making pictures for, and how far it has come.

Migration 10 gives a picture to every other thing the operator keeps in
words: the poses in words and the expressions. The picture of such a
thing is kept in its own table, because those things live in the
preferences and not in a table of their own. The sweep of the pictures
gets a table of its own, and the old one is carried over: the targets of
the old table are the ids of saved prompts, and a plain id is still a
saved prompt.

Migration 11 is the typed video work: the requests a service was given,
the money that was reserved for them, and the events that say what
happened. The money is counted in ticks - ten billion of them make a
dollar - and never as a float. Migration 12 makes the audit log optional:
events cannot be changed, but an operator may clear all of them together.
No table here refers to the jobs, so an enabled log survives the job itself.

Migration 13 gives a saved prompt a short note and preserves the longer names
of the old studio's prompts. The note says where a prompt came from, like
"Old studio", and nothing about the words themselves.

Migration 14 says what a saved prompt makes: a picture or a clip. Every
prompt carries the answer from now on, and a prompt of the older build is
a picture until it says otherwise.

Migration 15 adds the third kind of media: a sound of its own. The jobs
table and the artifacts table are built again, because SQLite cannot widen
the CHECK of a table that is already there, and every row is carried over.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator

from studio_mac.config import Settings

SCHEMA_VERSION = 21

_MIGRATION_ONE_NAME = "initial_schema"
_MIGRATION_TWO_NAME = "card_standards"
_MIGRATION_THREE_NAME = "preferences"
_MIGRATION_FOUR_NAME = "reference_videos"
_MIGRATION_FIVE_NAME = "queue_positions"
_MIGRATION_SIX_NAME = "location_kind"
_MIGRATION_SEVEN_NAME = "lora_library"
_MIGRATION_EIGHT_NAME = "pose_picture_uniqueness"
_MIGRATION_NINE_NAME = "prompt_covers"
_MIGRATION_TEN_NAME = "cover_kinds"
_MIGRATION_ELEVEN_NAME = "typed_video_cost_audit"
_MIGRATION_TWELVE_NAME = "audit_log_opt_in"
_MIGRATION_THIRTEEN_NAME = "prompt_notes"
_MIGRATION_FOURTEEN_NAME = "prompt_kind"
_MIGRATION_FIFTEEN_NAME = "audio_media"
_MIGRATION_SIXTEEN_NAME = "text_media"
_MIGRATION_SEVENTEEN_NAME = "job_private"
_MIGRATION_EIGHTEEN_NAME = "preset_show_chip"
_MIGRATION_NINETEEN_NAME = "recipes"
_MIGRATION_TWENTY_NAME = "drop_audit_log"
_MIGRATION_TWENTY_ONE_NAME = "character_reference_sets"

#: A job the operator marked Private: the gallery hides it unless asked.
_JOB_PRIVATE_STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE jobs ADD COLUMN hidden_private INTEGER NOT NULL DEFAULT 0",
)

#: Whether a saved prompt shows as a chip on the screens. Every prompt,
#: old and new, shows until the operator turns it off.
_PRESET_SHOW_CHIP_STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE presets ADD COLUMN show_chip INTEGER NOT NULL DEFAULT 1",
)

#: A recipe is one ordered document. Its cards change together, so there is
#: no second table that could get ahead of the document.
_RECIPES_STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE jobs ADD COLUMN recipe_card TEXT",
    "CREATE INDEX jobs_recipe_card_idx ON jobs(recipe_card)",
    """
    CREATE TABLE recipes (
        recipe_id     TEXT PRIMARY KEY,
        name          TEXT NOT NULL,
        document_json TEXT NOT NULL,
        created_at    TEXT NOT NULL,
        updated_at    TEXT NOT NULL
    )
    """,
)

#: Remove the retired audit log and generation-reminder preferences. Old
#: migrations remain intact so databases can still advance through history.
_DROP_AUDIT_LOG_STATEMENTS: tuple[str, ...] = (
    "DROP TABLE IF EXISTS audit_events",
    "DELETE FROM preferences WHERE key='audit_log'",
    "DELETE FROM preferences WHERE key='generation_milestones'",
)

#: A character may have more than one picture: the first one is the front
#: of it, and the others are the other views of the same person. The
#: other pictures are rows of the same table, hidden from the libraries:
#: only the front of a character is a character of the library.
_CHARACTER_SET_STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE assets ADD COLUMN character_parent_id TEXT "
    "REFERENCES assets(asset_id) ON DELETE CASCADE",
    "ALTER TABLE assets ADD COLUMN character_position INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE assets ADD COLUMN appearance_note TEXT NOT NULL DEFAULT ''",
    """
    CREATE INDEX assets_character_set_idx
        ON assets(character_parent_id, character_position)
    """,
)

_SCHEMA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE migrations (
        version       INTEGER PRIMARY KEY,
        name          TEXT NOT NULL,
        applied_at    TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE jobs (
        job_id             TEXT PRIMARY KEY,
        tool_id            TEXT NOT NULL,
        capability         TEXT NOT NULL,
        connector_id       TEXT NOT NULL,
        connector_kind     TEXT NOT NULL
                           CHECK (connector_kind IN ('local','remote','api','browser')),
        media_type         TEXT NOT NULL
                           CHECK (media_type IN ('image','video')),
        state              TEXT NOT NULL
                           CHECK (state IN (
                             'queued','submitted','running','fetching',
                             'completed','failed','cancelled'
                           )),
        external_id        TEXT,
        request_json       TEXT NOT NULL,
        result_json        TEXT,
        created_at         TEXT NOT NULL,
        updated_at         TEXT NOT NULL,
        completed_at       TEXT,
        error_code         TEXT,
        error_message      TEXT,
        parent_job_id      TEXT REFERENCES jobs(job_id) ON DELETE SET NULL,
        privacy            TEXT NOT NULL DEFAULT 'private'
                           CHECK (privacy = 'private'),
        offbox_consent_at  TEXT,
        estimated_cost     TEXT,
        settled_cost       TEXT,
        currency           TEXT,
        cancel_requested   INTEGER NOT NULL DEFAULT 0 CHECK (cancel_requested IN (0,1)),
        import_key         TEXT UNIQUE
    )
    """,
    """
    CREATE INDEX jobs_state_idx
        ON jobs(state, created_at)
    """,
    """
    CREATE INDEX jobs_gallery_idx
        ON jobs(media_type, state, created_at DESC)
    """,
    """
    CREATE INDEX jobs_connector_external_idx
        ON jobs(connector_id, external_id)
    """,
    """
    CREATE TABLE artifacts (
        artifact_id       TEXT PRIMARY KEY,
        job_id            TEXT NOT NULL REFERENCES jobs(job_id) ON DELETE CASCADE,
        media_type        TEXT NOT NULL CHECK (media_type IN ('image','video')),
        mime_type         TEXT NOT NULL,
        byte_size         INTEGER NOT NULL CHECK (byte_size >= 0),
        width             INTEGER,
        height            INTEGER,
        duration_ms       INTEGER,
        storage           TEXT NOT NULL
                          CHECK (storage IN ('owned','legacy_reference')),
        relative_path     TEXT,
        legacy_path       TEXT,
        sha256            TEXT,
        created_at        TEXT NOT NULL,
        ordinal           INTEGER NOT NULL DEFAULT 0 CHECK (ordinal >= 0),
        CHECK (
          (storage = 'owned' AND relative_path IS NOT NULL AND legacy_path IS NULL)
          OR
          (storage = 'legacy_reference' AND relative_path IS NULL AND legacy_path IS NOT NULL)
        ),
        UNIQUE(job_id, ordinal)
    )
    """,
    """
    CREATE INDEX artifacts_job_idx
        ON artifacts(job_id, ordinal)
    """,
    """
    CREATE TABLE assets (
        asset_id          TEXT PRIMARY KEY,
        kind              TEXT NOT NULL CHECK (kind IN ('character','pose','outfit')),
        display_name      TEXT NOT NULL CHECK (length(display_name) BETWEEN 1 AND 60),
        relative_path     TEXT NOT NULL UNIQUE,
        mime_type         TEXT NOT NULL,
        byte_size         INTEGER NOT NULL CHECK (byte_size >= 0),
        sha256            TEXT NOT NULL,
        source_job_id     TEXT REFERENCES jobs(job_id) ON DELETE SET NULL,
        legacy_import_key TEXT UNIQUE,
        created_at        TEXT NOT NULL,
        updated_at        TEXT NOT NULL
    )
    """,
    """
    CREATE INDEX assets_kind_name_idx
        ON assets(kind, display_name COLLATE NOCASE)
    """,
    """
    CREATE TABLE presets (
        preset_id          TEXT PRIMARY KEY,
        name               TEXT NOT NULL COLLATE NOCASE UNIQUE
                           CHECK (length(name) BETWEEN 1 AND 80),
        prompt             TEXT NOT NULL CHECK (length(prompt) <= 6000),
        created_at         TEXT NOT NULL,
        updated_at         TEXT NOT NULL,
        legacy_import_key  TEXT UNIQUE
    )
    """,
    """
    CREATE TABLE connector_health (
        connector_id      TEXT PRIMARY KEY,
        state             TEXT NOT NULL
                          CHECK (state IN ('active','down','disabled','not_set_up')),
        detail_code       TEXT,
        checked_at        TEXT,
        latency_ms        INTEGER
    )
    """,
    """
    CREATE TABLE import_runs (
        import_id         TEXT PRIMARY KEY,
        legacy_root_hash  TEXT NOT NULL,
        started_at        TEXT NOT NULL,
        completed_at      TEXT,
        dry_run           INTEGER NOT NULL CHECK (dry_run IN (0,1)),
        jobs_seen         INTEGER NOT NULL DEFAULT 0,
        jobs_imported     INTEGER NOT NULL DEFAULT 0,
        assets_seen       INTEGER NOT NULL DEFAULT 0,
        assets_imported   INTEGER NOT NULL DEFAULT 0,
        presets_seen      INTEGER NOT NULL DEFAULT 0,
        presets_imported  INTEGER NOT NULL DEFAULT 0
    )
    """,
)

#: The reference card standards: the layouts a card may use.
_CARD_STANDARDS_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE card_standards (
        standard_id  TEXT PRIMARY KEY,
        name         TEXT NOT NULL UNIQUE
                     CHECK (length(name) BETWEEN 1 AND 60),
        layout       TEXT NOT NULL CHECK (layout IN ('2x2','3x3')),
        mode         TEXT NOT NULL CHECK (mode IN ('per_pose','single')),
        background   TEXT NOT NULL CHECK (length(background) <= 600),
        cells_json   TEXT NOT NULL,
        created_at   TEXT NOT NULL,
        updated_at   TEXT NOT NULL
    )
    """,
    """
    INSERT INTO card_standards (
        standard_id, name, layout, mode, background, cells_json,
        created_at, updated_at
    ) VALUES (
        'std-2x2',
        'Standard 2×2',
        '2x2',
        'per_pose',
        'Plain light grey studio background, even soft light. Same person, same face, same hair and same clothing as the reference picture. Photorealistic.',
        '[{"label": "Front", "prompt": "Full body, facing the camera, standing straight, arms relaxed"},{"label": "Three-quarter", "prompt": "Full body, turned 45 degrees to the left, standing"},{"label": "Profile", "prompt": "Full body, side profile facing left, standing"},{"label": "Back", "prompt": "Full body, seen from behind, standing"}]',
        datetime('now'),
        datetime('now')
    )
    """,
    """
    INSERT INTO card_standards (
        standard_id, name, layout, mode, background, cells_json,
        created_at, updated_at
    ) VALUES (
        'std-3x3',
        'Standard 3×3',
        '3x3',
        'per_pose',
        'Plain light grey studio background, even soft light. Same person, same face, same hair and same clothing as the reference picture. Photorealistic.',
        '[{"label": "Front", "prompt": "Full body, facing the camera, standing straight, arms relaxed"},{"label": "Three-quarter", "prompt": "Full body, turned 45 degrees to the left, standing"},{"label": "Profile", "prompt": "Full body, side profile facing left, standing"},{"label": "Back", "prompt": "Full body, seen from behind, standing"},{"label": "Three-quarter right", "prompt": "Full body, turned 45 degrees to the right, standing"},{"label": "Profile right", "prompt": "Full body, side profile facing right, standing"},{"label": "Face close-up", "prompt": "Head and shoulders, facing the camera, neutral expression"},{"label": "Sitting", "prompt": "Full body, sitting on a simple stool, facing the camera"},{"label": "Walking", "prompt": "Full body, mid-stride walking toward the camera"}]',
        datetime('now'),
        datetime('now')
    )
    """,
)

#: The operator's preferences: one JSON value per key.
_PREFERENCES_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE preferences (
        key         TEXT PRIMARY KEY CHECK (length(key) BETWEEN 1 AND 60),
        value_json  TEXT NOT NULL,
        updated_at  TEXT NOT NULL
    )
    """,
)

#: The reference videos: the motion clips kept for the animation work.
#: The assets table is left alone: a clip is not a picture.
_REFERENCE_VIDEOS_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE reference_videos (
        video_id       TEXT PRIMARY KEY,
        display_name   TEXT NOT NULL CHECK(length(display_name) BETWEEN 1 AND 60),
        relative_path  TEXT NOT NULL UNIQUE,
        poster_path    TEXT,
        mime_type      TEXT NOT NULL,
        byte_size      INTEGER NOT NULL CHECK(byte_size >= 0),
        sha256         TEXT NOT NULL,
        duration_ms    INTEGER,
        width          INTEGER,
        height         INTEGER,
        source_url     TEXT,
        created_at     TEXT NOT NULL,
        updated_at     TEXT NOT NULL
    )
    """,
)

#: The queue: the place of every waiting local job, the card block it
#: belongs to, and the moment the local lane started it.
_QUEUE_STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE jobs ADD COLUMN queue_seq INTEGER",
    "ALTER TABLE jobs ADD COLUMN queue_group_id TEXT",
    "ALTER TABLE jobs ADD COLUMN queue_group_order INTEGER",
    "ALTER TABLE jobs ADD COLUMN started_at TEXT",
    """
    CREATE INDEX jobs_queue_idx
        ON jobs(connector_kind, state, queue_seq)
    """,
    """
    CREATE INDEX jobs_queue_group_idx
        ON jobs(queue_group_id, queue_group_order)
    """,
    # The jobs that may still run again are put back in the queue, in the
    # order they were made. The rows that can never run here (a remote
    # service, an import, a finished picture) keep a null place.
    """
    UPDATE jobs
       SET queue_seq = (
           SELECT COUNT(*) + 1
             FROM jobs AS earlier
            WHERE earlier.connector_kind = 'local'
              AND earlier.state IN ('queued','submitted','running','fetching')
              AND (
                    earlier.created_at < jobs.created_at
                 OR (earlier.created_at = jobs.created_at AND earlier.job_id < jobs.job_id)
              )
       )
     WHERE connector_kind = 'local'
       AND state IN ('queued','submitted','running','fetching')
       AND queue_seq IS NULL
    """,
)

#: The fourth library: the places and backgrounds.
#: SQLite cannot change the CHECK of a table that is already there, so the
#: assets table is built again under a new name, every row is carried over
#: by name, the old table is dropped and the new one takes its place. The
#: index on (kind, name) is made again afterwards, the same way it was.
_LOCATION_KIND_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE assets_new (
        asset_id          TEXT PRIMARY KEY,
        kind              TEXT NOT NULL CHECK (kind IN ('character','pose','outfit','location')),
        display_name      TEXT NOT NULL CHECK (length(display_name) BETWEEN 1 AND 60),
        relative_path     TEXT NOT NULL UNIQUE,
        mime_type         TEXT NOT NULL,
        byte_size         INTEGER NOT NULL CHECK (byte_size >= 0),
        sha256            TEXT NOT NULL,
        source_job_id     TEXT REFERENCES jobs(job_id) ON DELETE SET NULL,
        legacy_import_key TEXT UNIQUE,
        created_at        TEXT NOT NULL,
        updated_at        TEXT NOT NULL
    )
    """,
    """
    INSERT INTO assets_new (
        asset_id, kind, display_name, relative_path, mime_type, byte_size,
        sha256, source_job_id, legacy_import_key, created_at, updated_at
    )
    SELECT
        asset_id, kind, display_name, relative_path, mime_type, byte_size,
        sha256, source_job_id, legacy_import_key, created_at, updated_at
    FROM assets
    """,
    "DROP TABLE assets",
    "ALTER TABLE assets_new RENAME TO assets",
    """
    CREATE INDEX assets_kind_name_idx
        ON assets(kind, display_name COLLATE NOCASE)
    """,
)

#: The LoRA library: the operator's own LoRAs. The file itself lives in
#: ComfyUI's models/loras folder, under the studio-mac subfolder; the row
#: here says which file it is, which model it belongs to, how hard it
#: pushes and the words that switch it on.
_LORA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE loras (
        lora_id          TEXT PRIMARY KEY,
        name             TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 60),
        file_name        TEXT NOT NULL UNIQUE,
        family_id        TEXT NOT NULL,
        size_bytes       INTEGER NOT NULL CHECK (size_bytes >= 0),
        sha256           TEXT NOT NULL,
        trigger_words    TEXT,
        default_strength REAL NOT NULL DEFAULT 1.0
                         CHECK (default_strength >= 0.0 AND default_strength <= 2.0),
        created_at       TEXT NOT NULL
    )
    """,
    """
    CREATE INDEX loras_family_name_idx
        ON loras(family_id, name COLLATE NOCASE)
    """,
)

#: The pose library: one entry for one pose job. A picture that was
#: made twice by the older build keeps its picture, but only the older
#: one of the pair keeps the job as its parent, so that the rule below
#: can be made.
_POSE_UNIQUENESS_STATEMENTS: tuple[str, ...] = (
    """
    UPDATE assets
       SET source_job_id = NULL
     WHERE kind = 'pose'
       AND source_job_id IS NOT NULL
       AND EXISTS (
            SELECT 1 FROM assets AS older
             WHERE older.kind = assets.kind
               AND older.source_job_id = assets.source_job_id
               AND (
                    older.created_at < assets.created_at
                 OR (older.created_at = assets.created_at
                     AND older.asset_id < assets.asset_id)
               )
       )
    """,
    """
    CREATE UNIQUE INDEX assets_pose_source_idx
        ON assets(kind, source_job_id)
        WHERE kind = 'pose' AND source_job_id IS NOT NULL
    """,
)

#: The prompt covers: the picture that stands for a saved prompt, and the
#: sweep that makes them. The two columns of the presets table are empty
#: until a picture is made, and the run table holds the sweep: the
#: prompts it is making pictures for, the ones it could not make, and
#: whether it was running when the Mac stopped.
_PROMPT_COVER_STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE presets ADD COLUMN cover_job_id TEXT",
    "ALTER TABLE presets ADD COLUMN cover_artifact_id TEXT",
    """
    CREATE TABLE prompt_cover_runs (
        run_id         TEXT PRIMARY KEY,
        state          TEXT NOT NULL
                       CHECK (state IN ('running','stopped','finished')),
        targets_json   TEXT NOT NULL,
        failed_json    TEXT NOT NULL,
        created_at     TEXT NOT NULL,
        updated_at     TEXT NOT NULL
    )
    """,
)

#: The pictures of the things the operator keeps in words: the poses in
#: words and the expressions. The saved prompts keep their picture in the
#: two columns of the presets table; these two live in the preferences,
#: so their picture is kept here, one row for each thing. The sweep of
#: the pictures gets a table of its own, and the old one is carried over
#: as it is: the targets of the old table are the ids of saved prompts,
#: and a plain id is still a saved prompt.
_COVER_KINDS_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE cover_links (
        kind          TEXT NOT NULL
                      CHECK (kind IN ('word_pose','expression')),
        item_id       TEXT NOT NULL,
        job_id        TEXT NOT NULL,
        artifact_id   TEXT NOT NULL,
        created_at    TEXT NOT NULL,
        updated_at    TEXT NOT NULL,
        PRIMARY KEY (kind, item_id)
    )
    """,
    """
    CREATE TABLE cover_runs (
        run_id         TEXT PRIMARY KEY,
        state          TEXT NOT NULL
                       CHECK (state IN ('running','stopped','finished')),
        targets_json   TEXT NOT NULL,
        failed_json    TEXT NOT NULL,
        created_at     TEXT NOT NULL,
        updated_at     TEXT NOT NULL
    )
    """,
    """
    INSERT INTO cover_runs (
        run_id, state, targets_json, failed_json, created_at, updated_at
    )
    SELECT run_id, state, targets_json, failed_json, created_at, updated_at
      FROM prompt_cover_runs
    """,
    "DROP TABLE prompt_cover_runs",
)


#: The typed video work: the requests a service was given, the money that
#: was reserved for them and the events that say what happened. The money
#: is counted in ticks, and the events are append-only: the two triggers
#: refuse to change an event or to take one away.
_TYPED_VIDEO_COST_AUDIT_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE provider_requests (
        request_id          TEXT PRIMARY KEY,
        job_id              TEXT NOT NULL,
        provider            TEXT NOT NULL,
        operation           TEXT NOT NULL,
        model               TEXT NOT NULL,
        provider_request_id TEXT,
        submitted_at        TEXT NOT NULL,
        last_polled_at      TEXT,
        completed_at        TEXT,
        status              TEXT NOT NULL CHECK (
            status IN ('submitting','submitted','running','completed','failed','cancelled')
        ),
        error_code          TEXT,
        UNIQUE(provider, provider_request_id)
    )
    """,
    """
    CREATE INDEX provider_requests_job_idx
        ON provider_requests(job_id, submitted_at)
    """,
    """
    CREATE TABLE cost_ledger (
        ledger_id       TEXT PRIMARY KEY,
        job_id          TEXT NOT NULL UNIQUE,
        provider        TEXT NOT NULL,
        operation       TEXT NOT NULL,
        month_key       TEXT NOT NULL,
        timezone        TEXT NOT NULL,
        estimated_ticks INTEGER NOT NULL CHECK (estimated_ticks >= 0),
        reserved_ticks  INTEGER NOT NULL CHECK (reserved_ticks >= 0),
        settled_ticks   INTEGER CHECK (settled_ticks IS NULL OR settled_ticks >= 0),
        state           TEXT NOT NULL CHECK (
            state IN ('reserved','reconciled','released')
        ),
        reserved_at     TEXT NOT NULL,
        updated_at      TEXT NOT NULL,
        settled_at      TEXT
    )
    """,
    """
    CREATE INDEX cost_ledger_month_idx
        ON cost_ledger(month_key, provider, state)
    """,
    """
    CREATE TABLE audit_events (
        event_id             TEXT PRIMARY KEY,
        occurred_at          TEXT NOT NULL,
        actor_os_user        TEXT NOT NULL,
        studio_session_id    TEXT NOT NULL,
        action               TEXT NOT NULL,
        job_id               TEXT NOT NULL,
        provider             TEXT NOT NULL,
        operation            TEXT NOT NULL,
        model                 TEXT NOT NULL,
        provider_request_id  TEXT,
        consent              INTEGER NOT NULL CHECK (consent IN (0,1)),
        estimated_cost_ticks INTEGER,
        settled_cost_ticks   INTEGER,
        prompt_sha256        TEXT NOT NULL,
        input_sha256_json    TEXT NOT NULL,
        output_sha256_json   TEXT NOT NULL
    )
    """,
    """
    CREATE INDEX audit_events_job_idx
        ON audit_events(job_id, occurred_at)
    """,
    """
    CREATE TRIGGER audit_events_no_update
    BEFORE UPDATE ON audit_events
    BEGIN
        SELECT RAISE(ABORT, 'audit events are append-only');
    END
    """,
    """
    CREATE TRIGGER audit_events_no_delete
    BEFORE DELETE ON audit_events
    BEGIN
        SELECT RAISE(ABORT, 'audit events are append-only');
    END
    """,
)

#: The audit log is an optional organisation feature.  Existing events are
#: deliberately removed when this change arrives; a fresh opt-in starts fresh.
_AUDIT_LOG_OPT_IN_STATEMENTS: tuple[str, ...] = (
    "DROP TRIGGER audit_events_no_delete",
    "DELETE FROM audit_events",
)

#: A saved prompt may say where it came from. The table is rebuilt because
#: SQLite cannot widen the old name check in place. One copied old-studio
#: name is longer than 80 characters, and its original name is kept.
_PROMPT_NOTE_STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE presets RENAME TO presets_before_prompt_notes",
    """
    CREATE TABLE presets (
        preset_id          TEXT PRIMARY KEY,
        name               TEXT NOT NULL COLLATE NOCASE UNIQUE
                           CHECK (length(name) BETWEEN 1 AND 120),
        prompt             TEXT NOT NULL CHECK (length(prompt) <= 6000),
        created_at         TEXT NOT NULL,
        updated_at         TEXT NOT NULL,
        legacy_import_key  TEXT UNIQUE,
        cover_job_id       TEXT,
        cover_artifact_id  TEXT,
        note               TEXT
    )
    """,
    """
    INSERT INTO presets (
        preset_id, name, prompt, created_at, updated_at, legacy_import_key,
        cover_job_id, cover_artifact_id, note
    )
    SELECT
        preset_id, name, prompt, created_at, updated_at, legacy_import_key,
        cover_job_id, cover_artifact_id, NULL
    FROM presets_before_prompt_notes
    """,
    "DROP TABLE presets_before_prompt_notes",
)

#: What a saved prompt makes: a picture or a clip. The column is added
#: to the table that is already there, so every row keeps its words. A
#: prompt of the older build is a picture until it says otherwise.
_PROMPT_KIND_STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE presets ADD COLUMN kind TEXT NOT NULL DEFAULT 'picture'"
    " CHECK (kind IN ('picture','video'))",
)

#: A sound of its own: the third kind of media. The jobs table and the
#: artifacts table knew two of them for a long time, and SQLite cannot
#: widen the CHECK of a table that is already there. Both tables are
#: built again under new names, every row is carried over by name, the
#: old tables are dropped and the new ones take their place. The indexes
#: are made again afterwards, the same way they were.
#:
#: This migration runs with the foreign keys off: a table that is dropped
#: while the keys are on takes its rows with it, and the rows of the
#: artifacts would go with the jobs.
_AUDIO_MEDIA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE jobs_new (
        job_id             TEXT PRIMARY KEY,
        tool_id            TEXT NOT NULL,
        capability         TEXT NOT NULL,
        connector_id       TEXT NOT NULL,
        connector_kind     TEXT NOT NULL
                           CHECK (connector_kind IN ('local','remote','api','browser')),
        media_type         TEXT NOT NULL
                           CHECK (media_type IN ('image','video','audio')),
        state              TEXT NOT NULL
                           CHECK (state IN (
                             'queued','submitted','running','fetching',
                             'completed','failed','cancelled'
                           )),
        external_id        TEXT,
        request_json       TEXT NOT NULL,
        result_json        TEXT,
        created_at         TEXT NOT NULL,
        updated_at         TEXT NOT NULL,
        completed_at       TEXT,
        error_code         TEXT,
        error_message      TEXT,
        parent_job_id      TEXT REFERENCES jobs(job_id) ON DELETE SET NULL,
        privacy            TEXT NOT NULL DEFAULT 'private'
                           CHECK (privacy = 'private'),
        offbox_consent_at  TEXT,
        estimated_cost     TEXT,
        settled_cost       TEXT,
        currency           TEXT,
        cancel_requested   INTEGER NOT NULL DEFAULT 0 CHECK (cancel_requested IN (0,1)),
        import_key         TEXT UNIQUE,
        queue_seq          INTEGER,
        queue_group_id     TEXT,
        queue_group_order  INTEGER,
        started_at         TEXT
    )
    """,
    """
    INSERT INTO jobs_new (
        job_id, tool_id, capability, connector_id, connector_kind, media_type,
        state, external_id, request_json, result_json, created_at, updated_at,
        completed_at, error_code, error_message, parent_job_id, privacy,
        offbox_consent_at, estimated_cost, settled_cost, currency,
        cancel_requested, import_key, queue_seq, queue_group_id,
        queue_group_order, started_at
    )
    SELECT
        job_id, tool_id, capability, connector_id, connector_kind, media_type,
        state, external_id, request_json, result_json, created_at, updated_at,
        completed_at, error_code, error_message, parent_job_id, privacy,
        offbox_consent_at, estimated_cost, settled_cost, currency,
        cancel_requested, import_key, queue_seq, queue_group_id,
        queue_group_order, started_at
    FROM jobs
    """,
    "DROP TABLE jobs",
    "ALTER TABLE jobs_new RENAME TO jobs",
    """
    CREATE INDEX jobs_state_idx
        ON jobs(state, created_at)
    """,
    """
    CREATE INDEX jobs_gallery_idx
        ON jobs(media_type, state, created_at DESC)
    """,
    """
    CREATE INDEX jobs_connector_external_idx
        ON jobs(connector_id, external_id)
    """,
    """
    CREATE INDEX jobs_queue_idx
        ON jobs(connector_kind, state, queue_seq)
    """,
    """
    CREATE INDEX jobs_queue_group_idx
        ON jobs(queue_group_id, queue_group_order)
    """,
    """
    CREATE TABLE artifacts_new (
        artifact_id       TEXT PRIMARY KEY,
        job_id            TEXT NOT NULL REFERENCES jobs(job_id) ON DELETE CASCADE,
        media_type        TEXT NOT NULL CHECK (media_type IN ('image','video','audio')),
        mime_type         TEXT NOT NULL,
        byte_size         INTEGER NOT NULL CHECK (byte_size >= 0),
        width             INTEGER,
        height            INTEGER,
        duration_ms       INTEGER,
        storage           TEXT NOT NULL
                          CHECK (storage IN ('owned','legacy_reference')),
        relative_path     TEXT,
        legacy_path       TEXT,
        sha256            TEXT,
        created_at        TEXT NOT NULL,
        ordinal           INTEGER NOT NULL DEFAULT 0 CHECK (ordinal >= 0),
        CHECK (
          (storage = 'owned' AND relative_path IS NOT NULL AND legacy_path IS NULL)
          OR
          (storage = 'legacy_reference' AND relative_path IS NULL AND legacy_path IS NOT NULL)
        ),
        UNIQUE(job_id, ordinal)
    )
    """,
    """
    INSERT INTO artifacts_new (
        artifact_id, job_id, media_type, mime_type, byte_size, width, height,
        duration_ms, storage, relative_path, legacy_path, sha256, created_at,
        ordinal
    )
    SELECT
        artifact_id, job_id, media_type, mime_type, byte_size, width, height,
        duration_ms, storage, relative_path, legacy_path, sha256, created_at,
        ordinal
    FROM artifacts
    """,
    "DROP TABLE artifacts",
    "ALTER TABLE artifacts_new RENAME TO artifacts",
    """
    CREATE INDEX artifacts_job_idx
        ON artifacts(job_id, ordinal)
    """,
)


#: Words are kept as artifacts of their own: the transcript of a sound is
#: a text file of the job, and the table of the artifacts has to be able
#: to say so.
#:
#: Only the table of the artifacts is made again here. The keys stay on:
#: the table that is dropped is the one that points at the jobs, and the
#: rows that go with it are the rows of that table alone.
_TEXT_MEDIA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE artifacts_new (
        artifact_id       TEXT PRIMARY KEY,
        job_id            TEXT NOT NULL REFERENCES jobs(job_id) ON DELETE CASCADE,
        media_type        TEXT NOT NULL CHECK (media_type IN ('image','video','audio','text')),
        mime_type         TEXT NOT NULL,
        byte_size         INTEGER NOT NULL CHECK (byte_size >= 0),
        width             INTEGER,
        height            INTEGER,
        duration_ms       INTEGER,
        storage           TEXT NOT NULL
                          CHECK (storage IN ('owned','legacy_reference')),
        relative_path     TEXT,
        legacy_path       TEXT,
        sha256            TEXT,
        created_at        TEXT NOT NULL,
        ordinal           INTEGER NOT NULL DEFAULT 0 CHECK (ordinal >= 0),
        CHECK (
          (storage = 'owned' AND relative_path IS NOT NULL AND legacy_path IS NULL)
          OR
          (storage = 'legacy_reference' AND relative_path IS NULL AND legacy_path IS NOT NULL)
        ),
        UNIQUE(job_id, ordinal)
    )
    """,
    """
    INSERT INTO artifacts_new (
        artifact_id, job_id, media_type, mime_type, byte_size, width, height,
        duration_ms, storage, relative_path, legacy_path, sha256, created_at,
        ordinal
    )
    SELECT
        artifact_id, job_id, media_type, mime_type, byte_size, width, height,
        duration_ms, storage, relative_path, legacy_path, sha256, created_at,
        ordinal
    FROM artifacts
    """,
    "DROP TABLE artifacts",
    "ALTER TABLE artifacts_new RENAME TO artifacts",
    """
    CREATE INDEX artifacts_job_idx
        ON artifacts(job_id, ordinal)
    """,
)


#: Every migration, in the order it is applied. Each one runs once.
MIGRATIONS: tuple[tuple[int, str, tuple[str, ...]], ...] = (
    (1, _MIGRATION_ONE_NAME, _SCHEMA_STATEMENTS),
    (2, _MIGRATION_TWO_NAME, _CARD_STANDARDS_STATEMENTS),
    (3, _MIGRATION_THREE_NAME, _PREFERENCES_STATEMENTS),
    (4, _MIGRATION_FOUR_NAME, _REFERENCE_VIDEOS_STATEMENTS),
    (5, _MIGRATION_FIVE_NAME, _QUEUE_STATEMENTS),
    (6, _MIGRATION_SIX_NAME, _LOCATION_KIND_STATEMENTS),
    (7, _MIGRATION_SEVEN_NAME, _LORA_STATEMENTS),
    (8, _MIGRATION_EIGHT_NAME, _POSE_UNIQUENESS_STATEMENTS),
    (9, _MIGRATION_NINE_NAME, _PROMPT_COVER_STATEMENTS),
    (10, _MIGRATION_TEN_NAME, _COVER_KINDS_STATEMENTS),
    (11, _MIGRATION_ELEVEN_NAME, _TYPED_VIDEO_COST_AUDIT_STATEMENTS),
    (12, _MIGRATION_TWELVE_NAME, _AUDIT_LOG_OPT_IN_STATEMENTS),
    (13, _MIGRATION_THIRTEEN_NAME, _PROMPT_NOTE_STATEMENTS),
    (14, _MIGRATION_FOURTEEN_NAME, _PROMPT_KIND_STATEMENTS),
    (15, _MIGRATION_FIFTEEN_NAME, _AUDIO_MEDIA_STATEMENTS),
    (16, _MIGRATION_SIXTEEN_NAME, _TEXT_MEDIA_STATEMENTS),
    (17, _MIGRATION_SEVENTEEN_NAME, _JOB_PRIVATE_STATEMENTS),
    (18, _MIGRATION_EIGHTEEN_NAME, _PRESET_SHOW_CHIP_STATEMENTS),
    (19, _MIGRATION_NINETEEN_NAME, _RECIPES_STATEMENTS),
    (20, _MIGRATION_TWENTY_NAME, _DROP_AUDIT_LOG_STATEMENTS),
    (21, _MIGRATION_TWENTY_ONE_NAME, _CHARACTER_SET_STATEMENTS),
)

#: The migrations that must run with the foreign keys off. They rebuild a
#: table that other tables point at, and a table that is dropped while the
#: keys are on takes its rows with it.
_FOREIGN_KEY_OFF_MIGRATIONS = frozenset({_MIGRATION_FIFTEEN_NAME})


def utc_now() -> datetime:
    """The clock every repository and the runner share."""

    return datetime.now(timezone.utc)


def connect(settings: Settings) -> sqlite3.Connection:
    """Open the database with the pragmas the product relies on."""

    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        str(settings.db_path),
        check_same_thread=False,
        isolation_level=None,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


def _applied(conn: sqlite3.Connection, version: int) -> bool:
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'migrations'"
    ).fetchone()
    if row is None:
        return False
    found = conn.execute(
        "SELECT version FROM migrations WHERE version = ?", (version,)
    ).fetchone()
    return found is not None


def migrate(conn: sqlite3.Connection) -> None:
    """Apply every migration that has not been applied yet, in order.

    A database written by an older build keeps its migrations: only the
    ones it has never seen are applied, one version at a time.

    A migration that rebuilds a table that other tables point at runs
    with the foreign keys off: the keys are a promise the tables make to
    each other, and a table that is dropped while the promise is kept
    takes its rows with it.
    """

    for version, name, statements in MIGRATIONS:
        if _applied(conn, version):
            continue
        keys_off = name in _FOREIGN_KEY_OFF_MIGRATIONS
        if keys_off:
            # The pragma is a no-op inside a transaction, so it is set
            # before the transaction begins and put back after it ends.
            conn.execute("PRAGMA foreign_keys = OFF")
            conn.execute("PRAGMA legacy_alter_table = ON")
        try:
            with transaction(conn):
                for statement in statements:
                    conn.execute(statement)
                conn.execute(
                    "INSERT INTO migrations (version, name, applied_at) VALUES (?, ?, ?)",
                    (version, name, utc_now().isoformat()),
                )
        finally:
            if keys_off:
                conn.execute("PRAGMA legacy_alter_table = OFF")
                conn.execute("PRAGMA foreign_keys = ON")


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Run a block inside one immediate transaction."""

    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    else:
        conn.execute("COMMIT")
