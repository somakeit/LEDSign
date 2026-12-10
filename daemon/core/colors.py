"""Colour parsing and quantisation.

The API and plugins work in ordinary 8-bit RGB (0-255). The panels have
5 levels per channel with the L5 protocol, or 32 with L6, so every colour
is snapped to the nearest level when a frame is sent (see transport.py).
"""

from __future__ import annotations

from typing import Iterable, Tuple, Union

RGB = Tuple[int, int, int]
ColorLike = Union[str, Iterable[int]]

NAMED: dict[str, RGB] = {
    "black": (0, 0, 0),
    "white": (255, 255, 255),
    "red": (255, 0, 0),
    "green": (0, 255, 0),
    "blue": (0, 0, 255),
    "yellow": (255, 255, 0),
    "cyan": (0, 255, 255),
    "magenta": (255, 0, 255),
    "orange": (255, 128, 0),
    "purple": (128, 0, 255),
    "pink": (255, 64, 128),
    "gray": (128, 128, 128),
    "grey": (128, 128, 128),
}


def parse_color(value: ColorLike) -> RGB:
    """Parse '#rrggbb', '#rgb', 'r,g,b', a colour name, or [r, g, b] (0-255)."""
    if isinstance(value, str):
        s = value.strip().lower()
        if s in NAMED:
            return NAMED[s]
        if "," in s:
            return parse_color([p.strip() for p in s.split(",")])
        h = s.lstrip("#")
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        if len(h) == 6:
            try:
                return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
            except ValueError:
                pass
        raise ValueError(f"Invalid colour: {value!r}")

    try:
        parts = [int(v) for v in value]
    except (TypeError, ValueError):
        raise ValueError(f"Invalid colour: {value!r}") from None
    if len(parts) != 3 or not all(0 <= v <= 255 for v in parts):
        raise ValueError(f"Colour must be three values 0-255, got {value!r}")
    return (parts[0], parts[1], parts[2])


def to_hex(rgb: RGB) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def level(v: int) -> int:
    """8-bit channel value -> panel level 0-4 (same rounding as ledsign.Color.from8bit)."""
    return min(4, (v + 32) // 64)


def snap(rgb: RGB) -> RGB:
    """Snap a colour to what the panel can actually show (still 0-255 scale)."""
    return tuple(level(c) * 255 // 4 for c in rgb)  # type: ignore[return-value]
