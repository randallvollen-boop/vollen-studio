"""The tiers of the seam: the contract and the screen say the same.

The screen has one allowlist object, and it is the one place that says
what the agent may touch in Settings. The contract names the same tiers
and the same rows: a row that moves in the screen and not in the contract
is a change nobody agreed to.
"""

from __future__ import annotations

from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "agent-seam.md"
SCREEN = ROOT / "studio_mac" / "web" / "settings.js"


def tiers_of_screen() -> dict[str, set[str]]:
    """The tiers of the allowlist object of the screen."""

    source = SCREEN.read_text(encoding="utf-8")
    block = re.search(r"const AGENT_SETTINGS = \{(.*?)\n  \};", source, re.S)
    assert block, "the screen has one allowlist object"
    tiers: dict[str, set[str]] = {}
    for name, body in re.findall(r"(\w+): \[(.*?)\]", block.group(1), re.S):
        tiers[name] = set(re.findall(r"'([^']+)'", body))
    return tiers


def tiers_of_contract() -> dict[str, set[str]]:
    """The tiers of the contract, as the doc names them."""

    text = DOC.read_text(encoding="utf-8")
    block = re.search(r"```\n(set:.*?)```", text, re.S)
    assert block, "the contract names the tiers"
    tiers: dict[str, set[str]] = {}
    current = ""
    for line in block.group(1).split("\n"):
        if not line.strip():
            continue
        match = re.match(r"^(\w+):\s*(.*)$", line)
        if match:
            current = match.group(1)
            tiers[current] = set()
            body = match.group(2)
        else:
            body = line
        for row in body.split(","):
            row = row.strip()
            if row:
                tiers[current].add(row)
    return tiers


def test_the_contract_and_the_screen_name_the_same_tiers() -> None:
    """Every tier of the screen is in the contract, and the other way round."""

    assert tiers_of_contract() == tiers_of_screen()


def test_the_custom_providers_are_a_row_of_the_draft_tier() -> None:
    """The custom providers moved from the open tier to the draft one."""

    tiers = tiers_of_screen()
    assert tiers["draft"] == {"custom_providers"}
    assert "custom_providers" not in tiers["open"]
    assert "custom_providers" not in tiers["set"]


def test_the_contract_says_what_the_draft_tier_means() -> None:
    """The contract describes the draft tier, and how the operator reviews it."""

    text = DOC.read_text(encoding="utf-8")
    assert "draft (review and tap)" in text
    assert "the agent never saves a draft" in text.lower()
    assert "the operator reviews it, tests it and saves it" in text.lower()
    assert "the key field of the editor stays" in text.lower()
    assert "one draft is open at a time" in text.lower()
