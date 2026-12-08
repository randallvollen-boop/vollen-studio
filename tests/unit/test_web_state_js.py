"""Executable unit coverage for the pure shared web-state helpers."""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap


STATE = Path(__file__).resolve().parents[2] / "studio_mac" / "web" / "state.js"


def run_node(assertions: str) -> None:
    """Load the shared web state without a DOM, then run JavaScript assertions."""

    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const context = {window: {}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        const state = context.window.StudioMac.state;
        """
    ) + "\n(async () => {\n" + assertions + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });\n"
    result = subprocess.run(
        ["node", "-e", script, str(STATE)],
        check=True,
        text=True,
        capture_output=True,
        timeout=10,
    )
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_a_lora_that_is_not_in_the_list_of_the_engine_is_put_back() -> None:
    """The list of the engine of now decides what may ride the picture."""

    run_node(
        """
        const previous = [
          {lora_id: 'abc', name: 'TheseAlpacas v2'},
          {lora_id: 'xyz', name: 'Old One'}
        ];
        const loaded = [{lora_id: 'abc', name: 'TheseAlpacas v2'}];
        const chosen = [
          {loraId: 'abc', strength: 1},
          {loraId: 'xyz', strength: 0.5}
        ];
        const dropped = state.dropForeignLoras(chosen, loaded, previous);
        assert.deepEqual(Array.from(dropped.list, (item) => item.loraId), ['abc']);
        assert.equal(dropped.said, 'The LoRA "Old One"');
        """
    )


def test_a_lora_that_is_in_the_list_of_the_engine_is_kept() -> None:
    """A LoRA of the machine is kept too: the Mac says it fits."""

    run_node(
        """
        const loaded = [
          {lora_id: 'abc', name: 'TheseAlpacas v2'},
          {lora_id: 'machine:qwen21/x.safetensors', name: 'qwen_image21'}
        ];
        const chosen = [
          {loraId: 'abc', strength: 1},
          {loraId: 'machine:qwen21/x.safetensors', strength: 0.8}
        ];
        const dropped = state.dropForeignLoras(chosen, loaded, loaded);
        assert.equal(dropped.list.length, 2);
        assert.equal(dropped.said, '');
        """
    )


def test_the_answer_of_an_older_question_is_put_away() -> None:
    """The service and the engine change faster than the Mac answers."""

    run_node(
        """
        await (async function () {
          const asked = [];
          const pending = {};
          const picker = state.loraPicker(function (path) {
            asked.push(path);
            const id = path.indexOf('engine_id=e2') >= 0 ? 'e2' : 'e1';
            return new Promise(function (resolve) {
              pending[id] = function () {
                resolve({items: [{lora_id: id, name: id}]});
              };
            });
          });
          const older = picker.load('c1', 'e1');
          const newer = picker.load('c2', 'e2');
          /* Nothing of the last answer is shown while the new one is on
             its way. */
          assert.deepEqual(Array.from(picker.itemsFor('c2', 'e2'), (i) => i.lora_id), []);
          /* The answer of the newer question comes first, then the older
             one. */
          pending.e2();
          pending.e1();
          const answer = await newer;
          const old = await older;
          assert.equal(old, null);
          assert.equal(answer.length, 1);
          assert.equal(answer[0].lora_id, 'e2');
          /* The list of now is the one of the newer question. */
          assert.deepEqual(Array.from(picker.itemsFor('c2', 'e2'), (i) => i.lora_id), ['e2']);
          /* The list of another service and another engine is empty:
             nothing of the last answer is shown. */
          assert.deepEqual(Array.from(picker.itemsFor('c1', 'e1'), (i) => i.lora_id), []);
          /* The service and the engine travel in the address, and the
             id is never taken apart. */
          assert.ok(asked[0].indexOf('connector_id=c1') >= 0);
          assert.ok(asked[0].indexOf('engine_id=e1') >= 0);
          const third = picker.load('c3', 'qwen21/x');
          assert.ok(asked[2].indexOf('engine_id=qwen21%2Fx') >= 0);
          pending.e1();
          await third;
        })();
        """
    )


def test_a_failed_lora_question_keeps_the_last_list_and_can_be_asked_again() -> None:
    """A temporary read failure is not an empty compatible-LoRA list."""

    run_node(
        """
        await (async function () {
          let calls = 0;
          const picker = state.loraPicker(function () {
            calls += 1;
            if (calls === 1) return Promise.resolve({items: [{lora_id: 'kept'}]});
            if (calls === 2) return Promise.reject(new Error('The Mac is busy.'));
            return Promise.resolve({items: [{lora_id: 'new'}]});
          });
          await picker.load('c1', 'e1');
          await assert.rejects(picker.load('c2', 'e2'), /busy/);
          assert.deepEqual(Array.from(picker.lastItems(), (item) => item.lora_id), ['kept']);
          assert.equal(picker.askedFor('c2', 'e2'), false);
          assert.equal(picker.readyFor('c2', 'e2'), false);
          const retry = await picker.load('c2', 'e2');
          assert.deepEqual(Array.from(retry, (item) => item.lora_id), ['new']);
          assert.equal(calls, 3);
        })();
        """
    )


def test_a_lora_of_the_machine_says_where_it_lives() -> None:
    """The small note of a row: the machine, and a family nobody knows."""

    run_node(
        """
        assert.equal(state.loraNote(
          {source: 'machine', family_label: 'Qwen-Image 2.1'}, 'ComfyUI host'), '· ComfyUI host');
        assert.equal(state.loraNote(
          {source: 'ours', family_label: 'Qwen-Image 2.1'}, 'ComfyUI host'), '');
        assert.equal(state.loraNote(
          {source: 'machine', family_label: 'Family unknown'}, 'ComfyUI host'),
          '· ComfyUI host · Family unknown');
        assert.equal(state.loraNote(
          {source: 'ours', family_label: 'Family unknown'}, 'ComfyUI host'), '· Family unknown');
        """
    )


def test_the_service_of_the_operator_comes_first() -> None:
    """The service the operator picked is the service the screen uses."""

    run_node(
        """
        const list = [{id: 'local_comfy'}, {id: 'xai_grok'}];
        assert.equal(state.pickRunOn(list, 'xai_grok', 'local_comfy'), 'xai_grok');
        assert.equal(state.pickRunOn(list, 'local_comfy', 'xai_grok'), 'local_comfy');
        """
    )


def test_the_service_that_was_saved_for_the_screen_comes_next() -> None:
    """The service of Settings is used when the operator has not chosen
    one on the screen."""

    run_node(
        """
        const list = [{id: 'local_comfy'}, {id: 'xai_grok'}];
        assert.equal(state.pickRunOn(list, null, 'xai_grok'), 'xai_grok');
        assert.equal(state.pickRunOn(list, '', 'xai_grok'), 'xai_grok');
        """
    )


def test_the_first_service_is_used_when_the_saved_one_is_not_there() -> None:
    """A service that was switched off is not used: the first service
    this Mac publishes takes its place."""

    run_node(
        """
        const list = [{id: 'local_comfy'}, {id: 'xai_grok'}];
        assert.equal(state.pickRunOn(list, null, 'a_service_that_is_off'), 'local_comfy');
        assert.equal(state.pickRunOn(list, 'a_service_that_is_off', 'xai_grok'), 'xai_grok');
        """
    )


def test_a_mac_with_one_service_opens_on_it() -> None:
    """One service is enough: the screen opens on it."""

    run_node(
        """
        assert.equal(state.pickRunOn([{id: 'xai_grok'}], null, null), 'xai_grok');
        assert.equal(state.pickRunOn([{id: 'xai_grok'}], null, 'xai_grok'), 'xai_grok');
        assert.equal(state.pickRunOn([{id: 'xai_grok'}], 'xai_grok', null), 'xai_grok');
        """
    )


def test_a_screen_with_no_service_has_none() -> None:
    """No service to choose from means no service."""

    run_node(
        """
        assert.equal(state.pickRunOn([], null, null), null);
        assert.equal(state.pickRunOn([], 'xai_grok', 'xai_grok'), null);
        assert.equal(state.pickRunOn(null, null, null), null);
        """
    )
