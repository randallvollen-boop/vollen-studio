"""The capability map: what the switched-on services can do, by task.

The map is read in node with a fake studio: the services it publishes are
the ones under test, and nothing else is standing by. The table of the
tasks is not in the map any more: it comes with the bootstrap of the
studio, and the harness gives it to the map as the studio would.

The frozen map of Step 2 is still the oracle of the map: every task it
says the same thing about is compared, word for word, in every world.
The tasks that Step 3 changed on purpose are not compared: they are the
ones the plan says to fix, and the frozen table is not the oracle of
those any more.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import textwrap

from tests.unit.screen_contract_worlds import BROWSER

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"
CATALOG = Path(__file__).resolve().parents[2] / "studio_mac" / "catalog" / "outcomes.json"
BASELINE = Path(__file__).resolve().parents[1] / "fixtures" / "capability_map_step2_baseline.js"

#: The outcomes that Step 3 changed or added on purpose. The map says
#: something else about these, and the frozen table of Step 2 is not
#: their oracle: the picture upscale and the clip upscale are two
#: outcomes now, the cut-out of a clip is done in Edit video, the
#: removal keeps the person as well, the change of a marked part has an
#: outcome of its own, and the modes of Edit video that had none have
#: one each.
CHANGED = (
    "picture_edit", "remove", "masked_change", "new_look", "upscale", "cut_out",
    "cut_out_clip", "long_clip", "long_take", "new_angle", "seamless", "smooth",
    "sound_effects", "change_clip_with_words",
)

#: Every outcome Step 3 changed or added, pinned one by one: the screen
#: it is done in, the mode or the choice of that screen, and the ways it
#: is done on the services of the world below.
HARNESS = """
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const context = {window: {}};
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
vm.runInNewContext(fs.readFileSync(process.argv[2], 'utf8'), context);
const S = context.window.StudioMac;

/* The table of the tasks, whole. */
const CATALOG = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));

/* The studio says how many pictures an engine may carry, and it sends
   the table of the tasks with the bootstrap. */
S.state.data.bootstrap = {
  limits: {max_references: 3, max_references_per_engine: {}},
  outcomes: CATALOG
};

/* A Mac whose edition does not have that screen: the rows of the other
   screens are there, and the rows of this one are named and nothing
   else. */
function withoutScreen(screen) {
  const kept = [];
  const gone = [];
  CATALOG.forEach((row) => {
    if (row.screen === screen) {
      gone.push({id: row.id, name: row.name, words: row.words || []});
    } else {
      kept.push(row);
    }
  });
  S.state.data.bootstrap.outcomes = kept;
  S.state.data.bootstrap.excluded_outcomes = gone;
}

let published = [];
S.state.connectors = function () { return published; };

function use(list) { published = list; }
function taskOf(tasks, id) { return tasks.filter((one) => one.id === id)[0]; }

const CHATGPT = [{
  id: 'openai', label: 'ChatGPT', kind: 'remote', state: 'active', configured: true,
  capabilities: [
    {id: 't2i', engines: [{id: 'gpt_image', label: 'GPT Image'}]},
    {id: 'edit', engines: [{id: 'gpt_image_edit', label: 'GPT Image edit', max_refs: 4}]}
  ]
}];

