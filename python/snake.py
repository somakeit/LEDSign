#!/usr/bin/env python3
"""
Snake Game for LED Sign (4-bit color version)

Classic snake game with smooth color gradients and effects.

Controls:
    W / Up Arrow    - Move up
    S / Down Arrow  - Move down
    A / Left Arrow  - Move left
    D / Right Arrow - Move right
    Q / Escape      - Quit
    R              - Restart after game over

Usage:
    python snake.py                          # Use displays.json config
    python snake.py --ip=192.168.1.100       # Single display
"""

import sys
import time
import math
import random
import argparse
import json
import os
from collections import deque
from dataclasses import dataclass
from typing import Tuple, Optional
from ledsign import LEDSign, LEDSignArray, Color, BLACK, WHITE, RED, GREEN, YELLOW, CYAN

DEFAULT_CONFIG = os.path.join(os.path.dirname(__file__), 'displays.json')

# Cross-platform keyboard input
if sys.platform == 'win32':
    import msvcrt

    def get_key() -> Optional[str]:
        """Get a key press (non-blocking) on Windows."""
        if msvcrt.kbhit():
            key = msvcrt.getch()
            if key in (b'\xe0', b'\x00'):
                key = msvcrt.getch()
                arrow_map = {b'H': 'UP', b'P': 'DOWN', b'K': 'LEFT', b'M': 'RIGHT'}
                return arrow_map.get(key)
            if key == b'\x1b':
                return 'ESC'
            try:
                return key.decode('utf-8').upper()
            except:
                return None
        return None
else:
    import select
    import tty
    import termios

    _old_settings = None

    def _setup_terminal():
        global _old_settings
        _old_settings = termios.tcgetattr(sys.stdin)
        tty.setcbreak(sys.stdin.fileno())

    def _restore_terminal():
        global _old_settings
        if _old_settings:
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, _old_settings)

    def get_key() -> Optional[str]:
        """Get a key press (non-blocking) on Unix."""
        if select.select([sys.stdin], [], [], 0)[0]:
            key = sys.stdin.read(1)
            if key == '\x1b':
                if select.select([sys.stdin], [], [], 0.1)[0]:
                    key += sys.stdin.read(2)
                    arrow_map = {'\x1b[A': 'UP', '\x1b[B': 'DOWN',
                                 '\x1b[C': 'RIGHT', '\x1b[D': 'LEFT'}
                    return arrow_map.get(key, 'ESC')
                return 'ESC'
            return key.upper()
        return None


@dataclass
class Point:
    x: int
    y: int

    def __eq__(self, other):
        return self.x == other.x and self.y == other.y

    def __hash__(self):
        return hash((self.x, self.y))


