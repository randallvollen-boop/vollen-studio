"""Saving through the Agent uses the gallery's endpoint and private-job check."""

import json

import pytest

from test_agent_loop_js import FIND, run_node


@pytest.mark.parametrize("kind", ["character", "pose", "outfit", "location"])
def test_save_returns_a_pickable_library_item(kind: str) -> None:
    run_node(
        "const kind = " + json.dumps(kind) + ";\n" + FIND + """
        const saved = [];
        const picked = [];
        const originalPost = api.post;
        const originalGet = api.get;
        api.post = async (path, body) => {
          if (path.endsWith('/save-to-assets')) {
            saved.push({path, body});
            return {asset_id: 'asset-new', display_name: 'A new face', kind,
              content_url: '/api/assets/asset-new/content', source_job_id: 'picture-1'};
          }
          return originalPost(path, body);
        };
        api.get = async (path) => path === '/api/agent/library/asset-new'
          ? {id: 'asset-new', kind, name: 'A new face'} : originalGet(path);
        window.StudioMac.router.go = (route) => S.agentScreens.register(route, {
          ready: Promise.resolve(),
          readState: () => ({route, controls: {}, inputs: {}, ready: false, missing: []}),
          async pickInput(role, item) {
            picked.push({role, id: item.id, source: item.source});
            return {ok: true, state: this.readState()};
          }
        });
        script = [
          {text: '', tool_calls: [{id: 'save', name: 'save_to_library', arguments:
            {job_id: 'picture-1', kind, name: 'A new face'}}]},
          {text: '', tool_calls: [
            {id: 'open', name: 'open_screen', arguments: {route: '#create'}},
            {id: 'pick', name: 'pick_input', arguments: {role: kind, library_id: 'asset-new'}}]},
          {text: 'Which next?', tool_calls: []}
        ];
        await say('save picture-1 and use it');
        assert.deepEqual(JSON.parse(JSON.stringify(saved)), [{path: '/api/jobs/picture-1/save-to-assets',
          body: {kind, name: 'A new face'}}]);
        const result = JSON.parse(turns[1].messages.find(m => m.role === 'tool').content);
        assert.deepEqual(result, {ok: true, state: {library:
          [{id: 'asset-new', kind, name: 'A new face'}]}});
        assert.equal(JSON.stringify(picked), JSON.stringify([{role: kind, id: 'asset-new', source: 'library'}]));
        const call = turns[1].messages.find(m => m.tool_calls).tool_calls[0];
        assert.deepEqual(JSON.parse(JSON.stringify(call.arguments)), {job_id: 'picture-1', kind, name: 'A new face'});
        assert.ok(texts(panelNode).some(t => t === 'Saving to the library as A new face'));
        assert.ok(!JSON.stringify(turns).includes('/api/assets/'), 'no content addresses go to the model');
        """
    )


@pytest.mark.parametrize("problem", ["private", "unfinished", "no-result", "clip", "bad-kind", "empty-name", "long-name", "save-failed"])
def test_cannot_save_unusable_picture_or_invalid_library_request(problem: str) -> None:
    run_node(
        "const problem = " + json.dumps(problem) + ";\n" + """
        const originalGet = api.get;
        const originalPost = api.post;
        let saves = 0;
        if (problem === 'private') privateIds.add('picture-1');
        api.get = async path => {
          const job = await originalGet(path);
          if (problem === 'unfinished') job.state = 'running';
          if (problem === 'no-result') job.has_result = false;
          if (problem === 'clip') job.media_type = 'video';
          return job;
        };
        api.post = async (path, body) => {
          if (path.endsWith('/save-to-assets')) { saves += 1; throw new Error('not saved'); }
          return originalPost(path, body);
        };
        script = [
          {text: '', tool_calls: [{id: 'save', name: 'save_to_library', arguments:
            {job_id: 'picture-1', kind: problem === 'bad-kind' ? 'video' : 'character',
             name: problem === 'empty-name' ? '  ' : problem === 'long-name' ? 'x'.repeat(61) : 'Face'}}]},
          {text: 'Which picture?', tool_calls: []}
        ];
        await say('save picture-1');
        assert.equal(saves, problem === 'save-failed' ? 1 : 0);
        const result = JSON.parse(turns[1].messages.find(m => m.role === 'tool').content);
        assert.equal(result.ok, false);
        assert.ok(!result.state.library, 'failed saves return no item');
        """
    )


def test_a_picture_the_operator_did_not_name_is_asked_about_not_saved() -> None:
    run_node(
        """
        let saves = 0;
        const originalPost = api.post;
        api.post = async (path, body) => {
          if (path.endsWith('/save-to-assets')) { saves += 1; return {asset_id: 'a1', display_name: 'Face'}; }
          return originalPost(path, body);
        };
        script = [
          {text: '', tool_calls: [{id: 'save', name: 'save_to_library', arguments:
            {job_id: 'picture-1', kind: 'character', name: 'Face'}}]},
          {text: 'Saved.', tool_calls: []}
        ];
        await say('save one of my pictures as a character');
        assert.equal(saves, 0);
        assert.equal(script.length, 1, 'the run stops on the question');
        """
    )
