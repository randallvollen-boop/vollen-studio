/* Studio Mac — the styles a picture or a clip may be redrawn in.
   Photo edits ("Change the style") and Edit video ("Change with words")
   read the same lists, so the two say the same words. */
(function (global) {
  'use strict';

  const StudioMac = global.StudioMac = global.StudioMac || {};

  /* The looks. The chip shows the short name; the prompt says the same
     thing in words. */
  const STYLE_LOOKS = [
    'cartoon',
    'anime',
    '3D animated film',
    'comic book',
    'watercolour painting',
    'oil painting',
    'pencil sketch',
    'pixel art',
    'claymation',
    'storybook illustration',
    'paper collage',
    'hand-drawn',
    'flat vector',
    'dark documentary',
    'cinematic'
  ];

  /* Looks that need more than their name. The chip shows the short name;
     the prompt says what the look looks like. */
  const STYLE_LOOK_PHRASES = {
    'paper collage':
      'a paper collage: cut and torn paper layers, visible edges, taped-down ' +
      'pieces, soft shadows, matte paper texture',
    'hand-drawn':
      'a hand-drawn style: ink and pencil lines, cross-hatched shading, uneven ' +
      'edges, warm sepia tones on textured paper',
    'flat vector':
      'a flat vector style: clean geometric shapes, flat blocks of colour, no ' +
      'gradients, crisp edges, plenty of empty space',
    'dark documentary':
      'a dark documentary style: low light, hard shadows, muted colour with one ' +
      'warm accent, film grain, plain reportage framing',
    'cinematic':
      'a cinematic style: film-still framing, shallow focus, soft light through ' +
      'the air, rich colour, careful framing'
  };

  /* The famous artists. Each chip carries the words that go into the
     prompt; the chip itself shows only the name. */
  const STYLE_ARTISTS = [
    {
      name: 'Picasso',
      phrase: "Pablo Picasso's cubist style: fragmented geometric planes, " +
        'bold outlines, several viewpoints at once, muted earthy and blue tones'
    },
    {
      name: 'Van Gogh',
      phrase: "Vincent van Gogh's style: thick swirling impasto brushstrokes, " +
        'vivid yellows and blues, expressive movement'
    },
    {
      name: 'Monet',
      phrase: "Claude Monet's impressionist style: soft broken brushstrokes, " +
        'dappled natural light, pastel colour'
    },
    {
      name: 'Rembrandt',
      phrase: "Rembrandt's style: dramatic chiaroscuro, warm golden browns, " +
        'rich oil glazes'
    },
    {
      name: 'Klimt',
      phrase: "Gustav Klimt's golden phase: gold leaf patterns, ornamental " +
        'mosaics, flat decorative shapes'
    },
    {
      name: 'Hokusai',
      phrase: "Katsushika Hokusai's ukiyo-e woodblock style: crisp outlines, " +
        'flat colour, Prussian blue, fine line detail'
    },
    {
      name: 'Warhol',
      phrase: "Andy Warhol's pop art style: flat bold screen-print colours, " +
        'high contrast, graphic shapes'
    },
    {
      name: 'Dalí',
      phrase: "Salvador Dalí's surrealist style: dreamlike, smooth realistic " +
        'rendering, melting and impossible forms'
    },
    {
      name: 'Frida Kahlo',
      phrase: "Frida Kahlo's style: bold folk-art colour, flat naive " +
        'perspective, botanical and symbolic details'
    },
    {
      name: 'Edward Hopper',
      phrase: "Edward Hopper's style: quiet realism, strong raking light, " +
        'clean geometric shadows, muted colour'
    },
    {
      name: 'Mucha',
      phrase: "Alphonse Mucha's art nouveau style: flowing lines, decorative " +
        'floral frames, soft pastel palette'
    },
    {
      name: 'Lichtenstein',
      phrase: "Roy Lichtenstein's comic pop art style: Ben-Day dots, thick " +
        'black outlines, primary colours'
    }
  ];

  /* A look in words: "a cartoon style", "an anime style". The looks with a
     phrase of their own say what they look like instead. */
  function lookPhrase(name) {
    const look = String(name || '');
    if (Object.prototype.hasOwnProperty.call(STYLE_LOOK_PHRASES, look)) {
      return STYLE_LOOK_PHRASES[look];
    }
    return (/^[aeiou]/i.test(look) ? 'an ' : 'a ') + look + ' style';
  }

  StudioMac.styles = {looks: STYLE_LOOKS, artists: STYLE_ARTISTS, lookPhrase: lookPhrase};
})(window);
