"""The Advisor: the agreement, the answer, the busy Mac and the key.

Nothing here reaches the network: the cloud call is answered by a mock
transport, and the key only ever lives in the environment of the test.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import struct
import zlib
from typing import Callable

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from studio_mac.models import AdviseRequest, AssetKind

SECRET = "s" + "k-studio-mac-secret-4c1f9a"

#: The header every change carries.
HEAD = {"X-Studio-Request": "1"}


@pytest.fixture(autouse=True)
def enabled_chat_services(client: TestClient) -> None:
    client.patch("/api/settings/runtime", json={"services": {
        "minimax_image": {"enabled": True}, "xai_grok": {"enabled": True},
        "openai": {"enabled": True}, "venice": {"enabled": True},
        "meta_muse": {"enabled": True},
    }}, headers=HEAD)

#: A request the operator agreed to.
PROMPT = {
    "prompt": "a dog in a park",
    "mode": "picture",
    "offbox_consent": True,
}


def png_bytes(width: int = 8, height: int = 8) -> bytes:
    """A small valid picture, built without any library."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    raw = b"".join(b"\x00" + b"\x0c\x22\x38" * width for _ in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def answer(text: str) -> httpx.Response:
    """The cloud, answering in the Anthropic dialect."""

    return httpx.Response(200, json={"content": [{"type": "text", "text": text}]})


