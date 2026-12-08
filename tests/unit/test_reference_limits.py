"""How many pictures an edit may carry, and how big a pose picture is read.

Two numbers say how many reference pictures an edit may carry: the model
behind the engine says what it can take, and the operator says how many
this Mac will do. The limit is the smaller of the two. A pose picture only
lends a body position, so it is read small - and the operator may say how
small, or turn the shrink off.

No test here reaches the network, ComfyUI or the real data root: the graphs
are built from the templates in this checkout and the settings are held in
a temporary folder.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from studio_mac.config import Settings
from studio_mac.connectors.local_comfy import LocalComfyConnector
from studio_mac.families import (
    DEFAULT_FAMILY,
    FAMILIES,
    effective_max_refs,
    families,
    family_of,
    pose_megapixels_of,
)
from studio_mac.models import DefaultsPreferences, JobSubmitRequest, Preferences
from studio_mac.workflows import (
    POSE_MEGAPIXELS,
    build_qwen21_edit_gguf_workflow,
    load_template,
)
from studio_mac.workflows_flux2 import build_klein_edit

VENDOR = Path(__file__).resolve().parents[2] / "studio_mac" / "vendor"
QWEN_TEMPLATE = VENDOR / "qwen21_edit_gguf.api.json"
KLEIN_TEMPLATE = VENDOR / "flux2_klein_gguf.api.json"

#: The header every change carries.
HEAD = {"X-Studio-Request": "1"}

# The pictures of an edit, by their number.
def references(count: int) -> list[str]:
    """The names of the reference pictures of one edit."""

    return [f"studio-mac/ref-{index}.png" for index in range(1, count + 1)]


def defaults(**changes: Any) -> DefaultsPreferences:
    """The operator's own settings, with a change or two in them."""

    return DefaultsPreferences(**changes)


def make_asset(client: TestClient, picture_bytes: bytes, index: int) -> str:
    """A picture in the library, and its id."""

    answer = client.post(
        "/api/assets?kind=character&name=picture-" + str(index),
        content=picture_bytes,
        headers={"Content-Type": "image/png"},
    )
    assert answer.status_code == 201, answer.text
    return str(answer.json()["asset_id"])


def make_connector(tmp_path: Path, prefs: Any) -> LocalComfyConnector:
    """The picture service of a Mac, with the settings it works by."""

    settings = Settings.from_env(
        {
            "STUDIO_MAC_DATA_ROOT": str(tmp_path / "studio-mac"),
            "STUDIO_MAC_COMFY_URL": "http://127.0.0.1:8188",
        }
    )
    return LocalComfyConnector(
        settings=settings,
        client=httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json={})
            )
        ),
        workflow_template=load_template(QWEN_TEMPLATE),
        preferences_provider=lambda: prefs,
    )


def loads_of(graph: dict[str, Any]) -> int:
    """How many pictures the graph loads."""

    return len([
        node for node in graph.values()
        if node.get("class_type") == "LoadImage"
    ])


def scales_of(graph: dict[str, Any]) -> dict[str, float]:
    """The size every reference picture is read at, by the name of the
    picture."""

    found: dict[str, float] = {}
    for node in graph.values():
        if node.get("class_type") != "ImageScaleToTotalPixels":
            continue
        source = graph[node["inputs"]["image"][0]]["inputs"]["image"]
        found[source] = node["inputs"]["megapixels"]
    return found


# -- the limit ---------------------------------------------------------------


def test_the_limit_is_the_smaller_of_the_model_and_this_mac() -> None:
    # The Qwen model takes sixteen; this Mac allows three.
    assert effective_max_refs("edit", defaults()) == 3
    assert effective_max_refs("edit", defaults(max_edit_pictures=6)) == 6
    assert effective_max_refs("edit", defaults(max_edit_pictures=16)) == 16
    # The Klein model takes three, whatever this Mac allows.
    assert effective_max_refs("klein", defaults()) == 3
    assert effective_max_refs("klein", defaults(max_edit_pictures=6)) == 3
    # Without a preference the shipped limit of this Mac stands: three.
    assert effective_max_refs("edit", None) == 3
    assert effective_max_refs("klein", None) == 3


