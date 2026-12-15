"""Drawing helpers for plugins: fonts sized to fit, crisp text, marquee scrolling.

Text is drawn without anti-aliasing (fontmode "1"): with only 5 brightness
levels per channel, anti-aliased edges just look muddy on the panels.
"""

from __future__ import annotations

import logging
import os
from typing import Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

from .colors import RGB

log = logging.getLogger(__name__)

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
]

# Reference string used to measure line height, so text sits on a stable
# baseline whatever characters it contains.
REF_TEXT = "Ag0|"

Font = ImageFont.FreeTypeFont


class Fonts:
    """Loads one font family at any pixel size, with caching."""

    def __init__(self, path: Optional[str] = None):
        self.path = None
        for candidate in ([path] if path else []) + FONT_CANDIDATES:
            if candidate and os.path.exists(candidate):
                self.path = candidate
                break
        if path and self.path != path:
            log.warning("Font %s not found, falling back", path)
        log.info("Using font: %s", self.path or "Pillow built-in")
        self._cache: dict[int, Font] = {}
        self._fit_cache: dict[tuple, Font] = {}

    def get(self, size: int) -> Font:
        size = max(4, int(size))
        font = self._cache.get(size)
        if font is None:
            if self.path:
                font = ImageFont.truetype(self.path, size)
            else:
                font = ImageFont.load_default(size)
            self._cache[size] = font
        return font

    def fit(self, max_height: int, text: Optional[str] = None,
            max_width: Optional[int] = None, min_size: int = 6) -> Font:
        """Largest font whose line height fits max_height (and, if given,
        whose rendering of `text` fits max_width)."""
        key = (max_height, text if max_width else None, max_width, min_size)
        font = self._fit_cache.get(key)
        if font is not None:
            return font
        font = self.get(min_size)
        for size in range(max(min_size, max_height * 2), min_size - 1, -1):
            candidate = self.get(size)
            top, bottom = line_extent(candidate)
            if bottom - top > max_height:
                continue
            if max_width is not None and text and text_width(candidate, text) > max_width:
                continue
            font = candidate
            break
        if len(self._fit_cache) > 512:
            self._fit_cache.clear()
        self._fit_cache[key] = font
        return font

    def fit_caps(self, cap_height: int, text: Optional[str] = None,
                 max_width: Optional[int] = None, min_size: int = 6) -> Font:
        """Largest font whose capitals/digits are at most cap_height pixels
        tall (and, if given, whose rendering of `text` fits max_width).
        Use this to size text with no descenders, such as times."""
        key = ("caps", cap_height, text if max_width else None, max_width, min_size)
        font = self._fit_cache.get(key)
        if font is not None:
            return font
        font = self.get(min_size)
        for size in range(max(min_size, cap_height * 2), min_size - 1, -1):
            candidate = self.get(size)
            top, baseline = cap_extent(candidate)
            if baseline - top > cap_height:
                continue
            if max_width is not None and text and text_width(candidate, text) > max_width:
                continue
            font = candidate
            break
        if len(self._fit_cache) > 512:
            self._fit_cache.clear()
        self._fit_cache[key] = font
        return font


def line_extent(font: Font) -> Tuple[int, int]:
    """(top, bottom) of a line of text relative to the draw position."""
    _, top, _, bottom = font.getbbox(REF_TEXT)
    return top, bottom


def cap_extent(font: Font) -> Tuple[int, int]:
    """(cap top, baseline) relative to the draw position: the band that
    capitals and digits occupy. Centring this band is what makes text look
    vertically centred; descenders (g, y, p) hang below it."""
    _, top, _, bottom = font.getbbox("H")
    return top, bottom


def descender(font: Font) -> int:
    """How far descenders reach below the baseline, in pixels."""
    return max(0, font.getbbox("gjpqy")[3] - cap_extent(font)[1])


def draw_text_at(img: Image.Image, text: str, font: Font, color: RGB, cap_top: int,
                 x0: int = 0, x1: Optional[int] = None, align: str = "center",
                 x_offset: int = 0) -> None:
    """Draw one line with the top of its capitals at y = cap_top, aligned
    horizontally between x0 and x1."""
    x1 = img.width if x1 is None else x1
    w = text_width(font, text)
    if align == "left":
        x = x0
    elif align == "right":
        x = x1 - w
    else:
        x = x0 + ((x1 - x0) - w) // 2
    draw = ImageDraw.Draw(img)
    draw.fontmode = "1"
    left = min(0, font.getbbox(text)[0])
    draw.text((x + x_offset - left, cap_top - cap_extent(font)[0]), text, font=font, fill=color)


def text_width(font: Font, text: str) -> int:
    left, _, right, _ = font.getbbox(text)
    return right - min(0, left)


def draw_text(img: Image.Image, xy: Tuple[int, int], text: str, font: Font, color: RGB) -> None:
    """Draw text (no anti-aliasing) with its top-left at xy."""
    draw = ImageDraw.Draw(img)
    draw.fontmode = "1"
    top, _ = line_extent(font)
    left = min(0, font.getbbox(text)[0])
    draw.text((xy[0] - left, xy[1] - top), text, font=font, fill=color)


def draw_text_box(img: Image.Image, text: str, font: Font, color: RGB,
                  box: Optional[Tuple[int, int, int, int]] = None,
                  align: str = "center", x_offset: int = 0) -> None:
    """Draw one line of text vertically centred in box (x0, y0, x1, y1).

    The capitals/digits band is centred, so "12:34" sits exactly in the
    middle. If the text has descenders that would fall outside the box, it is
    nudged up just enough to keep them inside.

    align is "left", "center" or "right"; x_offset shifts it horizontally
    (used for scrolling).
    """
    x0, y0, x1, y1 = box or (0, 0, img.width, img.height)
    cap_top, baseline = cap_extent(font)
    y = y0 + ((y1 - y0) - (baseline - cap_top)) // 2      # where the cap top goes
    _, ink_top, _, ink_bottom = font.getbbox(text)
    y = min(y, y1 - (ink_bottom - cap_top))               # keep descenders in the box
    y = max(y, y0 - (ink_top - cap_top))                  # ...but never push the top out
    draw_text_at(img, text, font, color, y, x0, x1, align, x_offset)


def draw_marquee(img: Image.Image, text: str, font: Font, color: RGB,
                 elapsed: float, speed: float,
                 box: Optional[Tuple[int, int, int, int]] = None) -> None:
    """Draw text centred if it fits; otherwise scroll it right-to-left.

    elapsed: seconds since the text first appeared.
    speed:   pixels per second.
    The text enters from the right edge, leaves fully on the left, repeats.
    """
    x0, y0, x1, y1 = box or (0, 0, img.width, img.height)
    box_w = x1 - x0
    w = text_width(font, text)
    if w <= box_w:
        draw_text_box(img, text, font, color, (x0, y0, x1, y1))
        return
    cycle = w + box_w
    offset = box_w - int(elapsed * speed) % cycle
    region = img.crop((x0, y0, x1, y1))  # draw in a copy so the text is clipped to box
    draw_text_box(region, text, font, color, align="left", x_offset=offset)
    img.paste(region, (x0, y0))
