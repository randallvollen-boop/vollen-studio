"""The Ads apps: the ads that the studio serves beside the Freefield ones."""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import textwrap

ROOT = Path(__file__).resolve().parents[2]
VENDOR = ROOT / "studio_mac" / "vendor"
WEB = ROOT / "studio_mac" / "web"
ADS = VENDOR / "ads_apps.json"
FREEFIELD = VENDOR / "freefield_recipes.json"

ADS_IDS = {
    "photo": ["ad-static-ad", "ad-lifestyle-shot"],
    "video": [
        "ad-singing-ads",
        "ad-ugc-selfie",
        "ad-talking-object",
        "ad-micro-drama",
        "ad-inside-the-body",
        "ad-doll-story",
        "ad-crochet-story",
        "ad-claymation-story",
        "ad-cartoon-story",
        "ad-cinematic-story",
    ],
}

# The two ads that a Krea render sent back for a fix: the product went missing
# in one and the closing frame was garbled lettering in the other.
FIXED_ADS = ("ad-crochet-story", "ad-cinematic-story")

# H3 cannot draw readable letters, so an ad says that the frame stays clean.
NO_WORDS = "No words, captions or logos appear on screen."


def _ads_of(body: dict) -> list[dict]:
    """The ads of the answer, of both kinds."""
    return [
        app
        for kind in ("photo", "video")
        for app in body[kind]
        if app.get("group") == "Ads"
    ]


def _video_ads_of(body: dict) -> list[dict]:
    """The clip ads of the answer."""
    return [app for app in body["video"] if app.get("group") == "Ads"]


def _template_of(app: dict) -> str:
    """The words of an ad."""
    return app["templates"][0]["template"]


def _sentences(words: str) -> list[str]:
    """The sentences of some words, in the order they are written."""
    return [part for part in words.split(". ") if part.strip()]


def test_the_ads_apps_are_served(client) -> None:
    """The two picture ads and the ten clip ads, in the Ads group."""
    body = client.get("/api/apps").json()
    for kind, ids in ADS_IDS.items():
        ads = [app for app in body[kind] if app.get("group") == "Ads"]
        assert [app["id"] for app in ads] == ids
    assert len(_ads_of(body)) == 12


def test_the_ids_of_all_the_apps_are_unique(client) -> None:
    """No two apps of the studio share an id."""
    body = client.get("/api/apps").json()
    ids = [app["id"] for kind in ("photo", "video") for app in body[kind]]
    assert len(set(ids)) == len(ids)
    assert "ad-static-ad" in ids


def test_every_ads_template_is_full_and_its_words_are_known(client) -> None:
    """A template says something, and every word it asks for is an input."""
    body = client.get("/api/apps").json()
    for app in _ads_of(body):
        assert app["templates"], app["id"]
        known = {one["id"] for one in app["inputs"]}
        for template in app["templates"]:
            words = template["template"]
            assert words.strip(), app["id"]
            assert len(words) < 900, app["id"]
            for field in set(re.findall(r"\{([a-zA-Z0-9_]+)\}", words)):
                assert field in known, f"{app['id']}: {field}"


def test_an_ads_app_asks_for_one_picture_and_its_choices(client) -> None:
    """Every ad wants the product picture, and every choice can be "Any"."""
    body = client.get("/api/apps").json()
    for app in _ads_of(body):
        pictures = [one for one in app["inputs"] if one["type"] == "image"]
        assert len(pictures) == 1, app["id"]
        assert pictures[0]["required"] is True, app["id"]
        choices = [one for one in app["inputs"] if one["type"] == "select"]
        assert choices, app["id"]
        for choice in choices:
            assert choice["options"][0] == {"value": "", "label": "Any"}, app["id"]
            assert choice["default"] in {one["value"] for one in choice["options"]}, app["id"]


def test_the_freefield_apps_are_still_there(client) -> None:
    """The Freefield apps keep their place, and the ads come after them."""
    body = client.get("/api/apps").json()
    freefield = json.loads(FREEFIELD.read_text(encoding="utf-8"))
    for kind in ("photo", "video"):
        served = [app["id"] for app in body[kind]]
        assert served[: len(freefield[kind])] == [one["id"] for one in freefield[kind]]
        assert len(served) == len(freefield[kind]) + len(ADS_IDS[kind])


