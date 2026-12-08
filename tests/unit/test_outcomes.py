"""The catalog of outcomes: the table the browser routes with.

The catalog is data and not code, so it is checked before it is used: a
fault is said with the place of the fault - the file, the outcome and
the field - and is never carried on.

The frozen map of the fixture is the oracle of the table: the catalog
is that table, unchanged, with one default on every outcome.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess

import pytest

from studio_mac.outcomes import (
    SHIPPED_OUTCOMES_PATH,
    load_outcomes,
    validate_outcomes,
)
from studio_mac.registry import outcome_capability_ids

CATALOG = Path(__file__).resolve().parents[2] / "studio_mac" / "catalog" / "outcomes.json"
BASELINE = Path(__file__).resolve().parents[1] / "fixtures" / "capability_map_step2_baseline.js"

# Keep this in sync with test_capability_map_js.CHANGED.  These four Step 2
# outcomes intentionally moved in Step 3; new Step 3 outcomes are absent
# from the frozen baseline and are excluded by the common-id comparison.
CHANGED = {
    "picture_edit", "remove", "masked_change", "new_look", "upscale", "cut_out",
    "cut_out_clip", "long_clip", "long_take", "new_angle", "seamless", "smooth",
    "sound_effects", "change_clip_with_words",
}

#: The table of the frozen map is read from the source of the fixture:
#: it lives inside the closure of the file and is not given out of it.
#: Evaluating an in-memory copy with its local declaration rewritten to a
#: global assignment exposes exactly that literal without changing the oracle.
READ_TASKS = r"""
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync(process.argv[1], 'utf8');
if (!source.includes('const TASKS = ')) throw new Error('the frozen map holds no table');
const context = {window: {}};
vm.runInNewContext(
  source.replace('const TASKS = ', 'globalThis.__step2Tasks = '),
  context
);
console.log(JSON.stringify(context.__step2Tasks));
"""


def frozen_tasks() -> list[dict]:
    """The table of the frozen map, read from the fixture."""

    result = subprocess.run(
        ["node", "-e", READ_TASKS, str(BASELINE)],
        text=True,
        capture_output=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    return json.loads(result.stdout)


def _outcome(**overrides) -> dict:
    """One outcome of a catalog, as it may be written."""

    outcome = {
        "id": "one",
        "name": "One thing",
        "words": ["one thing"],
        "screen": "#create",
        "capabilities": ["t2i"],
        "default": "t2i",
    }
    outcome.update(overrides)
    return outcome


def _without(outcome: dict, field: str) -> dict:
    """The outcome without one of its fields."""

    return {key: value for key, value in outcome.items() if key != field}


def _text(document) -> str:
    return json.dumps(document, indent=2)


#: Every fault of a catalog, and the words the error must say.
CASES = [
    ("a file that is not json", "[\n  {\"id\": \"one\",}\n]\n", ("line", "column")),
    (
        "two outcomes with one id",
        _text([_outcome(), _outcome()]),
        ("outcome 1", "already the id"),
    ),
    (
        "an outcome without a name",
        _text([_without(_outcome(), "name")]),
        ("outcome 0", "name must be a text"),
    ),
    (
        "capabilities that are not a list",
        _text([_outcome(capabilities="t2i")]),
        ("capabilities must be a list of names"),
    ),
    (
        "a capability the product does not declare",
        _text([_outcome(capabilities=["nonsense"])]),
        ("capabilities names 'nonsense'"),
    ),
    (
        "an outcome without a default",
        _text([_without(_outcome(), "default")]),
        ("default must be a text"),
    ),
    (
        "a default that is not a way of its outcome",
        _text([_outcome(default="t2v")]),
        ("default names 't2v'"),
    ),
]


def test_catalog_is_verbatim_tasks_plus_defaults() -> None:
    """Unchanged outcomes remain the frozen table, with one default each."""

    frozen = frozen_tasks()
    shipped = json.loads(CATALOG.read_text(encoding="utf-8"))
    frozen = [outcome for outcome in frozen if outcome["id"] not in CHANGED]
    shipped_by_id = {outcome["id"]: outcome for outcome in shipped}
    for outcome in shipped:
        assert outcome["default"] == outcome["capabilities"][0], outcome["id"]
    without_defaults = []
    for outcome in frozen:
        row = dict(shipped_by_id[outcome["id"]])
        row.pop("default")
        without_defaults.append(row)
    assert without_defaults == frozen


def test_shipped_catalog_validates_without_services() -> None:
    """The catalog of the product is checked with no service and no app."""

    assert SHIPPED_OUTCOMES_PATH == CATALOG
    known = outcome_capability_ids()
    outcomes = load_outcomes(known_capabilities=known)
    assert len(outcomes) == len(json.loads(CATALOG.read_text(encoding="utf-8")))
    for outcome in outcomes:
        assert outcome["capabilities"], outcome["id"]
        for name in outcome["capabilities"]:
            assert name in known, (outcome["id"], name)
        for entry in outcome.get("also", []):
            assert entry["capability"] in known, (outcome["id"], entry)
    # The same catalog is valid without a vocabulary to check it with.
    assert len(load_outcomes()) == len(outcomes)
    assert validate_outcomes(outcomes) == outcomes


@pytest.mark.parametrize(
    "document,expected",
    [(document, expected) for _, document, expected in CASES],
    ids=[case[0] for case in CASES],
)
def test_invalid_catalog_names_its_location(tmp_path: Path, document: str, expected) -> None:
    """A broken catalog says where the fault is, and never goes on."""

    path = tmp_path / "outcomes.json"
    path.write_text(document, encoding="utf-8")
    with pytest.raises(ValueError) as caught:
        load_outcomes(path, known_capabilities={"t2i"})
    message = str(caught.value)
    assert message.startswith("outcomes.json"), message
    for part in expected:
        assert part in message, message


def test_an_alternate_default_is_named_by_service_and_engine() -> None:
    from studio_mac.outcomes import _default_resolves  # noqa: PLC0415

    swap = {
        "capabilities": ["replace"],
        "also": [{"capability": "restyle", "connector": "xai_grok", "engine": "standard"}],
    }
    assert _default_resolves(swap, "replace")
    assert _default_resolves(swap, "xai_grok/standard")
    assert not _default_resolves(swap, "restyle")
    assert not _default_resolves(swap, "xai_grok")