const GROK = [{
  id: 'xai_grok', label: 'Grok', kind: 'remote', state: 'active', configured: true,
  capabilities: [
    {id: 't2i', engines: [{id: 'grok_image', label: 'Grok Image'}]},
    {id: 'edit', engines: [{id: 'grok_image_edit', label: 'Grok Image edit'}]},
    {id: 't2v', engines: [{id: 'grok_video', label: 'Grok Video'}]},
    {id: 'i2v', engines: [{id: 'grok_video', label: 'Grok Video'}]},
    {id: 'first_last', engines: [{id: 'grok_video', label: 'Grok Video'}]},
    {id: 'extend', engines: [{id: 'grok_video', label: 'Grok Video'}]},
    {id: 'restyle', engines: [{id: 'standard', label: 'Grok standard'}]},
    {id: 'refs', engines: [{id: 'grok_video', label: 'Grok Video'}]}
  ]
}];
"""


def run_node(body: str) -> None:
    """Load the map with a fake studio, then run JavaScript assertions."""

    script = (
        BROWSER
        + HARNESS
        + "(async () => {\n"
        + textwrap.dedent(body)
        + "\nconsole.log('DONE');\n})().catch((e) => { console.error(e); process.exit(1); });"
    )
    result = subprocess.run(
        [
            "node",
            "-e",
            script,
            str(WEB / "state.js"),
            str(WEB / "capability-map.js"),
            str(CATALOG),
        ],
        text=True,
        capture_output=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_a_service_that_cannot_make_a_clip_is_not_offered_for_one() -> None:
    """ChatGPT makes pictures; it does not make clips."""

    run_node(
        """
        use(CHATGPT);
        const all = S.capabilityMap.tasks();
        const picture = taskOf(all, 'picture_from_words');
        assert.equal(picture.available, true);
        assert.equal(picture.screen, '#create');
        assert.equal(picture.routes.length, 1);
        assert.equal(picture.routes[0].service, 'ChatGPT');
        assert.equal(picture.routes[0].connectorId, 'openai');
        assert.equal(picture.routes[0].engines[0].id, 'gpt_image');
        assert.equal(picture.routes[0].engines[0].sizes, undefined, 'no size is made up');
        const clip = taskOf(all, 'clip_from_words');
        assert.equal(clip.available, false, 'ChatGPT cannot make a clip');
        assert.equal(clip.routes.length, 0);
        assert.equal(clip.notReady.length, 0, 'a service that cannot is not broken');
        """
    )


def test_a_character_swap_is_done_by_the_grok_words_edit() -> None:
    """Grok has no swap of its own; it has the words edit, and it is named."""

    run_node(
        """
        use(GROK);
        const swap = taskOf(S.capabilityMap.tasks(), 'character_swap');
        assert.equal(swap.available, true);
        assert.equal(swap.choice, 'character_swap');
        assert.equal(swap.routes.length, 1, 'the Grok words edit is the only way');
        assert.equal(swap.routes[0].service, 'Grok');
        assert.equal(swap.routes[0].connectorId, 'xai_grok');
        assert.equal(swap.routes[0].engines[0].id, 'standard');
        assert.ok(swap.routes[0].how.indexOf('Grok edit') >= 0, swap.routes[0].how);
        assert.ok(swap.routes[0].how.indexOf('describe the new person in words') >= 0,
          swap.routes[0].how);
        """
    )


def test_a_service_that_is_not_ready_is_not_offered() -> None:
    """A service that is down is named, and never offered."""

    run_node(
        """
        use([{
          id: 'local_comfy', label: 'Picture service', kind: 'local', state: 'down', configured: true,
          health_reason: 'The picture service is asleep.',
          capabilities: [{id: 't2i', engines: [{id: 'qwen', label: 'Qwen'}]}]
        }]);
        const picture = taskOf(S.capabilityMap.tasks(), 'picture_from_words');
        assert.equal(picture.available, false);
        assert.equal(picture.routes.length, 0);
        assert.equal(picture.notReady.length, 1);
        assert.equal(picture.notReady[0].service, 'Picture service');
        assert.equal(picture.notReady[0].connectorId, 'local_comfy');
        assert.equal(picture.notReady[0].reason, 'The picture service is asleep.');
        """
    )


def test_the_words_of_the_operator_find_the_task() -> None:
    """'Animate a clip' is a clip, and the map says what can do it."""

    run_node(
        """
        use(GROK);
        const found = S.capabilityMap.find('animate a clip');
        const ids = Array.from(found.matches, (one) => one.id);
        assert.ok(ids.indexOf('clip_from_words') >= 0, ids.join(','));
        assert.ok(ids.indexOf('clip_from_picture') >= 0, ids.join(','));
        assert.ok(found.matches.every((one) => one.screen === '#animate'), ids.join(','));
        assert.ok(found.matches.length <= 3, 'three tasks at most');
        assert.ok(found.available.indexOf('Make a clip from words') >= 0, found.available.join(','));
        assert.ok(found.available.indexOf('Make a picture from words') >= 0, found.available.join(','));
        """
    )


def test_the_in_page_upscale_is_offered_and_the_other_in_page_tools_are_not() -> None:
    """The tools of the page are not services: only the upscaler is a task."""

    run_node(
        """
        use([{
          id: 'browser_upscale', label: 'On-device browser upscale', kind: 'browser',
          state: 'active', configured: true,
          capabilities: [{id: 'browser_upscale', engines: [{id: 'balanced', label: 'Balanced'}]}]
        }]);
        const all = S.capabilityMap.tasks();
        const upscale = taskOf(all, 'upscale');
        assert.equal(upscale.available, true);
        assert.equal(upscale.routes.length, 1);
        assert.equal(upscale.routes[0].service, 'On-device browser upscale');
        assert.equal(taskOf(all, 'picture_from_words').available, false,
          'the page is not a picture service');
        """
    )


def test_grok_is_the_words_change() -> None:
    run_node(
        """
        use(GROK);
        const tasks = S.capabilityMap.tasks();
        const words = taskOf(tasks, 'change_clip_with_words');
        assert.equal(words.available, true, 'Grok edit does Change with words');
        assert.ok(words.routes.some((route) => route.connectorId === 'xai_grok'));
        """
    )


def test_character_swap_alternate_requires_its_exact_engine() -> None:
    """A character-swap alternate disappears when its exact engine is absent."""

    run_node(
        """
        use([{
          id: 'xai_grok', label: 'Grok', kind: 'remote', state: 'active', configured: true,
          capabilities: [{id: 'restyle', engines: [{id: 'not-standard', label: 'Other'}]}]
        }]);
        const tasks = S.capabilityMap.tasks();
        const swap = taskOf(tasks, 'character_swap');
        const words = taskOf(tasks, 'change_clip_with_words');
        assert.equal(swap.available, false);
        assert.equal(swap.routes.length, 0);
        assert.equal(words.available, true);
        assert.equal(words.routes.length, 1);
        assert.equal(words.routes[0].engines[0].id, 'not-standard');
        """
    )


def test_a_reference_card_is_offered_on_a_cloud_service() -> None:
    run_node(
        """
        use(CHATGPT);
        const card = taskOf(S.capabilityMap.tasks(), 'reference_card');
        assert.equal(card.available, true, 'a cloud service may draw a card');
        assert.equal(card.routes.length, 1);
        assert.equal(card.routes[0].connectorId, 'openai');
        """
    )


#: The two maps are read in two studios of their own, so that neither of
#: them is the other. The frozen map keeps its own table; the map of now
#: reads the table the studio sends with the bootstrap.
PARITY = """
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function studio(files) {
  const context = {window: {}};
  files.forEach((file) => {
    vm.runInNewContext(fs.readFileSync(file, 'utf8'), context);
  });
  return context.window.StudioMac;
}