class SnakeGame:
    """Snake game with 4-bit color effects."""

    UP = (0, -1)
    DOWN = (0, 1)
    LEFT = (-1, 0)
    RIGHT = (1, 0)

    def __init__(self, panels: list = None, ips: list = None, layout: str = 'horizontal'):
        """Initialize the snake game."""
        if panels is not None:
            if len(panels) == 1 and panels[0][1] == 0 and panels[0][2] == 0:
                self.sign = LEDSign(panels[0][0])
                self.width = LEDSign.WIDTH
                self.height = LEDSign.HEIGHT
            else:
                self.sign = LEDSignArray(panels)
                self.width = self.sign.total_width
                self.height = self.sign.total_height
        elif ips is not None:
            if len(ips) == 1:
                self.sign = LEDSign(ips[0])
                self.width = LEDSign.WIDTH
                self.height = LEDSign.HEIGHT
            else:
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
        self.reset_game()

    def reset_game(self):
        """Reset the game state."""
        start_x = self.width // 2
        start_y = self.height // 2
        self.snake = deque([
            Point(start_x, start_y),
            Point(start_x - 1, start_y),
            Point(start_x - 2, start_y),
        ])
        self.direction = self.RIGHT
        self.next_direction = self.RIGHT
        self.food = self._spawn_food()
        self.score = 0
        self.game_over = False
        self.speed = 0.15
        self.animation_time = 0

    def _spawn_food(self) -> Point:
        """Spawn food at a random location not on the snake."""
        snake_positions = set((p.x, p.y) for p in self.snake)
        attempts = 0
        while attempts < 1000:
            x = random.randint(0, self.width - 1)
            y = random.randint(0, self.height - 1)
            if (x, y) not in snake_positions:
                return Point(x, y)
            attempts += 1
        for x in range(self.width):
            for y in range(self.height):
                if (x, y) not in snake_positions:
                    return Point(x, y)
        return Point(0, 0)

    def _move_snake(self) -> bool:
        """Move the snake one step. Returns True if alive."""
        self.direction = self.next_direction

        head = self.snake[0]
        new_head = Point(
            head.x + self.direction[0],
            head.y + self.direction[1]
        )

        # Wall collision
        if (new_head.x < 0 or new_head.x >= self.width or
            new_head.y < 0 or new_head.y >= self.height):
            return False

        # Self collision
        for i, segment in enumerate(self.snake):
            if i == len(self.snake) - 1:
                continue
            if new_head.x == segment.x and new_head.y == segment.y:
                return False

        self.snake.appendleft(new_head)

        # Food collision
        if new_head.x == self.food.x and new_head.y == self.food.y:
            self.score += 10
            self.food = self._spawn_food()
            self.speed = max(0.05, self.speed - 0.002)
        else:
            self.snake.pop()

        return True

    def _render(self):
        """Render the game with smooth color effects."""
        self.sign.clear()
        self.animation_time += 0.1

        # Draw food with pulsing effect (5 levels: 0-4)
        pulse = (math.sin(self.animation_time * 4) + 1) / 2  # 0 to 1
        food_brightness = int(2 + pulse * 2)  # 2 to 4

        # Draw food glow (dim surrounding pixels)
        for dx in [-1, 0, 1]:
            for dy in [-1, 0, 1]:
                gx, gy = self.food.x + dx, self.food.y + dy
                if 0 <= gx < self.width and 0 <= gy < self.height:
                    if dx == 0 and dy == 0:
                        # Food center - bright red/yellow
                        self.sign.set_pixel(gx, gy, (food_brightness, int(food_brightness * 0.5), 0))
                    else:
                        # Glow - dim orange
                        glow = int(pulse * 1)
                        self.sign.set_pixel(gx, gy, (glow, 0, 0))

        # Draw snake with gradient from head to tail
        snake_len = len(self.snake)
        for i, segment in enumerate(self.snake):
            # Calculate brightness based on position (head=brightest, tail=dimmest)
            progress = i / max(1, snake_len - 1)  # 0 at head, 1 at tail

            if i == 0:
                # Head - bright white
                self.sign.set_pixel(segment.x, segment.y, (4, 4, 4))
            else:
                # Body gradient: bright green -> dark green (4 to 1)
                green = int(4 - progress * 3)  # 4 to 1
                blue = int(2 - progress * 2)   # 2 to 0
                self.sign.set_pixel(segment.x, segment.y, (0, max(1, green), blue))

        self.sign.send()

    def _render_game_over(self):
        """Render game over with death animation."""
        self.sign.clear()
        self.animation_time += 0.15

        # Snake fades to red and dims (5 levels: 0-4)
        for i, segment in enumerate(self.snake):
            # Ripple effect from head
            delay = i * 0.3
            segment_fade = abs(math.sin(self.animation_time * 2 - delay))
            seg_brightness = int(segment_fade * 4)  # 0 to 4
            self.sign.set_pixel(segment.x, segment.y, (seg_brightness, 0, 0))

        self.sign.send()

    def handle_input(self):
        """Handle keyboard input."""
        key = get_key()
        if key is None:
            return

        if key in ('Q', 'ESC'):
            self.running = False
            return

        if self.game_over:
            if key == 'R':
                self.reset_game()
            return

        if key in ('W', 'UP') and self.direction != self.DOWN:
            self.next_direction = self.UP
        elif key in ('S', 'DOWN') and self.direction != self.UP:
            self.next_direction = self.DOWN
        elif key in ('A', 'LEFT') and self.direction != self.RIGHT:
            self.next_direction = self.LEFT
        elif key in ('D', 'RIGHT') and self.direction != self.LEFT:
            self.next_direction = self.RIGHT

    def run(self):
        """Run the game loop."""
        print("=" * 50)
        print("     SNAKE GAME (4-bit Color Edition)")
        print("=" * 50)
        print()
        print("Controls:")
        print("  W / Up Arrow    - Move up")
        print("  S / Down Arrow  - Move down")
        print("  A / Left Arrow  - Move left")
        print("  D / Right Arrow - Move right")
        print("  Q / Escape      - Quit")
        print("  R               - Restart after game over")
        print()
        print(f"Display size: {self.width}x{self.height}")
        print(f"Color depth: 4-bit (4096 colors)")
        print()
        print("Starting game... Press Q to quit")
        print()

        if sys.platform != 'win32':
            _setup_terminal()

        last_move = time.time()

        try:
            while self.running:
                self.handle_input()

                if not self.game_over:
                    now = time.time()
                    if now - last_move >= self.speed:
                        alive = self._move_snake()
                        if not alive:
                            self.game_over = True
                            print(f"GAME OVER! Score: {self.score}")
                            print("Press R to restart or Q to quit")
                        last_move = now

                    self._render()
                else:
                    self._render_game_over()

                time.sleep(0.016)

        except KeyboardInterrupt:
            print("\nQuitting...")
        finally:
            if sys.platform != 'win32':
                _restore_terminal()

            self.sign.clear()
            self.sign.send()
            if hasattr(self.sign, 'close'):
                self.sign.close()

            print(f"\nFinal Score: {self.score}")


