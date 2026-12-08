"""The configurable Agent system text does not widen the Agent surface."""

from __future__ import annotations

from studio_mac.api.agent import AGENT_ROUTES, SYSTEM_PROMPT, TOOLS
from studio_mac.editable_prompts import default_prompt

ALLOWED_TOOLS = {
    "open_screen", "open_section", "read_screen", "set_mode", "set_control",
    "pick_input", "list_library", "clear_input", "list_jobs", "find_help", "write_recipe",
    "save_to_library", "find_capability", "draft_provider",
}
ALLOWED_ROUTES = {"#create", "#photo-edits", "#animate", "#edit-video", "#ref-card", "#settings"}


def test_the_shipped_agent_system_text_is_byte_for_byte_the_live_default() -> None:
    assert default_prompt("agent.system") == SYSTEM_PROMPT


def test_agent_tools_routes_and_schemas_are_unchanged() -> None:
    assert {tool["name"] for tool in TOOLS} == ALLOWED_TOOLS
    assert set(AGENT_ROUTES) == ALLOWED_ROUTES
    open_screen = next(tool for tool in TOOLS if tool["name"] == "open_screen")
    assert set(open_screen["parameters"]["properties"]["route"]["enum"]) == ALLOWED_ROUTES
    find_help = next(tool for tool in TOOLS if tool["name"] == "find_help")
    assert find_help["parameters"] == {
        "type": "object",
        "properties": {
            "question": {"type": "string", "minLength": 1, "maxLength": 500},
        },
        "required": ["question"],
        "additionalProperties": False,
    }
    assert all(tool["parameters"].get("additionalProperties") is False for tool in TOOLS)


def test_write_recipe_schema_offers_only_draft_fields() -> None:
    schema = next(tool["parameters"] for tool in TOOLS if tool["name"] == "write_recipe")
    cards = schema["properties"]["cards"]
    assert (cards["minItems"], cards["maxItems"]) == (1, 20)
    card = cards["items"]
    assert set(card["properties"]["type"]["enum"]) == {
        "picture", "clip", "save", "frame", "join", "add_sound"
    }
    assert not {"status", "job_id", "output", "takes"} & card["properties"].keys()
    for part in (schema, card, card["properties"]["request"], card["properties"]["inputs"]["items"]):
        assert part["additionalProperties"] is False


def test_the_draft_of_a_provider_carries_a_definition_and_nothing_else() -> None:
    """The action that drafts a provider takes a definition and a name.

    It takes no key: there is nowhere in it to put one.
    """

    schema = next(tool["parameters"] for tool in TOOLS if tool["name"] == "draft_provider")
    assert set(schema["properties"]) == {"definition"}
    assert schema["required"] == ["definition"]
    assert schema["additionalProperties"] is False
    assert not {"key", "api_key", "token", "secret"} & set(schema["properties"])
