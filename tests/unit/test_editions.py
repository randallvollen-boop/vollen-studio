"""The edition of this Mac: three fields, and every name checked.

An edition says which services this Mac may use, which screens it shows
and which screen it opens on. A file that is not exactly right is never
started with, and the refusal says what is wrong with the file.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from studio_mac import editions
from studio_mac.editions import Edition, load_edition

#: The editions the product ships with.
EDITIONS_DIR = Path(__file__).resolve().parents[2] / "studio_mac" / "catalog" / "editions"


def _write(tmp_path: Path, document: dict) -> Path:
    """One edition file, in a temporary folder."""

    path = tmp_path / "edition.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def _refused(tmp_path: Path, document: dict) -> str:
    """The fault of one edition file, as it is said."""

    with pytest.raises(ValueError) as caught:
        load_edition(_write(tmp_path, document))
    message = str(caught.value)
    assert message.startswith("edition"), message
    return message


# -- the three fields --------------------------------------------------------


def test_an_edition_has_exactly_three_fields(tmp_path: Path) -> None:
    """A fourth field is a fault: the product reads three."""

    message = _refused(
        tmp_path,
        {
            "services": ["openai"],
            "screens": ["gallery"],
            "start_screen": "gallery",
            "branding": "a name of our own",
        },
    )
    assert "branding" in message, message


def test_a_missing_field_is_a_fault(tmp_path: Path) -> None:
    """A field that is not there is a fault too."""

    message = _refused(
        tmp_path,
        {"services": ["openai"], "screens": ["gallery"]},
    )
    assert "start_screen" in message, message


def test_the_names_are_lists(tmp_path: Path) -> None:
    """A field that is not a list of names is a fault."""

    message = _refused(
        tmp_path,
        {
            "services": "openai",
            "screens": ["gallery"],
            "start_screen": "gallery",
        },
    )
    assert "services" in message, message


def test_a_name_is_not_a_number(tmp_path: Path) -> None:
    """A name that is not a text is a fault."""

    message = _refused(
        tmp_path,
        {
            "services": [7],
            "screens": ["gallery"],
            "start_screen": "gallery",
        },
    )
    assert "services" in message, message


def test_a_name_may_not_be_empty(tmp_path: Path) -> None:
    """An empty name names nothing."""

    message = _refused(
        tmp_path,
        {
            "services": ["  "],
            "screens": ["gallery"],
            "start_screen": "gallery",
        },
    )
    assert "services" in message, message


def test_a_name_may_not_be_twice(tmp_path: Path) -> None:
    """The same name twice is a fault: it says one thing twice."""

    message = _refused(
        tmp_path,
        {
            "services": ["openai", "openai"],
            "screens": ["gallery"],
            "start_screen": "gallery",
        },
    )
    assert "twice" in message, message


def test_a_screen_is_named_without_its_hash(tmp_path: Path) -> None:
    """The address of a screen carries a '#'; the name does not."""

    message = _refused(
        tmp_path,
        {
            "services": ["openai"],
            "screens": ["#gallery"],
            "start_screen": "#gallery",
        },
    )
    assert "#" in message, message


def test_an_unknown_service_is_a_fault(tmp_path: Path) -> None:
    """A service this product cannot construct is not a service."""

    message = _refused(
        tmp_path,
        {
            "services": ["not-a-service"],
            "screens": ["gallery"],
            "start_screen": "gallery",
        },
    )
    assert "not-a-service" in message, message


def test_an_unknown_screen_is_a_fault(tmp_path: Path) -> None:
    """A screen this product does not have is not a screen."""

    message = _refused(
        tmp_path,
        {
            "services": ["openai"],
            "screens": ["not-a-screen"],
            "start_screen": "not-a-screen",
        },
    )
    assert "not-a-screen" in message, message


def test_the_start_screen_is_one_of_the_screens(tmp_path: Path) -> None:
    """The screen the studio opens on is one it has."""

    message = _refused(
        tmp_path,
        {
            "services": ["openai"],
            "screens": ["gallery"],
            "start_screen": "photo-edits",
        },
    )
    assert "photo-edits" in message, message


def test_a_file_that_is_not_json_is_a_fault(tmp_path: Path) -> None:
    """A file that is not JSON is never started with."""

    path = tmp_path / "edition.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError) as caught:
        load_edition(path)
    message = str(caught.value)
    assert message.startswith("edition"), message


def test_a_file_that_is_not_there_is_a_fault(tmp_path: Path) -> None:
    """A file that is not there is never started with."""

    with pytest.raises(ValueError) as caught:
        load_edition(tmp_path / "nowhere.json")
    message = str(caught.value)
    assert message.startswith("edition"), message


# -- the two that ship ------------------------------------------------------


def test_the_picture_edits_edition_loads_with_its_values() -> None:
    """The edition of the ChatGPT picture edits."""

    edition = load_edition(EDITIONS_DIR / "chatgpt-picture-edits.json")

    assert edition is not None
    assert edition.services == ("openai",)
    assert edition.screens == ("photo-edits", "gallery", "settings")
    assert edition.start_screen == "photo-edits"


def test_the_grok_edition_loads_with_its_values() -> None:
    """The edition of Grok."""

    edition = load_edition(EDITIONS_DIR / "grok.json")

    assert edition is not None
    assert edition.services == ("xai_grok",)
    assert edition.screens == (
        "create",
        "photo-edits",
        "animate",
        "edit-video",
        "gallery",
        "settings",
    )
    assert edition.start_screen == "create"


def test_the_shipped_editions_are_valid_files() -> None:
    """Every file that ships is exactly right: it is read the same way."""

    for path in sorted(EDITIONS_DIR.glob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        assert set(document) == {"services", "screens", "start_screen"}, path
        assert load_edition(path) is not None, path


# -- no edition --------------------------------------------------------------


def test_no_edition_is_none() -> None:
    """A Mac with no edition file is the whole product."""

    assert load_edition(None) is None
    assert load_edition("") is None
    assert load_edition("   ") is None


def test_the_edition_asks_what_it_allows() -> None:
    """The edition says yes to its own names and no to the others."""

    edition = Edition(
        services=("openai",),
        screens=("gallery", "settings"),
        start_screen="gallery",
    )

    assert edition.allows_service("openai") is True
    assert edition.allows_service("xai_grok") is False
    assert edition.allows_screen("gallery") is True
    assert edition.allows_screen("#gallery") is True
    assert edition.allows_screen("create") is False
    assert edition.public() == {
        "services": ["openai"],
        "screens": ["gallery", "settings"],
        "start_screen": "gallery",
    }


# -- the names the product knows ---------------------------------------------


def test_the_services_are_the_ones_the_product_can_construct() -> None:
    """The services come from the factory plan and the shipped providers."""

    from studio_mac import app as app_module
    from studio_mac import providers as providers_module

    known = editions.known_service_ids()
    plan = app_module.connector_service_ids()
    shipped = {item.id for item in providers_module.load_shipped_definitions()}

    assert plan <= known
    assert shipped <= known
    assert "local_comfy" in known
    assert "xai_grok" in known
    assert "openai" in known


def test_the_screens_are_the_ones_the_product_has() -> None:
    """The screens come from the routes of the tools and of the Agent."""

    from studio_mac import registry
    from studio_mac.api import agent

    known = editions.known_screen_ids()
    tools = {item.route.lstrip("#") for item in registry.TOOL_CATALOG}
    routes = {item.lstrip("#") for item in agent.AGENT_ROUTES}

    assert tools <= known
    assert routes <= known
    assert editions.BROWSER_SCREEN_IDS <= known
    assert "settings" in known
    assert "photo-edits" in known
