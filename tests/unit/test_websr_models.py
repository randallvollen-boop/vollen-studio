"""Contract checks for the browser-only WebSR declaration."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

from studio_mac.connectors.browser_upscale import _browser_spec
from studio_mac.registry import public_capability


ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "studio_mac" / "vendor" / "browser-models-manifest.json"


EXPECTED = {
    "upscale-websr-balanced": ("upscale-websr/gan-s.bin", "94982de53a6e958fa85922ff68e63c47e57a40d9ebf383abaeb1740d4a7090f1"),
    "upscale-websr-best": ("upscale-websr/gan-m.bin", "5cf3548391bac234df20a5fe130d27295c48c982c5b910a12eba2a0d42ffb865"),
    "websr-0.1.1": ("websr-0.1.1/websr.js", "0398ae6b154e341abc26dae983cde3afcc8394fe1966d1857424873ad519347f"),
    "mediabunny-1.65.2": ("mediabunny-1.65.2/mediabunny.min.mjs", "08149edcc8cf980da65d94a0a54a8fc0fa85a65f89b66f55c906f33618363919"),
}


def test_websr_manifest_has_only_the_verified_runtime_and_weight_paths() -> None:
    payload = json.loads(MANIFEST.read_text())
    entries = {item["id"]: item for item in payload["models"] + payload["runtimes"]}
    assert set(entries) == set(EXPECTED)
    for name, (path, sha) in EXPECTED.items():
        assert entries[name]["path"] == path
        assert entries[name]["sha256"] == sha
    assert entries["upscale-websr-balanced"]["name"] == "Balanced"
    assert entries["upscale-websr-best"]["name"] == "Best"


@pytest.mark.parametrize("entry", EXPECTED)
def test_explicit_staged_file_hash_when_present(entry) -> None:
    location = os.environ.get("STUDIO_WEBSR_TEST_MODELS")
    if not location:
        pytest.skip("No isolated model staging directory supplied; never inspect live data")
    root = Path(location).expanduser().resolve()
    protected = Path.home() / "Library" / "Application Support"
    if root.is_relative_to(protected) or not root.is_dir():
        pytest.skip("Staging is absent or points into protected live data")
    relative, expected_sha = EXPECTED[entry]
    file = (root / relative).resolve()
    if file.is_relative_to(protected) or not file.is_relative_to(root):
        pytest.skip("Staged file points outside the isolated model directory")
    if not file.is_file():
        pytest.skip("This model file is not staged")
    with file.open("rb") as stream:
        assert hashlib.file_digest(stream, "sha256").hexdigest() == expected_sha


def test_browser_upscale_publishes_picture_and_local_video_modes() -> None:
    capabilities = {item.id: item for item in _browser_spec().capabilities}
    picture = capabilities["browser_upscale"]
    video = capabilities["upscale"]
    assert picture.free and not picture.prompt_required
    assert [engine.id for engine in picture.engines] == ["balanced", "best"]
    assert video.free and not video.prompt_required
    assert [engine.flavor for engine in video.engines] == ["On this Mac", "On this Mac"]
    assert video.input_slots[0].role.value == "source_video"
    published = public_capability(video).model_dump()
    assert published["free"] is True
    assert published["prompt_required"] is False
    assert published["inputs"][0]["media_kind"] == "video"
    assert [item["id"] for item in published["engines"]] == ["balanced", "best"]
    assert {item["flavor"] for item in published["engines"]} == {"On this Mac"}
