"""Small copies keep a cut out's see-through part; others stay JPEG."""

from __future__ import annotations

from pathlib import Path
import subprocess
import textwrap

from PIL import Image

from studio_mac.thumbnails import thumbnail

GALLERY = Path(__file__).resolve().parents[2] / "studio_mac" / "web" / "gallery.js"


def test_a_cut_out_keeps_its_clear_part(tmp_path: Path) -> None:
    source = tmp_path / "cut.png"
    picture = Image.new("RGBA", (64, 64), (200, 10, 10, 0))
    picture.paste((10, 200, 10, 255), (16, 16, 48, 48))
    picture.save(source)

    made = thumbnail(source, tmp_path / "cache" / "a1", 32)

    assert made is not None
    path, media_type = made
    assert media_type == "image/png"
    assert path.name == "a1.png"
    with Image.open(path) as small:
        assert small.mode == "RGBA"
        assert small.size == (32, 32)
        assert small.getpixel((0, 0))[3] == 0
        assert small.getpixel((16, 16))[3] == 255


def test_a_plain_picture_is_still_a_jpeg(tmp_path: Path) -> None:
    source = tmp_path / "plain.png"
    Image.new("RGB", (64, 64), (1, 2, 3)).save(source)

    made = thumbnail(source, tmp_path / "cache" / "a2", 32)

    assert made is not None
    assert made[1] == "image/jpeg"
    assert made[0].name == "a2.jpg"
    with Image.open(made[0]) as small:
        assert small.format == "JPEG"


def test_a_palette_picture_with_a_clear_colour_keeps_it(tmp_path: Path) -> None:
    source = tmp_path / "palette.png"
    picture = Image.new("P", (8, 8), 0)
    picture.putpalette([0, 0, 0, 255, 255, 255] + [0] * 762)
    picture.info["transparency"] = 0
    picture.save(source, transparency=0)

    made = thumbnail(source, tmp_path / "cache" / "a3", 8)

    assert made is not None and made[1] == "image/png"


def test_an_unreadable_file_gives_no_thumbnail(tmp_path: Path) -> None:
    source = tmp_path / "broken.png"
    source.write_bytes(b"not a picture")

    assert thumbnail(source, tmp_path / "cache" / "a4", 32) is None


def _node(assertions: str) -> None:
    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        const context = {window: {StudioMac: {ui: {}, state: {}, screens: {}}},
          sessionStorage: {getItem: () => null, setItem: () => {}}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        const words = context.window.StudioMac.galleryWords;
        """
    ) + assertions
    subprocess.run(["node", "-e", script, str(GALLERY)], check=True,
                   text=True, capture_output=True)


def test_the_delete_question_names_the_pictures_made_together() -> None:
    _node(
        """
        const cut = {job_id: 'j1'};
        const mask = {job_id: 'j1'};
        const other = {job_id: 'j2'};
        assert.equal(words.deleteQuestion([cut, other], 'j1'),
          'Delete this picture for good?');
        assert.equal(words.deleteQuestion([cut, mask, other], 'j1'),
          'Delete this picture and the 1 other made with it?');
        assert.equal(words.deleteQuestion([cut, mask, {job_id: 'j1'}], 'j1'),
          'Delete this picture and the 2 others made with it?');
        """
    )
