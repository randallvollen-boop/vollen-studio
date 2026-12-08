"""The sweep button is honest when there is nothing to make."""
from pathlib import Path

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


def test_sweep_says_so_when_every_one_has_a_picture() -> None:
    source = (WEB / "libraries.js").read_text(encoding="utf-8")
    start = source.index("function startCoverSweep(")
    body = source[start : source.index("function paintCoverRunner", start)]
    assert "sweep.total === 0" in body
    assert "Every one already has a picture." in body
    assert "Making the pictures." in body
    # The promise is not made before the answer is known.
    assert body.index("onDone") < body.index("Making the pictures.")
