"""Recipe drafts reuse only listed sources that are still visible."""

from __future__ import annotations

import json

import pytest

from tests.unit.test_agent_loop_js import run_node


@pytest.mark.parametrize(
    ("source", "listed", "answer", "hidden"),
    [
        ("upload", True, {}, False),
        ("job_artifact", False, {}, False),
        ("library_asset", False, {}, False),
        ("library_asset", True, {}, True),
        ("video_library", True, {"id": "source-1", "kind": "character"}, False),
        ("job_artifact", True, {}, True),
        ("job_artifact", True, {"job_id": "source-1", "state": "running", "has_result": True}, False),
        ("job_artifact", True, {"job_id": "source-1", "state": "completed", "has_result": False}, False),
    ],
)
def test_invalid_or_changed_sources_never_reach_recipe_create(source, listed, answer, hidden) -> None:
    case = json.dumps(dict(source=source, listed=listed, answer=answer, hidden=hidden))
    run_node(
        "const testCase = " + case + ";\n" + """
        const originalPost = api.post;
        const recipePosts = [];
        const lookups = [];
        api.get = async (path) => {
          if (path.startsWith('/api/agent/jobs?')) return {items: testCase.listed
            ? [{job_id: 'source-1', state: 'completed', has_result: true}] : []};
          if (path.startsWith('/api/agent/library?')) return {items: testCase.listed
            ? [{id: 'source-1', kind: 'character', name: 'A character'}] : []};
          lookups.push(path);
          if (testCase.hidden) { const error = new Error('Not found'); error.status = 404; throw error; }
          return testCase.answer;
        };
        api.post = async (path, body) => {
          if (path === '/api/agent/turn') return originalPost(path, body);
          recipePosts.push(path);
          throw new Error('No draft should be saved');
        };
        script = [
          {text: '', tool_calls: [
            {id: 'l', name: 'list_library', arguments: {}},
            {id: 'j', name: 'list_jobs', arguments: {}}]},
          {text: '', tool_calls: [{id: 'w', name: 'write_recipe', arguments: {
            name: 'A sequence', cards: [{card_id: 'one', type: 'picture', title: 'First',
              inputs: [{role: 'reference_image', source: testCase.source, id: 'source-1'}]}]
          }}]},
          {text: 'Please choose another input.', tool_calls: []}
        ];
        await say('Plan several shots');
        assert.equal(turns.length, 3);
        assert.deepEqual(recipePosts, []);
        assert.equal(makes, 0);
        const result = JSON.parse(turns[2].messages.find((item) => item.tool_call_id === 'w').content);
        assert.equal(result.ok, false);
        assert.ok(result.problems.length > 0);
        if (testCase.listed && testCase.source !== 'upload') assert.equal(lookups.length, 1);
        else assert.equal(lookups.length, 0);
        """
    )


def test_sources_cannot_be_hidden_in_a_card_request() -> None:
    run_node("""
        const originalPost = api.post;
        const writes = [];
        api.post = async (path, body) => {
          if (path === '/api/agent/turn') return originalPost(path, body);
          writes.push(path);
          throw new Error('No draft should be saved');
        };
        script = [
          {text: '', tool_calls: [{id: 'w', name: 'write_recipe', arguments: {
            name: 'A sequence', cards: [{card_id: 'one', type: 'picture', title: 'First',
              request: {prompt: 'A portrait', characters: [{asset_id: 'not-listed'}]}}]
          }}]},
          {text: 'I will use the card inputs.', tool_calls: []}
        ];
        await say('Plan several shots');
        assert.deepEqual(writes, []);
        const result = JSON.parse(turns[1].messages.find((item) => item.tool_call_id === 'w').content);
        assert.equal(result.ok, false);
        assert.ok(result.problems.length);
    """)
