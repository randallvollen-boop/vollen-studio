"""The contracts of the screens, and the catalog that routes with them.

Two authorities are compared here. The catalog of outcomes says what the
operator may ask for and where it is done; the screens say what they
would offer right now. They are read apart on purpose: the catalog is
data and the screens are the code of the page, and a test that read one
out of the other would prove nothing.

The screens are read in node with a fake studio: the services of the
world are the ones under test and nothing else is standing by. The
screens are not mounted. Only their contracts and their offers are
read, so that loading them asks nothing of the studio.

The catalog routes must be accepted by their screens, and every usable
offer of every screen in scope must have a catalog route. The recipes
of Photo edits that are the same edit in other words are normalized to
that one catalog entry; the style edit is a distinct task.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import textwrap

from tests.unit.screen_contract_worlds import (
    BROWSER,
    CHATGPT,
    GROK,
    MUSE,
    THIS_MAC,
    VENICE,
)

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"
CATALOG = Path(__file__).resolve().parents[2] / "studio_mac" / "catalog" / "outcomes.json"

#: The files that are read to get the contracts of the screens: the
#: state of the studio, the styles the photo edits read, the map that
#: routes with the catalog, and the screens themselves. The order is
#: the order of the page.
FILES = [
    "state.js",
    "styles.js",
    "capability-map.js",
    "create.js",
    "photo-edits.js",
    "cutout.js",
    "animate.js",
    "frame.js",
    "describe.js",
    "add-sound.js",
    "ref-card.js",
    "upscale.js",
]


HARNESS = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const WEB = process.argv[1];
const CATALOG = process.argv[2];

/* The studio of the test: the api is a counter, so that a screen that
   asks the studio for something while it is loaded is seen. */
const apiCalls = [];
const api = {
  get(path) { apiCalls.push(path); return Promise.resolve({}); },
  post(path) { apiCalls.push(path); return Promise.resolve({}); },
  artifactUrl() { return ''; },
  messageOf(error) { return String((error && error.message) || error); }
};

const context = {window: {StudioMac: {api: api}}, console: console};
FILES.forEach((name) => {
  vm.runInNewContext(fs.readFileSync(WEB + '/' + name, 'utf8'), context);
});
const S = context.window.StudioMac;

/* The upscaler of the page registers its own screen; here it is
   registered by hand, so that the screen of it is there to be read. */
S.upscaleHost.registerTool({
  label: 'Upscale', hint: 'Make a picture 2x larger in this browser.',
  render: () => ({}), leave: () => {}
});

const OUTCOMES = JSON.parse(fs.readFileSync(CATALOG, 'utf8'));

/* The screens the catalog names. */
const SCREENS = ['#create', '#photo-edits', '#animate', '#edit-video', '#cutout', '#upscale',
  '#ref-card', '#frame', '#describe', '#add-sound'];

function publish(world) {
  S.state.data.bootstrap = {
    connectors: world,
    outcomes: OUTCOMES,
    limits: {max_references: 3, max_references_per_engine: {}}
  };
}

function outcomeOf(id) { return OUTCOMES.filter((one) => one.id === id)[0]; }
function taskOf(id) { return S.capabilityMap.tasks().filter((one) => one.id === id)[0]; }

function contractOf(route) {
  const screen = S.screens[route];
  return (screen && screen.contract) ? screen.contract : null;
}

function variantsOf(route) {
  const contract = contractOf(route);
  return (contract && Array.isArray(contract.variants)) ? contract.variants : [];
}

function offersOf(route, world) {
  const screen = S.screens[route];
  if (!screen || typeof screen.offers !== 'function') return [];
  return screen.offers(world);
}

/* ---- the variants of the screens ------------------------------------- */

/* The variant of the screen that an outcome is. An explicit mode or
   choice is a promise about that variant: it may not quietly fall back
   to a capability when the promise matches nothing. */
function variantOf(outcome) {
  const variants = variantsOf(outcome.screen);
  if (outcome.mode || outcome.choice) {
    let found = variants.filter(
      (one) => (!outcome.mode || one.mode === outcome.mode) &&
        (!outcome.choice || one.choice === outcome.choice))[0];
    /* A mode on its own names the ordinary variant of that mode. A
       choice on its own may name a choice whose backing mode differs. */
    if (outcome.mode && !outcome.choice) {
      found = variants.filter(
        (one) => one.mode === outcome.mode && one.choice === outcome.mode)[0];
    }
    return found || null;
  }
  const byCapability = variants.filter(
    (one) => (outcome.capabilities || []).indexOf(one.capability) >= 0);
  return byCapability[0] || null;
}

/* The engines of a capability that another variant owns: they are not
   free for this one. */
function ownedEngines(route, capability, variant) {
  const owned = [];
  variantsOf(route).forEach((other) => {
    if (other === variant) return;
    if (other.capability !== capability) return;
    (other.engines || []).forEach((id) => {
      if (owned.indexOf(id) < 0) owned.push(id);
    });
  });
  return owned;
}

/* The engines a variant accepts on a service: its own service and
   engine restrictions come first. An unrestricted variant gets the
   engines of its capability less the ones another variant owns. */
function acceptedEngines(route, variant, connector, capability) {
  if (Array.isArray(variant.only) &&
      variant.only.indexOf(connector && connector.id) < 0) return [];
  const caps = (connector && Array.isArray(connector.capabilities)) ? connector.capabilities : [];
  const found = caps.filter((one) => one && one.id === capability)[0];
  const engines = (found && Array.isArray(found.engines)) ? found.engines : [];
  if (Array.isArray(variant.engines)) {
    return engines.filter((engine) => engine && variant.engines.indexOf(engine.id) >= 0)
      .map((engine) => engine.id);
  }
  const owned = ownedEngines(route, capability, variant);
  return engines
    .filter((engine) => engine && owned.indexOf(engine.id) < 0)
    .map((engine) => engine.id);
}

/* The variant that owns another way: the one that names the engine, or
   the one that takes the engines that no other variant of it owns. */
function ownerVariant(route, also) {
  const variants = variantsOf(route).filter((one) => one.capability === also.capability);
  const named = variants.filter(
    (one) => (one.engines || []).indexOf(also.engine) >= 0)[0];
  if (named) return named;
  const owned = [];
  variants.forEach((one) => (one.engines || []).forEach((id) => owned.push(id)));
  if (owned.indexOf(also.engine) >= 0) return null;
  return variants[0] || null;
}

/* The engines of a capability on a service. */
function enginesOfCapability(connector, capability) {
  const caps = (connector && Array.isArray(connector.capabilities)) ? connector.capabilities : [];
  const found = caps.filter((one) => one && one.id === capability)[0];
  const engines = (found && Array.isArray(found.engines)) ? found.engines : [];
  return engines.filter((engine) => engine && engine.id).map((engine) => engine.id);
}

/* ---- C2: every route of the catalog is one the screen accepts -------- */

function checkC2(world) {
  publish(world);
  const tasks = S.capabilityMap.tasks();
  const problems = [];
  OUTCOMES.forEach((outcome) => {
    if (!variantsOf(outcome.screen).length) {
      problems.push(outcome.id + ': the screen has no contract');
      return;
    }
    const variant = variantOf(outcome);
    if (!variant) {
      problems.push(outcome.id + ': the screen does not offer this task');
      return;
    }
    const task = taskOf(outcome.id);
    if (!task) {
      problems.push(outcome.id + ': the map does not know the task');
      return;
    }
    const capability = outcome.capabilities[0];
    task.routes.forEach((route) => {
      const connector = world.filter((one) => one && one.id === route.connectorId)[0];
      if (!connector) {
        problems.push(outcome.id + ': the route names a service that is not here');
        return;
      }
      /* The engines of another way of the task are not the engines of
         this capability: they are checked with the other way. */
      const ofCapability = enginesOfCapability(connector, capability);
      const mine = route.engines.filter((engine) => ofCapability.indexOf(engine.id) >= 0);
      if (!mine.length) return;
      const accepted = acceptedEngines(outcome.screen, variant, connector, capability);
      mine.forEach((engine) => {
        if (accepted.indexOf(engine.id) < 0) {
          problems.push(outcome.id + ': the engine ' + engine.id +
            ' is not one the screen offers for this task');
        }
      });
    });
    /* The other ways of the task: the service and the engine are named,
       and the screen must have a variant that owns them. */
    (outcome.also || []).forEach((also) => {
      if (!world.some((connector) => connector && connector.id === also.connector)) return;
      const owner = ownerVariant(outcome.screen, also);
      if (!owner) {
        problems.push(outcome.id + ': the other way (' + also.capability +
          ') is not one of the screen');
        return;
      }
      if (owner.only && owner.only.indexOf(also.connector) < 0) {
        problems.push(outcome.id + ': the other way is not made by ' + also.connector);
        return;
      }
      const route = task.routes.filter((one) => one.connectorId === also.connector &&
        one.engines.some((engine) => engine.id === also.engine))[0];
      if (!route) {
        problems.push(outcome.id + ': the other way is not a route of the map');
      }
    });
  });
  assert.equal(problems.length, 0, problems.join(' | '));
}

/* ---- C3: every offer of the screens has an outcome ------------------- */

/* Photo edits: every recipe with an outcome of its own (free, style,
   remove, cartoon, expression, hair, restore) must match it exactly.
   Deliberate exceptions: Box and Expand have no outcome of their own and
   count as the free edit (both are Comfy-only); Apps is not a mode, only
   a menu of the other edits, so the screen offers nothing under it. */
const PHOTO_EDIT_AS_FREE = ['box', 'expand'];
function normalizedVariant(route, variant) {
  if (route === '#photo-edits' && variant && PHOTO_EDIT_AS_FREE.indexOf(variant.mode) >= 0) {
    return {mode: 'free', choice: 'free'};
  }
  /* A reference card is one job, however it is made (per pose, in one
     picture, from pose pictures, from a pose sheet). Sheet mode staying
     on this Mac is pinned by test_ref_card_sheet_does_not_use_cloud. */
  if (route === '#ref-card' && variant) {
    return {mode: 'card', choice: 'per_pose'};
  }
  return variant;
}

function sameVariant(route, left, right) {
  const one = normalizedVariant(route, left);
  const two = normalizedVariant(route, right);
  return !!one && !!two && one.mode === two.mode && one.choice === two.choice;
}

/* Whether an outcome covers an offer of a screen. */
function coveredBy(offer, outcome, tasks, world) {
  if (outcome.screen !== offer.screen) return false;
  const offered = variantsOf(offer.screen).filter(
    (one) => one.mode === offer.mode && one.choice === offer.choice)[0];
  if (!offered) return false;
  const task = tasks.filter((one) => one.id === outcome.id)[0];
  if (!task) return false;
  /* An alternate route may have the same connector and engine as the
     task's primary route. Its choice is the one the alternate owns. */
  const also = (outcome.also || []).filter(
    (one) => one.capability === offer.capability &&
      one.connector === offer.connectorId && one.engine === offer.engineId)[0];
  if (also) {
    const owner = ownerVariant(offer.screen, also);
    return !!owner && sameVariant(offer.screen, owner, offered);
  }
  if ((outcome.capabilities || []).indexOf(offer.capability) < 0) return false;
  const routes = task.routes.filter((one) => one.connectorId === offer.connectorId);
  const hit = routes.filter(
    (one) => one.engines.some((engine) => engine.id === offer.engineId))[0];
  if (hit) {
    /* The variant of the offer must take the engine, and the outcome
       must be the one of that variant: the engines of a choice belong
       to that choice alone. */
    const variant = offered;
    const connector = world.filter((one) => one && one.id === offer.connectorId)[0];
    const accepted = acceptedEngines(offer.screen, variant, connector, offer.capability);
    if (accepted.indexOf(offer.engineId) < 0) return false;
    const own = variantOf(outcome);
    return sameVariant(offer.screen, own, variant);
  }
  return false;
}

function checkC3(world) {
  publish(world);
  const tasks = S.capabilityMap.tasks();
  const problems = [];
  SCREENS.forEach((route) => {
    offersOf(route, world).filter((offer) => offer.usable).forEach((offer) => {
      const covering = OUTCOMES.filter((one) => coveredBy(offer, one, tasks, world));
      if (!covering.length) {
        problems.push('the offer ' + offer.screen + ' ' + offer.mode + '/' +
          offer.choice + ' on ' + offer.connectorId + ' (' + offer.engineId +
          ') is covered by no outcome');
      }
    });
  });
  assert.equal(problems.length, 0, problems.join(' | '));
}

/* The services that are not one service: they are never put into a
   world of one service. */
const LOCAL_SERVICES = ['local_comfy', 'local_ffmpeg'];
"""