def test_a_preference_that_cannot_be_read_means_the_shipped_limit() -> None:
    """A setting that is not a number is not a number of pictures."""

    assert effective_max_refs("edit", {"defaults": {"max_edit_pictures": "six"}}) == 3
    assert effective_max_refs("edit", {"defaults": {"max_edit_pictures": True}}) == 3
    assert effective_max_refs("edit", {"defaults": {}}) == 3


def test_the_limit_of_a_whole_set_of_preferences() -> None:
    prefs = Preferences(defaults=defaults(max_edit_pictures=5))
    assert effective_max_refs("edit", prefs) == 5
    assert effective_max_refs("klein", prefs) == 3


def test_the_limit_is_never_below_one_picture() -> None:
    assert effective_max_refs("edit", defaults(max_edit_pictures=1)) == 1


# -- the graphs --------------------------------------------------------------


def test_a_qwen_edit_takes_six_pictures_when_this_mac_allows_six() -> None:
    limit = effective_max_refs("edit", defaults(max_edit_pictures=6))
    assert limit == 6
    graph, _ = build_qwen21_edit_gguf_workflow(
        load_template(QWEN_TEMPLATE),
        prompt="edit",
        reference_images=references(6),
        seed=1,
        filename_prefix="studio-mac/job/image",
        max_references=limit,
    )
    assert loads_of(graph) == 6
    _, encoder = [
        (node_id, node) for node_id, node in graph.items()
        if node.get("class_type") == "TextEncodeQwenImage21"
    ][0]
    keys = sorted(
        key for key in encoder["inputs"] if key.startswith("images.image_")
    )
    assert keys == [f"images.image_{index}" for index in range(1, 7)]


def test_the_fourth_picture_is_refused_when_this_mac_allows_three() -> None:
    limit = effective_max_refs("edit", defaults())
    assert limit == 3
    with pytest.raises(ValueError):
        build_qwen21_edit_gguf_workflow(
            load_template(QWEN_TEMPLATE),
            prompt="edit",
            reference_images=references(4),
            seed=1,
            filename_prefix="studio-mac/job/image",
            max_references=limit,
        )


def test_klein_stays_at_three_even_when_this_mac_allows_six() -> None:
    limit = effective_max_refs("klein", defaults(max_edit_pictures=6))
    assert limit == 3
    with pytest.raises(ValueError):
        build_klein_edit(
            load_template(KLEIN_TEMPLATE),
            prompt="edit",
            reference_images=references(4),
            seed=1,
            filename_prefix="studio-mac/job/image",
            max_references=limit,
        )


def test_a_klein_edit_takes_three_pictures() -> None:
    graph, _ = build_klein_edit(
        load_template(KLEIN_TEMPLATE),
        prompt="edit",
        reference_images=references(3),
        seed=1,
        filename_prefix="studio-mac/job/image",
        max_references=effective_max_refs("klein", defaults(max_edit_pictures=6)),
    )
    assert loads_of(graph) == 3


# -- the queued job ----------------------------------------------------------


