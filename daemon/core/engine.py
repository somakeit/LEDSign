"""The render loop: composes plugin output, messages and the border, and
pushes frames to the panels. All state changes go through this class."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from typing import Any, Dict, Optional

from PIL import Image, ImageDraw

from .colors import parse_color, to_hex
from .gfx import Fonts, draw_text_box
from .messages import Message, MessageQueue
from .plugin import Plugin
from .transport import PANEL_H, PANEL_W, Transport

log = logging.getLogger(__name__)

MAX_BORDER = 4
BRIGHTNESS_REFRESH = 10.0   # seconds; re-send brightness in case a panel rebooted


def gradient_strip(width: int = PANEL_W) -> Image.Image:
    """A 1-pixel-high test pattern: black-to-full ramps in red, green, blue
    and white, side by side. Shows how many levels the protocol gives."""
    strip = Image.new("RGB", (width, 1))
    channels = [(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 1)]
    seg = width // len(channels)
    for i, (r, g, b) in enumerate(channels):
        for x in range(seg):
            v = round(255 * x / (seg - 1)) if seg > 1 else 255
            strip.putpixel((i * seg + x, 0), (r * v, g * v, b * v))
    return strip


class Engine:
    def __init__(self, transport: Transport, plugins: Dict[str, Plugin], fonts: Fonts,
                 state_file: Optional[str] = None, fps: int = 30,
                 brightness: int = 128, default_plugin: str = "worldclock"):
        self.transport = transport
        self.width, self.height = transport.width, transport.height
        self.plugins = plugins
        self.fonts = fonts
        self.state_file = state_file
        self.fps = max(1, min(60, int(fps)))

        self.lock = threading.RLock()
        self.brightness = brightness
        self.border = {"enabled": False, "color": "#ff0000", "width": 1}
        self.test_strip = False
        self._strip = gradient_strip()
        # Top-left corner of every physical panel, so the strip goes on the
        # bottom row of each one. Virtual displays are tiled into panels.
        panels = getattr(transport, "panels", None)
        if panels:
            self._panel_origins = [(x, y) for _, x, y in panels]
        else:
            self._panel_origins = [(x, y) for y in range(0, self.height, PANEL_H)
                                   for x in range(0, self.width, PANEL_W)]
        self.active = default_plugin if default_plugin in plugins else next(iter(plugins), None)
        self.messages = MessageQueue()
        self.last_frame = Image.new("RGB", (self.width, self.height))

        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_log: Dict[str, float] = {}

    # ----- persistence -----------------------------------------------------

    def load_state(self) -> None:
        if not self.state_file or not os.path.exists(self.state_file):
            return
        try:
            with open(self.state_file, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            log.exception("Could not read state file %s, ignoring", self.state_file)
            return
        for name, params in data.get("plugin_params", {}).items():
            if name in self.plugins:
                try:
                    self.plugins[name].update_params(params)
                except ValueError as e:
                    log.warning("Saved params for %s rejected: %s", name, e)
        try:
            if "brightness" in data:
                self.brightness = max(0, min(255, int(data["brightness"])))
            self.test_strip = bool(data.get("test_strip", False))
            if "protocol" in data:
                self.transport.set_protocol(data["protocol"])
            if "border" in data:
                b = data["border"]
                self.set_border(b.get("enabled"), b.get("color"), b.get("width"), save=False)
        except (ValueError, TypeError) as e:
            log.warning("Saved display settings rejected: %s", e)
        if data.get("active_plugin") in self.plugins:
            self.active = data["active_plugin"]
        log.info("Restored state from %s", self.state_file)

    def save_state(self) -> None:
        if not self.state_file:
            return
        data = {
            "brightness": self.brightness,
            "protocol": self.transport.protocol,
            "test_strip": self.test_strip,
            "border": self.border,
            "active_plugin": self.active,
            "plugin_params": {n: p.params for n, p in self.plugins.items()},
        }
        tmp = self.state_file + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp, self.state_file)
        except OSError:
            log.exception("Could not write state file %s", self.state_file)

    # ----- control (called from the API) ------------------------------------

    def set_brightness(self, value: int) -> None:
        with self.lock:
            self.brightness = max(0, min(255, int(value)))
            self.transport.set_brightness(self.brightness)
            self.save_state()

    def set_protocol(self, protocol: str) -> None:
        """Frame format sent to the panels: "L5" (5 levels, any firmware) or
        "L6" (32 levels, needs the BCM firmware). Applies from the next frame."""
        with self.lock:
            self.transport.set_protocol(protocol)
            log.info("Protocol: %s", protocol)
            self.save_state()

    def set_test_strip(self, enabled: bool) -> None:
        """Show a gradient test strip on the bottom row of every panel."""
        with self.lock:
            self.test_strip = bool(enabled)
            self.save_state()

    def set_border(self, enabled: Optional[bool] = None, color: Any = None,
                   width: Optional[int] = None, save: bool = True) -> dict:
        with self.lock:
            border = dict(self.border)
            if enabled is not None:
                border["enabled"] = bool(enabled)
            if color is not None:
                border["color"] = to_hex(parse_color(color))
            if width is not None:
                width = int(width)
                limit = min(MAX_BORDER, (min(self.width, self.height) - 1) // 2)
                if not 1 <= width <= limit:
                    raise ValueError(f"Border width must be 1-{limit}")
                border["width"] = width
            self.border = border
            if save:
                self.save_state()
            return dict(border)

    def set_plugin(self, name: str, params: Optional[dict] = None) -> None:
        with self.lock:
            if name not in self.plugins:
                raise KeyError(name)
            plugin = self.plugins[name]
            if params:
                plugin.update_params(params)
            if name != self.active:
                if self.active:
                    self._call(self.plugins[self.active].deactivate)
                self.active = name
                self._call(plugin.activate)
                log.info("Active plugin: %s", name)
            self.save_state()

    def update_plugin_params(self, name: str, params: dict) -> dict:
        with self.lock:
            if name not in self.plugins:
                raise KeyError(name)
            self.plugins[name].update_params(params)
            self.save_state()
            return dict(self.plugins[name].params)

    def post_message(self, text: str, color: Any = "#ffffff", background: Any = "#000000",
                     duration: float = 10, speed: float = 30, interrupt: bool = False) -> dict:
        msg = Message(text=text, color=parse_color(color), background=parse_color(background),
                      duration=float(duration), speed=float(speed))
        with self.lock:
            position = self.messages.add(msg, interrupt)
            return {"id": msg.id, "position": position}

    def clear_messages(self) -> None:
        with self.lock:
            self.messages.clear()

    def describe(self) -> dict:
        with self.lock:
            return {
                "display": {"width": self.width, "height": self.height, "fps": self.fps},
                "brightness": self.brightness,
                "protocol": self.transport.protocol,
                "test_strip": self.test_strip,
                "border": dict(self.border),
                "network": {"packets_sent": getattr(self.transport, "packets_sent", 0),
                            "bytes_sent": getattr(self.transport, "bytes_sent", 0)},
                "active_plugin": self.active,
                "messages": self.messages.describe(time.monotonic()),
            }

    def preview(self) -> Image.Image:
        """The last frame as it looks on the panels."""
        return self.transport.snap(self.last_frame)

    # ----- render loop -------------------------------------------------------

    def start(self) -> None:
        with self.lock:
            if self.active:
                self._call(self.plugins[self.active].activate)
        self.transport.set_brightness(self.brightness)
        self._thread = threading.Thread(target=self._run, name="render", daemon=True)
        self._thread.start()

    def stop(self, blank: bool = True) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        with self.lock:
            if self.active:
                self._call(self.plugins[self.active].deactivate)
        if blank:
            try:
                self.transport.send(Image.new("RGB", (self.width, self.height)))
            except OSError:
                pass
        self.transport.close()

    def _run(self) -> None:
        period = 1.0 / self.fps
        next_frame = time.monotonic()
        last_brightness = next_frame
        while not self._stop.is_set():
            now = time.monotonic()
            try:
                frame = self.render_frame(now)
            except Exception:
                self._log_limited("render", "Error rendering frame", exc=True)
                frame = Image.new("RGB", (self.width, self.height))
            self.last_frame = frame
            try:
                self.transport.send(frame)
                if now - last_brightness >= BRIGHTNESS_REFRESH:
                    self.transport.set_brightness(self.brightness)
                    last_brightness = now
            except OSError as e:
                self._log_limited("send", f"Error sending to panels: {e}")

            next_frame += period
            delay = next_frame - time.monotonic()
            if delay < 0:          # running behind: don't try to catch up
                next_frame = time.monotonic()
                delay = 0
            self._stop.wait(delay)

    def render_frame(self, now: float) -> Image.Image:
        with self.lock:
            bw = self.border["width"] if self.border["enabled"] else 0
            frame = Image.new("RGB", (self.width, self.height))
            content = Image.new("RGB", (self.width - 2 * bw, self.height - 2 * bw))

            msg = self.messages.tick(now)
            if msg:
                msg.render(content, now, self.fonts)
            elif self.active:
                plugin = self.plugins[self.active]
                try:
                    plugin.render(content, now)
                except Exception:
                    self._log_limited(f"plugin.{plugin.name}", f"Plugin {plugin.name} failed to render", exc=True)
                    content = Image.new("RGB", content.size)
                    draw_text_box(content, "plugin error", self.fonts.fit(min(10, content.height)), (255, 0, 0))

            frame.paste(content, (bw, bw))
            if bw:
                color = parse_color(self.border["color"])
                draw = ImageDraw.Draw(frame)
                for i in range(bw):
                    draw.rectangle((i, i, self.width - 1 - i, self.height - 1 - i), outline=color)
            if self.test_strip:      # on top of everything, including the border
                for x, y in self._panel_origins:
                    frame.paste(self._strip, (x, y + PANEL_H - 1))
            return frame

    # ----- helpers -----------------------------------------------------------

    def _call(self, fn) -> None:
        try:
            fn()
        except Exception:
            log.exception("Error in %s", getattr(fn, "__qualname__", fn))

    def _log_limited(self, key: str, msg: str, exc: bool = False, every: float = 30.0) -> None:
        """Log at most once per `every` seconds per key, so a broken plugin
        doesn't fill the journal at 30 lines a second."""
        now = time.monotonic()
        if now - self._last_log.get(key, -every) >= every:
            self._last_log[key] = now
            log.error(msg, exc_info=exc)
