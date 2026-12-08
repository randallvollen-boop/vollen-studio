"""The operator chooses which prompts and starters show as chips."""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap

import pytest

from studio_mac import db as db_module
from studio_mac import examples
from studio_mac.db import connect, migrate

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


def test_existing_prompts_show_as_chips_after_migration(settings, monkeypatch) -> None:
    conn = connect(settings)
    try:
        monkeypatch.setattr(db_module, "MIGRATIONS", db_module.MIGRATIONS[:17])
        migrate(conn)
        conn.execute(
            "INSERT INTO presets (preset_id, name, prompt, created_at, updated_at)"
            " VALUES ('p1', 'Old one', 'words', '2026-01-01T00:00:00+00:00',"
            " '2026-01-01T00:00:00+00:00')"
        )
        monkeypatch.undo()
        migrate(conn)
        row = conn.execute("SELECT show_chip FROM presets WHERE preset_id = 'p1'").fetchone()
        assert row[0] == 1
    finally:
        conn.close()


def test_the_flag_is_public_and_changes_through_the_update_route(client) -> None:
    made = client.post("/api/presets", json={"name": "Dolly", "prompt": "slow push", "kind": "video"})
    assert made.status_code == 201
    assert made.json()["show_chip"] is True
    preset_id = made.json()["preset_id"]

    off = client.patch(
        f"/api/presets/{preset_id}",
        json={"name": "Dolly", "prompt": "slow push", "kind": "video", "show_chip": False},
    )
    assert off.status_code == 200
    assert off.json()["show_chip"] is False

    # An edit that does not name the flag keeps it.
    renamed = client.patch(f"/api/presets/{preset_id}", json={"name": "Dolly in", "prompt": "slow push"})
    assert renamed.json()["show_chip"] is False
    listed = {item["preset_id"]: item for item in client.get("/api/presets").json()["items"]}
    assert listed[preset_id]["show_chip"] is False


def test_a_starter_copy_is_a_video_prompt_shown_as_a_chip(client) -> None:
    if not examples.OLD_STUDIO_FILE.is_file():
        pytest.skip("the old-studio starters are not in this build")

    starter = client.get("/api/starters").json()["items"]
    video = [item for item in starter if item["kind"] == "video"]
    assert video
    copy = client.post(
        "/api/presets",
        json={"name": video[0]["name"] + " (copy)", "prompt": video[0]["prompt"], "kind": "video"},
    )
    assert copy.status_code == 201
    assert copy.json()["kind"] == "video"
    assert copy.json()["show_chip"] is True
    assert copy.json()["prompt"] == video[0]["prompt"]


def test_hidden_starters_round_trip_through_preferences(client) -> None:
    assert client.get("/api/preferences").json()["hidden_starters"] == []
    answer = client.patch("/api/preferences", json={"hidden_starters": ["Orbit", " Orbit ", "Zoom"]})
    assert answer.status_code == 200
    assert answer.json()["hidden_starters"] == ["Orbit", "Zoom"]
    assert client.get("/api/preferences").json()["hidden_starters"] == ["Orbit", "Zoom"]
    # Another change leaves the hidden starters alone.
    client.patch("/api/preferences", json={"tutorial": {"done": True}})
    assert client.get("/api/preferences").json()["hidden_starters"] == ["Orbit", "Zoom"]
    # Showing them all again.
    assert client.patch("/api/preferences", json={"hidden_starters": []}).json()["hidden_starters"] == []


def _node(assertions: str) -> None:
    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const context = {window: {StudioMac: {ui: {}, state: {}, screens: {}}}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        vm.runInNewContext(fs.readFileSync(process.argv[2], 'utf8'), context);
        const animate = context.window.StudioMac.animate;
        const names = (list) => JSON.stringify(list.map((item) => item.name));
        """
    ) + textwrap.dedent(assertions)
    subprocess.run(
        ["node", "-e", script, str(WEB / "styles.js"), str(WEB / "animate.js")],
        check=True,
        text=True,
        capture_output=True,
    )


def test_both_rows_show_only_what_is_turned_on() -> None:
    _node(
        """
        const saved = [{name: 'A'}, {name: 'B', show_chip: false}, {name: 'C', show_chip: true}];
        assert.equal(names(animate.shownPresets(saved)), '["A","C"]');
        assert.equal(animate.shownPresets(null).length, 0);
        const starters = [{name: 'Orbit'}, {name: 'Zoom'}, {name: 'Pan'}];
        assert.equal(names(animate.shownStarters(starters, ['Zoom'])), '["Orbit","Pan"]');
        assert.equal(names(animate.shownStarters(starters, null)), '["Orbit","Zoom","Pan"]');
        assert.equal(JSON.stringify(animate.toggledNames(['Zoom'], 'Orbit', true)), '["Zoom","Orbit"]');
        assert.equal(JSON.stringify(animate.toggledNames(['Zoom', 'Orbit'], 'Zoom', false)), '["Orbit"]');
        assert.equal(JSON.stringify(animate.toggledNames(['Zoom'], 'Zoom', true)), '["Zoom"]');
        """
    )
