"""Temporary messages shown on top of the active plugin."""

from __future__ import annotations

import itertools
from collections import deque
from dataclasses import dataclass, field
from typing import Deque, Optional

from PIL import Image

from .colors import RGB, to_hex
from .gfx import Fonts, draw_marquee

_ids = itertools.count(1)


@dataclass
class Message:
    text: str
    color: RGB
    background: RGB
    duration: float          # seconds on screen
    speed: float             # scroll speed, pixels per second
    id: int = field(default_factory=lambda: next(_ids))
    started: Optional[float] = None

    def remaining(self, now: float) -> float:
        if self.started is None:
            return self.duration
        return max(0.0, self.duration - (now - self.started))

    def render(self, img: Image.Image, now: float, fonts: Fonts) -> None:
        img.paste(self.background, (0, 0, img.width, img.height))
        font = fonts.fit(img.height)
        draw_marquee(img, self.text, font, self.color, now - (self.started or now), self.speed)

    def describe(self, now: float) -> dict:
        return {"id": self.id, "text": self.text, "color": to_hex(self.color),
                "background": to_hex(self.background), "duration": self.duration,
                "speed": self.speed, "remaining": round(self.remaining(now), 1)}


class MessageQueue:
    """Messages are shown one at a time, in order, each for its duration."""

    def __init__(self, max_queued: int = 50):
        self.current: Optional[Message] = None
        self.queue: Deque[Message] = deque()
        self.max_queued = max_queued

    def add(self, msg: Message, interrupt: bool = False) -> int:
        """Queue a message; returns its position (0 = showing next/now)."""
        if interrupt:
            self.clear()
        if len(self.queue) >= self.max_queued:
            raise ValueError(f"Message queue full ({self.max_queued})")
        self.queue.append(msg)
        return len(self.queue) - 1 + (1 if self.current else 0)

    def clear(self) -> None:
        self.current = None
        self.queue.clear()

    def tick(self, now: float) -> Optional[Message]:
        """Advance the queue; returns the message to show now, if any."""
        if self.current and now - self.current.started >= self.current.duration:
            self.current = None
        if self.current is None and self.queue:
            self.current = self.queue.popleft()
            self.current.started = now
        return self.current

    def describe(self, now: float) -> dict:
        return {"current": self.current.describe(now) if self.current else None,
                "queued": [m.describe(now) for m in self.queue]}
