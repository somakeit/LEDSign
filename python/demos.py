#!/usr/bin/env python3
"""
Fun demos for LED Sign (5-level brightness - 125 colors)

Usage:
    python demos.py <demo_name>
    python demos.py <demo_name> --ip=<ip1,ip2,...> [--layout=horizontal|vertical|grid]

Demos:
    matrix    - Matrix rain effect with smooth fading
    fire      - Animated fire with color gradients
    plasma    - Plasma wave effect
    life      - Conway's Game of Life
    starfield - Flying through stars with depth
    wave      - Colorful sine waves
    clock     - Animated clock
    scroller  - Scrolling text
    spectrum  - Fake audio spectrum with smooth bars
    pong      - Auto-playing pong
    gradient  - Color gradient test pattern

Examples:
    python demos.py matrix
    python demos.py matrix --ip=192.168.1.100
    python demos.py plasma --ip=192.168.1.100,192.168.1.101 --layout=horizontal
"""

import sys
import time
import math
import random
import argparse
import json
import os
from ledsign import LEDSign, LEDSignArray, BLACK, RED, GREEN, BLUE, YELLOW, CYAN, MAGENTA, WHITE

DEFAULT_CONFIG = os.path.join(os.path.dirname(__file__), 'displays.json')

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    print("Pillow required: pip install Pillow")
    sys.exit(1)


def load_config(config_path: str) -> dict:
    """
    Load display configuration from JSON file.

    Config format:
    {
        "brightness": 128,
        "displays": [
            {"ip": "192.168.1.100", "x": 0, "y": 0},
            {"ip": "192.168.1.101", "x": 64, "y": 0}
        ]
    }

    Returns:
        Dict with 'panels' list and 'brightness' value
    """
    with open(config_path, 'r') as f:
        config = json.load(f)

    panels = []
    for display in config['displays']:
        ip = display['ip']
        x = display.get('x', 0)
        y = display.get('y', 0)
        panels.append((ip, x, y))

    return {
        'panels': panels,
        'brightness': config.get('brightness', 128)
    }


