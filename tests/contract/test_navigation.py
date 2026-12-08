"""The navigation of the studio: four places, and one way to each.

The rules this file guards:

* the dock holds exactly four places - Create, Gallery, Libraries, Tools;
* a screen that is not a place of its own marks the place it belongs to;
* the old Hub address still opens the screen that took the Hub's place;
* the app opens on Create;
* the Tools screen carries the tools that are not Create, Gallery or
  Libraries, and no second way to one of those;
* the Libraries screen carries a card for the saved prompts.

The front end has no test runner of its own, so the rules are read out
of the source that carries them. Every assertion below names the place
in the source it is about.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "studio_mac" / "web"


def web(name: str) -> str:
    """One file of the web folder, as text."""

    return (WEB / name).read_text(encoding="utf-8")


def _block(text: str, start: str, end: str) -> str:
    """The text between two markers, so that a rule may be read alone."""

    found = text.find(start)
    assert found >= 0, start
    tail = text[found + len(start):]
    stop = tail.find(end)
    assert stop >= 0, end
    return tail[:stop]


# --------------------------------------------------------------------------
# the dock
# --------------------------------------------------------------------------


def test_the_dock_holds_exactly_the_four_places() -> None:
    app = web("app.js")
    dock = _block(app, "const DOCK = [", "];")

    assert re.findall(r"route: '([^']+)'", dock) == [
        "#create",
        "#gallery",
        "#libraries",
        "#tools",
    ]
    assert re.findall(r"label: '([^']+)'", dock) == [
        "Create",
        "Gallery",
        "Libraries",
        "Tools",
    ]
    assert re.findall(r"testid: '([^']+)'", dock) == [
        "nav-create",
        "nav-gallery",
        "nav-libraries",
        "nav-tools",
    ]


def test_the_dock_marks_the_place_a_screen_belongs_to() -> None:
    """A secondary screen marks the tab it was opened from."""

    app = web("app.js")
    table = _block(app, "const TAB_OF_ROUTE = {", "};")

    owned = dict(re.findall(r"'([^']+)':\s*'([^']+)'", table))
    assert owned["#prompts"] == "#libraries"
    for route in (
        "#admin",
        "#settings",
        "#crop",
        "#frame",
        "#photo-edits",
        "#describe",
        "#animate",
        "#upscale",
        "#ref-card",
        "#card-builder",
        "#clean-voice",
        "#recipe",
    ):
        assert owned[route] == "#tools", route
    assert owned["#create"] == "#create"
    assert owned["#gallery"] == "#gallery"
    assert owned["#libraries"] == "#libraries"
    assert owned["#tools"] == "#tools"

    # The marking uses that table, and not the route itself. A Mac with
    # an edition has a place of its own for every screen it shows, and
    # then the route is the place.
    assert "function navTab(route) {" in app
    assert "return tabOf(route);" in app
    assert "TAB_OF_ROUTE[route] || route" in app


def test_admin_edits_the_prompt_catalog_in_collapsed_groups() -> None:
    admin = web("admin.js")
    index = web("index.html")

    assert "StudioMac.screens['#admin']" in admin
    assert "title: 'Admin'" in admin
    assert "The words Studio sends to its models. Changes apply to the next job." in admin
    assert "const GROUPS = ['Advisor', 'Describe', 'Agent', 'Recipes'];" in admin
    assert "'details', 'step step--quiet'" in admin
    assert "'Changed'" in admin
    assert "Reset to default" in admin
    assert "'/api/settings/prompts'" in admin
    assert "advisor_preview" in admin
    assert "wordCount(payload.advisor_preview)" in admin
    assert "Do not paste keys or passwords here." in admin
    assert '<script src="/web/admin.js"></script>' in index


def test_settings_links_to_admin_without_the_old_advisor_editor() -> None:
    settings = web("settings.js")
    advisor_api = (ROOT / "studio_mac" / "api" / "advisor.py").read_text(encoding="utf-8")

    assert "Edit the Advisor's words in Admin" in settings
    assert "settings-admin" in settings
    assert "StudioMac.router.go('#admin')" in settings
    assert "buildAdvisorInstructions" not in settings
    assert "/api/advisor/instructions" not in settings
    assert "/api/advisor/instructions" not in advisor_api


def test_photo_edits_reads_the_admin_recipe_words_once() -> None:
    photo_edits = web("photo-edits.js")

    assert "loadPhotoRecipeWords" in photo_edits
    assert "'/api/settings/prompts'" in photo_edits
    assert "recipe.photo.style" in photo_edits
    assert "recipe.photo.expression" in photo_edits
    assert "recipe.photo.box" in photo_edits
    assert "recipe.photo.restore" in photo_edits
    assert "model.promptEdited" in photo_edits


# --------------------------------------------------------------------------
# the routes
# --------------------------------------------------------------------------


def test_the_app_opens_on_create() -> None:
    app = web("app.js")

    assert "const DEFAULT_ROUTE = '#create';" in app
    assert "#hub" not in app.split("const ROUTE_ALIASES")[0]


def test_the_old_hub_address_opens_the_tools_screen() -> None:
    app = web("app.js")

    assert "'#hub': '#tools'" in app
    assert "const alias = ROUTE_ALIASES[route];" in app
    assert "global.history.replaceState(null, '', alias + queryOf(global.location.hash));" in app


def test_the_tools_screen_is_the_one_the_hub_used_to_be() -> None:
    tools = web("tools.js")

    assert "StudioMac.screens['#tools'] = {" in tools
    assert "title: 'Tools'" in tools
    # The old screen is gone: the file of the Hub is not served any more.
    assert not (WEB / "hub.js").exists()
    index = web("index.html")
    assert '<script src="/web/tools.js"></script>' in index
    assert "hub.js" not in index


def test_the_tools_screen_carries_the_gear_that_opens_the_settings() -> None:
    tools = web("tools.js")

    assert "testid: 'tools-settings'" in tools
    assert "StudioMac.router.go('#settings')" in tools
    # The Settings screen keeps its own address.
    assert "StudioMac.screens['#settings'] = {" in web("settings.js")


def test_animate_has_the_video_advisor_controls() -> None:
    animate = web("animate.js")
    words = _block(animate, "function paintWords() {", "function paintWho() {")

    assert "ui.advisor.button" in words
    assert "ui.advisor.improve({" in words
    assert "'video' : 'video_edit'" in words
    assert "ui.advisor.levelChip" in words


def test_ref_card_has_the_picture_advisor_controls() -> None:
    ref_card = web("ref-card.js")
    editor = _block(ref_card, "function openEditor(standard, ready) {",
                    "async function saveStandard() {")

    assert "ui.advisor.button" in editor
    assert "ui.advisor.improve({" in editor
    assert "mode: 'picture'" in editor
    assert "ui.advisor.levelChip" in editor


def test_prompts_has_the_picture_advisor_controls() -> None:
    prompts = web("prompts.js")
    editor = _block(prompts, "function openEditor(preset) {", "async function savePreset(")

    assert "ui.advisor.button" in editor
    assert "ui.advisor.improve({" in editor
    assert "mode: 'picture'" in editor
    assert "ui.advisor.levelChip" in editor


def test_video_tiles_and_viewers_are_inline_and_playable() -> None:
    gallery = web("gallery.js")
    libraries = web("libraries.js")
    job_detail = web("job-detail.js")

    assert "gallery-video-play-badge" in gallery
    assert "StudioMac.fmt.clipLength(artifact.duration_ms)" in gallery
    assert "media.setAttribute('playsinline', 'playsinline')" in gallery
    assert "media.controls = true" in gallery
    assert "media.preload = 'metadata'" in gallery
    assert "gallery-details-video-player" in gallery
    assert "gallery-video-details" in gallery
    assert "videoDetailsText(recipe)" in gallery
    assert "Length ' + recipe.video_duration_s + ' s" in gallery
    assert "gallery-more" in gallery
    assert "label: 'Animate'" in gallery
    assert "libraries-video-play-badge" in libraries
    assert "player.setAttribute('playsinline', 'playsinline')" in libraries
    assert "player.controls = true" in libraries
    assert "job-detail-video-player" in job_detail
    assert "player.setAttribute('playsinline', 'playsinline')" in job_detail
    assert "['Video', videoDetailsText(recipe)]" in job_detail
    assert "parts.push('Length ' + seconds + ' s')" in job_detail


# --------------------------------------------------------------------------
# the tiles of Tools
# --------------------------------------------------------------------------


def _tool_groups(tools: str) -> list[list[str]]:
    groups = _block(tools, "const GROUPS = [", "];")
    return [re.findall(r"'([^']+)'", ids) for ids in re.findall(r"tools: \[([^\]]*)\]", groups)]


def test_the_tools_screen_carries_the_tools_and_nothing_else() -> None:
    """Grouped by what you work on: Pictures, Video, People and cards, Sound."""

    assert _tool_groups(web("tools.js")) == [
        ["photo-edits", "cutout", "describe", "upscale", "crop"],
        ["animate", "edit-video", "title-card", "frame"],
        ["ref-card", "card-builder", "recipes"],
        ["clean-voice", "add-sound"],
    ]


def test_the_tools_screen_has_no_second_way_to_a_place() -> None:
    """Create, Gallery, Libraries and Prompts are somewhere else."""

    tiles = sum(_tool_groups(web("tools.js")), [])
    for tool_id in ("quick", "gallery", "libraries", "prompts", "outfits", "poses", "locations"):
        assert tool_id not in tiles, tool_id


def test_the_tools_screen_has_no_tiles_of_what_is_coming() -> None:
    tools = web("tools.js")

    assert "COMING_SOON" not in tools
    assert "Coming soon" not in tools
    assert "hub-tool-" not in tools


def test_the_tools_tiles_keep_the_reason_a_tool_is_off() -> None:
    tools = web("tools.js")

    assert "tool.available === false" in tools
    assert "card.setAttribute('data-available', 'false')" in tools
    assert "ui.statusBadge(tool.reason, 'warn')" in tools


def test_support_links_live_in_settings_about_only() -> None:
    tools = web("tools.js")
    settings = web("settings.js")

    assert "donate-banner" not in tools
    assert "ui.supportLinks(payload" in settings
    assert "Support the project" in settings


# --------------------------------------------------------------------------
# the Libraries cards
# --------------------------------------------------------------------------


def test_the_libraries_screen_carries_a_card_for_the_prompts() -> None:
    libraries = web("libraries.js")

    assert "'libraries-card-prompts'" in libraries
    assert "StudioMac.router.go('#prompts')" in libraries
    assert "countText('prompts', found)" in libraries


def test_the_prompts_stay_reachable_from_quick_create() -> None:
    """The contextual way in from Create is not taken away."""

    create = web("create.js")

    assert "'Browse prompts'" in create
    assert "browseStarters" in create


def test_create_characters_fill_the_engine_picture_budget() -> None:
    create = web("create.js")

    assert "MAX_CHARACTERS" not in create
    assert "{kind: 'character', label: 'Characters'}" in create
    assert "'Characters (optional)'" in create
    assert "picked === 1 ? ' character' : ' characters'" in create
    assert "These characters leave room for " in create
    assert "picked > 0 && !openSlot && roomLeft() > 0" in create
    assert "'Choose character ' + (index + 1)" in create


def test_animate_offers_multi_character_library_picks() -> None:
    animate = web("animate.js")
    components = web("components.js")

    # One Library sheet for every kind (characters, poses, outfits, locations).
    assert "ui.pickAssets('', {title: 'Choose from the library', max: remaining})" in animate
    assert "pickCharacters" not in animate
    assert "max: remaining" in animate
    assert "source: 'library_asset'" in animate
    assert "function pickAssets(kind, options)" in components
    assert "pickAssets: pickAssets" in components



def test_the_registry_still_publishes_every_tool() -> None:
    """The tiles move; the tools do not disappear."""

    registry = (ROOT / "studio_mac" / "registry.py").read_text(encoding="utf-8")
    catalog = _block(registry, "TOOL_CATALOG: tuple[ToolDefinition, ...] = (", "\n)\n")
    for tool_id in (
        "quick",
        "outfits",
        "poses",
        "locations",
        "gallery",
        "prompts",
        "crop",
        "frame",
        "photo-edits",
        "describe",
        "cutout",
        "animate",
        "upscale",
        "ref-card",
        "card-builder",
        "libraries",
        "clean-voice",
        "title-card",
    ):
        assert 'id="' + tool_id + '"' in catalog, tool_id


def test_the_libraries_summary_carries_the_prompts() -> None:
    libraries = (ROOT / "studio_mac" / "api" / "libraries.py").read_text(encoding="utf-8")

    assert 'kind="prompts"' in libraries
    assert "app.state.presets.count()" in libraries
    assert "app.state.presets.newest_covers(" in libraries


# --------------------------------------------------------------------------
# the guide
# --------------------------------------------------------------------------


def test_the_guide_page_of_the_tools_is_named_for_it() -> None:
    guide = ROOT / "docs" / "guide"

    assert (guide / "tools-and-navigation.md").is_file()
    assert not (guide / "hub-tour.md").exists()
    index = (guide / "index.md").read_text(encoding="utf-8")
    assert "[Tools and navigation](tools-and-navigation.md)" in index
    assert "hub-tour.md" not in index


def test_typed_media_tags_are_converted_in_any_case() -> None:
    import subprocess

    script = """
        const assert = require('node:assert/strict');
        const vm = require('node:vm');
        const context = {window: {StudioMac: {ui: {}, state: {}, screens: {}}}};
        vm.runInNewContext(require('node:fs').readFileSync(0, 'utf8'), context);
        const convert = context.window.StudioMac.animate.wordsInStyle;
        assert.equal(convert('  @iMaGe1 in @VIDEO2 with @Audio3.\\n', 'angle_brackets'),
          '  <Image 1> in <Video 2> with <Audio 3>.\\n');
        assert.equal(convert('<Video 1> remove the bicycle', 'angle_brackets'),
          '<Video 1> remove the bicycle');
        assert.equal(convert('@Video1 remove the bicycle', 'as_written'),
          '@Video1 remove the bicycle');
        console.log('DONE');
    """
    result = subprocess.run(
        ['node', '-e', script], input=web('animate.js'),
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().endswith('DONE'), result.stdout
