"""The writer of a title card: the program, the remix and the refusals.

The chat service is a fake one here: the call is answered by a mock, so
nothing leaves this Mac, no key is read and no program is ever run.
"""

from __future__ import annotations

import logging

from fastapi.testclient import TestClient
import pytest

from studio_mac import advisor


#: The header every change carries.
HEAD = {"X-Studio-Request": "1"}

#: The key of the chat service in the test.
SECRET = "sk-studio-mac-secret-4c1f9a"

#: The words the operator types.
DESCRIPTION = "a quiet title card for a film"

#: A program the writer may have written.
CARD = """const DURATION = 4;

function draw(ctx, t, w, h) {
  ctx.fillStyle = "#101418";
  ctx.fillRect(0, 0, w, h);
  ctx.fillStyle = "#f2f4f7";
  ctx.font = "64px sans-serif";
  ctx.textAlign = "center";
  ctx.fillText("The Quiet Hour", w / 2, h / 2);
}
"""

#: What the operator asks for.
REQUEST = {
    "description": DESCRIPTION,
    "shape": "landscape",
}

#: What the operator is told when the answer cannot be used.
UNUSABLE = "The writer's answer could not be used. Try again."


class FakeChat:
    """The chat service of the writer, faked.

    It answers with the text the test gives it, and it keeps every call it
    was given, so that a test may look at what the writer asked for.
    """

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.answer = ""

    async def call_model(self, **kwargs):
        self.calls.append(kwargs)
        return self.answer


@pytest.fixture(autouse=True)
def enabled_chat_services(client: TestClient) -> None:
    """The chat services of this Mac are on, as they are in the studio."""

    client.patch("/api/settings/runtime", json={"services": {
        "minimax_image": {"enabled": True}, "xai_grok": {"enabled": True},
        "openai": {"enabled": True}, "venice": {"enabled": True},
        "meta_muse": {"enabled": True},
    }}, headers=HEAD)


@pytest.fixture
def chat(monkeypatch: pytest.MonkeyPatch) -> FakeChat:
    """The chat service of the writer, faked: no network and no key."""

    monkeypatch.setenv("MINIMAX_API_KEY", SECRET)
    fake = FakeChat()
    monkeypatch.setattr(advisor, "call_model", fake.call_model)
    return fake


# -- the program -------------------------------------------------------------


def test_the_writer_gives_the_program_of_the_card(
    client: TestClient, chat: FakeChat
) -> None:
    """A good answer is the program of the card, without its fence."""

    chat.answer = "```javascript\n" + CARD + "```"
    answer = client.post("/api/title-card/write", json=REQUEST)
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["code"] == CARD.strip()
    assert body["duration"] == 4
    assert body["provider"] == "minimax"
    assert body["model"] == "MiniMax-M3"


def test_words_around_the_program_are_left_out(
    client: TestClient, chat: FakeChat
) -> None:
    """The program is what is wanted, with or without words around it."""

    chat.answer = (
        "Here is the program:\n```javascript\n" + CARD + "```\nHope it helps."
    )
    answer = client.post("/api/title-card/write", json=REQUEST)
    assert answer.status_code == 200, answer.text
    assert answer.json()["code"] == CARD.strip()


