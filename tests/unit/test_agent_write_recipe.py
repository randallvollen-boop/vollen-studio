"""Writing a recipe saves a new draft and leaves making it to the operator."""

from __future__ import annotations

import copy
import json
from unittest.mock import AsyncMock

import pytest

from tests.unit.test_agent_loop_js import run_node


CARDS = [
    {"card_id": "portrait", "type": "picture", "title": "Portrait",
     "request": {"prompt": "Ada by a window"},
     "inputs": [{"role": "reference_image", "source": "library_asset", "id": "ada"}]},
    {"card_id": "motion", "type": "clip", "title": "Turn toward the window",
     "request": {"prompt": "Slow turn", "video_duration_s": 5},
     "inputs": [{"role": "start_frame", "from_card": "portrait"}]},
    {"card_id": "frame", "type": "frame", "title": "Keep a frame",
     "inputs": [{"role": "source_video", "source": "job_artifact", "id": "clip-1"}]},
    {"card_id": "save", "type": "save", "title": "Save the portrait",
     "inputs": [{"role": "reference_image", "from_card": "frame"}]},
    {"card_id": "join", "type": "join", "title": "Put the clips together",
     "inputs": [{"role": "source_video", "from_card": "motion"},
                {"role": "source_video", "source": "video_library", "id": "walk"}]},
]


def test_recipe_tool_payload_creates_new_incomplete_drafts_without_starting(client, monkeypatch) -> None:
    start = AsyncMock(side_effect=AssertionError("Drafting must not start a recipe"))
    stop = AsyncMock(side_effect=AssertionError("Drafting must not stop a recipe"))
    submit = AsyncMock(side_effect=AssertionError("Drafting must not submit a job"))
    monkeypatch.setattr(client.app.state.recipe_driver, "start", start)
    monkeypatch.setattr(client.app.state.recipe_driver, "stop", stop)
    monkeypatch.setattr(client.app.state.runner, "submit", submit)
    payload = {"name": "Window sequence", "cards": CARDS}
    answers = [client.post("/api/recipes", json=payload) for _ in range(2)]
    assert all(answer.status_code == 201 for answer in answers), [answer.json() for answer in answers]
    first, second = [answer.json() for answer in answers]
    assert first["recipe_id"] != second["recipe_id"]
    saved = client.get("/api/recipes/" + first["recipe_id"]).json()
    assert saved["running"] is False
    assert [card["type"] for card in saved["cards"]] == [card["type"] for card in CARDS]
    assert saved["cards"][0]["request"] == CARDS[0]["request"]
    assert saved["cards"][1]["inputs"][0]["from_card"] == "portrait"
    assert all(card["status"] == "waiting" and card["job_id"] is None for card in saved["cards"])
    start.assert_not_called()
    stop.assert_not_called()
    submit.assert_not_called()


@pytest.mark.parametrize("mistake", ["forward", "unknown_setting", "too_many"])
def test_bad_draft_returns_validation_without_creating_a_recipe(client, mistake) -> None:
    cards = copy.deepcopy(CARDS)
    if mistake == "forward":
        cards[0]["inputs"] = [{"role": "reference_image", "from_card": "frame"}]
    elif mistake == "unknown_setting":
        cards[0]["request"]["not_a_setting"] = True
    else:
        cards = [{"card_id": f"shot-{i}", "title": "Shot", "type": "picture"} for i in range(21)]
    before = client.get("/api/recipes").json()["items"]
    answer = client.post("/api/recipes", json={"name": "Draft", "cards": cards})
    assert answer.status_code == 422
    assert answer.json()["message"]
    # The Mac ships its starter recipes; the refused draft adds nothing.
    assert client.get("/api/recipes").json()["items"] == before


NAVIGATION = """
const handoffs = [];
const routes = [];
let route = '#create';
const unmount = S.agentScreens.register('#create', {
  readState: () => ({route: '#create', ready: true, controls: {}, inputs: {}})
});
S.state.setHandoff = (value) => handoffs.push(value);
S.router.currentRoute = () => route;
S.router.go = (next) => {
  const changed = route !== next;
  route = next;
  routes.push(next);
  unmount();
  if (changed) setTimeout(() => listeners.hashchange(), 0);
};
"""