def run_node(body: str) -> None:
    """Read the screens and the catalog, then run the JavaScript assertions."""

    script = (
        "const FILES = "
        + json.dumps(FILES)
        + ";\n"
        + GROK
        + CHATGPT
        + MUSE
        + THIS_MAC
        + VENICE
        + BROWSER
        + HARNESS
        + "(async () => {\n"
        + textwrap.dedent(body)
        + "\n})().then(() => console.log('DONE'))"
        + ".catch((e) => { console.error(e); process.exit(1); });"
    )
    result = subprocess.run(
        ["node", "-e", script, str(WEB), str(CATALOG)],
        text=True,
        capture_output=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_contracts_load_without_mounting() -> None:
    """Every screen of the catalog has a contract, and loading asks nothing.

    Join is a mode of Edit video and not a screen of its own.
    """

    run_node(
        """
        for (const route of SCREENS) {
          const screen = S.screens[route];
          assert.ok(screen, route + ' is a screen of the studio');
          const contract = screen.contract;
          assert.ok(contract, route + ' says what it is');
          assert.ok(Array.isArray(contract.variants) && contract.variants.length,
            route + ' names the ways of it');
        }
        /* The frame of a clip is drawn here in the page. */
        assert.equal(contractOf('#frame').browser, true, 'the frame is a tool of the page');
        /* Join is a mode of Edit video. */
        assert.equal(S.screens['#join'], undefined, 'Join is not a screen of its own');
        const join = outcomeOf('join');
        assert.equal(join.screen, '#edit-video', 'Join is done in Edit video');
        assert.ok(variantsOf('#edit-video').some((one) => one.mode === 'join'),
          'the join mode is one of Edit video');
        /* Nothing was asked of the studio while the screens were read. */
        assert.deepEqual(apiCalls, [], 'loading asks nothing of the studio');
        """
    )


def test_every_outcome_route_is_accepted() -> None:
    """Every route of the catalog is one the screen of it accepts.

    The screen names the mode, the capability and the engines of every
    way of it, and the route of the catalog must be one of them.
    """

    run_node(
        """
        checkC2(GROK);
        checkC2(CHATGPT);
        checkC2(MUSE);
        checkC2(THIS_MAC);
        checkC2(VENICE);
        checkC2(BROWSER);
        """
    )


def test_every_screen_offer_has_an_outcome() -> None:
    """Every offer of the screens is covered by an outcome of the catalog.

    The engines of a choice belong to that choice alone.
    """

    run_node(
        """
        checkC3(GROK);
        checkC3(CHATGPT);
        checkC3(MUSE);
        checkC3(THIS_MAC);
        checkC3(VENICE);
        checkC3(BROWSER);
        """
    )


def test_contract_checks_reject_mismatched_catalog_entries() -> None:
    """Each direction rejects a small, in-memory catalog mismatch."""

    run_node(
        """
        /* C2 must not turn a misspelled explicit mode into a capability
           match. */
        const clip = outcomeOf('clip_from_picture');
        const clipMode = clip.mode;
        clip.mode = 'i2v_typo';
        assert.throws(() => checkC2(VENICE), /clip_from_picture: the screen does not offer this task/);
        clip.mode = clipMode;

        /* A retained photo edit may not name an engine the screen does
           not offer. */
        const style = outcomeOf('picture_new_style');
        const styleVariant = variantOf(style);
        styleVariant.engines = ['not_here'];
        assert.throws(() => checkC2(THIS_MAC),
          /picture_new_style: the engine turbo is not one the screen offers/);
        delete styleVariant.engines;

        /* C3 starts with every offer, rather than with the outcomes that
           happen to exist. */
        const motion = outcomeOf('motion_reference');
        const motionIndex = OUTCOMES.indexOf(motion);
        OUTCOMES.splice(motionIndex, 1);
        assert.throws(() => checkC3(VENICE), /#edit-video motion_ref\\/motion_ref/);
        OUTCOMES.splice(motionIndex, 0, motion);

        /* A matching connector and engine do not let the t2i catalog
           entry cover Quick Create's edit variant. */
        publish(CHATGPT);
        const createEdit = offersOf('#create', CHATGPT).filter(
          (one) => one.capability === 'edit')[0];
        assert.ok(createEdit, 'Quick Create offers an image edit');
        assert.equal(coveredBy(createEdit, outcomeOf('picture_from_words'),
          S.capabilityMap.tasks(), CHATGPT), false,
        'coverage keeps the screen, capability and variant together');
        """
    )


def test_single_service_worlds() -> None:
    """One service at a time: what such a Mac can do, and what it cannot."""

    run_node(
        """
        /* Grok alone: the change with words is the Grok edit. */
        publish(GROK);
        const edit = offersOf('#edit-video', GROK);
        const words = edit.filter((one) => one.choice === 'words_change');
        assert.equal(words.length, 1, 'Grok does the change with words');
        assert.equal(words[0].connectorId, 'xai_grok');
        assert.equal(words[0].engineId, 'standard');
        assert.equal(words[0].mode, 'restyle');
        /* The ordinary restyle choice is not the Grok edit. */
        assert.equal(edit.filter((one) => one.mode === 'restyle' && one.choice === 'restyle').length,
          0, 'the Grok edit is only the words change');
        /* The map says the same: the words change is there. */
        assert.equal(taskOf('change_clip_with_words').available, true, 'the words change is there');
        /* A Mac with one cloud service has no service of its own. */
        assert.ok(!edit.some((one) => LOCAL_SERVICES.indexOf(one.connectorId) >= 0),
          'no local service is standing by');

        /* ChatGPT alone: it makes pictures, and it edits them. */
        publish(CHATGPT);
        assert.ok(offersOf('#photo-edits', CHATGPT).some(
          (one) => one.mode === 'free' && one.connectorId === 'openai'),
          'ChatGPT edits a picture');
        assert.ok(offersOf('#ref-card', CHATGPT).some(
          (one) => one.connectorId === 'openai'), 'ChatGPT draws a card');
        assert.equal(offersOf('#animate', CHATGPT).length, 0, 'ChatGPT makes no clip');
        assert.equal(offersOf('#edit-video', CHATGPT).length, 0, 'ChatGPT changes no clip');

        /* Muse alone: it makes pictures, edits them, and cuts things out. */
        publish(MUSE);
        assert.ok(offersOf('#photo-edits', MUSE).some((one) => one.mode === 'free'),
          'Muse edits a picture');
        assert.ok(offersOf('#ref-card', MUSE).length, 'Muse draws a card');
        assert.ok(offersOf('#cutout', MUSE).length, 'Muse cuts a thing out');
        assert.equal(offersOf('#animate', MUSE).length, 0, 'Muse makes no clip');

        /* In no world of one service is a local service standing by. */
        [GROK, CHATGPT, MUSE].forEach((world) => {
          publish(world);
          const routes = S.capabilityMap.tasks().reduce((all, task) => all.concat(task.routes), []);
          assert.ok(!routes.some((one) => LOCAL_SERVICES.indexOf(one.connectorId) >= 0),
            'no local service is a route');
          const offers = SCREENS.reduce((all, route) => all.concat(offersOf(route, world)), []);
          assert.ok(!offers.some((one) => LOCAL_SERVICES.indexOf(one.connectorId) >= 0),
            'no local service is offered');
        });
        """
    )


def test_picture_and_video_routes_do_not_cross() -> None:
    """The picture tools do not take the clip capabilities.

    The clip that is made bigger is a mode of Edit video, and the frame
    of a clip is drawn here in the page.
    """

    run_node(
        """
        const upscale = variantsOf('#upscale');
        assert.ok(upscale.length, 'the picture upscaler is a screen');
        assert.ok(upscale.every((one) => one.capability !== 'upscale'),
          'the picture upscaler does not make a clip bigger');
        assert.ok(upscale.some((one) => one.capability === 'browser_upscale'),
          'the picture upscaler makes a picture bigger');
        const cutout = variantsOf('#cutout');
        assert.ok(cutout.length, 'the cut-out of a picture is a screen');
        assert.ok(cutout.every((one) => one.capability !== 'video_cutout'),
          'the cut-out of a picture does not cut a clip out');
        assert.ok(cutout.some((one) => one.capability === 'cutout'),
          'the cut-out of a picture cuts a picture out');
        const edit = variantsOf('#edit-video');
        assert.ok(edit.some((one) => one.capability === 'upscale'),
          'Edit video makes a clip bigger');
        /* The frame of a clip is drawn here in the page: the FFmpeg
           service publishes a frame of its own, and that one is not
           this screen. */
        assert.equal(contractOf('#frame').browser, true, 'the frame is a tool of the page');
        """
    )


def test_kept_picture_style_outcome_matches_the_cartoon_recipe() -> None:
    """The retained style outcome points at the retained cartoon recipe."""

    run_node(
        """
        publish(THIS_MAC);
        const tasks = S.capabilityMap.tasks();
        const style = taskOf('picture_new_style');
        assert.ok(style.routes.length, 'Change the style is done on this Mac');
        assert.equal(style.choice, 'cartoon');
        assert.deepEqual(Array.from(style.routes[0].engines, (one) => one.id), ['turbo']);
        const offers = offersOf('#photo-edits', THIS_MAC);
        const styleOffers = offers.filter((one) => one.mode === 'cartoon');
        assert.ok(styleOffers.length, 'Change the style is offered');
        styleOffers.forEach((one) => assert.equal(one.engineId, 'turbo'));
        """
    )


def test_ref_card_sheet_does_not_use_cloud() -> None:
    """A card in one picture is drawn by this Mac alone."""

    run_node(
        """
        const world = THIS_MAC.concat(MUSE);
        publish(world);
        const offers = offersOf('#ref-card', world);
        const sheet = offers.filter((one) => one.choice === 'sheet');
        assert.ok(sheet.length, 'the card in one picture is offered');
        sheet.forEach((one) => {
          assert.equal(one.connectorId, 'local_comfy',
            'the card in one picture is drawn by this Mac');
        });
        const ordinary = offers.filter((one) => one.choice === 'per_pose');
        assert.ok(ordinary.some((one) => one.connectorId === 'meta_muse'),
          'an ordinary card may be drawn in the cloud');
        """
    )


def test_the_grok_edit_belongs_to_the_change_with_words() -> None:
    """The Grok edit is a change with words, and not a character swap.

    The other way of an outcome does not inherit the choice of its
    parent: the Grok edit is offered under the change with words.
    """

    run_node(
        """
        publish(GROK);
        const offers = offersOf('#edit-video', GROK);
        const grok = offers.filter((one) => one.mode === 'restyle' && one.engineId === 'standard');
        assert.ok(grok.length, 'the Grok edit is offered');
        grok.forEach((one) => {
          assert.equal(one.choice, 'words_change', 'the Grok edit is a change with words');
          assert.equal(one.mode, 'restyle');
        });
        /* The screen says the same: the variant that owns the engine of
           the Grok edit is the change with words. */
        const owners = variantsOf('#edit-video').filter(
          (one) => (one.engines || []).indexOf('standard') >= 0);
        assert.equal(owners.length, 1, 'one variant owns the Grok edit');
        assert.equal(owners[0].choice, 'words_change');
        """
    )
