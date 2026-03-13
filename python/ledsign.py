"""
LED Sign Controller Library

Sends frames to ESP32-based LED sign panels over UDP.
Each panel is 64x16 pixels with 3-bit color (8 colors).

Usage:
    from ledsign import LEDSign

    sign = LEDSign("192.168.1.100")
    sign.clear()
    sign.set_pixel(0, 0, LEDSign.RED)
    sign.send()
"""

import socket
import struct
from typing import Tuple, List, Optional
from PIL import Image, ImageDraw, ImageFont


class LEDSign:
    """Controller for a single 64x16 LED panel."""

    # Panel dimensions
    WIDTH = 64
    HEIGHT = 16

    # Colors (3-bit RGB: bit0=R, bit1=G, bit2=B)
    BLACK   = 0b000
    RED     = 0b001
    GREEN   = 0b010
    YELLOW  = 0b011
    BLUE    = 0b100
    MAGENTA = 0b101
    CYAN    = 0b110
    WHITE   = 0b111

    def __init__(self, ip: str, port: int = 5000):
        """
        Initialize connection to LED sign.

        Args:
            ip: IP address of the ESP32
            port: UDP port (default 5000)
        """
        self.ip = ip
        self.port = port
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.frame_num = 0
        self._brightness = 255

        # Frame buffer: 2D array of 3-bit color values
        self.buffer = [[0] * self.WIDTH for _ in range(self.HEIGHT)]

    @property
    def brightness(self) -> int:
        """Get current brightness (0-255)."""
        return self._brightness

    @brightness.setter
    def brightness(self, value: int):
        """Set brightness (0-255) and send to display."""
        self._brightness = max(0, min(255, value))
        self.send_brightness(self._brightness)

    def send_brightness(self, value: int):
        """Send brightness command to display."""
        packet = b'LB' + bytes([value & 0xFF, 0])
        self.sock.sendto(packet, (self.ip, self.port))

    def clear(self, color: int = BLACK):
        """Clear the display to a solid color."""
        for y in range(self.HEIGHT):
            for x in range(self.WIDTH):
                self.buffer[y][x] = color

    def set_pixel(self, x: int, y: int, color: int):
        """Set a single pixel."""
        if 0 <= x < self.WIDTH and 0 <= y < self.HEIGHT:
            self.buffer[y][x] = color & 0x07

    def get_pixel(self, x: int, y: int) -> int:
        """Get the color of a pixel."""
        if 0 <= x < self.WIDTH and 0 <= y < self.HEIGHT:
            return self.buffer[y][x]
        return 0

    def draw_rect(self, x: int, y: int, w: int, h: int, color: int, fill: bool = True):
        """Draw a rectangle."""
        for py in range(y, min(y + h, self.HEIGHT)):
            for px in range(x, min(x + w, self.WIDTH)):
                if fill or py == y or py == y + h - 1 or px == x or px == x + w - 1:
                    self.set_pixel(px, py, color)

    def draw_line(self, x0: int, y0: int, x1: int, y1: int, color: int):
        """Draw a line using Bresenham's algorithm."""
        dx = abs(x1 - x0)
        dy = abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx - dy

        while True:
            self.set_pixel(x0, y0, color)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                x0 += sx
            if e2 < dx:
                err += dx
                y0 += sy

    def load_image(self, image: Image.Image, threshold: int = 128, dither: bool = True):
        """
        Load a PIL Image onto the display.

        Args:
            image: PIL Image (will be resized to 64x16)
            threshold: Brightness threshold for each color channel
            dither: Use Floyd-Steinberg dithering
        """
        # Resize to panel dimensions
        img = image.convert('RGB').resize((self.WIDTH, self.HEIGHT), Image.Resampling.LANCZOS)

        if dither:
            # Simple ordered dithering
            pixels = img.load()
            for y in range(self.HEIGHT):
                for x in range(self.WIDTH):
                    r, g, b = pixels[x, y]
                    # Add dither noise based on position
                    dither_val = ((x % 2) * 32 + (y % 2) * 64) - 48
                    r = max(0, min(255, r + dither_val))
                    g = max(0, min(255, g + dither_val))
                    b = max(0, min(255, b + dither_val))

                    color = 0
                    if r >= threshold: color |= 0b001
                    if g >= threshold: color |= 0b010
                    if b >= threshold: color |= 0b100
                    self.buffer[y][x] = color
        else:
            pixels = img.load()
            for y in range(self.HEIGHT):
                for x in range(self.WIDTH):
                    r, g, b = pixels[x, y]
                    color = 0
                    if r >= threshold: color |= 0b001
                    if g >= threshold: color |= 0b010
                    if b >= threshold: color |= 0b100
                    self.buffer[y][x] = color

    def draw_text(self, x: int, y: int, text: str, color: int,
                  font: Optional[ImageFont.FreeTypeFont] = None):
        """
        Draw text onto the display using PIL.

        Args:
            x, y: Position
            text: Text to draw
            color: 3-bit color
            font: PIL font (default: built-in)
        """
        # Create temporary image for text rendering
        img = Image.new('1', (self.WIDTH, self.HEIGHT), 0)
        draw = ImageDraw.Draw(img)

        if font is None:
            draw.text((x, y), text, fill=1)
        else:
            draw.text((x, y), text, fill=1, font=font)

        # Copy to buffer
        pixels = img.load()
        for py in range(self.HEIGHT):
            for px in range(self.WIDTH):
                if pixels[px, py]:
                    self.set_pixel(px, py, color)

    def _pack_frame(self) -> bytes:
        """
        Pack the frame buffer into the wire format.

        Format:
        - Bytes 0-1: Magic "LS"
        - Bytes 2-3: Frame number (uint16_t LE)
        - Bytes 4+: Packed pixel data (3 bits per pixel)

        Returns:
            388-byte packet
        """
        # Header
        header = b'LS' + struct.pack('<H', self.frame_num & 0xFFFF)

        # Pack pixels: 3 bits each, MSB first
        packed = bytearray()
        current_byte = 0
        bit_pos = 7  # Start at MSB

        for y in range(self.HEIGHT):
            for x in range(self.WIDTH):
                pixel = self.buffer[y][x] & 0x07

                # Pack 3 bits
                for i in range(2, -1, -1):  # Bits 2, 1, 0
                    bit = (pixel >> i) & 1
                    current_byte |= (bit << bit_pos)
                    bit_pos -= 1

                    if bit_pos < 0:
                        packed.append(current_byte)
                        current_byte = 0
                        bit_pos = 7

        # Append any remaining bits
        if bit_pos != 7:
            packed.append(current_byte)

        return header + bytes(packed)

    def send(self):
        """Send the current frame buffer to the display."""
        packet = self._pack_frame()
        self.sock.sendto(packet, (self.ip, self.port))
        self.frame_num += 1

    def close(self):
        """Close the socket."""
        self.sock.close()


