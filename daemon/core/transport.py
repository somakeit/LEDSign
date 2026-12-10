"""UDP transport to the ESP32 panels.

Implements the same protocol as python/ledsign.py (see the root README),
but packs frames with Pillow's C routines instead of per-pixel Python loops
so the daemon can run at 30 fps on small hardware such as a Raspberry Pi.
"""

from __future__ import annotations

import logging
import socket
import struct
import time
from typing import List, Tuple

from PIL import Image, ImageChops

from .colors import level

log = logging.getLogger(__name__)

PANEL_W = 64
PANEL_H = 16

# Re-send the sync mode this often, so a panel that rebooted (and so lost it)
# picks it up again.
MODE_RESEND_S = 2.0

# Lookup tables turning an 8-bit channel into its share of the packed pixel
# value r*25 + g*5 + b (levels 0-4).
_LUT_R = [level(v) * 25 for v in range(256)]
_LUT_G = [level(v) * 5 for v in range(256)]
_LUT_B = [level(v) for v in range(256)]
# For the web preview: 8-bit -> level -> back to 8-bit.
_LUT_PREVIEW = [level(v) * 255 // 4 for v in range(256)]


def snap_image(img: Image.Image) -> Image.Image:
    """Return a copy of an RGB image as the panel would show it."""
    return img.point(_LUT_PREVIEW * 3)


class Transport:
    """Base class: a display of a given size that frames are sent to."""

    def __init__(self, width: int, height: int):
        self.width = width
        self.height = height

    def send(self, frame: Image.Image) -> None:
        pass

    def set_brightness(self, value: int) -> None:
        pass

    def close(self) -> None:
        pass


class VirtualTransport(Transport):
    """No hardware: frames are only shown in the web preview."""


class UDPTransport(Transport):
    def __init__(self, panels: List[Tuple[str, int, int]], port: int = 5000,
                 sync: bool = False, broadcast_ip: str | None = None):
        if not panels:
            raise ValueError("No panels configured")
        self.panels = panels
        self.port = port
        self.sync = sync
        width = max(x + PANEL_W for _, x, _ in panels)
        height = max(y + PANEL_H for _, _, y in panels)
        super().__init__(width, height)

        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self.broadcast_ip = broadcast_ip or panels[0][0].rsplit(".", 1)[0] + ".255"
        self.frame_num = 0
        self._send_mode()

    def _sendto(self, data: bytes, ip: str) -> None:
        self.sock.sendto(data, (ip, self.port))

    def _send_mode(self) -> None:
        self._mode_sent = time.monotonic()
        for ip, _, _ in self.panels:
            self._sendto(b"LM" + bytes([1 if self.sync else 0, 0]), ip)

    def send(self, frame: Image.Image) -> None:
        if time.monotonic() - self._mode_sent > MODE_RESEND_S:
            self._send_mode()
        r, g, b = frame.convert("RGB").split()
        packed = ImageChops.add(ImageChops.add(r.point(_LUT_R), g.point(_LUT_G)), b.point(_LUT_B))
        header = b"L5" + struct.pack("<H", self.frame_num & 0xFFFF)
        for ip, x, y in self.panels:
            self._sendto(header + packed.crop((x, y, x + PANEL_W, y + PANEL_H)).tobytes(), ip)
        if self.sync:
            self._sendto(b"LY\x00\x00", self.broadcast_ip)
        self.frame_num += 1

    def set_brightness(self, value: int) -> None:
        for ip, _, _ in self.panels:
            self._sendto(b"LB" + bytes([value & 0xFF, 0]), ip)
        # Re-assert sync mode at the same time, in case a panel rebooted.
        self._send_mode()

    def close(self) -> None:
        self.sock.close()