def test_tool_lists_sources_saves_then_opens_recipe_and_cannot_make_on_go() -> None:
    run_node(NAVIGATION + "const cards = " + json.dumps(CARDS) + ";\n" + """
        const originalPost = api.post;
        const saved = [];
        const lookups = [];
        api.get = async (path) => {
          if (path.startsWith('/api/agent/library?')) return {items: [
            {id: 'ada', kind: 'character', name: 'Ada'}, {id: 'walk', kind: 'video', name: 'Walk'}]};
          if (path.startsWith('/api/agent/jobs?')) return {items: [
            {job_id: 'clip-1', state: 'completed', has_result: true}]};
          lookups.push(path);
          if (path.endsWith('/ada')) return {id: 'ada', kind: 'character'};
          if (path.endsWith('/walk')) return {id: 'walk', kind: 'video'};
          if (path.endsWith('/clip-1')) return {job_id: 'clip-1', state: 'completed', has_result: true};
          throw new Error('Unexpected GET ' + path);
        };
        api.post = async (path, body) => {
          if (path === '/api/agent/turn') {
            const reply = await originalPost(path, body);
            await new Promise((resolve) => setTimeout(resolve, 1));
            return reply;
          }
          assert.equal(path, '/api/recipes', 'no run, stop, or job submission');
          saved.push(body);
          return {recipe_id: 'draft-' + saved.length};
        };
        script = [
          {text: '', tool_calls: [{id: 'l', name: 'list_library', arguments: {}},
            {id: 'j', name: 'list_jobs', arguments: {}}]},
          {text: '', tool_calls: [{id: 'w', name: 'write_recipe', arguments: {name: 'Window sequence', cards}}]},
          {text: 'Check the cards.', tool_calls: []}
        ];
        await say('Plan these shots');
        assert.equal(turns.length, 3, 'navigation must not stop the next model turn');
        assert.equal(saved.length, 1);
        assert.equal(JSON.stringify(saved[0].cards), JSON.stringify(cards));
        assert.equal(JSON.stringify(handoffs[0]), JSON.stringify({intent: 'recipe-open', recipeId: 'draft-1'}));
        assert.deepEqual(routes, ['#recipe']);
        assert.equal(lookups.length, 3, 'each fixed source rechecked');
        const message = turns[2].messages.find((item) => item.tool_call_id === 'w');
        const result = JSON.parse(message.content);
        assert.equal(result.state.recipe_id, 'draft-1');
        assert.equal(result.state.message, 'Your recipe is ready: check the cards and press Make all.');
        assert.equal(result.state.cards, undefined);
        assert.equal(S.agentScreens.current(), null);
        await say('go');
        assert.equal(makes, 0);
        assert.equal(turns.length, 3);
        script = [{text: '', tool_calls: [{id: 'w2', name: 'write_recipe', arguments: {name: 'Another', cards}}]},
          {text: 'Check the new draft.', tool_calls: []}];
        await say('Plan another recipe');
        assert.equal(saved.length, 2, 'even on Recipe a call creates a NEW draft');
        assert.equal(handoffs[1].recipeId, 'draft-2');
        assert.equal(turns.length, 5);
    """)


def test_api_validation_problems_reach_model_and_one_correction_succeeds() -> None:
    run_node(NAVIGATION + """
        const originalPost = api.post;
        let attempts = 0;
        api.post = async (path, body) => {
          if (path === '/api/agent/turn') return originalPost(path, body);
          assert.equal(path, '/api/recipes');
          attempts += 1;
          if (attempts === 1) {
            const error = new Error('Card first: names later, which must be earlier');
            error.status = 422;
            throw error;
          }
          assert.equal(body.cards[0].inputs.length, 0);
          return {recipe_id: 'fixed'};
        };
        script = [
          {text: '', tool_calls: [{id: 'bad', name: 'write_recipe', arguments: {
            name: 'Draft', cards: [{card_id: 'first', type: 'picture', title: 'First',
              inputs: [{role: 'reference_image', from_card: 'later'}]}]}}]},
          {text: '', tool_calls: [{id: 'fixed', name: 'write_recipe', arguments: {
            name: 'Draft', cards: [{card_id: 'first', type: 'picture', title: 'First', inputs: []}]}}]},
          {text: 'Check the cards.', tool_calls: []}
        ];
        await say('Plan several steps');
        assert.equal(attempts, 2);
        assert.equal(handoffs.length, 1, 'invalid drafts do not navigate');
        const failure = JSON.parse(turns[1].messages.find((item) => item.tool_call_id === 'bad').content);
        assert.equal(failure.ok, false);
        assert.ok(failure.problems[0].includes('must be earlier'));
        const remembered = turns[1].messages.find((item) => item.tool_calls).tool_calls[0].arguments;
        assert.equal(remembered.cards[0].inputs[0].from_card, 'later');
        assert.equal(makes, 0);
    """)