@pytest.fixture(autouse=True)
def public_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every call goes through the safe http of this product.

    The name is resolved again for every request and every answer is
    looked at: the address here is a public one.
    """

    monkeypatch.setattr(
        "studio_mac.safe_http.socket.getaddrinfo",
        lambda _host, _port, *_args, **_kwargs: [
            (None, None, None, None, ("93.184.216.34", 0))
        ],
    )


@pytest.fixture
def cloud(client: TestClient) -> Callable[[Callable[[httpx.Request], httpx.Response]], None]:
    """A Mac whose cloud answers without a network."""

    def install(handler: Callable[[httpx.Request], httpx.Response]) -> None:
        client.app.state.client = httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        )

    return install


@pytest.fixture
def sent(
    client: TestClient, cloud, monkeypatch: pytest.MonkeyPatch
) -> list[httpx.Request]:
    """The requests the cloud received, and the key to make them."""

    monkeypatch.setenv("MINIMAX_API_KEY", SECRET)
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return answer('{"suggestion": "a dog in a park", "notes": []}')

    cloud(handler)
    return requests


def library_picture(client: TestClient, kind: str, name: str, content: bytes | None = None) -> str:
    """A library picture on this Mac, and its id."""

    record = client.app.state.assets.create_from_bytes(
        kind=AssetKind(kind),
        display_name=name,
        content=content or png_bytes(),
        mime_type="image/png",
    )
    return record.asset_id


def request_words(request: httpx.Request) -> str:
    """The words the Advisor was shown."""

    body = json.loads(request.content)
    content = body["messages"][0]["content"]
    if isinstance(content, str):
        return content
    return "\n".join(
        str(part.get("text") or "") for part in content if part.get("type") == "text"
    )


def request_pictures(request: httpx.Request) -> list[dict]:
    """The picture blocks the Advisor was shown, in the order they went."""

    body = json.loads(request.content)
    content = body["messages"][0]["content"]
    if not isinstance(content, list):
        return []
    return [part for part in content if part.get("type") == "image"]


def picture_size(data: bytes) -> tuple[int, int]:
    """The size of a picture, in pixels."""

    from PIL import Image

    with Image.open(io.BytesIO(data)) as image:
        return image.size


# -- the agreement -----------------------------------------------------------


def test_the_words_may_not_go_without_the_agreement(
    client: TestClient, cloud
) -> None:
    cloud(lambda request: answer("{}"))
    missing = client.post(
        "/api/advise", json={"prompt": "a dog in a park", "mode": "picture"}
    )
    assert missing.status_code in (400, 422)
    refused = client.post("/api/advise", json={**PROMPT, "offbox_consent": False})
    assert refused.status_code in (400, 422)


def test_an_advice_request_accepts_video_mode() -> None:
    request = AdviseRequest(
        prompt="a kite rises in the wind",
        mode="video",
        offbox_consent=True,
    )

    assert request.mode == "video"


def test_the_advisor_is_off_when_the_operator_turned_it_off(
    client: TestClient, cloud
) -> None:
    cloud(lambda request: answer("{}"))
    client.put("/api/preferences", json={"advisor": {"enabled": False}}, headers=HEAD)
    response = client.post("/api/advise", json=PROMPT)
    assert response.status_code == 409
    assert response.json()["code"] == "advisor_off"


def test_a_mac_without_a_key_says_what_is_missing(
    client: TestClient, cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("MINIMAX_API_KEY", "XAI_API_KEY", "OPENAI_API_KEY", "VENICE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    cloud(lambda request: answer("{}"))
    response = client.post("/api/advise", json=PROMPT)
    assert response.status_code == 503
    assert response.json()["code"] == "advisor_not_configured"
    assert "MiniMax" in response.json()["message"]


def test_the_first_provider_with_a_key_takes_over_without_changing_preferences(
    client: TestClient, cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("MINIMAX_API_KEY", "XAI_API_KEY", "VENICE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", SECRET)
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": '{"suggestion": "a dog in a park", "notes": []}',
                        }
                    }
                ]
            },
        )

    cloud(handler)
    options = client.get("/api/advisor/options").json()
    assert options["in_effect"] == {
        "advisor": {"provider": "openai", "model": "gpt-5.4-mini"},
        "describe": {"provider": "openai", "model": "gpt-5.4-mini"},
        # The agent never falls back: it stays on what Settings say. The
        # name of it is there too, and whether this Mac may use it.
        "agent": {
            "provider": "xai",
            "model": "grok-4.20-0309-non-reasoning",
            "label": "Grok (xAI)",
            "allowed_in_edition": True,
        },
    }

    response = client.post("/api/advise", json=PROMPT)
    assert response.status_code == 200, response.text
    assert response.json()["model"] == "gpt-5.4-mini"
    assert len(sent) == 1
    assert sent[0].headers["host"] == "api.openai.com"
    assert json.loads(sent[0].content)["model"] == "gpt-5.4-mini"
    preferences = client.get("/api/preferences").json()
    assert preferences["advisor"]["provider"] == "minimax"
    assert preferences["describe"]["provider"] == "minimax"


# -- the answer --------------------------------------------------------------


def test_the_answer_becomes_a_suggestion_and_notes(
    client: TestClient, cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MINIMAX_API_KEY", SECRET)
    cloud(
        lambda request: answer(
            '{"suggestion": "a dog in a park, soft evening light", '
            '"notes": ["Added the light"]}'
        )
    )
    response = client.post("/api/advise", json=PROMPT)
    assert response.status_code == 200
    body = response.json()
    assert body["suggestion"] == "a dog in a park, soft evening light"
    assert body["notes"] == ["Added the light"]
    assert body["model"] == "MiniMax-M3"
    assert body["elapsed_ms"] >= 0


def test_an_answer_in_a_code_fence_is_read(
    client: TestClient, cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MINIMAX_API_KEY", SECRET)
    cloud(
        lambda request: answer(
            '```json\n{"suggestion": "a dog in a park", '
            '"notes": ["Kept the dog"]}\n```'
        )
    )
    body = client.post("/api/advise", json=PROMPT).json()
    assert body["suggestion"] == "a dog in a park"
    assert body["notes"] == ["Kept the dog"]


def test_an_answer_that_is_not_json_becomes_the_suggestion(
    client: TestClient, cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MINIMAX_API_KEY", SECRET)
    cloud(lambda request: answer("a dog in a park, soft evening light"))
    body = client.post("/api/advise", json=PROMPT).json()
    assert body["suggestion"] == "a dog in a park, soft evening light"
    assert body["notes"] == []


def test_the_words_go_the_way_the_description_service_asks(
    client: TestClient, cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MINIMAX_API_KEY", SECRET)
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return answer('{"suggestion": "a dog in a park", "notes": []}')

    cloud(handler)
    client.post("/api/advise", json=PROMPT)

    assert len(sent) == 1
    request = sent[0]
    assert request.url.path == "/anthropic/v1/messages"
    assert request.headers["anthropic-version"] == "2023-06-01"
    assert request.headers["x-api-key"] == SECRET
    body = json.loads(request.content)
    assert body["model"] == "MiniMax-M3"
    assert "a dog in a park" in body["messages"][0]["content"]
    assert isinstance(body.get("system"), str)


def test_a_service_that_fails_is_asked_once_more(
    client: TestClient, cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MINIMAX_API_KEY", SECRET)
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(500, text="the service is busy")

    cloud(handler)
    response = client.post("/api/advise", json=PROMPT)
    assert response.status_code == 502
    assert len(calls) == 2


def test_the_key_never_shows_up_in_the_answer_or_in_the_log(
    client: TestClient, cloud, monkeypatch: pytest.MonkeyPatch, caplog
) -> None:
    monkeypatch.setenv("MINIMAX_API_KEY", SECRET)
    cloud(lambda request: answer('{"suggestion": "a dog in a park", "notes": []}'))
    with caplog.at_level(logging.DEBUG):
        response = client.post("/api/advise", json=PROMPT)
    assert response.status_code == 200
    assert SECRET not in response.text
    assert SECRET not in caplog.text


# -- one at a time -----------------------------------------------------------


def test_a_second_request_is_refused_while_the_first_thinks(
    client: TestClient, cloud, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MINIMAX_API_KEY", SECRET)
    cloud(lambda request: answer('{"suggestion": "a dog in a park", "notes": []}'))

    class _Busy:
        """A lock that is already held."""

        def locked(self) -> bool:
            return True

        async def __aenter__(self) -> "_Busy":
            return self

        async def __aexit__(self, *exc_info: object) -> bool:
            return False

    client.app.state.advisor_lock = _Busy()
    response = client.post("/api/advise", json=PROMPT)
    assert response.status_code == 409
    assert response.json()["code"] == "advisor_busy"


async def test_only_one_advice_at_a_time(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MINIMAX_API_KEY", SECRET)

    class _Gate(httpx.AsyncBaseTransport):
        """A cloud that waits until the test lets it answer."""

        def __init__(self) -> None:
            self.entered = asyncio.Event()
            self.release = asyncio.Event()

        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            self.entered.set()
            await self.release.wait()
            return answer('{"suggestion": "a dog in a park", "notes": []}')

    gate = _Gate()
    async with app.router.lifespan_context(app):
        app.state.client = httpx.AsyncClient(transport=gate)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
            headers={"X-Studio-Request": "1"},
        ) as caller:
            enabled = await caller.patch(
                "/api/settings/runtime",
                json={"services": {"minimax_image": {"enabled": True}}},
            )
            assert enabled.status_code == 200
            first = asyncio.create_task(caller.post("/api/advise", json=PROMPT))
            await asyncio.wait_for(gate.entered.wait(), timeout=5)
            second = await caller.post("/api/advise", json=PROMPT)
            gate.release.set()
            finished = await first

    assert second.status_code == 409
    assert second.json()["code"] == "advisor_busy"
    assert finished.status_code == 200


# -- the settings ------------------------------------------------------------


def test_the_advisor_starts_with_the_shipped_defaults(client: TestClient) -> None:
    body = client.get("/api/preferences").json()
    assert body["advisor"] == {
        "enabled": True,
        "provider": "minimax",
        "model": "MiniMax-M3",
        "style": "light",
        "ask_each_time": True,
        "max_words": 120,
        "extra_guidance": "",
        "level": "structure",
        "rules": "",
        "family_rules": {},
        "picture_rules": "",
        "advanced_rules": "",
    }


def test_the_advisor_settings_are_saved_and_come_back(client: TestClient) -> None:
    wanted = {
        "enabled": False,
        "provider": "minimax",
        "model": "MiniMax-M3",
        "style": "rewrite",
        "ask_each_time": False,
        "max_words": 200,
        "extra_guidance": "always natural skin texture",
        "level": "details",
        "rules": "",
        "family_rules": {"model_rules": "- One clear idea."},
        "picture_rules": "",
        "advanced_rules": "",
    }
    saved = client.put("/api/preferences", json={"advisor": wanted}, headers=HEAD).json()
    assert saved["advisor"] == wanted
    assert client.get("/api/preferences").json()["advisor"] == wanted


def test_a_bad_advisor_setting_is_refused(client: TestClient) -> None:
    bad_settings = [
        {"provider": "local"},
        {"style": "wild"},
        {"max_words": 10},
        {"max_words": 5000},
        {"max_words": "120"},
        {"model": "with a space"},
        {"model": ""},
        {"extra_guidance": "x" * 401},
        {"rules": "x" * 4001},
        {"family_rules": {"model_rules": "x" * 4001}},
        {"family_rules": {"no_such_family": "Say it plainly."}},
        {"family_rules": "not a mapping"},
        {"picture_rules": "x" * 4001},
        {"enabled": "yes"},
        {"ask_each_time": 1},
        {"unknown": True},
    ]
    for bad in bad_settings:
        response = client.put("/api/preferences", json={"advisor": bad}, headers=HEAD)
        assert response.status_code in (400, 422), bad


def test_a_text_for_a_family_this_mac_does_not_know_is_refused(
    client: TestClient,
) -> None:
    """Only the families of the registry may hold a text of their own."""

    response = client.patch(
        "/api/preferences",
        json={"advisor": {"family_rules": {"no_such_family": "Say it plainly."}}},
        headers=HEAD,
    )
    assert response.status_code == 422, response.text
    # Nothing was written: the mapping of the Mac is untouched.
    body = client.get("/api/preferences").json()
    assert body["advisor"]["family_rules"] == {}


def test_the_advisor_is_saved_alone(client: TestClient) -> None:
    client.put("/api/preferences", json={"advisor": {"enabled": False}}, headers=HEAD)
    body = client.get("/api/preferences").json()
    assert body["advisor"]["enabled"] is False
    # The rest of the preferences keeps its value.
    assert body["defaults"]["engine"] == "turbo"


# -- the levels: what reaches the model ---------------------------------------


def _ask(client: TestClient, level: str, references: list, **extra) -> None:
    envelope = {
        name: extra.pop(name)
        for name in ("include_private", "skip_private")
        if name in extra
    }
    body = {**PROMPT, **envelope, "level": level,
            "details": {"shape": {"width": 832, "height": 1216}, "engine_id": "edit",
                        "capability": "edit", "references": references, **extra}}
    response = client.post("/api/advise", json=body, headers=HEAD)
    assert response.status_code == 200, response.text


def test_structure_sends_numbers_and_roles_only(client: TestClient, sent) -> None:
    asset_id = library_picture(client, "location", "Paris balcony", png_bytes(64, 64))
    _ask(client, "structure",
         [{"n": 1, "role": "location", "asset_id": asset_id, "name": "client name"}],
         style="Picasso", extra="add a scarf")
    words = request_words(sent[0])
    assert "image 1" in words and "location" in words
    assert "Paris balcony" not in words and "client name" not in words
    assert "Picasso" not in words and "scarf" not in words
    assert request_pictures(sent[0]) == []


def test_the_words_of_a_pose_reach_the_model_at_every_level(
    client: TestClient, sent
) -> None:
    """A pose in words is a pose of its own.

    The structure level takes away the names and the extra words, never
    the pose: the model has to know the pose, even when it sees no
    picture of it.
    """

    for level in ("structure", "details", "pictures"):
        _ask(client, level, [], pose_words="walking toward the camera mid-stride")
        words = request_words(sent[-1])
        assert "Pose: walking toward the camera mid-stride." in words


def test_details_uses_the_macs_own_names_and_no_pictures(client: TestClient, sent) -> None:
    asset_id = library_picture(client, "location", "Paris balcony", png_bytes(64, 64))
    _ask(client, "details",
         [{"n": 1, "role": "location", "asset_id": asset_id, "name": "client name"}],
         extra="add a scarf")
    words = request_words(sent[0])
    assert "Paris balcony" in words and "client name" not in words
    assert "scarf" in words
    assert request_pictures(sent[0]) == []


def test_the_details_level_names_both_characters(client: TestClient, sent) -> None:
    """Two people in the picture are named, each one of them.

    The names come from the records of the Mac, never from the client.
    """

    first = library_picture(client, "character", "Mara", png_bytes(64, 64))
    second = library_picture(client, "character", "Ben", png_bytes(64, 64))
    _ask(client, "details",
         [{"n": 1, "role": "character", "asset_id": first, "name": "client name"},
          {"n": 2, "role": "character", "asset_id": second, "name": "client name"}])
    words = request_words(sent[0])
    assert "image 1 = person 'Mara'" in words
    assert "image 2 = person 'Ben'" in words
    assert "client name" not in words


def test_the_structure_level_tells_the_two_characters_apart(
    client: TestClient, sent
) -> None:
    """Two people are two pictures, even when no name is given."""

    first = library_picture(client, "character", "Mara", png_bytes(64, 64))
    second = library_picture(client, "character", "Ben", png_bytes(64, 64))
    _ask(client, "structure",
         [{"n": 1, "role": "character", "asset_id": first},
          {"n": 2, "role": "character", "asset_id": second}])
    words = request_words(sent[0])
    assert "image 1 = person" in words
    assert "image 2 = person" in words
    assert "Mara" not in words and "Ben" not in words


def test_pictures_attaches_small_copies_in_order(client: TestClient, sent) -> None:
    first = library_picture(client, "character", "Mara", png_bytes(1600, 1200))
    second = library_picture(client, "location", "Paris balcony", png_bytes(900, 1400))
    _ask(client, "pictures", [{"n": 1, "role": "character", "asset_id": first},
                              {"n": 2, "role": "location", "asset_id": second}])
    pictures = request_pictures(sent[0])
    assert len(pictures) == 2
    for block in pictures:
        size = picture_size(base64.b64decode(block["source"]["data"]))
        assert max(size) <= 768


def test_a_missing_picture_is_skipped_not_fatal(client: TestClient, sent) -> None:
    _ask(client, "pictures", [{"n": 1, "role": "location", "asset_id": "0" * 32}])
    assert request_pictures(sent[0]) == []


def test_a_file_name_is_never_sent_as_a_picture_name() -> None:
    from studio_mac.advisor import is_file_name, with_names

    for name in ("IMG-4161", "DSC01234.JPG", "PXL_20261101_123456", "photo.png", "a3f9c2d1e4b5a6c7"):
        assert is_file_name(name)
    for name in ("Paris balcony at dusk", "Anna", "Red dress 2"):
        assert not is_file_name(name)
    details = {"references": [{"n": 1, "role": "character"}, {"n": 2, "role": "pose"}]}
    named = with_names(details, {1: "Anna", 2: "IMG-4161"})
    assert named["references"][0]["name"] == "Anna"
    assert "name" not in named["references"][1]


def test_the_rules_forbid_names_in_the_prompt() -> None:
    from studio_mac.advisor import PICTURE_RULES

    assert "Never write a picture's name" in PICTURE_RULES


def test_the_instruction_carries_the_model_best_practice() -> None:
    from studio_mac import advisor

    assert "Best practice for Qwen-Image 2.1" in advisor.MODEL_RULES
    assert "lock the identity" in advisor.PICTURE_RULES


def test_every_instruction_includes_the_model_best_practice() -> None:
    from studio_mac.advisor import UNKNOWN_MODEL_RULES, build_system_prompt

    text = build_system_prompt(mode="edit", style="light", max_words=80, extra_guidance="")
    assert UNKNOWN_MODEL_RULES in text


def test_clothing_only_comes_from_an_outfit_or_the_operator() -> None:
    from studio_mac.advisor import build_system_prompt

    text = build_system_prompt(mode="picture", style="rewrite", max_words=80, extra_guidance="")
    assert "Clothing comes only from an outfit picture" in text


# -- the instruction the operator may write -----------------------------------

#: The instruction this Mac shipped before the operator could change it. The
#: text the model is given must still start with it, byte for byte.
OLD_BASE_RULES = (
    "You are the Advisor of a picture studio that runs on one Mac. You write "
    "image prompts for Qwen-Image 2.1, the model that draws the pictures on "
    "that Mac.\n\n"
    "Answer with one JSON object and nothing else:\n"
    '{"suggestion": "the improved prompt", "notes": ["one short line", '
    '"another short line"]}\n\n'
    "Rules:\n"
    "- Keep the subject, the people and the intent of the operator's own "
    "words. You improve the prompt, you never change the idea behind it.\n"
    "- Write in concrete visual words: light, lens, camera, distance, "
    "composition, materials, colour, texture, weather, time of day.\n"
    "- Do not name an artist, a brand or a celebrity the operator did not "
    "name.\n"
    "- Clothing comes only from an outfit picture or from the operator's own "
    "words. When no outfit picture is attached, do not describe, add, layer "
    "or change any clothing beyond what the operator wrote, and do not "
    "describe the clothes seen in the other pictures.\n"
    "- Stay within the word limit you are given.\n"
    "- The result must be tasteful, safe and of editorial quality. Never "
    "refuse and never lecture: if a request cannot be made as it stands, "
    "write the nearest good prompt instead and say so in a note.\n"
    "- The notes are one short line each, saying what you changed. Between "
    "one and four of them. One note may be a best-practice tip for this "
    "model or these pictures that the operator can act on (for example a "
    "better pose picture or a clearer face picture)."
)

#: The shipped picture modes: a plain one, one with pictures, and style.
INSTRUCTION_CASES = [
    {
        "mode": "picture",
        "style": "light",
        "max_words": 120,
        "extra_guidance": "",
        "level": "structure",
        "details": {"shape": {"width": 832, "height": 1216}},
    },
    {
        "mode": "edit",
        "style": "rewrite",
        "max_words": 200,
        "extra_guidance": "always natural skin texture",
        "level": "pictures",
        "details": {
            "shape": {"width": 832, "height": 1216},
            "capability": "edit",
            "references": [
                {"n": 1, "role": "character"},
                {"n": 2, "role": "pose"},
            ],
        },
    },
    {
        "mode": "style",
        "style": "light",
        "max_words": 120,
        "extra_guidance": "",
        "level": "details",
        "details": {},
    },
]


def test_the_shipped_instruction_has_a_model_neutral_header() -> None:
    from studio_mac.advisor import (
        ANSWER_FORMAT,
        DEFAULT_RULES,
        MODEL_RULES,
        PICTURE_RULES,
        UNKNOWN_MODEL_RULES,
        build_system_prompt,
    )

    assert "picture engine chosen by the operator" in ANSWER_FORMAT
    assert "Qwen-Image" not in ANSWER_FORMAT
    assert DEFAULT_RULES in build_system_prompt(
        mode="picture", style="light", max_words=80, extra_guidance=""
    )
    for arguments in INSTRUCTION_CASES:
        plain = build_system_prompt(**arguments)
        empty = build_system_prompt(
            **arguments,
            custom={"rules": "", "model_rules": "", "picture_rules": ""},
        )
        assert plain == empty, arguments
        assert plain.startswith(ANSWER_FORMAT), arguments
        assert DEFAULT_RULES in plain, arguments
        assert UNKNOWN_MODEL_RULES in plain, arguments
        assert MODEL_RULES not in plain, arguments
        if arguments["details"].get("references"):
            assert PICTURE_RULES in plain, arguments


def test_video_instruction_uses_video_intro_and_motion_rules() -> None:
    from studio_mac.advisor import (
        FLUX_MODEL_RULES,
        KREA_MODEL_RULES,
        MODEL_RULES,
        MODE_RULES,
        VIDEO_ANSWER_FORMAT,
        VIDEO_MODEL_RULES,
        build_system_prompt,
    )

    text = build_system_prompt(
        mode="video",
        style="light",
        max_words=80,
        extra_guidance="",
        details={"engine_id": "a-video-engine", "capability": "t2i"},
    )

    assert text.startswith(VIDEO_ANSWER_FORMAT)
    assert MODE_RULES["video"] in text
    assert VIDEO_MODEL_RULES in text
    assert MODEL_RULES not in text
    assert FLUX_MODEL_RULES not in text
    assert KREA_MODEL_RULES not in text


def test_a_custom_rules_text_takes_the_place_of_the_shipped_one() -> None:
    from studio_mac.advisor import (
        ANSWER_FORMAT,
        DEFAULT_RULES,
        LEVEL_RULES,
        build_system_prompt,
    )

    text = build_system_prompt(
        mode="picture",
        style="light",
        max_words=80,
        extra_guidance="",
        level="details",
        custom={"rules": "- Only the face, in window light."},
    )
    assert "- Only the face, in window light." in text
    assert DEFAULT_RULES not in text
    assert ANSWER_FORMAT in text
    assert LEVEL_RULES["details"] in text


def test_a_custom_picture_rule_is_left_out_without_pictures() -> None:
    from studio_mac.advisor import build_system_prompt

    custom = {"picture_rules": "- Call every picture by its number."}
    without = build_system_prompt(
        mode="picture",
        style="light",
        max_words=80,
        extra_guidance="",
        details={"shape": {"width": 832, "height": 1216}},
        custom=custom,
    )
    assert "- Call every picture by its number." not in without

    with_pictures = build_system_prompt(
        mode="picture",
        style="light",
        max_words=80,
        extra_guidance="",
        details={"references": [{"n": 1, "role": "character"}]},
        custom=custom,
    )
    assert "- Call every picture by its number." in with_pictures


def test_the_custom_rules_reach_the_model(client: TestClient, sent) -> None:
    client.patch(
        "/api/preferences",
        json={"advisor": {"rules": "- Only the face, in window light."}},
        headers=HEAD,
    )
    _ask(client, "structure", [])
    body = json.loads(sent[0].content)
    assert "- Only the face, in window light." in body["system"]


def test_a_patch_saves_the_rules_and_an_empty_text_puts_them_back(
    client: TestClient,
) -> None:
    saved = client.patch(
        "/api/preferences",
        json={"advisor": {"rules": "- Only the face, in window light."}},
        headers=HEAD,
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["advisor"]["rules"] == "- Only the face, in window light."
    assert client.get("/api/preferences").json()["advisor"]["rules"] == \
        "- Only the face, in window light."

    # A null keeps the text: there is nothing to clear it to.
    kept = client.patch(
        "/api/preferences", json={"advisor": {"rules": None}}, headers=HEAD
    )
    assert kept.status_code == 200, kept.text
    assert kept.json()["advisor"]["rules"] == "- Only the face, in window light."

    # An empty text puts the shipped text back.
    back = client.patch(
        "/api/preferences", json={"advisor": {"rules": ""}}, headers=HEAD
    )
    assert back.status_code == 200, back.text
    assert back.json()["advisor"]["rules"] == ""
    assert client.get("/api/preferences").json()["advisor"]["rules"] == ""


def test_the_other_two_instruction_texts_are_saved_the_same_way(
    client: TestClient,
) -> None:
    saved = client.patch(
        "/api/preferences",
        json={
            "advisor": {
                "family_rules": {"model_rules": "- One clear idea."},
                "picture_rules": "- Call every picture by its number.",
            }
        },
        headers=HEAD,
    )
    assert saved.status_code == 200, saved.text
    body = client.get("/api/preferences").json()["advisor"]
    assert body["family_rules"] == {"model_rules": "- One clear idea."}
    assert body["picture_rules"] == "- Call every picture by its number."


def test_the_text_of_a_family_reaches_the_model(client: TestClient, sent) -> None:
    """The text the operator wrote for a family is the text that goes out."""

    client.patch(
        "/api/preferences",
        json={"advisor": {"family_rules": {"krea_model_rules": "Say it plainly."}}},
        headers=HEAD,
    )
    _ask(client, "structure", [], engine_id="krea")
    body = json.loads(sent[0].content)
    assert "Say it plainly." in body["system"]
    assert "Best practice for Krea 2 on this Mac:" not in body["system"]


def test_the_advanced_craft_rides_every_instruction_and_can_be_replaced() -> None:
    from studio_mac.advisor import ADVANCED_RULES, DEFAULT_RULES, build_system_prompt

    text = build_system_prompt(mode="picture", style="rewrite", max_words=80, extra_guidance="")
    assert ADVANCED_RULES in text and DEFAULT_RULES in text
    custom = build_system_prompt(mode="picture", style="rewrite", max_words=80, extra_guidance="",
                                 custom={"advanced_rules": "- Only this."})
    assert "- Only this." in custom and ADVANCED_RULES not in custom and DEFAULT_RULES in custom


def test_a_clip_edit_keeps_its_tags_and_uses_the_video_rules() -> None:
    from studio_mac.advisor import MODE_RULES, MODEL_RULES, VIDEO_MODEL_RULES, build_system_prompt

    text = build_system_prompt(
        mode="video_edit", style="light", max_words=80, extra_guidance="",
        details={"capability": "t2i"},
    )
    assert MODE_RULES["video_edit"] in text
    assert "@Video1" in MODE_RULES["video_edit"]
    assert VIDEO_MODEL_RULES in text
    assert MODEL_RULES not in text


def test_clip_capabilities_describe_the_real_operation() -> None:
    from studio_mac.advisor import CAPABILITY_WORDS
    from studio_mac.models import AdviseDetails

    assert AdviseDetails(capability="i2v").capability == "i2v"
    assert AdviseDetails(capability="audio").capability == "audio"
    assert CAPABILITY_WORDS["i2v"] == "animates a picture into a video"
    assert CAPABILITY_WORDS["audio"] == "makes sound from words"
    assert CAPABILITY_WORDS["v2v"] == "edits an existing video"


def test_the_clip_advisor_keeps_media_tags_and_avoids_seconds() -> None:
    from studio_mac.advisor import MODE_RULES

    assert "@Image1" in MODE_RULES["video"] and "@Video1" in MODE_RULES["video"]
    assert "exactly as written" in MODE_RULES["video"]
    assert "instead of seconds" in MODE_RULES["video"]


def test_a_clip_gets_no_still_photo_craft_and_hears_of_its_clips() -> None:
    from studio_mac.advisor import ADVANCED_RULES, build_system_prompt, build_view

    text = build_system_prompt(mode="video", style="light", max_words=80,
                               extra_guidance="", details={"capability": "t2i"})
    assert ADVANCED_RULES not in text
    assert "\n\n\n\n" not in text
    picture = build_system_prompt(mode="picture", style="light", max_words=80,
                                  extra_guidance="", details={})
    assert ADVANCED_RULES in picture

    view = build_view(level="structure", details={"videos": 1, "sounds": 0,
                      "references": [{"n": 1, "role": "location"}, {"n": 2, "role": "outfit"}]})
    assert "Clips: 1 attached (@Video1)" in view.text
    assert "image 1 = location" in view.text and "image 2 = outfit" in view.text
