"""UDP transport to the ESP32 panels.

Implements the protocol in the root README. Frames are packed with Pillow's
C routines instead of per-pixel Python loops so the daemon can run at 30 fps
on small hardware such as a Raspberry Pi.

Two frame formats:
  L5  5 levels per channel, one packet per panel. Works with every firmware.
  L6  32 levels per channel (RGB555), two packets per panel. Needs the
      firmware with binary-coded modulation. The levels are linear in light
      output, so colours are gamma-corrected on the way out.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import socket
import struct
import time
from typing import List, Tuple

from PIL import Image, ImageChops

from .colors import level

log = logging.getLogger(__name__)

PANEL_W = 64
PANEL_H = 16
PROTOCOLS = ("L5", "L6")
DEFAULT_GAMMA = 2.2

# Re-send the sync mode this often, so a panel that rebooted (and so lost it)
# picks it up again.
MODE_RESEND_S = 2.0

# A panel's frame is only re-sent when it changes, or after this many seconds
# without a send. Must stay well under the firmware's IDLE_TIMEOUT_MS (10 s),
# after which it shows its IP address. Also bounds how long a lost UDP packet
# can leave a panel showing an old picture.
DEFAULT_KEEPALIVE_S = 1.0

AUTH_TAG_LEN = 8


def sign_packet(data: bytes, key: bytes | None) -> bytes:
    """Append the 8-byte HMAC-SHA256 tag the firmware expects when AUTH_KEY is set."""
    if not key:
        return data
    return data + hmac.new(key, data, hashlib.sha256).digest()[:AUTH_TAG_LEN]

# ----- L5 lookup tables: 8-bit channel -> its share of r*25 + g*5 + b -------
_L5_R = [level(v) * 25 for v in range(256)]
_L5_G = [level(v) * 5 for v in range(256)]
_L5_B = [level(v) for v in range(256)]
_L5_PREVIEW = [level(v) * 255 // 4 for v in range(256)]


def _l6_tables(gamma: float):
    """8-bit -> 5-bit lookups for RGB555, split into the low and high byte."""
    q = [round(31 * (v / 255) ** gamma) for v in range(256)]
    return {
        # low byte:  g[2:0] << 5 | b      high byte: r << 2 | g[4:3]
        "lo_g": [(c & 7) << 5 for c in q],
        "lo_b": q,
        "hi_r": [c << 2 for c in q],
        "hi_g": [c >> 3 for c in q],
        "preview": [round(255 * (c / 31) ** (1 / gamma)) for c in q],
    }


class Transport:
    """Base class: a display of a given size that frames are sent to."""

    def __init__(self, width: int, height: int, protocol: str = "L5", gamma: float = DEFAULT_GAMMA):
        if protocol not in PROTOCOLS:
            raise ValueError(f"protocol must be one of {PROTOCOLS}, got {protocol!r}")
        self.width = width
        self.height = height
        self.gamma = gamma
        self._l6 = None
        self.protocol = "L5"
        self.set_protocol(protocol)

    def set_protocol(self, protocol: str) -> None:
        """Switch frame format; takes effect from the next frame. Safe to call
        while the render thread is sending (tables are built before the switch)."""
        if protocol not in PROTOCOLS:
            raise ValueError(f"protocol must be one of {', '.join(PROTOCOLS)}, got {protocol!r}")
        if protocol == "L6" and self._l6 is None:
            self._l6 = _l6_tables(self.gamma)
        self.protocol = protocol

    def snap(self, img: Image.Image) -> Image.Image:
        """Return a copy of an RGB image as the panels would show it."""
        lut = self._l6["preview"] if self.protocol == "L6" else _L5_PREVIEW
        return img.convert("RGB").point(lut * 3)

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
                 sync: bool = False, broadcast_ip: str | None = None,
                 protocol: str = "L5", gamma: float = DEFAULT_GAMMA,
                 key: str | None = None, keepalive: float = DEFAULT_KEEPALIVE_S):
        if not panels:
            raise ValueError("No panels configured")
        self.panels = panels
        self.port = port
        self.sync = sync
        self.keepalive = keepalive
        # Per panel index: the frame payload last sent, and when.
        self._last_payload: dict = {}
        self._last_sent: dict = {}
        self.packets_sent = 0
        self.bytes_sent = 0
        key = key or os.environ.get("LEDSIGN_KEY")
        self.key = key.encode() if key else None
        width = max(x + PANEL_W for _, x, _ in panels)
        height = max(y + PANEL_H for _, _, y in panels)
        super().__init__(width, height, protocol, gamma)

        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self.broadcast_ip = broadcast_ip or panels[0][0].rsplit(".", 1)[0] + ".255"
        self.frame_num = 0
        self._send_mode()

    def _sendto(self, data: bytes, ip: str) -> None:
        packet = sign_packet(data, self.key)
        self.sock.sendto(packet, (ip, self.port))
        self.packets_sent += 1
        self.bytes_sent += len(packet)

    def set_protocol(self, protocol: str) -> None:
        super().set_protocol(protocol)
        self._last_payload = {}        # force a full send in the new format

    def _send_mode(self) -> None:
        self._mode_sent = time.monotonic()
        for ip, _, _ in self.panels:
            self._sendto(b"LM" + bytes([1 if self.sync else 0, 0]), ip)

    def _payloads_l5(self, r: Image.Image, g: Image.Image, b: Image.Image) -> list:
        """Per panel: [one 64x16 frame payload], without headers."""
        packed = ImageChops.add(ImageChops.add(r.point(_L5_R), g.point(_L5_G)), b.point(_L5_B))
        return [[packed.crop((x, y, x + PANEL_W, y + PANEL_H)).tobytes()] for _, x, y in self.panels]

    def _payloads_l6(self, r: Image.Image, g: Image.Image, b: Image.Image) -> list:
        """Per panel: [top half, bottom half] payloads, without headers."""
        t = self._l6
        lo = ImageChops.add(g.point(t["lo_g"]), b.point(t["lo_b"]))   # never exceeds 255
        hi = ImageChops.add(r.point(t["hi_r"]), g.point(t["hi_g"]))   # never exceeds 127
        pixels = Image.merge("LA", (lo, hi))  # tobytes() interleaves: lo, hi per pixel = uint16 LE
        half = PANEL_H // 2
        return [[pixels.crop((x, y + part * half, x + PANEL_W, y + (part + 1) * half)).tobytes()
                 for part in range(2)] for _, x, y in self.panels]

    def send(self, frame: Image.Image) -> None:
        """Send the frame to every panel whose part of it changed since the
        last send, plus any panel due a keepalive. Unchanged panels get
        nothing, so a still picture costs one frame per panel per
        `keepalive` seconds instead of one per rendered frame."""
        now = time.monotonic()
        if now - self._mode_sent > MODE_RESEND_S:
            self._send_mode()
        r, g, b = frame.convert("RGB").split()
        l6 = self.protocol == "L6"
        payloads = self._payloads_l6(r, g, b) if l6 else self._payloads_l5(r, g, b)
        last_payload = self._last_payload

        due = [i for i, parts in enumerate(payloads)
               if last_payload.get(i) != parts or now - self._last_sent.get(i, 0.0) >= self.keepalive]
        if not due:
            return

        # A panel only shows an L6 frame once both halves with the same frame
        # number have arrived, so a changed panel always gets both halves.
        num = self.frame_num & 0xFFFF
        for i in due:
            ip = self.panels[i][0]
            for part, data in enumerate(payloads[i]):
                header = b"L6" + struct.pack("<HBB", num, part, 0) if l6 else b"L5" + struct.pack("<H", num)
                self._sendto(header + data, ip)
            last_payload[i] = payloads[i]
            self._last_sent[i] = now
        if self.sync:
            self._sendto(b"LY\x00\x00", self.broadcast_ip)
        self.frame_num += 1          # only advances when something was sent

    def set_brightness(self, value: int) -> None:
        for ip, _, _ in self.panels:
            self._sendto(b"LB" + bytes([value & 0xFF, 0]), ip)
        # Re-assert sync mode at the same time, in case a panel rebooted.
        self._send_mode()

    def close(self) -> None:
        self.sock.close()