const outcomes = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));

const frozen = studio([process.argv[1], process.argv[4]]);
const now = studio([process.argv[1], process.argv[2]]);

let published = [];

function prepare(S) {
  S.state.data.bootstrap = {
    limits: {max_references: 3, max_references_per_engine: {}},
    outcomes: outcomes
  };
  S.state.connectors = function () { return published; };
}

prepare(frozen);
prepare(now);

const CHATGPT = [{
  id: 'openai', label: 'ChatGPT', kind: 'remote', state: 'active', configured: true,
  capabilities: [
    {id: 't2i', engines: [{id: 'gpt_image', label: 'GPT Image'}]},
    {id: 'edit', engines: [{id: 'gpt_image_edit', label: 'GPT Image edit', max_refs: 4}]}
  ]
}];

const GROK = [{
  id: 'xai_grok', label: 'Grok', kind: 'remote', state: 'active', configured: true,
  capabilities: [
    {id: 't2i', engines: [{id: 'grok_image', label: 'Grok Image'}]},
    {id: 'edit', engines: [{id: 'grok_image_edit', label: 'Grok Image edit'}]},
    {id: 't2v', engines: [{id: 'grok_video', label: 'Grok Video'}]},
    {id: 'i2v', engines: [{id: 'grok_video', label: 'Grok Video'}]},
    {id: 'first_last', engines: [{id: 'grok_video', label: 'Grok Video'}]},
    {id: 'extend', engines: [{id: 'grok_video', label: 'Grok Video'}]},
    {id: 'restyle', engines: [{id: 'standard', label: 'Grok standard'}]},
    {id: 'refs', engines: [{id: 'grok_video', label: 'Grok Video'}]}
  ]
}];

