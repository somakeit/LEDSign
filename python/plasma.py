#!/usr/bin/env python3
"""
Plasma Effect for LED Sign

Creates smooth, flowing color patterns using sine waves.

Usage:
    python plasma.py                          # Use displays.json config
    python plasma.py --ip=192.168.14.191      # Single display
"""

import sys
import time
import math
import argparse
import json
import os
from ledsign import LEDSign, LEDSignArray

DEFAULT_CONFIG = os.path.join(os.path.dirname(__file__), 'displays.json')

def plasma(sign, duration=60):
    """Run plasma effect."""
    print(f"Running plasma effect for {duration} seconds...")
    print("Press Ctrl+C to stop")

    # Handle both single sign and array
    if hasattr(sign, 'total_width'):
        width = sign.total_width
        height = sign.total_height
    else:
        width = sign.WIDTH
        height = sign.HEIGHT

    print(f"Display size: {width}x{height}")
    t = 0

    start = time.time()
    frame = 0

    try:
        while time.time() - start < duration:
            for y in range(height):
                for x in range(width):
                    # Multiple sine waves combined for plasma effect
                    v1 = math.sin(x * 0.1 + t)
                    v2 = math.sin((y * 0.1 + t) * 1.2)
                    v3 = math.sin((x * 0.1 + y * 0.1 + t) * 0.8)
                    v4 = math.sin(math.sqrt((x - width/2)**2 + (y - height/2)**2) * 0.2 - t)

                    # Combine and normalize to 0-1
                    v = (v1 + v2 + v3 + v4) / 4.0
                    v = (v + 1) / 2.0  # 0 to 1

                    # Map to RGB with color cycling
                    hue = (v + t * 0.1) % 1.0

                    # Simple HSV to RGB (saturation=1, value=1)
                    h = hue * 6.0
                    i = int(h)
                    f = h - i

                    if i == 0:
                        r, g, b = 1.0, f, 0.0
                    elif i == 1:
                        r, g, b = 1.0 - f, 1.0, 0.0
                    elif i == 2:
                        r, g, b = 0.0, 1.0, f
                    elif i == 3:
                        r, g, b = 0.0, 1.0 - f, 1.0
                    elif i == 4:
                        r, g, b = f, 0.0, 1.0
                    else:
                        r, g, b = 1.0, 0.0, 1.0 - f

                    # Scale to 5 levels (0-4)
                    sign.set_pixel(x, y, (int(r * 4), int(g * 4), int(b * 4)))

            sign.send()
            t += 0.15
            frame += 1

            # Limit frame rate
            time.sleep(0.03)

    except KeyboardInterrupt:
        print("\nStopping...")

    elapsed = time.time() - start
    print(f"Rendered {frame} frames in {elapsed:.1f}s ({frame/elapsed:.1f} fps)")

    # Clear display
    sign.clear()
    sign.send()


def load_config(config_path: str):
    """Load display configuration from JSON file."""
    with open(config_path, 'r') as f:
        config = json.load(f)

    panels = []
    for display in config['displays']:
        ip = display['ip']
        x = display.get('x', 0)
        y = display.get('y', 0)
        panels.append((ip, x, y))

    return panels, config.get('brightness', 128)


def main():
    parser = argparse.ArgumentParser(description='Plasma Effect for LED Sign')
    parser.add_argument('--ip', help='IP address of single LED sign')
    parser.add_argument('--config', '-c', default=DEFAULT_CONFIG, help='Config file path')
    parser.add_argument('--duration', type=int, default=60, help='Duration in seconds')

    args = parser.parse_args()

    if args.ip:
        sign = LEDSign(args.ip)
    else:
        if not os.path.exists(args.config):
            print(f"Config file not found: {args.config}")
            print("Use --ip to specify a single display")
            sys.exit(1)
        panels, brightness = load_config(args.config)
        print(f"Loaded {len(panels)} display(s) from {args.config}")
        sign = LEDSignArray(panels)

    plasma(sign, args.duration)
    sign.close()


if __name__ == "__main__":
    main()
