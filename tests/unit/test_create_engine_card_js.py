"""The engine card of Quick Create: the engine that draws the picture, the
service it runs on, and the Change that opens the picture options.

The screen is mounted on the small DOM of test_picture_variations_js, so that
what is checked is what the screen does and not what its source says: the
real create.js is loaded, and the Mac it talks to is a mock that answers when
the test says so.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import subprocess


_HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location(
    "_create_harness", _HERE / "test_picture_variations_js.py")
_harness = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_harness)

WEB = _harness.WEB
HARNESS = _harness.HARNESS


def run(assertions: str) -> None:
    """Mount the Create screen on the small DOM, then assert."""

    script = (
        HARNESS
        + "\n(async () => {\n"
        + assertions
        + "\n})().then(() => console.log('DONE')).catch((error) => { console.error(error); process.exit(1); });\n"
    )
    result = subprocess.run(
        [
            "node",
            "-e",
            script,
            str(WEB / "state.js"),
            str(WEB / "components.js"),
            str(WEB / "create.js"),
        ],
        text=True,
        capture_output=True,
        timeout=90,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert result.stdout.strip().endswith("DONE"), result.stderr + result.stdout


def test_the_engine_card_is_the_first_thing_in_the_form() -> None:
    """The card stands right under the header of the screen, before every
    field of the form."""

    run(
        """
        setDraft(draftFor({}));
        const screen = mountScreen();
        await flush();
        const card = screen.root.querySelector('[data-testid="create-engine"]');
        assert.ok(card, 'no engine card');
        assert.ok(card.classList.contains('engine-card'),
          'the card of Quick Create is not the shared engine card');
        const change = screen.root.querySelector('[data-testid="create-engine-change"]');
        assert.ok(change, 'the card has no Change button');
        assert.equal(change.className, 'ds-btn ds-btn--secondary ds-btn--sm',
          'the Change of the card is not the Change of every screen');
        const main = screen.root.querySelector('.create-main');
        assert.ok(main, 'no form');
        const header = main.querySelector('.screen-header');
        assert.ok(header, 'no header');
        assert.equal(card.parentNode, main, 'the card is not in the form');
        assert.equal(main.children.indexOf(card), main.children.indexOf(header) + 1,
          'the card does not come right under the header');
        /* Every field of the form comes after the card. */
        ['.create-picks', '.quick-summary', '.create-bar'].forEach((selector) => {
          const field = main.querySelector(selector);
          assert.ok(field, 'the form has no ' + selector);
          assert.ok(main.children.indexOf(card) < main.children.indexOf(field),
            selector + ' stands above the card');
        });
        screen.handle.destroy();
        """
    )


def test_the_card_names_the_engine_and_the_service() -> None:
    """The first line is the engine that draws the picture, the second is the
    service it runs on and what the picture costs there."""

    run(
        """
        CLOUD.capabilities[0].engines[0].label = 'Cloud Draw';
        setDraft(draftFor({}));
        const screen = mountScreen();
        await flush();
        const name = screen.root.querySelector('[data-testid="create-engine-name"]');
        assert.ok(name, 'the card has no name line');
        assert.equal(name.textContent, 'Cloud Draw');
        const where = screen.root.querySelector('[data-testid="create-engine-where"]');
        assert.ok(where, 'the card has no where line');
        assert.equal(where.textContent, 'Cloud · $0.04');
        screen.handle.destroy();
        """
    )


def test_a_service_that_costs_nothing_says_so() -> None:
    """A service that does the work here, for nothing, says so on the card."""

    run(
        """
        LOCAL.capabilities[0].free = true;
        setDraft(draftFor({connectorId: 'local', engineId: 'e-local'}));
        const screen = mountScreen();
        await flush();
        const name = screen.root.querySelector('[data-testid="create-engine-name"]');
        assert.equal(name.textContent, 'Local');
        const where = screen.root.querySelector('[data-testid="create-engine-where"]');
        assert.equal(where.textContent, 'This Mac · Free');
        screen.handle.destroy();
        """
    )


def test_a_service_without_a_price_says_only_where_it_runs() -> None:
    """A service that says nothing of the price keeps its own words: the
    card says where the picture runs, and nothing else."""

    run(
        """
        setDraft(draftFor({connectorId: 'local', engineId: 'e-local'}));
        const screen = mountScreen();
        await flush();
        const where = screen.root.querySelector('[data-testid="create-engine-where"]');
        assert.equal(where.textContent, 'This Mac');
        screen.handle.destroy();
        """
    )


def test_the_card_follows_the_service_and_the_engine() -> None:
    """The card is painted again when the service or the engine changes: it
    says the engine and the service of now."""

    run(
        """
        CLOUD.capabilities[0].engines[0].label = 'Cloud One';
        CLOUD.capabilities[0].engines.push({id: 'e-cloud-2', label: 'Cloud Draw',
          proven: true, sizes: [{width: 1024, height: 1024, shape: 'square',
            tier: 'standard', proven: true}]});
        CLOUD.capabilities[0].models.push({id: 'cloud-model-2', engine_id: 'e-cloud-2'});
        CLOUD.capabilities[0].cost_formula.fixed_ticks_by_model['cloud-model-2'] = 800000000;
        setDraft(draftFor({}));
        const screen = mountScreen();
        await flush();
        let name = screen.root.querySelector('[data-testid="create-engine-name"]');
        assert.equal(name.textContent, 'Cloud One');
        let where = screen.root.querySelector('[data-testid="create-engine-where"]');
        assert.equal(where.textContent, 'Cloud · $0.04');

        /* The options are opened: the service and the engine are chosen
           there. */
        screen.root.querySelector('[data-testid="create-engine-change"]').click();
        const engine = overlay.querySelectorAll('[data-testid="settings-engine"]')
          .filter((chip) => chip.getAttribute('data-option-id') === 'e-cloud-2')[0];
        assert.ok(engine, 'the picture options have no second engine');

        /* Another engine draws the picture: the card says so. */
        engine.click();
        name = screen.root.querySelector('[data-testid="create-engine-name"]');
        assert.equal(name.textContent, 'Cloud Draw');
        where = screen.root.querySelector('[data-testid="create-engine-where"]');
        assert.equal(where.textContent, 'Cloud · $0.08');

        /* Another service runs it: the card says that too. */
        const service = overlay.querySelectorAll('[data-testid="settings-connector"]')
          .filter((chip) => chip.getAttribute('data-option-id') === 'local')[0];
        assert.ok(service, 'the picture options have no local service');
        service.click();
        name = screen.root.querySelector('[data-testid="create-engine-name"]');
        assert.equal(name.textContent, 'Local');
        where = screen.root.querySelector('[data-testid="create-engine-where"]');
        assert.equal(where.textContent, 'This Mac');
        screen.handle.destroy();
        """
    )


def test_change_opens_the_picture_options() -> None:
    """The Change of the card opens the picture options of Quick Create,
    where the service and the engine are chosen."""

    run(
        """
        setDraft(draftFor({}));
        const screen = mountScreen();
        await flush();
        const change = screen.root.querySelector('[data-testid="create-engine-change"]');
        assert.ok(change, 'the card has no Change button');
        assert.equal(change.tagName, 'BUTTON');
        change.click();
        const sheet = overlay.querySelector('[data-testid="create-settings-close"]');
        assert.ok(sheet, 'the picture options did not open');
        assert.ok(overlay.querySelector('[data-testid="settings-connector-run"]'),
          'the picture options have no service');
        assert.ok(overlay.querySelector('[data-testid="settings-engine-engine"]'),
          'the picture options have no engine');
        screen.handle.destroy();
        """
    )
