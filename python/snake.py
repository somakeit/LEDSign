#!/usr/bin/env python3
"""
Snake Game for LED Sign

Classic snake game playable on the LED sign display.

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
import threading
from collections import deque
from dataclasses import dataclass
from typing import Tuple, Optional
from ledsign import LEDSign, LEDSignArray, BLACK, RED, GREEN, YELLOW, CYAN, WHITE

DEFAULT_CONFIG = os.path.join(os.path.dirname(__file__), 'displays.json')

# Cross-platform keyboard input
if sys.platform == 'win32':
    import msvcrt

    def get_key() -> Optional[str]:
        """Get a key press (non-blocking) on Windows."""
        if msvcrt.kbhit():
            key = msvcrt.getch()
            # Handle arrow keys (they come as two bytes: 0xe0 or 0x00 followed by code)
            if key in (b'\xe0', b'\x00'):
                key = msvcrt.getch()
                arrow_map = {b'H': 'UP', b'P': 'DOWN', b'K': 'LEFT', b'M': 'RIGHT'}
                return arrow_map.get(key)
            # Handle escape
            if key == b'\x1b':
                return 'ESC'
            # Handle regular keys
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
            # Handle escape sequences (arrow keys)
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
    """Snake game for LED sign."""

    # Direction vectors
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
        # Snake starts in the middle, moving right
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
        self.speed = 0.15  # Seconds per move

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
        # Fallback: find any empty spot
        for x in range(self.width):
            for y in range(self.height):
                if (x, y) not in snake_positions:
                    return Point(x, y)
        return Point(0, 0)  # No space left (you won!)

    def _move_snake(self) -> bool:
        """
        Move the snake one step.
        Returns True if alive, False if dead.
        """
        # Apply direction change
        self.direction = self.next_direction

        # Calculate new head position
        head = self.snake[0]
        new_head = Point(
            head.x + self.direction[0],
            head.y + self.direction[1]
        )

        # Check wall collision
        if (new_head.x < 0 or new_head.x >= self.width or
            new_head.y < 0 or new_head.y >= self.height):
            return False

        # Check self collision (excluding tail which will move)
        for i, segment in enumerate(self.snake):
            if i == len(self.snake) - 1:
                continue  # Tail will move out of the way
            if new_head.x == segment.x and new_head.y == segment.y:
                return False

        # Move snake
        self.snake.appendleft(new_head)

        # Check food collision
        if new_head.x == self.food.x and new_head.y == self.food.y:
            # Eat food - don't remove tail (snake grows)
            self.score += 10
            self.food = self._spawn_food()
            # Speed up slightly
            self.speed = max(0.05, self.speed - 0.002)
        else:
            # Remove tail
            self.snake.pop()

        return True

    def _render(self):
        """Render the game to the display."""
        self.sign.clear()

        # Draw food (blinking)
        if int(time.time() * 4) % 2 == 0:
            self.sign.set_pixel(self.food.x, self.food.y, RED)
        else:
            self.sign.set_pixel(self.food.x, self.food.y, YELLOW)

        # Draw snake
        for i, segment in enumerate(self.snake):
            if i == 0:
                # Head is bright
                self.sign.set_pixel(segment.x, segment.y, WHITE)
            else:
                # Body is green
                self.sign.set_pixel(segment.x, segment.y, GREEN)

        self.sign.send()

    def _render_game_over(self):
        """Render game over screen."""
        self.sign.clear()

        # Flash the snake red
        flash = int(time.time() * 2) % 2 == 0
        color = RED if flash else BLACK

        for segment in self.snake:
            self.sign.set_pixel(segment.x, segment.y, color)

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

        # Direction changes (can't reverse)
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
        print("         SNAKE GAME FOR LED SIGN")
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
        print()
        print("Starting game... Press Q to quit")
        print()

        # Setup terminal for Unix
        if sys.platform != 'win32':
            _setup_terminal()

        last_move = time.time()

        try:
            while self.running:
                # Handle input
                self.handle_input()

                if not self.game_over:
                    # Move snake at regular intervals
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

                # Small sleep to prevent CPU spinning
                time.sleep(0.016)  # ~60 FPS input polling

        except KeyboardInterrupt:
            print("\nQuitting...")
        finally:
            # Restore terminal on Unix
            if sys.platform != 'win32':
                _restore_terminal()

            # Clear display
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
    python snake.py                              # Use displays.json config
    python snake.py --config=my_displays.json    # Use custom config
    python snake.py --ip=192.168.1.100           # Single display
    python snake.py --ip=192.168.1.100,192.168.1.101 --layout=horizontal
        """
    )
    parser.add_argument('--config', '-c', default=DEFAULT_CONFIG,
                        help=f'Config file path (default: {DEFAULT_CONFIG})')
    parser.add_argument('--ip', help='IP address(es), comma-separated (overrides config)')
    parser.add_argument('--layout', choices=['horizontal', 'vertical', 'grid'],
                        default='horizontal', help='Layout for multiple displays')

    args = parser.parse_args()

    if args.ip:
        ips = [ip.strip() for ip in args.ip.split(',')]
        print(f"Initializing {len(ips)} display(s) from command line...")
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