def test_a_six_picture_job_is_taken_and_still_builds(
    client: TestClient, picture_bytes: bytes, tmp_path: Path
) -> None:
    """The limit is enforced when the job is taken, and once.

    A job that waits in the queue keeps the pictures it was given: the
    graph is built with the number the model takes, not with the number
    of the moment. The operator may lower the limit while the job waits.
    """

    client.patch(
        "/api/preferences",
        json={"defaults": {"max_edit_pictures": 6}},
        headers=HEAD,
    )
    asset_ids = [make_asset(client, picture_bytes, index) for index in range(6)]
    answer = client.post(
        "/api/jobs",
        json={
            "tool_id": "quick",
            "connector_id": "local_comfy",
            "capability": "edit",
            "prompt": "edit exactly this",
            "engine_id": "edit",
            "references": [{"asset_id": asset_id} for asset_id in asset_ids],
        },
    )
    assert answer.status_code == 202, answer.text
    job_id = answer.json()["job_id"]

    # The operator lowers the limit while the job waits.
    client.patch(
        "/api/preferences",
        json={"defaults": {"max_edit_pictures": 3}},
        headers=HEAD,
    )
    record = client.app.state.jobs.get(job_id)
    assert record is not None
    # The job keeps the six pictures it was taken with.
    assert len(record.request["inputs"]) == 6
    # And the graph is built with them.
    connector = make_connector(tmp_path, defaults(max_edit_pictures=3))
    graph, _ = connector.build_workflow(
        JobSubmitRequest.model_validate(
            {key: value for key, value in record.request.items() if not key.startswith("_")}
        ),
        reference_images=references(6),
    )
    assert loads_of(graph) == 6


def test_a_job_of_seven_pictures_is_refused_when_this_mac_allows_six(
    client: TestClient, picture_bytes: bytes
) -> None:
    """The limit of this Mac is a limit, not a suggestion."""

    client.patch(
        "/api/preferences",
        json={"defaults": {"max_edit_pictures": 6}},
        headers=HEAD,
    )
    asset_ids = [make_asset(client, picture_bytes, index) for index in range(7)]
    answer = client.post(
        "/api/jobs",
        json={
            "tool_id": "quick",
            "connector_id": "local_comfy",
            "capability": "edit",
            "prompt": "edit exactly this",
            "engine_id": "edit",
            "references": [{"asset_id": asset_id} for asset_id in asset_ids],
        },
    )
    assert answer.status_code == 422, answer.text


def test_the_pose_setting_is_stored_with_the_job(
    client: TestClient, picture_bytes: bytes
) -> None:
    """A job keeps the pose setting it was made with.

    A render that waits in the queue is read the way it was asked for,
    and not the way the setting is when it starts.
    """

    asset_id = make_asset(client, picture_bytes, 0)

    def take() -> dict[str, Any]:
        answer = client.post(
            "/api/jobs",
            json={
                "tool_id": "quick",
                "connector_id": "local_comfy",
                "capability": "edit",
                "prompt": "edit exactly this",
                "engine_id": "edit",
                "references": [{"asset_id": asset_id}],
            },
        )
        assert answer.status_code == 202, answer.text
        record = client.app.state.jobs.get(answer.json()["job_id"])
        assert record is not None
        return record.request

    # The shrink is on: the job says how small a pose picture is read.
    client.patch(
        "/api/preferences",
        json={"defaults": {"shrink_pose_pictures": True}},
        headers=HEAD,
    )
    assert take()["pose_megapixels"] == POSE_MEGAPIXELS

    # The shrink is off: the job says so, and null is how it says it.
    client.patch(
        "/api/preferences",
        json={"defaults": {"shrink_pose_pictures": False}},
        headers=HEAD,
    )
    assert take()["pose_megapixels"] is None

    # The setting may change afterwards: the job keeps what it was made
    # with.
    client.patch(
        "/api/preferences",
        json={"defaults": {"shrink_pose_pictures": True}},
        headers=HEAD,
    )
    assert take()["pose_megapixels"] == POSE_MEGAPIXELS


