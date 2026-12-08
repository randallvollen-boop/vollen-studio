"""OpenAI's GPT-6 models take actions only on the Responses API: the Agent
speaks it for them, and keeps chat completions for every other model."""

from __future__ import annotations

from studio_mac import advisor

TOOLS = [{"name": "open_screen", "description": "Open a screen",
          "parameters": {"type": "object", "properties": {"route": {"type": "string"}}}}]


def test_gpt6_goes_to_the_responses_api_and_gpt5_stays() -> None:
    openai = advisor.provider_of("openai")
    six = advisor.tool_provider(openai, "gpt-6.2-sol")
    assert six.endpoint == advisor.RESPONSES_ENDPOINT
    assert six.style == advisor.STYLE_RESPONSES
    assert advisor.tool_provider(openai, "gpt-5.5") is openai
    assert advisor.tool_provider(advisor.provider_of("xai"), "gpt-6-x").style == advisor.STYLE_OPENAI


def test_the_responses_body_carries_calls_and_results_as_items() -> None:
    six = advisor.tool_provider(advisor.provider_of("openai"), "gpt-6.1-sol")
    body = advisor.build_tool_body(six, model="gpt-6.1-sol", system_prompt="rules", tools=TOOLS,
        max_tokens=1200, messages=[
            {"role": "user", "content": "open animate"},
            {"role": "assistant", "content": "Opening.", "tool_calls": [
                {"id": "call_1", "name": "open_screen", "arguments": {"route": "#animate"}}]},
            {"role": "tool", "tool_call_id": "call_1", "content": "{\"ok\": true}"}])
    assert body["instructions"] == "rules"
    assert body["store"] is False
    assert body["tools"][0] == {"type": "function", "name": "open_screen",
                                "description": "Open a screen", "parameters": TOOLS[0]["parameters"]}
    assert body["input"] == [
        {"role": "user", "content": "open animate"},
        {"role": "assistant", "content": "Opening."},
        {"type": "function_call", "call_id": "call_1", "name": "open_screen", "arguments": "{\"route\": \"#animate\"}"},
        {"type": "function_call_output", "call_id": "call_1", "output": "{\"ok\": true}"},
    ]


def test_the_responses_reply_gives_words_and_actions() -> None:
    six = advisor.tool_provider(advisor.provider_of("openai"), "gpt-6.2-sol")
    reply = advisor.tool_reply(six, {"output": [
        {"type": "reasoning", "summary": []},
        {"type": "message", "content": [{"type": "output_text", "text": "I understood: open it."}]},
        {"type": "function_call", "call_id": "call_9", "name": "open_screen", "arguments": "{\"route\": \"#animate\"}"},
        {"type": "function_call", "call_id": "call_8", "name": "set_control", "arguments": "{bad"},
    ]})
    assert reply.text == "I understood: open it."
    assert [(c.id, c.name, c.arguments, c.error) for c in reply.tool_calls] == [
        ("call_9", "open_screen", {"route": "#animate"}, ""),
        ("call_8", "set_control", {}, "The arguments were not valid JSON."),
    ]
