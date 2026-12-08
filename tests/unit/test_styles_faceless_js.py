"""The faceless-video looks sit in the shared style list.

Photo edits ("Change the style"), Animate ("New look") and Recipes all read
the same lists, so the new looks must live in styles.js and say what they
look like.
"""

from __future__ import annotations

from pathlib import Path
import json
import subprocess
import textwrap

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"

OLD_LOOKS = [
    "cartoon",
    "anime",
    "3D animated film",
    "comic book",
    "watercolour painting",
    "oil painting",
    "pencil sketch",
    "pixel art",
    "claymation",
    "storybook illustration",
]

NEW_LOOKS = [
    "paper collage",
    "hand-drawn",
    "flat vector",
    "dark documentary",
    "cinematic",
]

HARNESS = """
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const context = {window: {StudioMac: {ui: {}, state: {}, screens: {}}}};
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
const styles = context.window.StudioMac.styles;
"""


def run_node(body: str) -> None:
    """Run one styles case without a browser."""

    script = (
        HARNESS
        + "const OLD_LOOKS = "
        + json.dumps(OLD_LOOKS)
        + ";\nconst NEW_LOOKS = "
        + json.dumps(NEW_LOOKS)
        + ";\n"
        + textwrap.dedent(body)
    )
    result = subprocess.run(
        ["node", "-e", script, str(WEB / "styles.js")],
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr + result.stdout


def test_the_new_looks_are_in_the_list_once_each() -> None:
    run_node(
        """
        const looks = JSON.parse(JSON.stringify(styles.looks));
        for (const look of NEW_LOOKS) {
          const found = looks.filter((item) => item === look);
          assert.equal(found.length, 1, look + ' should be in the list once');
        }
        assert.equal(new Set(looks).size, looks.length, 'no look should repeat');
        """
    )


def test_the_old_looks_are_kept_in_their_order() -> None:
    run_node(
        """
        const looks = JSON.parse(JSON.stringify(styles.looks));
        assert.deepEqual(looks.slice(0, OLD_LOOKS.length), OLD_LOOKS);
        for (const look of OLD_LOOKS) {
          assert.ok(looks.includes(look), look + ' should still be there');
        }
        assert.equal(looks.length, OLD_LOOKS.length + NEW_LOOKS.length);
        """
    )


def test_each_new_look_says_what_it_looks_like() -> None:
    run_node(
        """
        for (const look of NEW_LOOKS) {
          const phrase = styles.lookPhrase(look);
          assert.equal(typeof phrase, 'string');
          assert.ok(phrase.trim().length > 0, look + ' needs words');
          assert.ok(phrase.startsWith('a '), look + ' should read plainly');
          assert.ok(phrase.toLowerCase().includes(look.toLowerCase()),
            look + ' should name itself: ' + phrase);
          assert.ok(phrase.split(/\\s+/).length >= 8,
            look + ' should describe itself: ' + phrase);
        }
        """
    )


def test_the_old_looks_keep_the_same_words() -> None:
    run_node(
        """
        assert.equal(styles.lookPhrase('cartoon'), 'a cartoon style');
        assert.equal(styles.lookPhrase('anime'), 'an anime style');
        assert.equal(styles.lookPhrase('claymation'), 'a claymation style');
        assert.equal(styles.lookPhrase('storybook illustration'),
          'a storybook illustration style');
        """
    )
