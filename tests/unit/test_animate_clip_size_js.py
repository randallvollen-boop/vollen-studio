"""The sizes of a clip are picked in two rows: the shape, and the size.

The H3 makes a clip in thirteen sizes, and they were thirteen chips in
one row: 1344x768, 832x480, 512x288 and the rest of them, in no order
that meant anything.  Now the row says the shape of the frame first -
Landscape, Portrait, Square, 4:5 - and the row under it says how big
that shape is: Small, Medium, Large, and XL when the shape has four
sizes of its own.

A model that names its sizes in any other way ("480p", "720p") keeps
the plain row of chips it had before.
"""

from __future__ import annotations

import json

from tests.unit.test_now_screens_regressions import run_video_node


#: The thirteen sizes the H3 makes a clip in.
H3_SIZES = [
    '1344x768', '832x480', '512x288', '768x1344', '480x832', '288x512',
    '768x768', '480x480', '288x288', '768x960', '480x608', '288x352',
    '1024x1024'
]


#: The service on this Mac, with the model that makes clips of the
#: sizes above.
MODEL = """
const capability = BOOTSTRAP.connectors[0].capabilities[0];
capability.models = [{id: 'h3', engine_id: 'h3', durations_s: [3, 5, 10, 15],
  resolutions: %s}];
""" % json.dumps(H3_SIZES)


#: The helpers of the test: the chip of a testid, and the words of the
#: chips of a row. The options of the clip live in the sheet of the
#: gear, so they are looked for there.
HELPERS = """
const get = (id) => overlay.querySelector('[data-testid="' + id + '"]');
const chipsOf = (id) => {
  const row = get(id);
  return row ? row.childNodes.map((chip) => chip.textContent) : [];
};
const openOptions = (screen) => {
  screen.root.querySelector('[data-testid="animate-options"]').click();
};
"""


def test_the_sizes_of_a_model_are_grouped_into_shapes_and_sizes() -> None:
    """The shape comes first, and the size of that shape comes under it."""

    run_video_node("#animate", MODEL + HELPERS + r"""
        const screen = mountScreen(); await flush();
        openOptions(screen);
        /* The shapes the model makes, and only those. */
        assert.deepEqual(chipsOf('animate-resolution-shape'),
          ['Landscape', 'Portrait', 'Square', '4:5']);
        /* The sizes of the shape that is on, from the smallest to the
           largest, and named for their place. */
        assert.deepEqual(chipsOf('animate-resolution'),
          ['Small', 'Medium', 'Large']);
        /* Every size keeps the name it had before. */
        for (const id of ['512x288', '832x480', '1344x768']) {
          assert.ok(get('animate-resolution-' + id),
            'the size ' + id + ' is still there');
        }
        /* A shape of four sizes has four names. */
        get('animate-resolution-shape-square-1-1').click();
        assert.deepEqual(chipsOf('animate-resolution'),
          ['Small', 'Medium', 'Large', 'XL']);
        assert.equal(get('animate-resolution-288x288').textContent, 'Small');
        assert.equal(get('animate-resolution-1024x1024').textContent, 'XL');
        screen.handle.destroy();
    """)


def test_another_shape_keeps_the_size_of_the_clip() -> None:
    """A Large clip stays Large when the other shape has a Large size."""

    run_video_node("#animate", MODEL + HELPERS + r"""
        const screen = mountScreen(); await flush();
        openOptions(screen);
        /* The clip is made in the biggest of the three landscape sizes. */
        get('animate-resolution-1344x768').click();
        assert.equal(get('animate-resolution-readout').textContent,
          '1344 × 768 · Landscape 16:9 · Large');
        /* Another shape: the size of the clip is the Large one of that
           shape, and not the biggest of them. */
        get('animate-resolution-shape-square-1-1').click();
        assert.equal(get('animate-resolution-readout').textContent,
          '768 × 768 · Square 1:1 · Large');
        get('animate-resolution-shape-portrait-9-16').click();
        assert.equal(get('animate-resolution-readout').textContent,
          '768 × 1344 · Portrait 9:16 · Large');
        /* A shape of four sizes: the XL of them is not a size the
           others have, so the clip takes the nearest one. */
        get('animate-resolution-shape-square-1-1').click();
        get('animate-resolution-1024x1024').click();
        assert.equal(get('animate-resolution-readout').textContent,
          '1024 × 1024 · Square 1:1 · XL');
        get('animate-resolution-shape-landscape-16-9').click();
        assert.equal(get('animate-resolution-readout').textContent,
          '1344 × 768 · Landscape 16:9 · Large');
        screen.handle.destroy();
    """)