/* The picture service of this Mac and the upscaler of the page, as the
   other tests of this file publish them. */
const COMFY = [{
  id: 'local_comfy', label: 'Picture service', kind: 'local', state: 'active', configured: true,
  capabilities: [
    {id: 't2i', engines: [{id: 'turbo', label: 'Turbo'}]},
    {id: 'edit', engines: [{id: 'turbo', label: 'Turbo'}]}
  ]
}, {
  id: 'browser_upscale', label: 'On-device browser upscale', kind: 'browser',
  state: 'active', configured: true,
  capabilities: [{id: 'browser_upscale', engines: [{id: 'balanced', label: 'Balanced'}]}]
}];

/* A service that has no key yet: it is named, and it is not offered. */
const WITHOUT_KEY = [{
  id: 'xai_grok', label: 'Grok', kind: 'remote', state: 'active', configured: false,
  capabilities: [{id: 't2v', engines: [{id: 'grok_video', label: 'Grok Video'}]}]
}];

const WORLDS = [
  ['no service at all', []],
  ['ChatGPT', CHATGPT],
  ['Grok', GROK],
  ['ChatGPT and Grok', CHATGPT.concat(GROK)],
  ['the picture service of this Mac', COMFY],
  ['a service without a key', WITHOUT_KEY]
];

/* Engines with sizes, durations and reference limits, so a dropped field
   would show. */
const SIZED = [{
  id: 'seedance', label: 'Seedance', kind: 'remote', state: 'active', configured: true,
  capabilities: [
    {id: 't2v', engines: [{id: 'sd2', label: 'Seedance 2', durations: [5, 10],
      sizes: ['720p', '1080p'], max_refs: 4}]},
    {id: 'i2v', engines: [{id: 'sd2', label: 'Seedance 2', durations: [5, 10],
      sizes: ['720p'], max_refs: 1}]},
    {id: 'edit', engines: [{id: 'sd_edit', label: 'Edit', sizes: ['1024x1024'], max_refs: 9}]}
  ]
}];
WORLDS.push(['engines with sizes and durations', SIZED]);
WORLDS.push(['everything at once', CHATGPT.concat(GROK, COMFY, SIZED)]);

const CHANGED = __CHANGED__;
const frozenIds = frozen.capabilityMap.tasks().map((task) => task.id);
const unchangedIds = frozenIds.filter((id) => CHANGED.indexOf(id) < 0);
function unchanged(tasks) {
  return unchangedIds.map((id) =>
    tasks.filter((task) => task.id === id)[0]);
}
function findUnchanged(S, query) {
  const found = S.capabilityMap.find(query);
  const menu = unchangedIds.map((id) =>
    found.menu.filter((item) => item.id === id)[0]);
  return {
    matches: found.matches.filter((item) => unchangedIds.indexOf(item.id) >= 0),
    available: menu.filter((item) => item.available).map((item) => item.name),
    menu: menu
  };
}