def test_a_job_made_before_the_setting_falls_back_to_it(
    client: TestClient, picture_bytes: bytes, tmp_path: Path
) -> None:
    """A job that carries no setting is read the way the setting says."""

    asset_id = make_asset(client, picture_bytes, 0)
    answer = client.post(
        "/api/jobs",
        json={
            "tool_id": "quick",
            "connector_id": "local_comfy",
            "capability": "edit",
            "prompt": "edit exactly this",
            "engine_id": "edit",
            "references": [{"asset_id": asset_id}],
        },
    )
    assert answer.status_code == 202, answer.text
    record = client.app.state.jobs.get(answer.json()["job_id"])
    assert record is not None
    request = {
        key: value
        for key, value in record.request.items()
        if not key.startswith("_")
    }
    # A job of the time before the setting existed carries none.
    request.pop("pose_megapixels", None)
    connector = make_connector(tmp_path, defaults(shrink_pose_pictures=False))
    graph, _ = connector.build_workflow(
        JobSubmitRequest.model_validate(request),
        reference_images=["studio-mac/ref-1-pose.png"],
    )
    scales = scales_of(graph)
    assert scales["studio-mac/ref-1-pose.png"] == 1.0


# -- the pose pictures -------------------------------------------------------


def test_a_pose_picture_is_read_small_when_the_shrink_is_on() -> None:
    pose = pose_megapixels_of(defaults())
    assert pose == POSE_MEGAPIXELS
    graph, _ = build_qwen21_edit_gguf_workflow(
        load_template(QWEN_TEMPLATE),
        prompt="edit",
        reference_images=["studio-mac/ref-1.png", "studio-mac/ref-2-pose.png"],
        seed=1,
        filename_prefix="studio-mac/job/image",
        pose_megapixels=pose,
    )
    scales = scales_of(graph)
    assert scales["studio-mac/ref-1.png"] == 1.0
    assert scales["studio-mac/ref-2-pose.png"] == POSE_MEGAPIXELS


def test_a_pose_picture_is_read_like_any_other_when_the_shrink_is_off() -> None:
    pose = pose_megapixels_of(defaults(shrink_pose_pictures=False))
    assert pose is None
    graph, _ = build_qwen21_edit_gguf_workflow(
        load_template(QWEN_TEMPLATE),
        prompt="edit",
        reference_images=["studio-mac/ref-1.png", "studio-mac/ref-2-pose.png"],
        seed=1,
        filename_prefix="studio-mac/job/image",
        pose_megapixels=pose,
    )
    scales = scales_of(graph)
    assert scales["studio-mac/ref-1.png"] == 1.0
    assert scales["studio-mac/ref-2-pose.png"] == 1.0


def test_a_pose_picture_of_a_size_of_its_own_is_honoured() -> None:
    pose = pose_megapixels_of(defaults(pose_megapixels=0.4))
    assert pose == 0.4
    graph, _ = build_qwen21_edit_gguf_workflow(
        load_template(QWEN_TEMPLATE),
        prompt="edit",
        reference_images=["studio-mac/ref-1.png", "studio-mac/ref-2-pose.png"],
        seed=1,
        filename_prefix="studio-mac/job/image",
        pose_megapixels=pose,
    )
    scales = scales_of(graph)
    assert scales["studio-mac/ref-2-pose.png"] == 0.4


def test_the_klein_graph_reads_a_pose_picture_small() -> None:
    graph, _ = build_klein_edit(
        load_template(KLEIN_TEMPLATE),
        prompt="edit",
        reference_images=["studio-mac/ref-1.png", "studio-mac/ref-2-pose.png"],
        seed=1,
        filename_prefix="studio-mac/job/image",
        pose_megapixels=pose_megapixels_of(defaults()),
    )
    scales = scales_of(graph)
    assert scales["studio-mac/ref-1.png"] == 1.0
    assert scales["studio-mac/ref-2-pose.png"] == POSE_MEGAPIXELS


def test_the_klein_graph_reads_a_pose_picture_like_any_other_when_off() -> None:
    graph, _ = build_klein_edit(
        load_template(KLEIN_TEMPLATE),
        prompt="edit",
        reference_images=["studio-mac/ref-1.png", "studio-mac/ref-2-pose.png"],
        seed=1,
        filename_prefix="studio-mac/job/image",
        pose_megapixels=pose_megapixels_of(defaults(shrink_pose_pictures=False)),
    )
    scales = scales_of(graph)
    assert scales["studio-mac/ref-2-pose.png"] == 1.0