class Demos:
    def __init__(self, panels: list = None, ips: list = None, layout: str = 'horizontal'):
        """
        Initialize demos with one or more displays.

        Args:
            panels: List of (ip, x_offset, y_offset) tuples from config
            ips: List of IP addresses (alternative to panels)
            layout: 'horizontal', 'vertical', or 'grid' (used with ips)
        """
        if panels is not None:
            # Use explicit panel configuration
            if len(panels) == 1 and panels[0][1] == 0 and panels[0][2] == 0:
                # Single display at origin
                self.sign = LEDSign(panels[0][0])
                self.width = LEDSign.WIDTH
                self.height = LEDSign.HEIGHT
            else:
                self.sign = LEDSignArray(panels)
                self.width = self.sign.total_width
                self.height = self.sign.total_height
        elif ips is not None:
            if len(ips) == 1:
                # Single display
                self.sign = LEDSign(ips[0])
                self.width = LEDSign.WIDTH
                self.height = LEDSign.HEIGHT
            else:
                # Multiple displays - calculate offsets based on layout
                calc_panels = []
                if layout == 'horizontal':
                    for i, ip in enumerate(ips):
                        calc_panels.append((ip, i * LEDSign.WIDTH, 0))
                elif layout == 'vertical':
                    for i, ip in enumerate(ips):
                        calc_panels.append((ip, 0, i * LEDSign.HEIGHT))
                elif layout == 'grid':
                    cols = math.ceil(math.sqrt(len(ips)))
                    for i, ip in enumerate(ips):
                        x = (i % cols) * LEDSign.WIDTH
                        y = (i // cols) * LEDSign.HEIGHT
                        calc_panels.append((ip, x, y))
                else:
                    raise ValueError(f"Unknown layout: {layout}")

                self.sign = LEDSignArray(calc_panels)
                self.width = self.sign.total_width
                self.height = self.sign.total_height
        else:
            raise ValueError("Must provide either panels or ips")

        self.running = True

    def run(self, demo_name: str):
        demos = {
            'matrix': self.matrix_rain,
            'fire': self.fire,
            'plasma': self.plasma,
            'life': self.game_of_life,
            'starfield': self.starfield,
            'wave': self.wave,
            'clock': self.animated_clock,
            'scroller': self.scroller,
            'spectrum': self.spectrum,
            'pong': self.pong,
            'gradient': self.gradient_test,
        }

        if demo_name not in demos:
            print(f"Unknown demo: {demo_name}")
            print(f"Available: {', '.join(demos.keys())}")
            return

        print(f"Running {demo_name}... Press Ctrl+C to stop")
        try:
            demos[demo_name]()
        except KeyboardInterrupt:
            print("\nStopping...")
            self.sign.clear()
            self.sign.send()
            self.sign.close()

    # ==================== MATRIX RAIN (5-level smooth fading) ====================
    def matrix_rain(self):
        columns = [{'y': random.randint(-self.height, 0),
                    'speed': random.uniform(0.3, 1.0),
                    'length': random.randint(4, 10)}
                   for _ in range(self.width)]

        while self.running:
            self.sign.clear()

            for x, col in enumerate(columns):
                head_y = int(col['y'])
                for i in range(col['length']):
                    y = head_y - i
                    if 0 <= y < self.height:
                        # Smooth gradient from head to tail
                        progress = i / col['length']
                        if i == 0:
                            # Head is bright white
                            self.sign.set_pixel(x, y, (4, 4, 4))
                        else:
                            # Fade from bright green to dark green
                            green = int(4 * (1 - progress * 0.8))
                            self.sign.set_pixel(x, y, (0, green, 0))

                col['y'] += col['speed']

                if col['y'] - col['length'] > self.height:
                    col['y'] = random.randint(-10, -1)
                    col['speed'] = random.uniform(0.3, 1.0)
                    col['length'] = random.randint(4, 10)

            self.sign.send()
            time.sleep(0.05)

    # ==================== FIRE (5-level smooth gradients) ====================
    def fire(self):
        # Fire buffer (heat values 0-255)
        heat = [[0] * self.width for _ in range(self.height)]

        while self.running:
            # Cool down
            for y in range(self.height):
                for x in range(self.width):
                    cooling = random.randint(0, 4)
                    heat[y][x] = max(0, heat[y][x] - cooling)

            # Heat rises with spreading
            for y in range(self.height - 1, 0, -1):
                for x in range(self.width):
                    heat[y][x] = (heat[y-1][(x-1) % self.width] +
                                  heat[y-1][x] * 2 +
                                  heat[y-1][(x+1) % self.width]) // 4

            # Random sparks at bottom
            for x in range(self.width):
                if random.random() < 0.5:
                    heat[0][x] = min(255, heat[0][x] + random.randint(80, 200))

            # Render with smooth color gradient
            self.sign.clear()
            for y in range(self.height):
                for x in range(self.width):
                    h = heat[y][x]
                    # Map heat to 5-level fire palette
                    if h > 0:
                        if h > 200:
                            # White/yellow core
                            r = 4
                            g = min(4, 3 + (h - 200) // 55)
                            b = max(0, (h - 230) // 25)
                        elif h > 120:
                            # Yellow/orange
                            r = 4
                            g = (h - 120) // 20  # 0-4
                            b = 0
                        elif h > 40:
                            # Red/orange
                            r = 2 + (h - 40) // 40  # 2-4
                            g = max(0, (h - 80) // 40)
                            b = 0
                        else:
                            # Dark red
                            r = h // 20  # 0-2
                            g = 0
                            b = 0
                        self.sign.set_pixel(x, self.height - 1 - y, (r, g, b))

            self.sign.send()
            time.sleep(0.04)

    # ==================== PLASMA ====================
    def plasma(self):
        t = 0
        while self.running:
            self.sign.clear()

            for y in range(self.height):
                for x in range(self.width):
                    # Plasma formula
                    v1 = math.sin(x / 8.0 + t)
                    v2 = math.sin((y / 6.0 + t) / 2.0)
                    v3 = math.sin((x + y) / 10.0 + t)
                    v4 = math.sin(math.sqrt(x*x + y*y) / 8.0 + t)

                    v = (v1 + v2 + v3 + v4) / 4.0

                    # Map to colors
                    color_idx = int((v + 1) * 3.5) % 7
                    colors = [RED, YELLOW, GREEN, CYAN, BLUE, MAGENTA, WHITE]
                    self.sign.set_pixel(x, y, colors[color_idx])

            self.sign.send()
            t += 0.1
            time.sleep(0.03)

    # ==================== GAME OF LIFE ====================
    def game_of_life(self):
        # Initialize random grid
        grid = [[random.random() < 0.3 for _ in range(self.width)]
                for _ in range(self.height)]

        generation = 0
        while self.running:
            # Render
            self.sign.clear()
            for y in range(self.height):
                for x in range(self.width):
                    if grid[y][x]:
                        self.sign.set_pixel(x, y, GREEN)
            self.sign.send()

            # Calculate next generation
            new_grid = [[False] * self.width for _ in range(self.height)]
            for y in range(self.height):
                for x in range(self.width):
                    neighbors = 0
                    for dy in [-1, 0, 1]:
                        for dx in [-1, 0, 1]:
                            if dx == 0 and dy == 0:
                                continue
                            ny = (y + dy) % self.height
                            nx = (x + dx) % self.width
                            if grid[ny][nx]:
                                neighbors += 1

                    if grid[y][x]:
                        new_grid[y][x] = neighbors in [2, 3]
                    else:
                        new_grid[y][x] = neighbors == 3

            grid = new_grid
            generation += 1

            # Reset if stagnant
            if generation % 200 == 0:
                grid = [[random.random() < 0.3 for _ in range(self.width)]
                        for _ in range(self.height)]

            time.sleep(0.1)

    # ==================== STARFIELD (5-level smooth depth) ====================
    def starfield(self):
        # Scale star count with display size
        num_stars = max(40, (self.width * self.height) // 24)
        stars = [{'x': random.uniform(0, self.width),
                  'y': random.uniform(0, self.height),
                  'z': random.uniform(1, 12)}
                 for _ in range(num_stars)]

        while self.running:
            self.sign.clear()

            for star in stars:
                px = int(star['x'])
                py = int(star['y'])

                if 0 <= px < self.width and 0 <= py < self.height:
                    # Smooth brightness based on depth (closer = brighter)
                    z = star['z']
                    if z < 2:
                        # Very close - bright white
                        self.sign.set_pixel(px, py, (4, 4, 4))
                    elif z < 5:
                        # Medium - cyan/white gradient
                        brightness = int(4 - (z - 2) * 0.5)
                        self.sign.set_pixel(px, py, (max(0, brightness - 1), brightness, brightness))
                    elif z < 8:
                        # Far - blue tint
                        brightness = int(3 - (z - 5) * 0.5)
                        self.sign.set_pixel(px, py, (0, brightness // 2, brightness))
                    else:
                        # Very far - dim blue
                        brightness = max(1, int(2 - (z - 8) * 0.5))
                        self.sign.set_pixel(px, py, (0, 0, brightness))

                # Move star toward viewer
                star['z'] -= 0.15
                speed = 0.03 * (12 - star['z']) / 12  # Faster when closer
                star['x'] += (star['x'] - self.width / 2) * speed
                star['y'] += (star['y'] - self.height / 2) * speed

                # Reset if too close or off screen
                if star['z'] <= 0 or not (0 <= star['x'] < self.width and 0 <= star['y'] < self.height):
                    star['x'] = self.width / 2 + random.uniform(-8, 8)
                    star['y'] = self.height / 2 + random.uniform(-4, 4)
                    star['z'] = 12

            self.sign.send()
            time.sleep(0.04)

    # ==================== WAVE ====================
    def wave(self):
        t = 0
        while self.running:
            self.sign.clear()

            for x in range(self.width):
                # Multiple sine waves with different colors
                y1 = int(self.height/2 + math.sin(x/5.0 + t) * 4)
                y2 = int(self.height/2 + math.sin(x/7.0 + t*1.3) * 3)
                y3 = int(self.height/2 + math.sin(x/4.0 + t*0.7) * 5)

                if 0 <= y1 < self.height:
                    self.sign.set_pixel(x, y1, RED)
                if 0 <= y2 < self.height:
                    self.sign.set_pixel(x, y2, GREEN)
                if 0 <= y3 < self.height:
                    self.sign.set_pixel(x, y3, BLUE)

            self.sign.send()
            t += 0.15
            time.sleep(0.03)

    # ==================== ANIMATED CLOCK ====================
    def animated_clock(self):
        from datetime import datetime

        font = None
        try:
            for font_path in [
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                "C:/Windows/Fonts/arialbd.ttf",
                "/System/Library/Fonts/Helvetica.ttc",
            ]:
                try:
                    font = ImageFont.truetype(font_path, 14)
                    break
                except:
                    continue
        except:
            pass

        colors = [RED, GREEN, BLUE, YELLOW, CYAN, MAGENTA, WHITE]
        color_idx = 0
        last_second = -1

        while self.running:
            now = datetime.now()

            # Change color every second
            if now.second != last_second:
                color_idx = (color_idx + 1) % len(colors)
                last_second = now.second

            time_str = now.strftime("%H:%M:%S")

            self.sign.clear()
            self.sign.draw_text(4, 1, time_str, colors[color_idx], font)
            self.sign.send()

            time.sleep(0.1)

    # ==================== SCROLLER ====================
    def scroller(self, text: str = "Hello LED Sign! This is scrolling text... "):
        font = None
        try:
            for font_path in [
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                "C:/Windows/Fonts/arial.ttf",
                "/System/Library/Fonts/Helvetica.ttc",
            ]:
                try:
                    font = ImageFont.truetype(font_path, 14)
                    break
                except:
                    continue
        except:
            pass

        # Render full text to image to get width
        img = Image.new('1', (2000, self.height), 0)
        draw = ImageDraw.Draw(img)
        if font:
            bbox = draw.textbbox((0, 0), text, font=font)
            text_width = bbox[2] - bbox[0]
        else:
            text_width = len(text) * 6

        x = self.width
        while self.running:
            self.sign.clear()
            self.sign.draw_text(int(x), 1, text, YELLOW, font)
            self.sign.send()

            x -= 1
            if x < -text_width:
                x = self.width

            time.sleep(0.03)

    # ==================== SPECTRUM (5-level smooth bars) ====================
    def spectrum(self):
        # Fake audio spectrum analyzer with smooth colors
        num_bars = 16
        bar_width = self.width // num_bars
        levels = [0.0] * num_bars
        targets = [0.0] * num_bars
        peak_levels = [0.0] * num_bars  # Peak hold indicators

        while self.running:
            # Random target levels with some patterns
            for i in range(num_bars):
                if random.random() < 0.3:
                    # Bass and treble bias
                    if i < 4 or i > 12:
                        targets[i] = random.uniform(4, self.height)
                    else:
                        targets[i] = random.uniform(2, self.height - 2)

                # Smooth movement (faster up, slower down)
                if levels[i] < targets[i]:
                    levels[i] += 0.8
                else:
                    levels[i] -= 0.3

                levels[i] = max(0, levels[i])

                # Update peak hold
                if levels[i] > peak_levels[i]:
                    peak_levels[i] = levels[i]
                else:
                    peak_levels[i] -= 0.1
                peak_levels[i] = max(0, peak_levels[i])

            # Render bars
            self.sign.clear()
            for i in range(num_bars):
                x_start = i * bar_width
                bar_level = int(levels[i])
                peak = int(peak_levels[i])

                for y in range(bar_level):
                    # Smooth vertical color gradient
                    progress = y / self.height
                    if progress > 0.8:
                        # Red zone
                        r, g, b = 4, int((1 - progress) * 5), 0
                    elif progress > 0.5:
                        # Yellow/orange zone
                        r = 4
                        g = int(2 + (0.8 - progress) * 7)
                        b = 0
                    else:
                        # Green zone
                        r = int(progress * 3)
                        g = 3 + int(progress * 2)
                        b = 0

                    for x in range(x_start, x_start + bar_width - 1):
                        self.sign.set_pixel(x, self.height - 1 - y, (r, g, b))

                # Peak hold indicator
                if peak > bar_level and peak < self.height:
                    for x in range(x_start, x_start + bar_width - 1):
                        self.sign.set_pixel(x, self.height - 1 - peak, (4, 4, 4))

            self.sign.send()
            time.sleep(0.04)

    # ==================== PONG ====================
    def pong(self):
        # Ball
        ball_x, ball_y = self.width // 2, self.height // 2
        ball_dx, ball_dy = random.choice([-1, 1]) * 0.5, random.choice([-1, 1]) * 0.3

        # Paddles
        paddle_h = 4
        left_y = self.height // 2 - paddle_h // 2
        right_y = self.height // 2 - paddle_h // 2

        while self.running:
            # AI paddle movement
            if ball_dx < 0:  # Ball moving left
                if left_y + paddle_h // 2 < ball_y:
                    left_y = min(self.height - paddle_h, left_y + 0.5)
                elif left_y + paddle_h // 2 > ball_y:
                    left_y = max(0, left_y - 0.5)
            else:  # Ball moving right
                if right_y + paddle_h // 2 < ball_y:
                    right_y = min(self.height - paddle_h, right_y + 0.5)
                elif right_y + paddle_h // 2 > ball_y:
                    right_y = max(0, right_y - 0.5)

            # Ball movement
            ball_x += ball_dx
            ball_y += ball_dy

            # Ball collision with top/bottom
            if ball_y <= 0 or ball_y >= self.height - 1:
                ball_dy = -ball_dy

            # Ball collision with paddles
            if ball_x <= 2 and int(left_y) <= ball_y < int(left_y) + paddle_h:
                ball_dx = abs(ball_dx)
            elif ball_x >= self.width - 3 and int(right_y) <= ball_y < int(right_y) + paddle_h:
                ball_dx = -abs(ball_dx)

            # Ball out of bounds - reset
            if ball_x < 0 or ball_x >= self.width:
                ball_x, ball_y = self.width // 2, self.height // 2
                ball_dx = random.choice([-1, 1]) * 0.5

            # Render
            self.sign.clear()

            # Left paddle
            for y in range(int(left_y), min(int(left_y) + paddle_h, self.height)):
                self.sign.set_pixel(0, y, GREEN)

            # Right paddle
            for y in range(int(right_y), min(int(right_y) + paddle_h, self.height)):
                self.sign.set_pixel(self.width - 1, y, GREEN)

            # Ball
            self.sign.set_pixel(int(ball_x), int(ball_y), WHITE)

            # Center line
            for y in range(0, self.height, 2):
                self.sign.set_pixel(self.width // 2, y, BLUE)

            self.sign.send()
            time.sleep(0.03)

    # ==================== GRADIENT TEST ====================
    def gradient_test(self):
        """Test pattern showing 5-level color gradients."""
        mode = 0
        mode_time = 0
        mode_duration = 5.0  # Seconds per mode

        while self.running:
            self.sign.clear()
            mode_time += 0.03

            if mode_time > mode_duration:
                mode = (mode + 1) % 5
                mode_time = 0
                print(f"Gradient mode: {['RGB Bars', 'Diagonal Rainbow', 'Radial', 'Brightness Ramp', 'Color Cycle'][mode]}")

            if mode == 0:
                # RGB gradient bars
                bar_width = self.width // 4
                for y in range(self.height):
                    for x in range(self.width):
                        if x < bar_width:
                            # Red gradient
                            level = (x * 5) // bar_width
                            self.sign.set_pixel(x, y, (level, 0, 0))
                        elif x < bar_width * 2:
                            # Green gradient
                            level = ((x - bar_width) * 5) // bar_width
                            self.sign.set_pixel(x, y, (0, level, 0))
                        elif x < bar_width * 3:
                            # Blue gradient
                            level = ((x - bar_width * 2) * 5) // bar_width
                            self.sign.set_pixel(x, y, (0, 0, level))
                        else:
                            # White gradient
                            level = ((x - bar_width * 3) * 5) // bar_width
                            self.sign.set_pixel(x, y, (level, level, level))

            elif mode == 1:
                # Diagonal rainbow
                t = mode_time * 2
                for y in range(self.height):
                    for x in range(self.width):
                        hue = (x + y + t * 10) % 48
                        r, g, b = self._hue_to_rgb(hue / 48)
                        self.sign.set_pixel(x, y, (r, g, b))

            elif mode == 2:
                # Radial gradient from center
                cx, cy = self.width / 2, self.height / 2
                max_dist = math.sqrt(cx*cx + cy*cy)
                t = mode_time * 3
                for y in range(self.height):
                    for x in range(self.width):
                        dist = math.sqrt((x - cx)**2 + (y - cy)**2)
                        hue = (dist / max_dist + t * 0.2) % 1.0
                        r, g, b = self._hue_to_rgb(hue)
                        # Fade at edges
                        brightness = 1.0 - (dist / max_dist) * 0.5
                        self.sign.set_pixel(x, y, (
                            int(r * brightness),
                            int(g * brightness),
                            int(b * brightness)
                        ))

            elif mode == 3:
                # All 5 brightness levels
                for y in range(self.height):
                    for x in range(self.width):
                        level = (x * 5) // self.width
                        level = min(4, level)
                        self.sign.set_pixel(x, y, (level, level, level))

            elif mode == 4:
                # Smooth color cycle
                t = mode_time
                for y in range(self.height):
                    for x in range(self.width):
                        hue = (t * 0.5 + x * 0.02 + y * 0.05) % 1.0
                        r, g, b = self._hue_to_rgb(hue)
                        self.sign.set_pixel(x, y, (r, g, b))

            self.sign.send()
            time.sleep(0.03)

    def _hue_to_rgb(self, hue: float) -> tuple:
        """Convert hue (0-1) to RGB (0-4 per channel)."""
        hue = hue % 1.0
        if hue < 1/6:
            r, g, b = 4, int(hue * 6 * 4), 0
        elif hue < 2/6:
            r, g, b = int((2/6 - hue) * 6 * 4), 4, 0
        elif hue < 3/6:
            r, g, b = 0, 4, int((hue - 2/6) * 6 * 4)
        elif hue < 4/6:
            r, g, b = 0, int((4/6 - hue) * 6 * 4), 4
        elif hue < 5/6:
            r, g, b = int((hue - 4/6) * 6 * 4), 0, 4
        else:
            r, g, b = 4, 0, int((1 - hue) * 6 * 4)
        return (min(4, max(0, r)), min(4, max(0, g)), min(4, max(0, b)))


def main():
    parser = argparse.ArgumentParser(
        description='LED Sign Demos',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Demos:
    matrix    - Matrix rain effect
    fire      - Animated fire
    plasma    - Plasma wave effect
    life      - Conway's Game of Life
    starfield - Flying through stars
    wave      - Colorful sine waves
    clock     - Animated clock
    scroller  - Scrolling text
    spectrum  - Fake audio spectrum
    pong      - Auto-playing pong

Examples:
    python demos.py matrix                              # Use displays.json config
    python demos.py matrix --config=my_displays.json   # Use custom config
    python demos.py matrix --ip=192.168.1.100          # Single display
    python demos.py matrix --ip=192.168.1.100,192.168.1.101 --layout=horizontal
        """
    )
    parser.add_argument('demo', help='Demo name to run')
    parser.add_argument('--config', '-c', default=DEFAULT_CONFIG,
                        help=f'Config file path (default: {DEFAULT_CONFIG})')
    parser.add_argument('--ip', help='IP address(es), comma-separated (overrides config)')
    parser.add_argument('--layout', choices=['horizontal', 'vertical', 'grid'],
                        default='horizontal', help='Layout for multiple displays when using --ip')

    args = parser.parse_args()
    demo = args.demo.lower()

    if args.ip:
        # Use command-line IPs
        ips = [ip.strip() for ip in args.ip.split(',')]
        print(f"Initializing {len(ips)} display(s) from command line...")
        d = Demos(ips=ips, layout=args.layout)
    else:
        # Use config file
        if not os.path.exists(args.config):
            print(f"Config file not found: {args.config}")
            print("Create displays.json or use --ip to specify displays")
            sys.exit(1)

        config = load_config(args.config)
        print(f"Loaded {len(config['panels'])} display(s) from {args.config}")
        d = Demos(panels=config['panels'])

        # Set brightness from config
        brightness = config['brightness']
        if hasattr(d.sign, 'set_brightness'):
            d.sign.set_brightness(brightness)
        else:
            d.sign.brightness = brightness
        print(f"Brightness: {brightness}")

    print(f"Display size: {d.width}x{d.height}")
    d.run(demo)


if __name__ == "__main__":
    main()
