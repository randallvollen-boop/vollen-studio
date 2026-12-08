"""Preferences: shipped defaults, saving, and a damaged value."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from studio_mac.app import create_app
from studio_mac.models import ConnectorKind, JobState, MediaType
from studio_mac.repositories import JobRecord

#: The header every change carries.
HEAD = {"X-Studio-Request": "1"}

#: The expressions a fresh install starts with.
SHIPPED_EXPRESSIONS = [
    {"id": "neutral", "label": "Neutral",
     "phrase": "a calm, neutral expression with relaxed features"},
    {"id": "soft-smile", "label": "Soft smile",
     "phrase": "a soft, closed-mouth smile with relaxed eyes"},
    {"id": "smile", "label": "Smile",
     "phrase": "a warm, natural smile showing a little of the teeth"},
    {"id": "laugh", "label": "Laughing",
     "phrase": "laughing openly, eyes creased with real amusement"},
    {"id": "serious", "label": "Serious",
     "phrase": "a serious, composed expression, lips relaxed and closed"},
    {"id": "confident", "label": "Confident",
     "phrase": "a confident, self-assured look, chin slightly raised"},
    {"id": "thoughtful", "label": "Thoughtful",
     "phrase": "a thoughtful, faraway look, gaze resting just past the camera"},
    {"id": "surprised", "label": "Surprised",
     "phrase": "a surprised look, eyebrows raised and lips slightly parted"},
    {"id": "playful", "label": "Playful",
     "phrase": "a playful, teasing half smile with one eyebrow slightly raised"},
    {"id": "sad", "label": "Sad",
     "phrase": "a quietly sad expression, eyes lowered"},
    {"id": "wink", "label": "Winking",
     "phrase": "winking with a small smile"},
    {"id": "sultry", "label": "Sultry",
     "phrase": "a sultry, half-lidded gaze with a faint smile"},
]

#: The poses a fresh install starts with, in words.
SHIPPED_WORD_POSES = [
    {"id": "standing", "label": "Standing",
     "phrase": "standing upright, weight on one leg, arms relaxed at the sides"},
    {"id": "walking", "label": "Walking",
     "phrase": "walking toward the camera mid-stride, arms swinging naturally"},
    {"id": "sitting", "label": "Sitting",
     "phrase": "sitting on a chair, back straight, hands resting on the thighs"},
    {"id": "cross-legged", "label": "Cross-legged",
     "phrase": "sitting cross-legged on the floor, hands resting on the knees"},
    {"id": "leaning", "label": "Leaning",
     "phrase": "leaning one shoulder against a wall, arms loosely crossed"},
    {"id": "over-the-shoulder", "label": "Over the shoulder",
     "phrase": "standing turned away, looking back over the left shoulder"},
    {"id": "arms-crossed", "label": "Arms crossed",
     "phrase": "standing facing the camera with arms crossed"},
    {"id": "hands-in-pockets", "label": "Hands in pockets",
     "phrase": "standing relaxed with both hands in the pockets"},
    {"id": "hand-on-hip", "label": "Hand on hip",
     "phrase": "standing with one hand on the hip, the other arm relaxed"},
    {"id": "kneeling", "label": "Kneeling",
     "phrase": "kneeling on one knee, the other foot flat on the ground"},
    {"id": "lying", "label": "Lying",
     "phrase": "lying on the side, head propped on one hand"},
    {"id": "running", "label": "Running",
     "phrase": "running toward the camera, mid-stride, arms pumping"},
]


def test_a_fresh_install_has_the_shipped_defaults(client: TestClient) -> None:
    body = client.get("/api/preferences").json()
    assert body == {
        "create_sections_open": {
            "starter": True, "character": False, "pose": False, "outfit": False,
            "location": False},
        "advisor": {
            "enabled": True, "provider": "minimax", "model": "MiniMax-M3",
            "style": "light", "ask_each_time": True, "max_words": 120,
            "extra_guidance": "", "level": "structure",
            "rules": "", "family_rules": {},
            "picture_rules": "", "advanced_rules": ""},
        "describe": {"provider": "minimax", "model": "MiniMax-M3"},
        "custom_chat": {"base_url": "", "models_cached": []},
        "defaults": {
            "engine": "turbo", "connector": None, "width": 832, "height": 1216,
            "shape": "portrait", "tier": "standard",
            "custom_width": None, "custom_height": None,
            "edit_size": "match",
            "reuse_engine": "recipe",
            "fast_mode_create": False, "fast_mode_cards": False,
            "max_edit_pictures": 3, "shrink_pose_pictures": True,
            "pose_megapixels": 0.25,
            "pose_maker_method": "mannequin",
            "pose_maker_engine": None,
            "pose_maker_prompt": "",
            "prompt_view": "name"},
        "video_defaults": {
            "connector": None, "engine": None, "mode": "t2v",
            "duration": None, "resolution": None, "quality": None,
            "sound": False, "per_engine": {}},
        "run_on_by_screen": {"photo_edits": None, "edit_video": None},
        "gallery": {"page_size": 30},
        "expressions": {"items": SHIPPED_EXPRESSIONS},
        "word_poses": {"items": SHIPPED_WORD_POSES},
        "spend": {
            "provider_job_cap_ticks": {},
            "provider_month_cap_ticks": {},
            "global_month_cap_ticks": 100_000_000_000,
            "operator_timezone": "America/New_York",
        },
        "express_setup": {"done": False, "current_step": 1},
        "tutorial": {
            "done": False, "current_step": 1, "skipped": [],
            "baseline": {}, "since": None},
        "service_models": {},
        "hidden_starters": [],
        "agent": {"provider": "xai", "model": "grok-4.20-0309-non-reasoning", "auto_make": True, "pace": "normal"},
        "prompt_overrides": {},
        "time_zone": "America/New_York",
        "private_carries_to_edits": True,
    }


def test_retired_audit_preference_is_ignored(client: TestClient) -> None:
    response = client.patch(
        "/api/preferences",
        headers=HEAD,
        json={"audit_log": {"enabled": True}},
    )

    assert response.status_code == 200, response.text
    assert "audit_log" not in response.json()


def test_a_fresh_install_has_the_twelve_shipped_expressions(client: TestClient) -> None:
    items = client.get("/api/preferences").json()["expressions"]["items"]
    assert len(items) == 12
    assert [item["id"] for item in items] == [
        entry["id"] for entry in SHIPPED_EXPRESSIONS]
    assert items[0] == SHIPPED_EXPRESSIONS[0]


def test_the_size_of_the_default_is_saved_as_a_shape_and_a_tier(
    client: TestClient,
) -> None:
    answer = client.patch(
        "/api/preferences",
        json={"defaults": {"shape": "landscape", "tier": "large",
                           "width": 1536, "height": 1152}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    body = client.get("/api/preferences").json()
    assert body["defaults"]["shape"] == "landscape"
    assert body["defaults"]["tier"] == "large"
    assert body["defaults"]["width"] == 1536
    assert body["defaults"]["height"] == 1152


def test_a_size_of_ones_own_is_saved_with_its_numbers(client: TestClient) -> None:
    answer = client.patch(
        "/api/preferences",
        json={"defaults": {"shape": "square", "tier": "standard",
                           "custom_width": 960, "custom_height": 640,
                           "width": 960, "height": 640}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    body = client.get("/api/preferences").json()
    assert body["defaults"]["custom_width"] == 960
    assert body["defaults"]["custom_height"] == 640


def test_the_size_of_an_edit_is_saved(client: TestClient) -> None:
    answer = client.patch(
        "/api/preferences",
        json={"defaults": {"edit_size": "set"}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    assert client.get("/api/preferences").json()["defaults"]["edit_size"] == "set"


def test_the_engine_of_a_reused_picture_is_saved(client: TestClient) -> None:
    """A reused picture may keep the default engine instead of its own."""

    answer = client.patch(
        "/api/preferences",
        json={"defaults": {"reuse_engine": "default"}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    body = client.get("/api/preferences").json()
    assert body["defaults"]["reuse_engine"] == "default"
    # The engine of the picture is the shipped choice again.
    answer = client.patch(
        "/api/preferences",
        json={"defaults": {"reuse_engine": "recipe"}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    assert client.get("/api/preferences").json()["defaults"]["reuse_engine"] == "recipe"
    # A choice that is not one of the two is refused.
    response = client.patch(
        "/api/preferences",
        json={"defaults": {"reuse_engine": "stretch"}},
        headers=HEAD,
    )
    assert response.status_code == 422


def test_a_size_that_is_not_allowed_is_refused(client: TestClient) -> None:
    response = client.patch(
        "/api/preferences",
        json={"defaults": {"shape": "round"}},
        headers=HEAD,
    )
    assert response.status_code in (400, 422)
    response = client.patch(
        "/api/preferences",
        json={"defaults": {"tier": "huge"}},
        headers=HEAD,
    )
    assert response.status_code in (400, 422)
    response = client.patch(
        "/api/preferences",
        json={"defaults": {"edit_size": "stretch"}},
        headers=HEAD,
    )
    assert response.status_code in (400, 422)


def test_a_patch_may_clear_a_value(client: TestClient) -> None:
    client.patch(
        "/api/preferences",
        json={"defaults": {"custom_width": 960, "custom_height": 640}},
        headers=HEAD,
    )
    client.patch(
        "/api/preferences",
        json={"defaults": {"custom_width": None, "custom_height": None}},
        headers=HEAD,
    )
    body = client.get("/api/preferences").json()
    assert body["defaults"]["custom_width"] is None
    assert body["defaults"]["custom_height"] is None
    # The rest of the defaults keeps its value.
    assert body["defaults"]["engine"] == "turbo"
    assert body["defaults"]["width"] == 832


def test_the_sections_are_accepted_and_ignored(client: TestClient) -> None:
    """Which Quick Create sections start open is remembered by the
    browser now. An old client that still sends them is not refused: the
    values are accepted and ignored."""

    wanted = {"create_sections_open": {
        "starter": False, "character": True, "pose": False, "outfit": False,
        "location": True}}
    answer = client.put("/api/preferences", json=wanted, headers=HEAD)
    assert answer.status_code == 200, answer.text
    assert answer.json()["create_sections_open"] != wanted["create_sections_open"]
    assert client.get("/api/preferences").json()["create_sections_open"] != \
        wanted["create_sections_open"]
    # A patch is accepted as well, and the stored value does not move.
    answer = client.patch(
        "/api/preferences",
        json={"create_sections_open": {"character": True}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["create_sections_open"]["character"] is False


def test_unknown_fields_are_refused(client: TestClient) -> None:
    response = client.put(
        "/api/preferences", json={"create_sections_open": {"starter": "no"}}, headers=HEAD
    )
    assert response.status_code in (400, 422)
    response = client.put("/api/preferences", json={"theme": "dark"}, headers=HEAD)
    assert response.status_code in (400, 422)


def test_a_patch_changes_only_the_field_that_was_named(client: TestClient) -> None:
    client.patch(
        "/api/preferences", json={"defaults": {"width": 1024}}, headers=HEAD
    )
    body = client.get("/api/preferences").json()
    assert body["defaults"]["width"] == 1024
    assert body["defaults"]["height"] == 1216
    assert body["defaults"]["engine"] == "turbo"
    assert body["advisor"]["enabled"] is True


def test_a_patch_may_change_the_advisor_alone(client: TestClient) -> None:
    client.patch("/api/preferences", json={"advisor": {"ask_each_time": False}}, headers=HEAD)
    body = client.get("/api/preferences").json()
    assert body["advisor"]["ask_each_time"] is False
    assert body["advisor"]["level"] == "structure"
    assert body["advisor"]["max_words"] == 120


def test_the_defaults_of_a_new_clip_are_saved(client: TestClient) -> None:
    """The service, the model, the mode, the length, the resolution and
    the sound of a new clip are kept on this Mac."""

    answer = client.patch(
        "/api/preferences",
        json={"video_defaults": {
            "connector": "venice",
            "engine": "wan-3-0",
            "mode": "i2v",
            "duration": 5,
            "resolution": "720p",
            "quality": "wan-3-0-image-to-video",
            "sound": True}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    body = client.get("/api/preferences").json()["video_defaults"]
    assert body["connector"] == "venice"
    assert body["engine"] == "wan-3-0"
    assert body["mode"] == "i2v"
    assert body["duration"] == 5
    assert body["resolution"] == "720p"
    assert body["quality"] == "wan-3-0-image-to-video"
    assert body["sound"] is True
    # The defaults of a picture are not moved by them.
    assert client.get("/api/preferences").json()["defaults"]["engine"] == "turbo"


def test_a_patch_of_the_video_defaults_changes_only_what_was_named(
    client: TestClient,
) -> None:
    client.patch(
        "/api/preferences",
        json={"video_defaults": {
            "connector": "venice", "engine": "wan-3-0", "mode": "i2v",
            "duration": 5, "resolution": "720p", "sound": True}},
        headers=HEAD,
    )
    answer = client.patch(
        "/api/preferences",
        json={"video_defaults": {"duration": 10}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    body = client.get("/api/preferences").json()["video_defaults"]
    assert body["duration"] == 10
    assert body["connector"] == "venice"
    assert body["engine"] == "wan-3-0"
    assert body["mode"] == "i2v"
    assert body["resolution"] == "720p"
    assert body["sound"] is True


def test_video_engine_defaults_round_trip_and_validate(client: TestClient) -> None:
    answer = client.patch(
        "/api/preferences",
        json={"video_defaults": {"per_engine": {
            "pictures_elsewhere:h3": {"duration": 8, "resolution": "720p", "sound": True}
        }}}, headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    assert client.get("/api/preferences").json()["video_defaults"]["per_engine"] == {
        "pictures_elsewhere:h3": {"duration": 8, "resolution": "720p", "sound": True}
    }
    bad = client.patch(
        "/api/preferences",
        json={"video_defaults": {"per_engine": {"pictures_elsewhere:h3": {"duration": 0}}}},
        headers=HEAD,
    )
    assert bad.status_code in (400, 422)


def test_a_video_default_that_is_not_allowed_is_refused(client: TestClient) -> None:
    """A mode that is not one of the two, a length of nothing and a sound
    that is not a switch are all refused."""

    response = client.patch(
        "/api/preferences",
        json={"video_defaults": {"mode": "restyle"}},
        headers=HEAD,
    )
    assert response.status_code in (400, 422)
    response = client.patch(
        "/api/preferences",
        json={"video_defaults": {"duration": 0}},
        headers=HEAD,
    )
    assert response.status_code in (400, 422)
    response = client.patch(
        "/api/preferences",
        json={"video_defaults": {"sound": "yes"}},
        headers=HEAD,
    )
    assert response.status_code in (400, 422)
    response = client.patch(
        "/api/preferences",
        json={"video_defaults": {"engine": "a name with spaces"}},
        headers=HEAD,
    )
    assert response.status_code in (400, 422)


def test_a_video_default_may_be_cleared(client: TestClient) -> None:
    """A service, an engine, a length, a resolution and a model are
    cleared by a null. The mode and the sound have no empty state."""

    client.patch(
        "/api/preferences",
        json={"video_defaults": {
            "connector": "venice", "engine": "wan-3-0", "duration": 5,
            "resolution": "720p", "quality": "wan-3-0-image-to-video"}},
        headers=HEAD,
    )
    client.patch(
        "/api/preferences",
        json={"video_defaults": {
            "connector": None, "engine": None, "duration": None,
            "resolution": None, "quality": None}},
        headers=HEAD,
    )
    body = client.get("/api/preferences").json()["video_defaults"]
    assert body["connector"] is None
    assert body["engine"] is None
    assert body["duration"] is None
    assert body["resolution"] is None
    assert body["quality"] is None
    # The mode and the sound keep their value.
    assert body["mode"] == "t2v"
    assert body["sound"] is False


def test_the_run_on_of_each_screen_is_empty_on_a_fresh_install(
    client: TestClient,
) -> None:
    """A screen opens on the first service this Mac publishes until the
    operator names one for it."""

    body = client.get("/api/preferences").json()
    assert body["run_on_by_screen"] == {"photo_edits": None, "edit_video": None}


def test_the_run_on_of_a_screen_is_saved_and_the_other_one_keeps_its_value(
    client: TestClient,
) -> None:
    """One key is changed at a time: the other screen keeps its service."""

    answer = client.patch(
        "/api/preferences",
        json={"run_on_by_screen": {"photo_edits": "xai_grok"}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    body = client.get("/api/preferences").json()["run_on_by_screen"]
    assert body["photo_edits"] == "xai_grok"
    assert body["edit_video"] is None

    answer = client.patch(
        "/api/preferences",
        json={"run_on_by_screen": {"edit_video": "venice"}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    body = client.get("/api/preferences").json()["run_on_by_screen"]
    assert body["photo_edits"] == "xai_grok"
    assert body["edit_video"] == "venice"


def test_a_run_on_that_is_cleared_is_removed_and_the_other_one_stays(
    client: TestClient,
) -> None:
    """A null service clears that screen: the screen opens on the first
    service that is there."""

    client.patch(
        "/api/preferences",
        json={"run_on_by_screen": {
            "photo_edits": "xai_grok", "edit_video": "venice"}},
        headers=HEAD,
    )
    answer = client.patch(
        "/api/preferences",
        json={"run_on_by_screen": {"photo_edits": None}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    body = client.get("/api/preferences").json()["run_on_by_screen"]
    assert body["photo_edits"] is None
    assert body["edit_video"] == "venice"


def test_a_run_on_of_a_screen_that_is_not_one_is_refused(
    client: TestClient,
) -> None:
    """Only the two screens of the studio have a Run on."""

    response = client.patch(
        "/api/preferences",
        json={"run_on_by_screen": {"cutout": "xai_grok"}},
        headers=HEAD,
    )
    assert response.status_code in (400, 422)


def test_a_service_that_is_switched_off_stays_remembered(
    client: TestClient,
) -> None:
    """The Mac does not check the service when it is saved: a service
    that is switched off is still the one the operator chose."""

    answer = client.patch(
        "/api/preferences",
        json={"run_on_by_screen": {"photo_edits": "a_service_that_is_off"}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    body = client.get("/api/preferences").json()["run_on_by_screen"]
    assert body["photo_edits"] == "a_service_that_is_off"


def test_the_run_on_of_each_screen_may_be_replaced_as_a_whole(
    client: TestClient,
) -> None:
    """The whole map is replaced when it is named: the screens that are
    not in it start over."""

    client.patch(
        "/api/preferences",
        json={"run_on_by_screen": {
            "photo_edits": "xai_grok", "edit_video": "venice"}},
        headers=HEAD,
    )
    answer = client.put(
        "/api/preferences",
        json={"run_on_by_screen": {"edit_video": "seedance"}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    body = client.get("/api/preferences").json()["run_on_by_screen"]
    assert body == {"photo_edits": None, "edit_video": "seedance"}


def test_the_family_texts_of_an_older_mac_are_read_into_the_mapping(
    client: TestClient,
) -> None:
    """A Mac that was set up before the mapping holds its texts by name.

    The preferences JSON may still hold the old keys: the texts of the
    operator are read into the mapping, and none of them is lost.
    """

    conn = client.app.state.db
    conn.execute(
        "INSERT INTO preferences (key, value_json, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
        (
            "advisor",
            '{"model_rules": "- One clear idea.", '
            '"flux_model_rules": "- Say it plainly.", '
            '"krea_model_rules": "- Say it more plainly."}',
            "2026-01-01T00:00:00+00:00",
        ),
    )
    body = client.get("/api/preferences").json()
    assert body["advisor"]["family_rules"] == {
        "model_rules": "- One clear idea.",
        "flux_model_rules": "- Say it plainly.",
        "krea_model_rules": "- Say it more plainly.",
    }


def test_the_old_put_still_replaces_a_part(client: TestClient) -> None:
    answer = client.put(
        "/api/preferences", json={"advisor": {"enabled": False}}, headers=HEAD
    ).json()
    assert answer["advisor"]["enabled"] is False
    assert answer["defaults"]["width"] == 832


# --------------------------------------------------------------------------
# the expression library
# --------------------------------------------------------------------------


def test_a_patch_replaces_the_whole_expression_list(client: TestClient) -> None:
    wanted = {"items": [
        {"id": "wry", "label": "Wry", "phrase": "a wry half smile"},
        {"id": "blank", "label": "Blank", "phrase": "a blank, unreadable look"},
    ]}
    answer = client.patch(
        "/api/preferences", json={"expressions": wanted}, headers=HEAD
    )
    assert answer.status_code == 200, answer.text
    body = client.get("/api/preferences").json()
    assert body["expressions"]["items"] == wanted["items"]


def test_the_expression_list_keeps_the_rest_of_the_preferences(client: TestClient) -> None:
    client.patch(
        "/api/preferences", json={"expressions": {"items": [
            {"id": "wry", "label": "Wry", "phrase": "a wry half smile"}]}},
        headers=HEAD,
    )
    body = client.get("/api/preferences").json()
    assert body["advisor"]["enabled"] is True
    assert body["defaults"]["width"] == 832
    assert body["gallery"]["page_size"] == 30


def test_two_expressions_with_the_same_id_are_refused(client: TestClient) -> None:
    response = client.patch(
        "/api/preferences",
        json={"expressions": {"items": [
            {"id": "smile", "label": "Smile", "phrase": "a warm smile"},
            {"id": "smile", "label": "Smile again", "phrase": "another smile"}]}},
        headers=HEAD,
    )
    assert response.status_code == 422, response.text


def test_an_expression_with_a_bad_shape_is_refused(client: TestClient) -> None:
    response = client.patch(
        "/api/preferences",
        json={"expressions": {"items": [
            {"id": "Not A Slug", "label": "Smile", "phrase": "a warm smile"}]}},
        headers=HEAD,
    )
    assert response.status_code == 422, response.text


def test_a_damaged_expression_list_falls_back_to_the_shipped_one(
    client: TestClient,
) -> None:
    conn = client.app.state.db
    conn.execute(
        "INSERT INTO preferences (key, value_json, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
        (
            "expressions",
            '{"items": [{"id": "Not A Slug", "label": "Smile", "phrase": "a warm smile"}]}',
            "2026-01-01T00:00:00+00:00",
        ),
    )
    body = client.get("/api/preferences").json()
    assert body["expressions"]["items"] == SHIPPED_EXPRESSIONS


def test_an_empty_expression_list_is_kept(client: TestClient) -> None:
    answer = client.patch(
        "/api/preferences", json={"expressions": {"items": []}}, headers=HEAD
    )
    assert answer.status_code == 200, answer.text
    assert client.get("/api/preferences").json()["expressions"]["items"] == []


# --------------------------------------------------------------------------
# the word poses
# --------------------------------------------------------------------------


def test_a_fresh_install_has_the_twelve_shipped_word_poses(
    client: TestClient,
) -> None:
    items = client.get("/api/preferences").json()["word_poses"]["items"]
    assert len(items) == 12
    assert [item["id"] for item in items] == [
        entry["id"] for entry in SHIPPED_WORD_POSES]
    assert items[0] == SHIPPED_WORD_POSES[0]


def test_a_patch_replaces_the_whole_word_pose_list(client: TestClient) -> None:
    wanted = {"items": [
        {"id": "crouched", "label": "Crouched",
         "phrase": "crouched low, knees bent, arms folded in"},
        {"id": "reaching", "label": "Reaching",
         "phrase": "reaching one arm up, palm open"},
    ]}
    answer = client.patch(
        "/api/preferences", json={"word_poses": wanted}, headers=HEAD
    )
    assert answer.status_code == 200, answer.text
    body = client.get("/api/preferences").json()
    assert body["word_poses"]["items"] == wanted["items"]


def test_the_old_put_replaces_the_word_poses(client: TestClient) -> None:
    wanted = {"items": [
        {"id": "crouched", "label": "Crouched",
         "phrase": "crouched low, knees bent, arms folded in"},
    ]}
    answer = client.put(
        "/api/preferences", json={"word_poses": wanted}, headers=HEAD
    ).json()
    assert answer["word_poses"]["items"] == wanted["items"]
    assert client.get("/api/preferences").json()["word_poses"]["items"] == \
        wanted["items"]


def test_the_word_pose_list_keeps_the_rest_of_the_preferences(
    client: TestClient,
) -> None:
    client.patch(
        "/api/preferences", json={"word_poses": {"items": [
            {"id": "crouched", "label": "Crouched",
             "phrase": "crouched low, knees bent"}]}},
        headers=HEAD,
    )
    body = client.get("/api/preferences").json()
    assert body["advisor"]["enabled"] is True
    assert body["defaults"]["width"] == 832
    assert body["gallery"]["page_size"] == 30
    assert body["expressions"]["items"] == SHIPPED_EXPRESSIONS


def test_two_word_poses_with_the_same_id_are_refused(client: TestClient) -> None:
    response = client.patch(
        "/api/preferences",
        json={"word_poses": {"items": [
            {"id": "standing", "label": "Standing", "phrase": "standing upright"},
            {"id": "standing", "label": "Standing again",
             "phrase": "standing straight"}]}},
        headers=HEAD,
    )
    assert response.status_code == 422, response.text


def test_a_word_pose_with_a_bad_shape_is_refused(client: TestClient) -> None:
    response = client.patch(
        "/api/preferences",
        json={"word_poses": {"items": [
            {"id": "Not A Slug", "label": "Standing",
             "phrase": "standing upright"}]}},
        headers=HEAD,
    )
    assert response.status_code == 422, response.text


def test_a_word_pose_that_is_too_long_is_refused(client: TestClient) -> None:
    response = client.patch(
        "/api/preferences",
        json={"word_poses": {"items": [
            {"id": "long", "label": "L" * 41, "phrase": "standing upright"}]}},
        headers=HEAD,
    )
    assert response.status_code == 422, response.text
    response = client.patch(
        "/api/preferences",
        json={"word_poses": {"items": [
            {"id": "long", "label": "Long", "phrase": "x" * 201}]}},
        headers=HEAD,
    )
    assert response.status_code == 422, response.text


def test_a_damaged_word_pose_list_falls_back_to_the_shipped_one(
    client: TestClient,
) -> None:
    conn = client.app.state.db
    conn.execute(
        "INSERT INTO preferences (key, value_json, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
        (
            "word_poses",
            '{"items": [{"id": "Not A Slug", "label": "Standing", '
            '"phrase": "standing upright"}]}',
            "2026-01-01T00:00:00+00:00",
        ),
    )
    body = client.get("/api/preferences").json()
    assert body["word_poses"]["items"] == SHIPPED_WORD_POSES


def test_an_empty_word_pose_list_is_kept(client: TestClient) -> None:
    answer = client.patch(
        "/api/preferences", json={"word_poses": {"items": []}}, headers=HEAD
    )
    assert answer.status_code == 200, answer.text
    assert client.get("/api/preferences").json()["word_poses"]["items"] == []


def test_the_shipped_word_poses_can_be_put_back(client: TestClient) -> None:
    """The Reset button writes the shipped list back over the own one."""

    client.patch(
        "/api/preferences", json={"word_poses": {"items": [
            {"id": "mine", "label": "Mine",
             "phrase": "standing my own way"}]}},
        headers=HEAD,
    )
    answer = client.patch(
        "/api/preferences", json={"word_poses": {"items": SHIPPED_WORD_POSES}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    body = client.get("/api/preferences").json()
    assert body["word_poses"]["items"] == SHIPPED_WORD_POSES


# --------------------------------------------------------------------------
# the spend limits
# --------------------------------------------------------------------------


def _store_spend(client: TestClient, value: str) -> None:
    """The spend limits as they are kept, damaged in the way a test needs."""

    client.app.state.db.execute(
        "INSERT INTO preferences (key, value_json, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
        ("spend", value, "2026-01-01T00:00:00+00:00"),
    )


def test_a_damaged_timezone_keeps_the_spend_limits(client: TestClient) -> None:
    """One damaged field does not take the rest of the limits with it.

    A deliberately low cap may never be raised by a damaged timezone.
    """

    _store_spend(
        client,
        '{"provider_job_cap_ticks": {"xai_grok": 1000000000},'
        ' "provider_month_cap_ticks": {"xai_grok": 20000000000},'
        ' "global_month_cap_ticks": 30000000000,'
        ' "operator_timezone": "Not/A Zone"}',
    )
    body = client.get("/api/preferences").json()
    assert body["spend"]["provider_job_cap_ticks"] == {"xai_grok": 1_000_000_000}
    assert body["spend"]["provider_month_cap_ticks"] == {"xai_grok": 20_000_000_000}
    assert body["spend"]["global_month_cap_ticks"] == 30_000_000_000
    assert body["spend"]["operator_timezone"] != "Not/A Zone"


def test_a_damaged_cap_keeps_the_other_spend_limits(client: TestClient) -> None:
    """A bad provider entry costs that one field and nothing else."""

    _store_spend(
        client,
        '{"provider_job_cap_ticks": {"xai_grok": -5},'
        ' "provider_month_cap_ticks": {"xai_grok": 20000000000},'
        ' "global_month_cap_ticks": 30000000000}',
    )
    body = client.get("/api/preferences").json()
    assert body["spend"]["provider_job_cap_ticks"] == {}
    assert body["spend"]["provider_month_cap_ticks"] == {"xai_grok": 20_000_000_000}
    assert body["spend"]["global_month_cap_ticks"] == 30_000_000_000


def test_the_old_dollar_limit_is_an_alias_and_is_never_kept(
    client: TestClient,
) -> None:
    """The old limit in dollars becomes ticks at once and is dropped."""

    answer = client.patch(
        "/api/preferences", json={"spend": {"max_video_usd": 0.25}}, headers=HEAD
    )
    assert answer.status_code == 200, answer.text
    body = client.get("/api/preferences").json()
    assert body["spend"]["provider_job_cap_ticks"]["xai_grok"] == 2_500_000_000
    # The alias is not kept: the stored limits are the caps and nothing else.
    stored = client.app.state.db.execute(
        "SELECT value_json FROM preferences WHERE key = 'spend'"
    ).fetchone()[0]
    assert "max_video_usd" not in stored
    # What older clients read is derived from the tick cap.
    assert client.get("/api/spend").json()["max_video_usd"] == 0.25


def test_the_two_spend_routes_apply_the_legacy_limit_the_same_way(
    client: TestClient,
) -> None:
    """The legacy limit replaces an existing XAI cap through either route."""

    client.patch(
        "/api/spend", json={"max_video_usd": 1.0}, headers=HEAD
    )
    changed = client.patch(
        "/api/preferences", json={"spend": {"max_video_usd": 0.25}}, headers=HEAD
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["spend"]["provider_job_cap_ticks"]["xai_grok"] == 2_500_000_000


def test_a_null_non_clearable_preference_keeps_its_value(client: TestClient) -> None:
    """A syntactically valid null must not reach the merged model as invalid."""

    before = client.get("/api/preferences").json()["advisor"]["enabled"]
    changed = client.patch(
        "/api/preferences", json={"advisor": {"enabled": None}}, headers=HEAD
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["advisor"]["enabled"] is before


# --------------------------------------------------------------------------
# the time zone
# --------------------------------------------------------------------------


def test_the_time_zone_of_a_fresh_install_is_the_eastern_one(
    client: TestClient,
) -> None:
    """A fresh install tells its times in the eastern zone."""

    assert client.get("/api/preferences").json()["time_zone"] == "America/New_York"


def test_the_time_zone_is_saved_and_read_back(client: TestClient) -> None:
    """The zone the operator chose is kept, and it is the one that is read."""

    changed = client.patch(
        "/api/preferences", json={"time_zone": "America/Chicago"}, headers=HEAD
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["time_zone"] == "America/Chicago"
    assert client.get("/api/preferences").json()["time_zone"] == "America/Chicago"


def test_a_time_zone_this_mac_does_not_know_is_refused(client: TestClient) -> None:
    """A zone that is not a zone is refused, and nothing else is touched."""

    changed = client.patch(
        "/api/preferences", json={"time_zone": "Mars/Base"}, headers=HEAD
    )
    assert changed.status_code == 422, changed.text
    assert client.get("/api/preferences").json()["time_zone"] == "America/New_York"


def test_a_damaged_stored_time_zone_falls_back_to_the_shipped_one(
    client: TestClient,
) -> None:
    """A zone that was stored and is not a zone any more is not used."""

    client.app.state.db.execute(
        "INSERT INTO preferences (key, value_json, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
        ("time_zone", '"Mars/Base"', "2026-01-01T00:00:00+00:00"),
    )
    assert client.get("/api/preferences").json()["time_zone"] == "America/New_York"


# --------------------------------------------------------------------------
# the express setup
# --------------------------------------------------------------------------


def test_a_fresh_install_has_not_done_the_express_setup(
    client: TestClient,
) -> None:
    """A Mac that was never set up has the walkthrough waiting for it."""

    body = client.get("/api/preferences").json()
    assert body["express_setup"] == {"done": False, "current_step": 1}


def test_an_install_that_has_made_something_is_done_already(
    client: TestClient,
) -> None:
    """A Mac that was in use before the walkthrough existed never sees it."""

    now = datetime.now(timezone.utc)
    client.app.state.jobs.create(
        JobRecord(
            job_id="job-before-the-walkthrough",
            tool_id="quick",
            capability="t2i",
            connector_id="local_comfy",
            connector_kind=ConnectorKind.LOCAL,
            media_type=MediaType.IMAGE,
            state=JobState.COMPLETED,
            external_id=None,
            request={"prompt": "a quiet portrait in window light"},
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
    body = client.get("/api/preferences").json()
    assert body["express_setup"] == {"done": True, "current_step": 1}


def test_the_express_setup_keeps_the_step_it_stopped_at(
    client: TestClient,
) -> None:
    answer = client.patch(
        "/api/preferences",
        json={"express_setup": {"current_step": 3}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["express_setup"] == {"done": False, "current_step": 3}
    body = client.get("/api/preferences").json()
    assert body["express_setup"] == {"done": False, "current_step": 3}


def test_the_express_setup_may_be_finished(client: TestClient) -> None:
    answer = client.patch(
        "/api/preferences",
        json={"express_setup": {"done": True, "current_step": 5}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["express_setup"] == {"done": True, "current_step": 5}
    # It stays done: the marker is on the Mac, not in the browser.
    body = client.get("/api/preferences").json()
    assert body["express_setup"] == {"done": True, "current_step": 5}


def test_another_preference_does_not_move_the_express_setup(
    client: TestClient,
) -> None:
    client.patch(
        "/api/preferences",
        json={"express_setup": {"current_step": 4}},
        headers=HEAD,
    )
    answer = client.patch(
        "/api/preferences",
        json={"defaults": {"shape": "landscape"}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["express_setup"] == {"done": False, "current_step": 4}


def test_a_replaced_preference_keeps_the_express_setup(
    client: TestClient,
) -> None:
    client.patch(
        "/api/preferences",
        json={"express_setup": {"current_step": 2}},
        headers=HEAD,
    )
    answer = client.put(
        "/api/preferences",
        json={"defaults": {"shape": "square"}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["express_setup"] == {"done": False, "current_step": 2}


def test_a_step_outside_the_walkthrough_is_refused(client: TestClient) -> None:
    for wanted in (0, 6, 1.5, "two"):
        answer = client.patch(
            "/api/preferences",
            json={"express_setup": {"current_step": wanted}},
            headers=HEAD,
        )
        assert answer.status_code == 422, answer.text


def test_a_damaged_express_setup_falls_back_to_the_first_step(
    client: TestClient,
) -> None:
    client.app.state.db.execute(
        "INSERT INTO preferences (key, value_json, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
        ("express_setup", "{not json", "2026-01-01T00:00:00+00:00"),
    )
    body = client.get("/api/preferences").json()
    assert body["express_setup"] == {"done": False, "current_step": 1}


# the first-run tutorial
# --------------------------------------------------------------------------


def test_a_fresh_install_has_not_done_the_tutorial(
    client: TestClient,
) -> None:
    """A Mac that was never set up has the tutorial waiting for it."""

    body = client.get("/api/preferences").json()
    assert body["tutorial"] == {
        "done": False, "current_step": 1, "skipped": [],
        "baseline": {}, "since": None,
    }


def test_an_install_that_has_made_something_is_done_with_the_tutorial(
    client: TestClient,
) -> None:
    """A Mac that was in use before the tutorial existed never sees it."""

    now = datetime.now(timezone.utc)
    client.app.state.jobs.create(
        JobRecord(
            job_id="job-before-the-tutorial",
            tool_id="quick",
            capability="t2i",
            connector_id="local_comfy",
            connector_kind=ConnectorKind.LOCAL,
            media_type=MediaType.IMAGE,
            state=JobState.COMPLETED,
            external_id=None,
            request={"prompt": "a quiet portrait in window light"},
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
    body = client.get("/api/preferences").json()
    assert body["tutorial"] == {
        "done": True, "current_step": 1, "skipped": [],
        "baseline": {}, "since": None,
    }


def test_the_tutorial_keeps_the_counts_of_the_libraries(
    client: TestClient,
) -> None:
    """The counts say what a library held when the tutorial started."""

    answer = client.patch(
        "/api/preferences",
        json={"tutorial": {"baseline": {"prompts": 2, "character": 1}}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["tutorial"]["baseline"] == {"prompts": 2, "character": 1}
    body = client.get("/api/preferences").json()
    assert body["tutorial"]["baseline"] == {"prompts": 2, "character": 1}


def test_the_tutorial_keeps_the_steps_that_were_skipped(
    client: TestClient,
) -> None:
    answer = client.patch(
        "/api/preferences",
        json={"tutorial": {"skipped": [2, 4]}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["tutorial"]["skipped"] == [2, 4]
    body = client.get("/api/preferences").json()
    assert body["tutorial"]["skipped"] == [2, 4]


def test_the_tutorial_may_be_finished(client: TestClient) -> None:
    answer = client.patch(
        "/api/preferences",
        json={"tutorial": {"done": True, "current_step": 8}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["tutorial"]["done"] is True
    assert answer.json()["tutorial"]["current_step"] == 8
    # It stays done: the marker is on the Mac, not in the browser.
    body = client.get("/api/preferences").json()
    assert body["tutorial"]["done"] is True


def test_the_tutorial_may_be_started_again(client: TestClient) -> None:
    """Starting it again counts the libraries anew."""

    client.patch(
        "/api/preferences",
        json={"tutorial": {
            "done": True, "current_step": 5, "skipped": [1],
            "baseline": {"prompts": 3}, "since": "2026-01-01T00:00:00.000Z",
        }},
        headers=HEAD,
    )
    answer = client.patch(
        "/api/preferences",
        json={"tutorial": {
            "done": False, "current_step": 1, "skipped": [],
            "baseline": {}, "since": None,
        }},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["tutorial"] == {
        "done": False, "current_step": 1, "skipped": [],
        "baseline": {}, "since": None,
    }


def test_another_preference_does_not_move_the_tutorial(
    client: TestClient,
) -> None:
    client.patch(
        "/api/preferences",
        json={"tutorial": {"current_step": 3}},
        headers=HEAD,
    )
    answer = client.patch(
        "/api/preferences",
        json={"defaults": {"shape": "landscape"}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["tutorial"]["current_step"] == 3


def test_a_replaced_preference_keeps_the_tutorial(
    client: TestClient,
) -> None:
    client.patch(
        "/api/preferences",
        json={"tutorial": {"current_step": 2}},
        headers=HEAD,
    )
    answer = client.put(
        "/api/preferences",
        json={"defaults": {"shape": "square"}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["tutorial"]["current_step"] == 2


def test_a_step_outside_the_tutorial_is_refused(client: TestClient) -> None:
    for wanted in (0, 9, 1.5, "two"):
        answer = client.patch(
            "/api/preferences",
            json={"tutorial": {"current_step": wanted}},
            headers=HEAD,
        )
        assert answer.status_code == 422, answer.text


def test_a_damaged_tutorial_falls_back_to_the_first_step(
    client: TestClient,
) -> None:
    client.app.state.db.execute(
        "INSERT INTO preferences (key, value_json, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
        ("tutorial", "{not json", "2026-01-01T00:00:00+00:00"),
    )
    body = client.get("/api/preferences").json()
    assert body["tutorial"] == {
        "done": False, "current_step": 1, "skipped": [],
        "baseline": {}, "since": None,
    }



def _catalogs(client: TestClient) -> dict:
    """The models of every service, as the settings show them."""

    body = client.get("/api/settings").json()
    return {item["service_id"]: item for item in body["service_models"]}


def test_a_fresh_install_shows_every_model_of_every_service(
    client: TestClient,
) -> None:
    catalogs = _catalogs(client)

    assert "venice" in catalogs
    venice = catalogs["venice"]
    assert venice["can_refresh"] is True
    engines = [item for item in venice["models"] if item["set_up"]]
    assert "venice_sd35" in {item["engine_id"] for item in engines}
    assert "flux_2_pro" in {item["engine_id"] for item in engines}
    assert all(item["selected"] for item in engines)
    # The models of the Advisor are chosen the same way.
    chat = [item for item in engines if "Advisor" in item["operations"]]
    assert chat
    assert all(item["selected"] for item in chat)


def test_the_models_of_a_service_are_saved_under_one_key(
    client: TestClient,
) -> None:
    answer = client.patch(
        "/api/preferences",
        json={"service_models": {"venice": ["venice_sd35"]}},
        headers=HEAD,
    )

    assert answer.status_code == 200, answer.text
    assert answer.json()["service_models"] == {"venice": ["venice_sd35"]}
    assert client.get("/api/preferences").json()["service_models"] == {
        "venice": ["venice_sd35"]
    }


def test_a_service_with_no_model_shows_none(client: TestClient) -> None:
    answer = client.patch(
        "/api/preferences",
        json={"service_models": {"venice": []}},
        headers=HEAD,
    )

    assert answer.status_code == 200, answer.text
    venice = _catalogs(client)["venice"]
    assert [item for item in venice["models"] if item["selected"]] == []


def test_a_model_that_is_not_known_is_dropped(client: TestClient) -> None:
    answer = client.patch(
        "/api/preferences",
        json={"service_models": {"venice": ["venice_sd35", "not_a_model"]}},
        headers=HEAD,
    )

    assert answer.status_code == 200, answer.text
    assert answer.json()["service_models"] == {"venice": ["venice_sd35"]}


def test_a_service_that_is_not_known_is_refused(client: TestClient) -> None:
    answer = client.patch(
        "/api/preferences",
        json={"service_models": {"nowhere": ["venice_sd35"]}},
        headers=HEAD,
    )

    assert answer.status_code == 422, answer.text


def test_a_model_that_is_named_twice_is_refused(client: TestClient) -> None:
    answer = client.patch(
        "/api/preferences",
        json={"service_models": {"venice": ["venice_sd35", "venice_sd35"]}},
        headers=HEAD,
    )

    assert answer.status_code == 422, answer.text


def test_the_choice_of_one_service_keeps_the_choice_of_another(
    client: TestClient,
) -> None:
    client.patch(
        "/api/preferences",
        json={"service_models": {"venice": ["venice_sd35"]}},
        headers=HEAD,
    )
    client.patch(
        "/api/preferences",
        json={"service_models": {"openai": ["openai_mini_low"]}},
        headers=HEAD,
    )

    assert client.get("/api/preferences").json()["service_models"] == {
        "venice": ["venice_sd35"],
        "openai": ["openai_mini_low"],
    }


def test_a_damaged_choice_of_models_shows_everything(
    client: TestClient,
) -> None:
    client.app.state.db.execute(
        "INSERT INTO preferences (key, value_json, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
        ("service_models", "{not json", "2026-01-01T00:00:00+00:00"),
    )

    assert client.get("/api/preferences").json()["service_models"] == {}


# --------------------------------------------------------------------------
# the Private mark that carries to edits
# --------------------------------------------------------------------------


def test_private_carries_to_edits_is_on_in_a_fresh_install(
    client: TestClient,
) -> None:
    """The mark of a Private picture carries to its results by default."""

    assert client.get("/api/preferences").json()["private_carries_to_edits"] is True


@pytest.mark.parametrize("wanted", [False, True])
def test_private_carries_to_edits_is_saved_and_read_back(
    client: TestClient, wanted: bool
) -> None:
    """The answer the operator gave is kept, and it is the one that is read."""

    changed = client.patch(
        "/api/preferences", json={"private_carries_to_edits": wanted}, headers=HEAD
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["private_carries_to_edits"] is wanted
    assert client.get("/api/preferences").json()["private_carries_to_edits"] is wanted


def test_private_carries_to_edits_survives_a_restart(
    settings, fake_connectors
) -> None:
    """A Mac that starts again reads the answer the operator gave."""

    app = create_app(settings=settings, connectors=list(fake_connectors))
    with TestClient(app, headers={"X-Studio-Request": "1"}) as client:
        changed = client.patch(
            "/api/preferences", json={"private_carries_to_edits": False}, headers=HEAD
        )
        assert changed.status_code == 200, changed.text

    again = create_app(settings=settings, connectors=list(fake_connectors))
    with TestClient(again, headers={"X-Studio-Request": "1"}) as fresh:
        body = fresh.get("/api/preferences").json()
    assert body["private_carries_to_edits"] is False


@pytest.mark.parametrize("payload", [{}, {"private_carries_to_edits": None}])
def test_an_omitted_private_carries_to_edits_keeps_its_answer(
    client: TestClient, payload: dict
) -> None:
    """A change that does not name the answer keeps the answer there is."""

    client.patch(
        "/api/preferences", json={"private_carries_to_edits": False}, headers=HEAD
    )
    changed = client.patch("/api/preferences", json=payload, headers=HEAD)
    assert changed.status_code == 200, changed.text
    assert changed.json()["private_carries_to_edits"] is False


@pytest.mark.parametrize("value", ["yes", 1, 0, "true"])
def test_a_private_carries_to_edits_that_is_not_a_switch_is_refused(
    client: TestClient, value: object
) -> None:
    """Only a real switch is an answer; anything else is not accepted."""

    changed = client.patch(
        "/api/preferences", json={"private_carries_to_edits": value}, headers=HEAD
    )
    assert changed.status_code == 422, changed.text
    assert client.get("/api/preferences").json()["private_carries_to_edits"] is True


@pytest.mark.parametrize("stored", ['"maybe"', "17", "null", "{not json"])
def test_a_damaged_stored_private_carries_to_edits_carries_the_mark(
    client: TestClient, stored: str
) -> None:
    """A stored answer that is not a switch is not used: the mark carries."""

    client.app.state.db.execute(
        "INSERT INTO preferences (key, value_json, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
        ("private_carries_to_edits", stored, "2026-01-01T00:00:00+00:00"),
    )
    assert client.get("/api/preferences").json()["private_carries_to_edits"] is True


def test_the_put_of_the_preferences_keeps_the_private_answer(
    client: TestClient,
) -> None:
    """A whole replacement that does not name the answer keeps it."""

    client.patch(
        "/api/preferences", json={"private_carries_to_edits": False}, headers=HEAD
    )
    changed = client.put("/api/preferences", json={"time_zone": "Europe/London"}, headers=HEAD)
    assert changed.status_code == 200, changed.text
    assert changed.json()["private_carries_to_edits"] is False

    changed = client.put(
        "/api/preferences", json={"private_carries_to_edits": True}, headers=HEAD
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["private_carries_to_edits"] is True

