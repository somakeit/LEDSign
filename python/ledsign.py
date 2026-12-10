"""
LED Sign Controller Library

Sends frames to ESP32-based LED sign panels over UDP.
Each panel is 64x16 pixels with 5 brightness levels per channel (0-4).

Usage:
    from ledsign import LEDSign, LEDSignArray

    sign = LEDSign("192.168.1.100")
    sign.set_pixel(0, 0, (4, 0, 0))  # Bright red
    sign.send()
"""

import hashlib
import hmac
import os
import socket
import struct
import threading
from typing import Tuple, List, Union
from PIL import Image, ImageDraw, ImageFont

AUTH_TAG_LEN = 8


def _key_bytes(key):
    """Panel auth key: the argument, else the LEDSIGN_KEY environment variable."""
    key = key or os.environ.get('LEDSIGN_KEY')
    return key.encode() if isinstance(key, str) else key


def sign_packet(data: bytes, key) -> bytes:
    """Append the HMAC tag the firmware expects when it has AUTH_KEY set."""
    if not key:
        return data
    return data + hmac.new(key, data, hashlib.sha256).digest()[:AUTH_TAG_LEN]


class Color:
    """RGB color with 5 brightness levels per channel (0-4)."""

    def __init__(self, r: int, g: int, b: int):
        self.r = max(0, min(4, int(r)))
        self.g = max(0, min(4, int(g)))
        self.b = max(0, min(4, int(b)))

    @classmethod
    def from8bit(cls, r: int, g: int, b: int) -> 'Color':
        return cls((r + 32) // 64, (g + 32) // 64, (b + 32) // 64)

    def to_tuple(self) -> Tuple[int, int, int]:
        return (self.r, self.g, self.b)


# Predefined colors
BLACK   = Color(0, 0, 0)
WHITE   = Color(4, 4, 4)
RED     = Color(4, 0, 0)
GREEN   = Color(0, 4, 0)
BLUE    = Color(0, 0, 4)
YELLOW  = Color(4, 4, 0)
CYAN    = Color(0, 4, 4)
MAGENTA = Color(4, 0, 4)
GRAY    = Color(2, 2, 2)
ORANGE  = Color(4, 2, 0)


class LEDSign:
    """Controller for a single 64x16 LED panel."""

    WIDTH = 64
    HEIGHT = 16

    def __init__(self, ip: str, port: int = 5000, key: str = None):
        self.ip = ip
        self.port = port
        self.key = _key_bytes(key)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.frame_num = 0
        self.buffer = [[(0, 0, 0) for _ in range(self.WIDTH)] for _ in range(self.HEIGHT)]

    def set_brightness(self, value: int):
        """Set brightness (0-255)."""
        self._send(b'LB' + bytes([value & 0xFF, 0]))

    def clear(self, color: Union[Color, Tuple[int, int, int]] = None):
        """Clear display to a solid color."""
        rgb = color.to_tuple() if isinstance(color, Color) else (color or (0, 0, 0))
        for y in range(self.HEIGHT):
            for x in range(self.WIDTH):
                self.buffer[y][x] = rgb

    def set_pixel(self, x: int, y: int, color: Union[Color, Tuple[int, int, int]]):
        """Set a pixel (color values 0-4 per channel)."""
        if 0 <= x < self.WIDTH and 0 <= y < self.HEIGHT:
            if isinstance(color, Color):
                self.buffer[y][x] = color.to_tuple()
            else:
                self.buffer[y][x] = (
                    max(0, min(4, color[0])),
                    max(0, min(4, color[1])),
                    max(0, min(4, color[2]))
                )

    def load_image(self, image: Image.Image, dither: bool = True):
        """Load a PIL Image onto the display."""
        img = image.convert('RGB').resize((self.WIDTH, self.HEIGHT), Image.Resampling.LANCZOS)
        pixels = img.load()

        dither_matrix = [[0, 32], [48, 16]] if dither else [[0, 0], [0, 0]]

        for y in range(self.HEIGHT):
            for x in range(self.WIDTH):
                r, g, b = pixels[x, y]
                d = dither_matrix[y % 2][x % 2]
                self.buffer[y][x] = (
                    min(4, (r + d) // 64),
                    min(4, (g + d) // 64),
                    min(4, (b + d) // 64)
                )

    def draw_text(self, x: int, y: int, text: str, color: Union[Color, Tuple[int, int, int]],
                  font: ImageFont.FreeTypeFont = None):
        """Draw text onto the display."""
        rgb = color.to_tuple() if isinstance(color, Color) else color

        img = Image.new('L', (self.WIDTH, self.HEIGHT), 0)
        draw = ImageDraw.Draw(img)
        draw.text((x, y), text, fill=255, font=font)

        pixels = img.load()
        for py in range(self.HEIGHT):
            for px in range(self.WIDTH):
                if pixels[px, py] > 0:
                    f = pixels[px, py] / 255.0
                    self.buffer[py][px] = (int(rgb[0] * f), int(rgb[1] * f), int(rgb[2] * f))

    def send(self):
        """Send the frame buffer to the display."""
        header = b'L5' + struct.pack('<H', self.frame_num & 0xFFFF)
        packed = bytearray()

        for y in range(self.HEIGHT):
            for x in range(self.WIDTH):
                r, g, b = self.buffer[y][x]
                packed.append((r * 25 + g * 5 + b) & 0x7F)

        self._send(header + bytes(packed))
        self.frame_num += 1

    def set_sync_mode(self, enabled: bool):
        """Enable sync mode (buffer frames until sync command)."""
        self._send(b'LM' + bytes([1 if enabled else 0, 0]))

    def sync(self):
        """Send sync command to display buffered frame."""
        self._send(b'LY\x00\x00')

    def _send(self, packet: bytes):
        self.sock.sendto(sign_packet(packet, self.key), (self.ip, self.port))

    def close(self):
        self.sock.close()


class LEDSignArray:
    """Controller for multiple LED panels arranged in a grid."""

    def __init__(self, panels: List[Tuple[str, int, int]], broadcast_ip: str = None, key: str = None):
        """
        Args:
            panels: List of (ip, x_offset, y_offset) tuples
            broadcast_ip: Broadcast address for sync (auto-detected if None)
            key: Panel auth key (default: LEDSIGN_KEY environment variable)
        """
        self.key = _key_bytes(key)
        self.panels = [(LEDSign(ip, key=key), x, y) for ip, x, y in panels]
        self.total_width = max(x + LEDSign.WIDTH for _, x, _ in self.panels)
        self.total_height = max(y + LEDSign.HEIGHT for _, _, y in self.panels)
        self.buffer = [[(0, 0, 0) for _ in range(self.total_width)] for _ in range(self.total_height)]

        # Broadcast socket for sync
        self.broadcast_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.broadcast_sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self.broadcast_ip = broadcast_ip or panels[0][0].rsplit('.', 1)[0] + '.255'
        self.port = 5000

    def clear(self, color: Union[Color, Tuple[int, int, int]] = None):
        rgb = color.to_tuple() if isinstance(color, Color) else (color or (0, 0, 0))
        for y in range(self.total_height):
            for x in range(self.total_width):
                self.buffer[y][x] = rgb

    def set_pixel(self, x: int, y: int, color: Union[Color, Tuple[int, int, int]]):
        if 0 <= x < self.total_width and 0 <= y < self.total_height:
            if isinstance(color, Color):
                self.buffer[y][x] = color.to_tuple()
            else:
                self.buffer[y][x] = (
                    max(0, min(4, color[0])),
                    max(0, min(4, color[1])),
                    max(0, min(4, color[2]))
                )

    def load_image(self, image: Image.Image, dither: bool = True):
        img = image.convert('RGB').resize((self.total_width, self.total_height), Image.Resampling.LANCZOS)
        pixels = img.load()
        dither_matrix = [[0, 32], [48, 16]] if dither else [[0, 0], [0, 0]]

        for y in range(self.total_height):
            for x in range(self.total_width):
                r, g, b = pixels[x, y]
                d = dither_matrix[y % 2][x % 2]
                self.buffer[y][x] = (min(4, (r + d) // 64), min(4, (g + d) // 64), min(4, (b + d) // 64))

    def draw_text(self, x: int, y: int, text: str, color: Union[Color, Tuple[int, int, int]],
                  font: ImageFont.FreeTypeFont = None):
        rgb = color.to_tuple() if isinstance(color, Color) else color
        img = Image.new('L', (self.total_width, self.total_height), 0)
        draw = ImageDraw.Draw(img)
        draw.text((x, y), text, fill=255, font=font)

        pixels = img.load()
        for py in range(self.total_height):
            for px in range(self.total_width):
                if pixels[px, py] > 0:
                    f = pixels[px, py] / 255.0
                    self.buffer[py][px] = (int(rgb[0] * f), int(rgb[1] * f), int(rgb[2] * f))

    def _send_panel(self, sign, x_off, y_off):
        for y in range(LEDSign.HEIGHT):
            for x in range(LEDSign.WIDTH):
                sign.buffer[y][x] = self.buffer[y_off + y][x_off + x]
        sign.send()

    def send(self):
        """Send frames to all panels in parallel."""
        threads = [threading.Thread(target=self._send_panel, args=(s, x, y)) for s, x, y in self.panels]
        for t in threads: t.start()
        for t in threads: t.join()

    def set_brightness(self, value: int):
        for sign, _, _ in self.panels:
            sign.set_brightness(value)

    def set_sync_mode(self, enabled: bool):
        for sign, _, _ in self.panels:
            sign.set_sync_mode(enabled)

    def sync(self):
        """Broadcast sync command to all panels."""
        self.broadcast_sock.sendto(sign_packet(b'LY\x00\x00', self.key), (self.broadcast_ip, self.port))

    def send_synced(self):
        """Send frames to all panels, then broadcast sync."""
        self.send()
        self.sync()

    def close(self):
        for sign, _, _ in self.panels:
            sign.close()
        self.broadcast_sock.close()
