"""An edit that follows its picture keeps the picture's shape: a portrait
source is sent at the model's portrait size, not the first (square) one
(OpenAI edits of 1024x1536 pictures came back 1024x1024 and stretched)."""

from types import SimpleNamespace

from PIL import Image

from studio_mac.connectors.declarative_http import DeclarativeHttpConnector

MODEL = SimpleNamespace(resolutions=["1024x1024", "1024x1536", "1536x1024"])


def context(tmp_path, size, width=None, height=None):
    path = tmp_path / "source.png"
    Image.new("RGB", size).save(path)
    request = SimpleNamespace(video_resolution=None, width=width, height=height)
    return SimpleNamespace(request=request, inputs=[SimpleNamespace(path=path)])


def test_a_portrait_source_asks_for_the_portrait_size(tmp_path) -> None:
    assert DeclarativeHttpConnector._resolution_for(MODEL, context(tmp_path, (832, 1248))) == "1024x1536"


def test_a_landscape_source_asks_for_the_landscape_size(tmp_path) -> None:
    assert DeclarativeHttpConnector._resolution_for(MODEL, context(tmp_path, (1500, 1000))) == "1536x1024"


def test_a_size_the_operator_chose_is_kept(tmp_path) -> None:
    assert DeclarativeHttpConnector._resolution_for(
        MODEL, context(tmp_path, (832, 1248), 1024, 1024)) == "1024x1024"
