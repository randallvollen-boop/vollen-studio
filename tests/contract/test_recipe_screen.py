"""The Recipe screen remains joined to its routes and editing seam."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "studio_mac" / "web"


def web(name: str) -> str:
    """One served web file."""

    return (WEB / name).read_text(encoding="utf-8")


def test_recipe_is_loaded_and_belongs_to_tools() -> None:
    recipe = web("recipe.js")
    app = web("app.js")
    page = web("index.html")

    assert "StudioMac.screens['#recipe']" in recipe
    assert "'#recipe': '#tools'" in app
    assert '<script src="/web/recipe.js"></script>' in page
    assert page.index('/web/recipe.js') < page.index('/web/app.js')


def test_tools_offers_recipes() -> None:
    tools = web("tools.js")

    assert "'recipes'" in tools
    assert "RECIPES_TOOL" in tools
    assert "route: '#recipe'" in tools


def test_recipe_uses_its_server_and_screen_seams() -> None:
    recipe = web("recipe.js")

    assert "'/api/recipes'" in recipe
    assert "'/run'" in recipe
    assert "'/stop'" in recipe
    assert "recipe-card-saved" in recipe
    assert "recipe-open" in recipe
    assert "intent: 'recipe-card'" in recipe
    assert "state.setHandoff" in recipe
    assert "state.takeHandoff" in recipe
