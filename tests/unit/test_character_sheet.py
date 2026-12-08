"""The card that is made in one picture: the whole sheet in one render.

Nothing here reaches the network: the graph is built from the template
that is shipped, and the picture service is a fake that answers with a
small picture.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from studio_mac import character_sheet
from studio_mac import pose_sheets
from studio_mac import sizes
from studio_mac.app import create_app
from studio_mac.connectors.base import (
    FetchResult,
    PollResult,
    SubmitContext,
    SubmitResult,
)
from studio_mac.models import JobState, ReferenceInput
from studio_mac.workflows import build_qwen21_edit_gguf_workflow

TEMPLATE = (
    Path(__file__).resolve().parents[2]
    / "studio_mac" / "vendor" / "qwen21_edit_gguf.api.json"
)

#: The speed LoRA of the model, as the template names it.

#: The size of the picture the fake connector hands back.
PICTURE_SIZE = (8, 6)


from tests.conftest import png_bytes


def load_template() -> dict:
    return json.loads(TEMPLATE.read_text(encoding="utf-8"))


def model_chain(graph: dict) -> list[tuple[str, dict]]:
    """The nodes of the chain of the model, from the sampler backwards."""

    sampler = None
    for node in graph.values():
        if node.get("class_type") == "KSampler":
            sampler = node
            break
    assert sampler is not None
    chain: list[tuple[str, dict]] = []
    link = (sampler.get("inputs") or {}).get("model")
    while isinstance(link, list) and len(link) == 2:
        node_id = str(link[0])
        node = graph.get(node_id)
        if node is None:
            break
        chain.append((node_id, node))
        link = (node.get("inputs") or {}).get("model")
    return chain


def sheet_graph(**overrides: Any) -> dict:
    """The graph of a sheet, as the picture service builds it."""

    arguments: dict[str, Any] = {
        "prompt": "draw the sheet",
        "reference_images": ["pose-sheet.png", "character.png"],
        "speed_lora": True,
        "seed": 7,
        "filename_prefix": "studio-mac/job/image",
        "lead_loras": [(character_sheet.POSESTUDIO_LORA, 1.0)],
    }
    arguments.update(overrides)
    graph, _save = build_qwen21_edit_gguf_workflow(load_template(), **arguments)
    return graph


# --------------------------------------------------------------------------
# the graph
# --------------------------------------------------------------------------


def test_the_pose_sheet_is_image_one_and_the_character_image_two() -> None:
    graph = sheet_graph()
    encode = [
        node
        for node in graph.values()
        if node.get("class_type") == "TextEncodeQwenImage21"
    ][0]
    inputs = encode["inputs"]
    def loaded_name(link: list[Any]) -> str:
        node = graph[str(link[0])]
        if node["class_type"] == "ImageScaleToTotalPixels":
            node = graph[str(node["inputs"]["image"][0])]
        assert node["class_type"] == "LoadImage"
        return str(node["inputs"]["image"])

    assert loaded_name(inputs["images.image_1"]) == "pose-sheet.png"
    assert loaded_name(inputs["images.image_2"]) == "character.png"


def test_a_sheet_without_the_speed_lora_still_rides_the_lora_of_the_sheets() -> None:
    chain = model_chain(sheet_graph(speed_lora=False))
    loras = [
        node
        for _node_id, node in chain
        if node.get("class_type") == "LoraLoaderModelOnly"
    ]
    assert [node["inputs"]["lora_name"] for node in loras] == [
        character_sheet.POSESTUDIO_LORA
    ]


# --------------------------------------------------------------------------
# the request
# --------------------------------------------------------------------------


def test_the_request_puts_the_sheet_first_and_the_words_last() -> None:
    request = character_sheet.build_sheet_request(
        engine_id="edit",
        connector_id="local_comfy",
        character=ReferenceInput(asset_id="character-1"),
        pose_sheet=ReferenceInput(asset_id="sheet-1"),
        words="she wears a black hoodie",
        width=1216,
        height=832,
    )
    assert request.references == [
        ReferenceInput(asset_id="sheet-1"),
        ReferenceInput(asset_id="character-1"),
    ]
    assert "black background" in request.prompt
    assert request.prompt.endswith("she wears a black hoodie")
    assert request.lead_loras[0].name == character_sheet.POSESTUDIO_LORA
    assert request.lead_loras[0].strength == 1.0
    assert request.speed_lora is True
    assert request.width == 1216
    assert request.height == 832


def test_a_single_pose_does_not_ask_for_five_views() -> None:
    request = character_sheet.build_sheet_request(
        engine_id="edit",
        connector_id="local_comfy",
        character=ReferenceInput(asset_id="character-1"),
        pose_sheet=ReferenceInput(asset_id="pose-1"),
        stock_sheet=False,
        width=1216,
        height=832,
    )
    assert request.prompt == (
        "Draw the character from image2 in the pose of image1. keep the "
        "character of image2 exactly. black background."
    )
    assert "5 views" not in request.prompt


def test_the_size_of_a_sheet_is_a_published_landscape_size() -> None:
    table = sizes.table_sizes(sizes.PROVEN_ALL)
    width, height = character_sheet.sheet_size(table)
    # The published landscape size that is closest to the shape of the
    # pose sheets, and never a size of its own.
    assert (width, height) == (1216, 832)


# --------------------------------------------------------------------------
# what may be made here
# --------------------------------------------------------------------------


def test_a_missing_lora_says_so() -> None:
    available, reason = character_sheet.availability("edit", [])
    assert available is False
    assert reason == "Needs the PoseStudio LoRA in the ComfyUI loras folder."


def test_the_lora_that_is_there_says_nothing() -> None:
    available, reason = character_sheet.availability(
        "edit", [character_sheet.POSESTUDIO_LORA]
    )
    assert available is True
    assert reason == ""


def test_a_picture_service_that_did_not_answer_is_not_a_missing_lora() -> None:
    available, reason = character_sheet.availability("edit", None)
    assert available is True
    assert reason == ""


def test_another_model_says_so() -> None:
    available, reason = character_sheet.availability(
        "klein", [character_sheet.POSESTUDIO_LORA]
    )
    assert available is False
    assert reason == "Needs Qwen Image 2.1 on this Mac."


# --------------------------------------------------------------------------
# the sheets of this Mac
# --------------------------------------------------------------------------


class SheetConnector:
    """A local connector that answers without a network.

    It says which LoRA files it holds, so that the screen may say whether
    the sheet may be made here.
    """

    def __init__(self, spec: Any, *, loras: list[str] | None = None) -> None:
        self.spec = spec
        self.loras = loras
        self.requests: list[Any] = []

    async def submit(self, context: SubmitContext) -> SubmitResult:
        self.requests.append(context.request)
        return SubmitResult(external_id=f"ext-{context.job_id}")

    async def poll(self, external_id: str) -> PollResult:
        return PollResult(state=JobState.COMPLETED, result={"fake": True})

    async def fetch(
        self, external_id: str, result: Any, destination: Path
    ) -> FetchResult:
        destination.mkdir(parents=True, exist_ok=True)
        path = destination / f".incoming-{external_id}.png"
        path.write_bytes(png_bytes(*PICTURE_SIZE))
        return FetchResult(files=(path,), mime_types=("image/png",), result=result)

    async def cancel(self, external_id: str) -> None:
        return None

    async def model_files(self) -> dict[str, list[str] | None]:
        return {"loras": self.loras}


@pytest.fixture
def make_client(settings, specs, monkeypatch):
    """A client with the card routes and one local connector."""

    monkeypatch.setattr("studio_mac.cards.POLL_INTERVAL_S", 0.01)

    def build(connector: Any) -> TestClient:
        app = create_app(
            settings=settings, connectors=[connector], seed_pose_sheets=True
        )
        return TestClient(app, headers={"X-Studio-Request": "1"})

    return build


def import_source(client: TestClient) -> str:
    """Put a picture in the gallery and return its job id."""

    response = client.post(
        "/api/jobs/import",
        content=png_bytes(*PICTURE_SIZE),
        headers={
            "Content-Type": "image/png",
            "X-Studio-Tool": "gallery-upload",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["job_id"]


def wait_for_card(client: TestClient, card_id: str, timeout: float = 30.0) -> dict:
    """Wait until the card reaches a state that will not change."""

    deadline = time.monotonic() + timeout
    progress: dict = {}
    while time.monotonic() < deadline:
        response = client.get("/api/cards/" + card_id)
        assert response.status_code == 200, response.text
        progress = response.json()
        if progress["state"] in ("completed", "failed", "cancelled"):
            return progress
        time.sleep(0.02)
    raise AssertionError(f"the card did not finish: {progress}")


def test_the_sheets_are_seeded_once(settings, fake_connectors) -> None:
    """The two sheets of this Mac are put in the Pose library, once."""

    first = create_app(
        settings=settings,
        connectors=list(fake_connectors),
        seed_pose_sheets=True,
    )
    with TestClient(first, headers={"X-Studio-Request": "1"}) as client:
        items = client.get("/api/assets?kind=pose").json()["items"]
    assert [item["display_name"] for item in items] == [
        pose_sheets.FULL_BODY_NAME,
        pose_sheets.HEAD_NAME,
    ]
    assert (settings.data_root / "runtime" / "pose-sheets-seeded").is_file()

    second = create_app(
        settings=settings,
        connectors=list(fake_connectors),
        seed_pose_sheets=True,
    )
    with TestClient(second, headers={"X-Studio-Request": "1"}) as client:
        items = client.get("/api/assets?kind=pose").json()["items"]
    assert len(items) == 2
    assert {item["pose_source"] for item in items} == {"stock_sheet"}


def test_the_screen_is_told_what_the_sheet_needs(make_client, specs) -> None:
    with make_client(SheetConnector(specs["local"]())) as client:
        answer = client.get("/api/cards/sheet")
        assert answer.status_code == 200, answer.text
        body = answer.json()
        assert body["available"] is True
        assert body["reason"] == ""
        assert body["default_asset_id"]


def test_a_missing_lora_greys_the_choice(make_client, specs) -> None:
    with make_client(SheetConnector(specs["local"](), loras=[])) as client:
        body = client.get("/api/cards/sheet").json()
        assert body["available"] is False
        assert body["reason"] == (
            "Needs the PoseStudio LoRA in the ComfyUI loras folder."
        )


def test_a_card_made_in_one_picture_is_one_render(make_client, specs) -> None:
    connector = SheetConnector(specs["local"](), loras=[character_sheet.POSESTUDIO_LORA])
    with make_client(connector) as client:
        source = import_source(client)
        sheets = client.get("/api/assets?kind=pose").json()["items"]
        sheet = sheets[0]
        started = client.post(
            "/api/cards",
            json={
                "source": {"job_id": source},
                "sheet_asset_id": sheet["asset_id"],
                "sheet_words": "she wears a black hoodie",
            },
        )
        assert started.status_code == 202, started.text
        answer = started.json()
        assert answer["total"] == 1

        progress = wait_for_card(client, answer["card_id"])
        assert progress["state"] == "completed", progress
        assert progress["job_id"] == progress["cell_job_ids"][0]

        assert len(connector.requests) == 1
        request = connector.requests[0]
        inputs = list(request.inputs)
        assert [item.id for item in inputs] == [sheet["asset_id"], source]
        assert "all 5 views" in request.prompt
        assert request.prompt.endswith("she wears a black hoodie")
        assert request.lead_loras[0].name == character_sheet.POSESTUDIO_LORA
        assert request.lead_loras[0].strength == 1.0
        assert (request.width, request.height) == (1216, 832)
        assert request.speed_lora is True


def test_an_uploaded_pose_uses_the_single_pose_prompt(make_client, specs) -> None:
    connector = SheetConnector(
        specs["local"](), loras=[character_sheet.POSESTUDIO_LORA]
    )
    with make_client(connector) as client:
        source = import_source(client)
        uploaded = client.post(
            "/api/assets?kind=pose&name=Standing",
            content=png_bytes(),
            headers={"Content-Type": "image/png"},
        )
        assert uploaded.status_code == 201, uploaded.text
        pose = uploaded.json()
        assert pose["pose_source"] == "other"

        started = client.post(
            "/api/cards",
            json={
                "source": {"job_id": source},
                "sheet_asset_id": pose["asset_id"],
            },
        )
        assert started.status_code == 202, started.text
        wait_for_card(client, started.json()["card_id"])
        assert connector.requests[-1].prompt == character_sheet.SINGLE_POSE_PROMPT


def test_a_card_made_in_one_picture_needs_the_lora(make_client, specs) -> None:
    with make_client(SheetConnector(specs["local"](), loras=[])) as client:
        source = import_source(client)
        sheet = client.get("/api/assets?kind=pose").json()["items"][0]
        refused = client.post(
            "/api/cards",
            json={
                "source": {"job_id": source},
                "sheet_asset_id": sheet["asset_id"],
            },
        )
        assert refused.status_code == 422, refused.text