WORLDS.forEach((world) => {
  published = world[1];
  assert.equal(
    JSON.stringify(unchanged(now.capabilityMap.tasks())),
    JSON.stringify(unchanged(frozen.capabilityMap.tasks())),
    'the tasks with ' + world[0]
  );
  unchangedIds.forEach((query) => {
    assert.equal(
      JSON.stringify(findUnchanged(now, query)),
      JSON.stringify(findUnchanged(frozen, query)),
      'the lookup of "' + query + '" with ' + world[0]
    );
  });
});
"""


def run_parity() -> None:
    """Read the frozen map and the map of now over the same worlds."""

    result = subprocess.run(
        [
            "node",
            "-e",
            PARITY.replace("__CHANGED__", json.dumps(CHANGED)),
            str(WEB / "state.js"),
            str(WEB / "capability-map.js"),
            str(CATALOG),
            str(BASELINE),
        ],
        text=True,
        capture_output=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr + result.stdout


def test_step2_map_matches_baseline() -> None:
    """The map of now says the same as the frozen one, in every world.

    The table moved into the catalog of the studio; the map of now reads
    it from there. What the map says about the services must not have
    changed: the same routes, in the same order, with the same names.
    """

    run_parity()


def test_an_exact_phrase_beats_looser_matches() -> None:
    run_node(
        """
        use(CHATGPT.concat(GROK));
        const first = (text) => S.capabilityMap.find(text).matches[0].id;
        assert.equal(first('upscale the clip'), 'upscale_clip');
        """
    )


def test_a_picture_recipe_request_goes_to_photo_edits() -> None:
    run_node(
        """
        use(CHATGPT);
        const first = (text) => S.capabilityMap.find(text).matches[0];
        const remove = first('remove the lamp from the picture');
        assert.equal(remove.id, 'picture_remove');
        assert.equal(remove.screen, '#photo-edits');
        assert.equal(remove.available, true, 'ChatGPT can take it out');
        assert.equal(first('make it a cartoon').id, 'picture_new_style');
        assert.equal(first('restore an old photo').id, 'picture_restore');
        assert.equal(first('remove the person').id, 'picture_remove');
        """
    )


# -- the tasks an edition took away -------------------------------------------


def test_a_task_that_is_not_in_this_edition_is_said_so() -> None:
    """Without Create, a picture from words is not in this edition.

    Nothing else is offered in its place: the operator asked for that
    task, and it is not here.
    """

    run_node(
        """
        withoutScreen('#create');
        const found = S.capabilityMap.find('make a picture');
        assert.deepEqual(Array.from(found.matches), [], 'no other task is offered');
        assert.equal(found.not_in_edition.id, 'picture_from_words');
        assert.equal(found.not_in_edition.name, 'Make a picture from words');
        """
    )


def test_the_id_of_a_task_that_is_not_in_this_edition_is_said_so() -> None:
    """The id of a task is that task: even when it is not here."""

    run_node(
        """
        withoutScreen('#create');
        const found = S.capabilityMap.find('picture_from_words');
        assert.deepEqual(Array.from(found.matches), []);
        assert.equal(found.not_in_edition.id, 'picture_from_words');
        """
    )


def test_a_frame_that_is_not_in_this_edition_is_said_so() -> None:
    """Without Frame, a picture from a clip is not in this edition.

    Both ways of saying it are the same task, and both are refused with
    the reason of the edition.
    """

    run_node(
        """
        withoutScreen('#frame');
        const one = S.capabilityMap.find('take a picture from a clip');
        assert.deepEqual(Array.from(one.matches), []);
        assert.equal(one.not_in_edition.id, 'frame_from_clip');
        const two = S.capabilityMap.find('take a picture from the clip');
        assert.deepEqual(Array.from(two.matches), []);
        assert.equal(two.not_in_edition.id, 'frame_from_clip');
        const byId = S.capabilityMap.find('frame_from_clip');
        assert.equal(byId.not_in_edition.id, 'frame_from_clip');
        """
    )


def test_a_kept_style_task_beats_a_shorter_task_that_is_not() -> None:
    """The more specific task wins, whether it is here or not.

    A short phrase of a task that is not here must not take a task of
    this Mac away: "new picture" is a way of saying a task that is gone,
    and changing the style of a picture is a task of this Mac.
    """

    run_node(
        """
        withoutScreen('#create');
        const found = S.capabilityMap.find('change the style of the picture');
        assert.equal(found.not_in_edition, undefined,
          'the task that is here is not refused');
        assert.equal(found.matches[0].id, 'picture_new_style');
        """
    )


def test_a_broad_word_is_not_refused_by_an_edition() -> None:
    """A word that many tasks share says nothing: it is not a refusal.

    One word alone never names a task: the refusal is only for a phrase
    of several words that names one task and one task only.
    """

    run_node(
        """
        const before = S.capabilityMap.find('clip');
        withoutScreen('#create');
        const after = S.capabilityMap.find('clip');
        assert.equal(after.not_in_edition, undefined,
          'a broad word is not a task of the edition');
        assert.deepEqual(Array.from(after.matches, (one) => one.id),
          Array.from(before.matches, (one) => one.id));
        assert.equal(S.capabilityMap.find('picture').not_in_edition, undefined,
          'a broad word is not a task of the edition');
        """
    )