class LEDSignArray:
    """Controller for multiple LED panels arranged in a grid."""

    def __init__(self, panels: List[Tuple[str, int, int]]):
        """
        Initialize array of panels.

        Args:
            panels: List of (ip, x_offset, y_offset) tuples
                    x_offset and y_offset are in pixels
        """
        self.panels = []
        self.total_width = 0
        self.total_height = 0

        for ip, x_off, y_off in panels:
            sign = LEDSign(ip)
            self.panels.append((sign, x_off, y_off))
            self.total_width = max(self.total_width, x_off + LEDSign.WIDTH)
            self.total_height = max(self.total_height, y_off + LEDSign.HEIGHT)

        # Virtual frame buffer for the entire array
        self.buffer = [[0] * self.total_width for _ in range(self.total_height)]

    def clear(self, color: int = LEDSign.BLACK):
        """Clear all panels."""
        for y in range(self.total_height):
            for x in range(self.total_width):
                self.buffer[y][x] = color

    def set_pixel(self, x: int, y: int, color: int):
        """Set a pixel in the virtual buffer."""
        if 0 <= x < self.total_width and 0 <= y < self.total_height:
            self.buffer[y][x] = color & 0x07

    def load_image(self, image: Image.Image, threshold: int = 128, dither: bool = True):
        """Load an image onto the entire array."""
        img = image.convert('RGB').resize((self.total_width, self.total_height),
                                           Image.Resampling.LANCZOS)
        pixels = img.load()

        if dither:
            for y in range(self.total_height):
                for x in range(self.total_width):
                    r, g, b = pixels[x, y]
                    dither_val = ((x % 2) * 32 + (y % 2) * 64) - 48
                    r = max(0, min(255, r + dither_val))
                    g = max(0, min(255, g + dither_val))
                    b = max(0, min(255, b + dither_val))

                    color = 0
                    if r >= threshold: color |= 0b001
                    if g >= threshold: color |= 0b010
                    if b >= threshold: color |= 0b100
                    self.buffer[y][x] = color
        else:
            for y in range(self.total_height):
                for x in range(self.total_width):
                    r, g, b = pixels[x, y]
                    color = 0
                    if r >= threshold: color |= 0b001
                    if g >= threshold: color |= 0b010
                    if b >= threshold: color |= 0b100
                    self.buffer[y][x] = color

    def draw_text(self, x: int, y: int, text: str, color: int,
                  font: Optional[ImageFont.FreeTypeFont] = None):
        """Draw text onto the array."""
        img = Image.new('1', (self.total_width, self.total_height), 0)
        draw = ImageDraw.Draw(img)

        if font is None:
            draw.text((x, y), text, fill=1)
        else:
            draw.text((x, y), text, fill=1, font=font)

        pixels = img.load()
        for py in range(self.total_height):
            for px in range(self.total_width):
                if pixels[px, py]:
                    self.set_pixel(px, py, color)

    def send(self):
        """Send frames to all panels."""
        import threading

        def send_panel(sign, x_off, y_off):
            # Copy relevant portion to panel's buffer
            for y in range(LEDSign.HEIGHT):
                for x in range(LEDSign.WIDTH):
                    src_x = x_off + x
                    src_y = y_off + y
                    if src_x < self.total_width and src_y < self.total_height:
                        sign.buffer[y][x] = self.buffer[src_y][src_x]
            sign.send()

        if len(self.panels) == 1:
            # Single panel, no threading needed
            sign, x_off, y_off = self.panels[0]
            send_panel(sign, x_off, y_off)
        else:
            # Send to all panels in parallel
            threads = []
            for sign, x_off, y_off in self.panels:
                t = threading.Thread(target=send_panel, args=(sign, x_off, y_off))
                t.start()
                threads.append(t)
            for t in threads:
                t.join()

    def set_brightness(self, value: int):
        """Set brightness on all panels (0-255)."""
        for sign, _, _ in self.panels:
            sign.brightness = value

    def close(self):
        """Close all panel connections."""
        for sign, _, _ in self.panels:
            sign.close()


# Color name aliases
BLACK = LEDSign.BLACK
RED = LEDSign.RED
GREEN = LEDSign.GREEN
YELLOW = LEDSign.YELLOW
BLUE = LEDSign.BLUE
MAGENTA = LEDSign.MAGENTA
CYAN = LEDSign.CYAN
WHITE = LEDSign.WHITE
