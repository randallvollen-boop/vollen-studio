"""What a send costs is told on the sheet, and it is the right one.

A service that says what its pictures cost says it in ticks, in the
registry: the model of the capability is what the ticks are keyed by. A
service that says it in words says it about one thing only: the price of
a picture is not the price of a sound, and only the words about what is
sent are kept. What nobody knows stays unknown.
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"

HARNESS = """
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const context = {window: {}};
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
vm.runInNewContext(fs.readFileSync(process.argv[2], 'utf8'), context);
vm.runInNewContext(fs.readFileSync(process.argv[3], 'utf8'), context);
const S = context.window.StudioMac;

/* The service that says its price in ticks: the model of the capability
   is what the ticks are keyed by. */
const OPENAI = {
  id: 'openai', label: 'OpenAI', kind: 'api', state: 'active', configured: true,
  privacy_class: 'offbox_media',
  capabilities: [{
    id: 'edit',
    engines: [{id: 'openai_mini_low', label: 'GPT Image mini - Low'}],
    models: [{id: 'gpt-image-1-mini-low', engine_id: 'openai_mini_low'}],
    cost_formula: {
      currency: 'USD',
      fixed_ticks_by_model: {'gpt-image-1-mini-low': 100000000},
      ticks_per_second_by_model_resolution: {},
      min_billable_ticks: 0
    }
  }]
};

/* The service that says its price in words: about a picture, and about
   a sound. */
const MUSE = {
  id: 'meta_muse', label: 'Muse (Meta)', kind: 'api', state: 'active',
  configured: true, privacy_class: 'offbox_media',
  cost_hint: '$0.01 per picture · $0.18 per hour of sound',
  capabilities: [{id: 'edit', engines: [{id: 'muse_edit', label: 'Muse edit'}]}]
};

/* The service that says the price of a picture and nothing else. */
const GROK = {
  id: 'xai_grok', label: 'Grok Imagine (xAI)', kind: 'api', state: 'active',
  configured: true, privacy_class: 'offbox_media',
  cost_hint: '$0.04 per picture',
  capabilities: [{id: 'edit', engines: [{id: 'grok_edit', label: 'Grok edit'}]}]
};

/* The service that says nothing about the price at all. */
const SILENT = {
  id: 'silent', label: 'Silent', kind: 'api', state: 'active', configured: true,
  privacy_class: 'offbox_media',
  capabilities: [{id: 'edit', engines: [{id: 'silent_edit', label: 'Edit'}]}]
};

function publish(list) { S.state.data.bootstrap = {connectors: list}; }
"""


def run_node(body: str) -> None:
    """Load the helper with a fake studio, then run the assertions."""

    script = (
        HARNESS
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
            str(WEB / "components.js"),
            str(WEB / "ref-card.js"),
        ],
        text=True,
        capture_output=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_the_registry_says_what_a_picture_costs() -> None:
    """The ticks of the model of now are the price of the sheet."""

    run_node(
        """
        publish([OPENAI]);
        const spec = S.state.connector('openai');
        assert.equal(S.ui.costFor(spec, {
          capability: 'edit', engineId: 'openai_mini_low', subject: 'picture'
        }), '$0.01');
        """
    )


def test_more_than_one_picture_costs_more_than_one() -> None:
    """Three pictures cost three times one, and the sheet says so."""

    run_node(
        """
        publish([OPENAI]);
        const spec = S.state.connector('openai');
        assert.equal(S.ui.costFor(spec, {
          capability: 'edit', engineId: 'openai_mini_low', count: 3,
          subject: 'picture'
        }), '3 pictures ≈ $0.03');
        """
    )


def test_only_the_words_of_what_is_sent_are_kept() -> None:
    """The price of a picture is not the price of a sound."""

    run_node(
        """
        publish([MUSE, GROK]);
        const muse = S.state.connector('meta_muse');
        assert.equal(S.ui.costFor(muse, {capability: 'edit', subject: 'picture'}),
          '$0.01 per picture');
        assert.equal(S.ui.costFor(muse, {capability: 'edit', subject: 'sound'}),
          '$0.18 per hour of sound');
        const grok = S.state.connector('xai_grok');
        assert.equal(S.ui.costFor(grok, {capability: 'edit', subject: 'picture'}),
          '$0.04 per picture');
        """
    )


def test_more_than_one_hint_price_keeps_the_count() -> None:
    """A service's words are its one-picture price, even in a batch."""

    run_node(
        """
        publish([MUSE]);
        const muse = S.state.connector('meta_muse');
        assert.equal(S.ui.costFor(muse, {
          capability: 'edit', count: 4, subject: 'picture'
        }), '4 × $0.01 per picture');
        """
    )


def test_a_price_nobody_knows_stays_unknown() -> None:
    """Nothing known is nothing said."""

    run_node(
        """
        publish([SILENT]);
        const spec = S.state.connector('silent');
        assert.equal(S.ui.costFor(spec, {
          capability: 'edit', engineId: 'silent_edit', subject: 'picture'
        }), '');
        """
    )


def test_a_card_costs_the_price_of_its_pictures() -> None:
    """One price per picture, and the card makes one picture per pose."""

    run_node(
        """
        publish([OPENAI]);
        const spec = S.state.connector('openai');
        assert.equal(S.refCard.cardCost(spec, 4), '4 pictures × $0.01 ≈ $0.04');
        """
    )


def test_a_counted_as_zero_hint_is_not_a_picture_price() -> None:
    """Spend-cap wording is not a promise that each picture is free."""

    run_node(
        """
        publish([{id: 'unknown', label: 'Unknown', kind: 'api', state: 'active',
          configured: true, cost_hint: 'Cost unknown — counted as $0 toward spend caps',
          capabilities: [{id: 'edit', engines: [{id: 'unknown_edit'}]}]}]);
        const spec = S.state.connector('unknown');
        assert.equal(S.refCard.cardCost(spec, 4),
          '4 pictures × Unknown per picture');
        """
    )


def test_clean_voice_consent_has_no_formula_capability() -> None:
    """Its formula is a reservation; the consent sheet uses the sound words."""

    source = (WEB / "clean-voice.js").read_text(encoding="utf-8")
    options = source.split("ui.confirmOffBox(spec, {", 1)[1].split("});", 1)[0]
    assert "subject: 'sound'" in options
    assert "capability" not in options
    assert "engineId" not in options


def test_a_clip_from_words_says_the_words_leave_not_a_picture():
    """Animate from words sends no picture: the sheet says the words leave."""

    components = (WEB / "components.js").read_text(encoding="utf-8")
    animate = (WEB / "animate.js").read_text(encoding="utf-8")
    assert "(opts.lead || ('This ' + (opts.subject || 'picture')))" in components
    assert "lead: model.mode === 't2v' ? 'Your words' : ''" in animate
    assert "extra: model.mode === 't2v' ? '' : 'The words you wrote go with it.'" in animate