def test_a_shape_with_two_ratios_says_which_ratio_it_is() -> None:
    """Two ratios of one shape are two shapes, and each says its ratio."""

    run_video_node("#animate", """
        const capability = BOOTSTRAP.connectors[0].capabilities[0];
        capability.models = [{id: 'h3', engine_id: 'h3', durations_s: [3, 5, 10, 15],
          resolutions: ['1344x768', '832x480', '1024x768', '480x480']}];
        """ + HELPERS + r"""
        const screen = mountScreen(); await flush();
        openOptions(screen);
        /* The two landscape ratios are two chips, and each says which
           ratio it is. */
        assert.deepEqual(chipsOf('animate-resolution-shape'),
          ['Landscape 16:9', 'Landscape 4:3', 'Square']);
        /* The sizes of the shape that is on are its own: two sizes are
           Small and Large. */
        assert.deepEqual(chipsOf('animate-resolution'), ['Small', 'Large']);
        screen.handle.destroy();
    """)


def test_the_line_under_the_rows_says_what_the_clip_is_made_in() -> None:
    """One plain line: the pixels, the shape, and the size of it."""

    run_video_node("#animate", MODEL + HELPERS + r"""
        const screen = mountScreen(); await flush();
        openOptions(screen);
        const readout = get('animate-resolution-readout');
        assert.ok(readout, 'the screen says what the clip is made in');
        assert.equal(readout.textContent, '832 × 480 · Landscape 16:9 · Medium');
        /* Another shape: the size of the clip keeps its place, and the
           shape of a different ratio says that ratio. */
        get('animate-resolution-shape-tall-4-5').click();
        assert.equal(get('animate-resolution-readout').textContent,
          '480 × 608 · 4:5 · Medium');
        screen.handle.destroy();
    """)


def test_a_model_that_names_its_sizes_otherwise_keeps_the_plain_row() -> None:
    """A model with sizes such as "480p" keeps the chips it had before."""

    run_video_node("#animate", """
        const capability = BOOTSTRAP.connectors[0].capabilities[0];
        capability.models = [{id: 'h3', engine_id: 'h3', durations_s: [3, 5, 10, 15],
          resolutions: ['480p', '720p']}];
        """ + HELPERS + r"""
        const screen = mountScreen(); await flush();
        openOptions(screen);
        /* The plain row of chips, with the names the model gave. */
        assert.deepEqual(chipsOf('animate-resolution'), ['480p', '720p']);
        assert.equal(get('animate-resolution-shape'), null);
        assert.equal(get('animate-resolution-readout'), null);
        /* The size that is on is the one that is lit. */
        assert.ok(get('animate-resolution-480p').classList.contains('is-on'));
        screen.handle.destroy();
    """)


def test_the_clip_goes_out_with_the_size_that_was_picked() -> None:
    """The request carries the size of the model, as it always did."""

    run_video_node("#animate", MODEL + HELPERS + r"""
        const screen = mountScreen(); await flush();
        openOptions(screen);
        get('animate-resolution-1344x768').click();
        const prompt = screen.root.querySelector('[data-testid="animate-prompt"]');
        prompt.value = 'a fox runs through the snow';
        prompt.dispatchEvent({type: 'input', target: prompt});
        screen.controller.make().catch(() => {});
        await flush();
        const posted = calls.post.filter((item) => item.path === '/api/jobs').at(-1);
        assert.ok(posted, 'the clip goes out');
        assert.equal(posted.body.video_resolution, '1344x768');
        screen.handle.destroy();
    """)