# -- the preferences ---------------------------------------------------------


def test_the_picture_limit_is_saved_and_comes_back(client: TestClient) -> None:
    answer = client.patch(
        "/api/preferences",
        json={"defaults": {"max_edit_pictures": 6}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    body = client.get("/api/preferences").json()
    assert body["defaults"]["max_edit_pictures"] == 6
    # The rest of the defaults keeps its value.
    assert body["defaults"]["engine"] == "turbo"
    assert body["defaults"]["width"] == 832


def test_the_pose_settings_are_saved_and_come_back(client: TestClient) -> None:
    answer = client.patch(
        "/api/preferences",
        json={"defaults": {"shrink_pose_pictures": False, "pose_megapixels": 0.5}},
        headers=HEAD,
    )
    assert answer.status_code == 200, answer.text
    body = client.get("/api/preferences").json()
    assert body["defaults"]["shrink_pose_pictures"] is False
    assert body["defaults"]["pose_megapixels"] == 0.5


def test_a_number_outside_the_bounds_is_refused(client: TestClient) -> None:
    for value in (0, 17):
        response = client.patch(
            "/api/preferences",
            json={"defaults": {"max_edit_pictures": value}},
            headers=HEAD,
        )
        assert response.status_code in (400, 422)
    for value in (0.05, 1.5):
        response = client.patch(
            "/api/preferences",
            json={"defaults": {"pose_megapixels": value}},
            headers=HEAD,
        )
        assert response.status_code in (400, 422)


def test_a_switch_is_not_a_number_of_pictures(client: TestClient) -> None:
    """A JSON true or false is refused where a number is asked for."""

    for value in (True, False):
        response = client.patch(
            "/api/preferences",
            json={"defaults": {"max_edit_pictures": value}},
            headers=HEAD,
        )
        assert response.status_code in (400, 422), response.text


def test_a_switch_is_not_a_number_of_megapixels(client: TestClient) -> None:
    """A JSON true or false is refused where a number is asked for."""

    for value in (True, False):
        response = client.patch(
            "/api/preferences",
            json={"defaults": {"pose_megapixels": value}},
            headers=HEAD,
        )
        assert response.status_code in (400, 422), response.text


def test_a_whole_number_of_megapixels_is_a_number(client: TestClient) -> None:
    """A number may be written without its decimals."""

    response = client.patch(
        "/api/preferences",
        json={"defaults": {"pose_megapixels": 1}},
        headers=HEAD,
    )
    assert response.status_code == 200, response.text
    body = client.get("/api/preferences").json()
    assert body["defaults"]["pose_megapixels"] == 1.0


def test_a_null_value_keeps_the_one_that_is_stored(client: TestClient) -> None:
    client.patch(
        "/api/preferences",
        json={"defaults": {"max_edit_pictures": 6, "pose_megapixels": 0.5}},
        headers=HEAD,
    )
    client.patch(
        "/api/preferences",
        json={"defaults": {"max_edit_pictures": None, "pose_megapixels": None}},
        headers=HEAD,
    )
    body = client.get("/api/preferences").json()
    assert body["defaults"]["max_edit_pictures"] == 6
    assert body["defaults"]["pose_megapixels"] == 0.5


# -- the order of the pictures ------------------------------------------------


def test_the_pictures_keep_the_order_they_were_sent_in(
    client: TestClient, picture_bytes: bytes
) -> None:
    """The pictures of an edit travel in one order.

    The source picture comes first, then the picks, then the extra
    pictures. The Mac keeps that order, so the numbers the prompt uses
    are the numbers of the references: the character is image 1, the pose
    is image 2, and the extra pictures that come after them move
    nothing.
    """

    asset_ids = [make_asset(client, picture_bytes, index) for index in range(4)]
    client.patch(
        "/api/preferences",
        json={"defaults": {"max_edit_pictures": 6}},
        headers=HEAD,
    )
    answer = client.post(
        "/api/jobs",
        json={
            "tool_id": "quick",
            "connector_id": "local_comfy",
            "capability": "edit",
            "prompt": "edit exactly this",
            "engine_id": "edit",
            "references": [{"asset_id": asset_id} for asset_id in asset_ids],
        },
    )
    assert answer.status_code == 202, answer.text
    record = client.app.state.jobs.get(answer.json()["job_id"])
    assert record is not None
    assert [
        item["id"] for item in record.request["inputs"]
    ] == asset_ids

    # The prompt numbers the picks the same way.
    assets = {
        asset_ids[0]: {
            "id": asset_ids[0],
            "source_id": "library",
            "kind": "character",
            "name": "A person",
            "origin": "asset:" + asset_ids[0],
            "materialization": "image",
        },
        asset_ids[1]: {
            "id": asset_ids[1],
            "source_id": "library",
            "kind": "pose",
            "name": "A pose",
            "origin": "asset:" + asset_ids[1],
            "materialization": "image",
        },
    }
    prompt = client.post(
        "/api/compose",
        json={
            "selection": {
                "mode": "picture",
                "character": asset_ids[0],
                "pose": asset_ids[1],
            },
            "assets": assets,
        },
    )
    assert prompt.status_code == 200, prompt.text
    text = prompt.json()["prompt"]
    assert "the person in image 1" in text
    assert "the pose in image 2" in text
    # The two pictures that come after them are not in the prompt: they
    # are pictures the model sees, and they earn no sentence.
    assert "image 3" not in text
    assert "image 4" not in text


# -- the poses in words ------------------------------------------------------


def test_a_word_pose_carries_no_picture_and_no_reference(
    client: TestClient, picture_bytes: bytes
) -> None:
    """The words of a pose are a pose, not a picture.

    They earn a sentence of their own, and they are no picture of their
    own: the numbers of the pictures do not move, the job carries them
    as words and not as a reference, and the limit of the edit does not
    count them.
    """

    answer = client.post(
        "/api/compose",
        json={
            "selection": {
                "mode": "picture",
                "character": "c1",
                "word_pose": "walking toward the camera mid-stride",
            },
            "assets": {
                "c1": {
                    "id": "c1",
                    "source_id": "library",
                    "kind": "character",
                    "name": "A person",
                    "origin": "asset:c1",
                    "materialization": "image",
                },
            },
        },
    )
    assert answer.status_code == 200, answer.text
    text = answer.json()["prompt"]
    assert "They are walking toward the camera mid-stride." in text
    assert "the person in image 1" in text
    # The words of the pose are no picture: they take no number.
    assert "image 2" not in text

    # The job body: the words travel with the job as words. They are no
    # reference of their own, so the limit of the edit does not count
    # them: an edit of three pictures with a word pose is an edit of
    # three pictures.
    asset_ids = [make_asset(client, picture_bytes, index) for index in range(3)]
    job = client.post(
        "/api/jobs",
        json={
            "tool_id": "quick",
            "connector_id": "local_comfy",
            "capability": "edit",
            "prompt": "edit exactly this",
            "engine_id": "edit",
            "width": None,
            "height": None,
            "references": [{"asset_id": asset_id} for asset_id in asset_ids],
            "word_pose": "walking toward the camera mid-stride",
        },
    )
    assert job.status_code == 202, job.text
    record = client.app.state.jobs.get(job.json()["job_id"])
    assert record is not None
    assert record.request["word_pose"] == "walking toward the camera mid-stride"
    # The references are the three that were sent: the words of the pose
    # are no picture, and they are no reference either.
    assert [
        item["id"] for item in record.request["inputs"]
    ] == asset_ids

    # The recipe of that job names the same three pictures and carries
    # the words of the pose beside them.
    recipe = client.get("/api/jobs/" + job.json()["job_id"] + "/recipe")
    assert recipe.status_code == 200, recipe.text
    assert [
        reference["id"] for reference in recipe.json()["references"]
    ] == asset_ids
    assert recipe.json()["word_pose"] == "walking toward the camera mid-stride"

    # One picture too many is refused, and the words of the pose are not
    # what is counted: the limit is the pictures.
    too_many = client.post(
        "/api/jobs",
        json={
            "tool_id": "quick",
            "connector_id": "local_comfy",
            "capability": "edit",
            "prompt": "edit exactly this",
            "engine_id": "edit",
            "width": None,
            "height": None,
            "references": [
                {"asset_id": asset_id}
                for asset_id in asset_ids + [make_asset(client, picture_bytes, 3)]
            ],
            "word_pose": "walking toward the camera mid-stride",
        },
    )
    assert too_many.status_code == 422, too_many.text


def test_a_selection_with_a_pose_picture_and_a_word_pose_is_refused(
    client: TestClient,
) -> None:
    """Two poses are one pose too many: the Mac refuses the selection."""

    answer = client.post(
        "/api/compose",
        json={
            "selection": {
                "mode": "picture",
                "pose": "p1",
                "word_pose": "standing upright",
            },
            "assets": {},
        },
    )
    assert answer.status_code == 400, answer.text


# -- the bootstrap -----------------------------------------------------------


def test_the_bootstrap_publishes_the_limit_of_every_engine(
    client: TestClient,
) -> None:
    limits = client.get("/api/bootstrap").json()["limits"]
    assert limits["max_references"] == 3
    assert limits["max_references_per_engine"]["edit"] == 3

    client.patch(
        "/api/preferences",
        json={"defaults": {"max_edit_pictures": 6}},
        headers=HEAD,
    )
    limits = client.get("/api/bootstrap").json()["limits"]
    assert limits["max_references"] == 6
    assert limits["max_references_per_engine"]["edit"] == 6


# -- the families that are not on this Mac yet --------------------------------


def test_the_families_that_are_not_on_this_mac_yet_are_not_listed() -> None:
    """A family that is not wired is not in the registry.

    The plans for the old FLUX.1 workflows and for the H3 model live in
    the dated plan, not in the live registry: a family that is listed here
    is one the studio can offer.
    """

    by_id = {family.id: family for family in FAMILIES}
    assert "flux1" not in by_id
    assert "h3" not in by_id
    # Krea 2 is a family of its own now: it has an engine and its files.
    # It is not here until the files are downloaded.
    assert by_id["krea2"].label == "Krea 2"
    assert by_id["krea2"].placeholder is False
    assert [engine.id for engine in by_id["krea2"].engines] == ["krea"]
    assert by_id["krea2"].unavailable_reason == (
        "Download the Krea 2 files in Settings"
    )


def test_a_family_that_is_not_wired_has_no_files_no_template_and_no_engine() -> None:
    for family in families():
        if not family.placeholder:
            continue
        assert family.files == ()
        assert family.template_name == ""
        assert family.engines == ()


def test_an_engine_of_a_family_that_is_not_here_is_never_offered() -> None:
    for family in FAMILIES:
        if not family.placeholder:
            continue
        # No engine of a placeholder family may be picked.
        assert family.engines == ()
    # An engine this Mac does not know belongs to the family that is here.
    assert family_of("flux1", fallback=DEFAULT_FAMILY).id == "qwen21"
    assert family_of("h3", fallback=DEFAULT_FAMILY).id == "qwen21"
    # And a caller that wants to know whether the engine is known here
    # gets nothing for it.
    assert family_of("flux1") is None
    assert family_of("h3") is None
    # The Krea engine is known here: it rides the Krea 2 family.
    assert family_of("krea").id == "krea2"
    assert family_of("edit").id == "qwen21"