def test_the_writer_asks_the_model_the_operator_chose(
    client: TestClient, chat: FakeChat, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The chat service is the one the Advisor uses, and the same model."""

    monkeypatch.setenv("XAI_API_KEY", SECRET)
    saved = client.patch(
        "/api/preferences",
        json={"advisor": {"provider": "xai", "model": "grok-4.7"}},
        headers=HEAD,
    )
    assert saved.status_code == 200, saved.text
    chat.answer = CARD
    answer = client.post("/api/title-card/write", json=REQUEST)
    assert answer.status_code == 200, answer.text
    assert answer.json()["provider"] == "xai"
    assert answer.json()["model"] == "grok-4.7"
    assert chat.calls[-1]["model"] == "grok-4.7"


def test_the_words_of_the_operator_go_with_the_question(
    client: TestClient, chat: FakeChat
) -> None:
    """The writer is asked for the card the operator described."""

    chat.answer = CARD
    answer = client.post("/api/title-card/write", json={
        "description": DESCRIPTION,
        "shape": "portrait",
    })
    assert answer.status_code == 200, answer.text
    question = chat.calls[-1]["content"]
    assert DESCRIPTION in question
    assert "portrait" in question
    assert "1080 by 1920" in question


def test_the_writer_is_told_to_keep_no_state_between_the_pictures(
    client: TestClient, chat: FakeChat
) -> None:
    """The writer is told how to write the program of a card: a value that
    changes is a let, and the drawing starts from nothing every time."""

    chat.answer = CARD
    answer = client.post("/api/title-card/write", json=REQUEST)
    assert answer.status_code == 200, answer.text
    prompt = chat.calls[-1]["system_prompt"]
    assert (
        "Use let for any value that changes between frames; never reassign a const."
        in prompt
    ), prompt
    assert (
        "draw must not keep state between calls: compute everything from t."
        in prompt
    ), prompt


def test_the_writer_is_told_to_fit_the_words_and_end_at_rest(
    client: TestClient, chat: FakeChat
) -> None:
    """A live end card ran its words off both edges and faded to grey: the
    writer is told to measure every line and to end fully shown."""

    chat.answer = CARD
    answer = client.post("/api/title-card/write", json=REQUEST)
    assert answer.status_code == 200, answer.text
    prompt = " ".join(chat.calls[-1]["system_prompt"].split())
    assert "ctx.measureText" in prompt, prompt
    assert "no wider than 0.85 * w" in prompt, prompt
    assert "at full brightness, not fading out" in prompt, prompt


# -- the remix ---------------------------------------------------------------


def test_a_remix_carries_the_program_and_the_change(
    client: TestClient, chat: FakeChat
) -> None:
    """A remix is the program as it stands, the change, and the whole
    program again."""

    chat.answer = CARD
    answer = client.post("/api/title-card/write", json={
        "description": DESCRIPTION,
        "previous_code": CARD,
        "change": "make the words gold",
        "shape": "landscape",
    })
    assert answer.status_code == 200, answer.text
    question = chat.calls[-1]["content"]
    assert CARD in question
    assert "make the words gold" in question
    assert "Write the whole program again" in question


def test_the_length_of_a_card_is_kept_between_two_and_ten(
    client: TestClient, chat: FakeChat
) -> None:
    """A card that says it is too long is held to what is allowed."""

    chat.answer = CARD.replace("const DURATION = 4;", "const DURATION = 30;")
    answer = client.post("/api/title-card/write", json=REQUEST)
    assert answer.status_code == 200, answer.text
    assert answer.json()["duration"] == 10
    assert "const DURATION = 10;" in answer.json()["code"]


# -- the refusals ------------------------------------------------------------


def test_a_card_without_a_drawing_function_is_refused(
    client: TestClient, chat: FakeChat
) -> None:
    """A program that cannot draw is of no use to the page."""

    chat.answer = "```javascript\nconst DURATION = 4;\n```"
    answer = client.post("/api/title-card/write", json=REQUEST)
    assert answer.status_code == 502, answer.text
    assert answer.json()["message"] == UNUSABLE


def test_a_card_without_a_length_is_refused(
    client: TestClient, chat: FakeChat
) -> None:
    """A program that says nothing about how long it is is refused."""

    chat.answer = "```javascript\nfunction draw(ctx, t, w, h) {}\n```"
    answer = client.post("/api/title-card/write", json=REQUEST)
    assert answer.status_code == 502, answer.text
    assert answer.json()["message"] == UNUSABLE


@pytest.mark.parametrize(
    "word",
    ["fetch(", "XMLHttpRequest", "WebSocket", "importScripts", "import("],
)
def test_a_card_that_may_reach_outside_is_refused(
    client: TestClient, chat: FakeChat, word: str
) -> None:
    """A program that may leave the canvas is refused at once."""

    chat.answer = (
        "```javascript\nconst DURATION = 4;\n"
        "function draw(ctx, t, w, h) {\n  " + word + ";\n}\n```"
    )
    answer = client.post("/api/title-card/write", json=REQUEST)
    assert answer.status_code == 502, answer.text
    assert answer.json()["message"] == UNUSABLE


def test_a_program_that_is_too_long_is_refused(
    client: TestClient, chat: FakeChat
) -> None:
    """A program that is too long to hold is refused."""

    chat.answer = CARD + ("// a long line\n" * 2000)
    answer = client.post("/api/title-card/write", json=REQUEST)
    assert answer.status_code == 502, answer.text
    assert answer.json()["message"] == UNUSABLE


# -- the same refusals as the Advisor ----------------------------------------


def test_the_writer_refuses_as_the_advisor_does_when_the_advisor_is_off(
    client: TestClient, chat: FakeChat
) -> None:
    """The Advisor is off: the writer is off too, in the same words."""

    client.patch("/api/preferences", json={"advisor": {"enabled": False}}, headers=HEAD)
    advise = client.post("/api/advise", json={
        "prompt": "a dog in a park", "mode": "picture", "offbox_consent": True,
    })
    answer = client.post("/api/title-card/write", json=REQUEST)
    assert advise.status_code == 409
    assert answer.status_code == advise.status_code
    assert answer.json()["code"] == advise.json()["code"] == "advisor_off"
    assert chat.calls == []


def test_the_writer_refuses_as_the_advisor_does_without_a_key(
    client: TestClient, chat: FakeChat, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A Mac without a key says what is missing, as the Advisor does."""

    for name in (
        "MINIMAX_API_KEY", "XAI_API_KEY", "OPENAI_API_KEY",
        "VENICE_API_KEY", "MODEL_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    advise = client.post("/api/advise", json={
        "prompt": "a dog in a park", "mode": "picture", "offbox_consent": True,
    })
    answer = client.post("/api/title-card/write", json=REQUEST)
    assert advise.status_code == 503
    assert answer.status_code == advise.status_code
    assert answer.json()["code"] == advise.json()["code"] == "advisor_not_configured"
    assert answer.json()["message"] == advise.json()["message"]
    assert chat.calls == []


