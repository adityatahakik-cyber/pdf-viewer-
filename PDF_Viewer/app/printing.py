"""Turning a rendered page into what the printer should put on paper.

Two things a drawing needs that a plain colour print does not give:

  * Black and white that keeps markup visible. A plain greyscale conversion
    turns red ink into mid-grey, which all but disappears next to black
    linework. Here anything coloured is driven to black while neutral greys
    (shading, photographs, scans) keep their tone.

  * Heavier lines. Thin CAD linework at a reduced scale prints faint. Making
    the dark pixels grow by a pixel or two at print resolution brings it back
    without touching anything else.

Both work on the rendered page, so they apply to the drawing and to markup
alike and need nothing from the PDF itself.
"""

# name -> how far dark pixels grow, in pixels at 300 dpi
LINE_WEIGHTS = {
    "normal": 0,
    "medium": 1,
    "heavy": 2,
}
LINE_WEIGHT_LABELS = [
    ("Normal - as the drawing is", "normal"),
    ("Medium - a little heavier", "medium"),
    ("Heavy - for faint or reduced drawings", "heavy"),
]
COLOR_MODES = [
    ("Colour", "colour"),
    ("Black and white", "bw"),
]


def _np():
    """numpy, loaded on first use: importing it costs about a tenth of a
    second of every launch, and nothing needs it until a page is printed."""
    import numpy
    return numpy


def to_black_and_white(rgb, colour_to_black=True):
    """Greyscale a page for printing.

    With colour_to_black, a coloured pixel (one whose channels differ) is
    taken to be ink someone added and is printed black; a neutral pixel keeps
    its brightness. That keeps red and blue markup readable on paper instead
    of fading into the linework.
    """
    np = _np()
    a = rgb.astype(np.int16)
    hi = a.max(axis=2)
    lo = a.min(axis=2)
    # Luminance, the usual weighting.
    lum = (0.299 * a[:, :, 0] + 0.587 * a[:, :, 1] + 0.114 * a[:, :, 2])
    if colour_to_black:
        chroma = (hi - lo)                       # 0 for any grey
        # Fully coloured (chroma >= 60) prints black; below that it fades
        # back to its own brightness, so faint tints are not blackened.
        t = np.clip(chroma / 60.0, 0.0, 1.0)
        out = lum * (1.0 - t)
    else:
        out = lum
    out = np.clip(out, 0, 255).astype(np.uint8)
    return np.repeat(out[:, :, None], 3, axis=2)


def thicken_lines(rgb, pixels):
    """Grow the dark parts of the page by `pixels`, so thin lines print."""
    np = _np()
    if pixels <= 0:
        return rgb
    out = rgb
    for _ in range(int(pixels)):
        a = out
        # The darkest value in each pixel's 3x3 neighbourhood: dark ink grows
        # outwards by one pixel and white paper stays white. Done by shifting
        # the array rather than a convolution, which keeps it fast on a page
        # several thousand pixels across.
        m = a
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy == 0 and dx == 0:
                    continue
                s = np.roll(np.roll(a, dy, axis=0), dx, axis=1)
                m = np.minimum(m, s)
        out = m
    return out


def prepare(rgb, colour_mode="colour", line_weight="normal", dpi=300,
            colour_to_black=True):
    """Apply the print settings to a rendered page (an HxWx3 uint8 array)."""
    out = rgb
    grow = LINE_WEIGHTS.get(line_weight, 0)
    if grow:
        # The setting is written for 300 dpi; at a higher print resolution the
        # same visual weight needs more pixels.
        grow = max(1, int(round(grow * max(dpi, 72) / 300.0)))
        out = thicken_lines(out, grow)
    if colour_mode == "bw":
        out = to_black_and_white(out, colour_to_black=colour_to_black)
    return out
