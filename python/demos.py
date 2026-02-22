#!/usr/bin/env python3
"""
Fun demos for LED Sign

Usage:
    python demos.py <ip> <demo_name>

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

Example:
    python demos.py 192.168.1.100 matrix
"""

import sys
import time
import math
import random
from ledsign import LEDSign, BLACK, RED, GREEN, BLUE, YELLOW, CYAN, MAGENTA, WHITE

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    print("Pillow required: pip install Pillow")
    sys.exit(1)


class Demos:
    def __init__(self, ip: str):
        self.sign = LEDSign(ip)
        self.width = LEDSign.WIDTH
        self.height = LEDSign.HEIGHT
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

    # ==================== MATRIX RAIN ====================
    def matrix_rain(self):
        columns = [{'y': random.randint(-self.height, 0),
                    'speed': random.uniform(0.3, 1.0),
                    'length': random.randint(3, 8)}
                   for _ in range(self.width)]

        while self.running:
            self.sign.clear()

            for x, col in enumerate(columns):
                # Draw the trail
                head_y = int(col['y'])
                for i in range(col['length']):
                    y = head_y - i
                    if 0 <= y < self.height:
                        # Head is bright, tail fades
                        if i == 0:
                            self.sign.set_pixel(x, y, WHITE)
                        elif i < 2:
                            self.sign.set_pixel(x, y, GREEN)
                        else:
                            self.sign.set_pixel(x, y, GREEN)

                # Move column down
                col['y'] += col['speed']

                # Reset when off screen
                if col['y'] - col['length'] > self.height:
                    col['y'] = random.randint(-10, -1)
                    col['speed'] = random.uniform(0.3, 1.0)
                    col['length'] = random.randint(3, 8)

            self.sign.send()
            time.sleep(0.05)

    # ==================== FIRE ====================
    def fire(self):
        # Fire buffer (heat values)
        heat = [[0] * self.width for _ in range(self.height)]

        while self.running:
            # Cool down
            for y in range(self.height):
                for x in range(self.width):
                    cooling = random.randint(0, 3)
                    heat[y][x] = max(0, heat[y][x] - cooling)

            # Heat rises
            for y in range(self.height - 1, 0, -1):
                for x in range(self.width):
                    heat[y][x] = (heat[y-1][(x-1) % self.width] +
                                  heat[y-1][x] +
                                  heat[y-1][(x+1) % self.width]) // 3

            # Random sparks at bottom
            for x in range(self.width):
                if random.random() < 0.4:
                    heat[0][x] = min(255, heat[0][x] + random.randint(100, 200))

            # Render
            self.sign.clear()
            for y in range(self.height):
                for x in range(self.width):
                    h = heat[y][x]
                    # Map heat to color
                    if h > 180:
                        self.sign.set_pixel(x, self.height - 1 - y, YELLOW)
                    elif h > 100:
                        self.sign.set_pixel(x, self.height - 1 - y, RED)
                    elif h > 50:
                        self.sign.set_pixel(x, self.height - 1 - y, RED)

            self.sign.send()
            time.sleep(0.05)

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

    # ==================== STARFIELD ====================
    def starfield(self):
        stars = [{'x': random.uniform(0, self.width),
                  'y': random.uniform(0, self.height),
                  'z': random.uniform(1, 10)}
                 for _ in range(30)]

        while self.running:
            self.sign.clear()

            for star in stars:
                # Project 3D to 2D
                px = int(star['x'])
                py = int(star['y'])

                if 0 <= px < self.width and 0 <= py < self.height:
                    # Brightness based on distance
                    if star['z'] < 3:
                        self.sign.set_pixel(px, py, WHITE)
                    elif star['z'] < 6:
                        self.sign.set_pixel(px, py, CYAN)
                    else:
                        self.sign.set_pixel(px, py, BLUE)

                # Move star toward viewer
                star['z'] -= 0.2
                star['x'] += (star['x'] - self.width / 2) * 0.02
                star['y'] += (star['y'] - self.height / 2) * 0.02

                # Reset if too close
                if star['z'] <= 0 or not (0 <= star['x'] < self.width and 0 <= star['y'] < self.height):
                    star['x'] = self.width / 2 + random.uniform(-5, 5)
                    star['y'] = self.height / 2 + random.uniform(-3, 3)
                    star['z'] = 10

            self.sign.send()
            time.sleep(0.05)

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

    # ==================== SPECTRUM ====================
    def spectrum(self):
        # Fake audio spectrum analyzer
        num_bars = 16
        bar_width = self.width // num_bars
        levels = [0] * num_bars
        targets = [0] * num_bars

        while self.running:
            # Random target levels
            for i in range(num_bars):
                if random.random() < 0.3:
                    targets[i] = random.randint(2, self.height)

                # Smooth movement
                if levels[i] < targets[i]:
                    levels[i] += 1
                elif levels[i] > targets[i]:
                    levels[i] -= 1

            # Render bars
            self.sign.clear()
            for i in range(num_bars):
                x_start = i * bar_width
                for y in range(levels[i]):
                    for x in range(x_start, x_start + bar_width - 1):
                        # Color gradient
                        if y > self.height - 3:
                            color = RED
                        elif y > self.height - 6:
                            color = YELLOW
                        else:
                            color = GREEN
                        self.sign.set_pixel(x, self.height - 1 - y, color)

            self.sign.send()
            time.sleep(0.05)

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


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)

    ip = sys.argv[1]
    demo = sys.argv[2].lower()

    d = Demos(ip)
    d.run(demo)


if __name__ == "__main__":
    main()