def test_the_words_may_not_go_without_the_agreement(
    client: TestClient, chat: FakeChat
) -> None:
    """The words of the operator leave this Mac only when they may."""

    answer = client.post(
        "/api/title-card/write", json={**REQUEST, "offbox_consent": False}
    )
    assert answer.status_code == 400, answer.text
    assert answer.json()["code"] == "offbox_consent_required"
    assert chat.calls == []


def test_too_many_words_are_refused(client: TestClient, chat: FakeChat) -> None:
    """The request may not carry more words than it may."""

    answer = client.post(
        "/api/title-card/write", json={"description": "x" * 1501, "shape": "landscape"}
    )
    assert answer.status_code == 422, answer.text
    assert chat.calls == []


# -- the log -----------------------------------------------------------------


def test_nothing_of_the_card_is_written_down(
    client: TestClient, chat: FakeChat, caplog: pytest.LogCaptureFixture
) -> None:
    """The words of the operator and the program of the card stay out of
    the log."""

    chat.answer = CARD
    with caplog.at_level(logging.DEBUG):
        answer = client.post("/api/title-card/write", json=REQUEST)
    assert answer.status_code == 200, answer.text
    written = "\n".join(record.getMessage() for record in caplog.records)
    assert DESCRIPTION not in written
    assert "function draw" not in written
    assert "The Quiet Hour" not in written
