"""The shipped manifest owns the browser assets, not a stale installed copy."""
from __future__ import annotations

import json


def test_shipped_manifest_wins_and_only_exact_paths_are_served(client, settings, monkeypatch, tmp_path):
    import studio_mac.app as app_module

    root = settings.models_root
    root.mkdir(parents=True, exist_ok=True)
    document = {"models": [{"id": "balanced", "path": "upscale-websr/gan-s.bin", "sha256": "a" * 64}]}
    bundled = tmp_path / "bundled.json"
    bundled.write_text(json.dumps(document))
    monkeypatch.setattr(app_module, "MODEL_MANIFEST", bundled)
    (root / "manifest.json").write_text(json.dumps({"models": [{"file": "old.onnx"}]}))
    allowed = root / "upscale-websr" / "gan-s.bin"
    allowed.parent.mkdir()
    allowed.write_bytes(b"model bytes")
    (root / "old.onnx").write_bytes(b"old model")
    (root / "balanced").write_bytes(b"not a model path")
    nested = root / "elsewhere" / "upscale-websr" / "gan-s.bin"
    nested.parent.mkdir(parents=True)
    nested.write_bytes(b"not the model")
    assert client.get("/models/manifest.json").json() == document
    assert client.get("/models/upscale-websr/gan-s.bin").content == b"model bytes"
    assert client.get("/models/old.onnx").status_code == 404
    assert client.get("/models/balanced").status_code == 404
    assert client.get("/models/elsewhere/upscale-websr/gan-s.bin").status_code == 404


def test_manifest_paths_work_on_windows(monkeypatch, tmp_path):
    from pathlib import PureWindowsPath
    import studio_mac.app as app_module

    bundled = tmp_path / "bundled.json"
    bundled.write_text(json.dumps({"models": [{"path": "upscale-websr/gan-s.bin"}]}))
    monkeypatch.setattr(app_module, "MODEL_MANIFEST", bundled)
    root = PureWindowsPath("C:/Studio/models")
    assert app_module._manifest_allows(root / "upscale-websr/gan-s.bin", root)
    assert not app_module._manifest_allows(root / "elsewhere/gan-s.bin", root)


def test_import_route_is_unique(client):
    routes = [route for route in client.app.routes if getattr(route, "path", None) == "/api/jobs/import"
              and "POST" in getattr(route, "methods", set())]
    assert len(routes) == 1