def load_config(config_path: str) -> dict:
    """Load display configuration from JSON file."""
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


def main():
    parser = argparse.ArgumentParser(
        description='Snake Game for LED Sign',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Controls:
    W / Up Arrow    - Move up
    S / Down Arrow  - Move down
    A / Left Arrow  - Move left
    D / Right Arrow - Move right
    Q / Escape      - Quit
    R               - Restart after game over

Examples:
    python snake.py
    python snake.py --ip=192.168.1.100
    python snake.py --ip=192.168.1.100,192.168.1.101 --layout=horizontal
        """
    )
    parser.add_argument('--config', '-c', default=DEFAULT_CONFIG,
                        help=f'Config file path (default: {DEFAULT_CONFIG})')
    parser.add_argument('--ip', help='IP address(es), comma-separated')
    parser.add_argument('--layout', choices=['horizontal', 'vertical', 'grid'],
                        default='horizontal', help='Layout for multiple displays')

    args = parser.parse_args()

    if args.ip:
        ips = [ip.strip() for ip in args.ip.split(',')]
        print(f"Initializing {len(ips)} display(s)...")
        game = SnakeGame(ips=ips, layout=args.layout)
    else:
        if not os.path.exists(args.config):
            print(f"Config file not found: {args.config}")
            print("Create displays.json or use --ip to specify displays")
            sys.exit(1)

        config = load_config(args.config)
        print(f"Loaded {len(config['panels'])} display(s) from {args.config}")
        game = SnakeGame(panels=config['panels'])

        brightness = config['brightness']
        if hasattr(game.sign, 'set_brightness'):
            game.sign.set_brightness(brightness)
        else:
            game.sign.brightness = brightness
        print(f"Brightness: {brightness}")

    game.run()


if __name__ == "__main__":
    main()