def test_the_ads_apps_fill_without_leftover_words() -> None:
    """The words of an ad are whole, with the defaults and with "Any"."""
    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const context = {window: {StudioMac: {}}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        const apps = context.window.StudioMac.apps;
        const data = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
        let filled = 0;
        for (const kind of ['photo', 'video']) {
          for (const app of data[kind]) {
            assert.ok(apps.usable(app), app.id);
            const words = apps.promptOf(app, apps.defaults(app), {single: kind === 'video'});
            assert.ok(words.length > 0, app.id);
            assert.ok(!/[{}<>]/.test(words), app.id + ': ' + words);
            assert.ok(!/  /.test(words), app.id);
            assert.ok(/picture/.test(words), app.id);
            const any = {};
            for (const input of app.inputs) {
              if (input.type !== 'image') any[input.id] = '';
            }
            const plain = apps.promptOf(app, any, {single: kind === 'video'});
            assert.ok(plain.length > 0, app.id);
            assert.ok(!/[{}<>]/.test(plain), app.id + ': ' + plain);
            assert.ok(!/  /.test(plain), app.id);
            filled += 1;
          }
        }
        assert.equal(filled, 12);
        """
    )
    subprocess.run(
        ["node", "-e", script, str(WEB / "apps.js"), str(ADS)],
        check=True,
        text=True,
        capture_output=True,
    )


def test_every_ads_clip_template_names_the_product_picture(client) -> None:
    """Every clip ad says which picture the product comes from."""
    body = client.get("/api/apps").json()
    for app in _video_ads_of(body):
        assert "<ref_image_0>" in _template_of(app), app["id"]


def test_the_fixed_ads_name_the_product_in_their_first_two_sentences(client) -> None:
    """The two fixed ads name the product at once, so H3 keeps it in frame."""
    body = client.get("/api/apps").json()
    templates = {app["id"]: _template_of(app) for app in _video_ads_of(body)}
    for app_id in FIXED_ADS:
        first_two = " ".join(_sentences(templates[app_id])[:2])
        assert "<ref_image_0>" in first_two, app_id


def test_the_fixed_ads_say_that_nothing_is_written_on_the_screen(client) -> None:
    """H3 cannot draw letters, so the two fixed ads ask for a clean frame."""
    body = client.get("/api/apps").json()
    templates = {app["id"]: _template_of(app) for app in _video_ads_of(body)}
    for app_id in FIXED_ADS:
        assert NO_WORDS in templates[app_id], app_id


def test_the_fixed_ads_describe_the_product_as_it_is_in_the_picture(client) -> None:
    """The shape, the colours and the label are the ones of the picture."""
    body = client.get("/api/apps").json()
    templates = {app["id"]: _template_of(app) for app in _video_ads_of(body)}
    for app_id in FIXED_ADS:
        words = templates[app_id]
        assert "the same shape, the same colours and the same label as in the picture" in words, app_id


def test_the_fixed_ads_keep_the_product_from_the_first_frame_to_the_last_beat(
    client,
) -> None:
    """The product is in the opening frame and holds the closing beat."""
    body = client.get("/api/apps").json()
    templates = {app["id"]: _template_of(app) for app in _video_ads_of(body)}
    for app_id in FIXED_ADS:
        words = templates[app_id]
        assert re.search(r"first (frame|second)", words), app_id
        assert re.search(r"(last beat|final second)", words), app_id
        assert "well lit" in words, app_id


def test_the_crochet_ad_keeps_the_real_product_and_moves_the_world_around_it(
    client,
) -> None:
    """The yarn world moves around the product; the product is not knitted."""
    body = client.get("/api/apps").json()
    templates = {app["id"]: _template_of(app) for app in _video_ads_of(body)}
    words = templates["ad-crochet-story"]
    assert "remade in wool" not in words
    assert "stays real" in words
    assert "The woolly world moves around the product" in words


def test_the_cinematic_ad_makes_one_slow_move_that_ends_on_the_product(
    client,
) -> None:
    """One slow camera move, and it ends on the product."""
    body = client.get("/api/apps").json()
    templates = {app["id"]: _template_of(app) for app in _video_ads_of(body)}
    words = templates["ad-cinematic-story"]
    assert "One slow camera move" in words
    assert "it ends on the product" in words
    assert "name of the product in the closing frame" not in words


def test_the_fixed_ads_are_filled_with_the_product_named_early(client) -> None:
    """The words the engine gets name the product in the first two sentences."""
    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const context = {window: {StudioMac: {}}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        const apps = context.window.StudioMac.apps;
        const data = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
        const fixed = process.argv.slice(3);
        let checked = 0;
        for (const id of fixed) {
          const app = data.video.find((one) => one.id === id);
          assert.ok(app, id);
          const words = apps.promptOf(app, apps.defaults(app), {single: true});
          const sentences = words.split('. ').filter((part) => part.trim());
          assert.ok(
            sentences.slice(0, 2).join(' ').toLowerCase().includes('the product from the picture'),
            id + ': ' + words
          );
          assert.ok(
            words.includes('No words, captions or logos appear on screen.'),
            id + ': ' + words
          );
          checked += 1;
        }
        assert.equal(checked, fixed.length);
        """
    )
    subprocess.run(
        ["node", "-e", script, str(WEB / "apps.js"), str(ADS), *FIXED_ADS],
        check=True,
        text=True,
        capture_output=True,
    )
