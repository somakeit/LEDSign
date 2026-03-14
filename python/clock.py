#!/usr/bin/env python3
"""
Clock Display for LED Sign

Shows date and time: Sat Mar 14  16:00

Usage:
    python clock.py                      # Use displays.json
    python clock.py --ip=192.168.1.100   # Single display
"""

import sys
import time
import argparse
import json
import os
from datetime import datetime
from ledsign import LEDSign, LEDSignArray, GREEN, CYAN, WHITE

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = None
    ImageDraw = None
    ImageFont = None

DEFAULT_CONFIG = os.path.join(os.path.dirname(__file__), 'displays.json')


def load_config(config_path: str):
    with open(config_path, 'r') as f:
        config = json.load(f)
    return [(d['ip'], d.get('x', 0), d.get('y', 0)) for d in config['displays']]


def get_font(size):
    """Try to load a nice font, fall back to default."""
    if ImageFont is None:
        return None

    font_paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
        "C:/Windows/Fonts/consola.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ]

    for path in font_paths:
        try:
            return ImageFont.truetype(path, size)
        except:
            pass

    return None


def draw_text_solid(sign, x, y, text, color, font=None):
    """Draw text with solid color (no anti-aliasing brightness variation)."""
    if hasattr(sign, 'total_width'):
        width, height = sign.total_width, sign.total_height
    else:
        width, height = sign.WIDTH, sign.HEIGHT

    rgb = color.to_tuple() if hasattr(color, 'to_tuple') else color

    # Render text to 1-bit image (no anti-aliasing)
    img = Image.new('1', (width, height), 0)
    draw = ImageDraw.Draw(img)
    draw.text((x, y), text, fill=1, font=font)

    # Copy to buffer - all lit pixels get full color
    pixels = img.load()
    for py in range(height):
        for px in range(width):
            if pixels[px, py]:
                sign.buffer[py][px] = rgb


def hue_to_rgb(hue):
    """Convert hue (0.0-1.0) to RGB tuple (0-4 per channel)."""
    h = (hue % 1.0) * 6.0
    i = int(h)
    f = h - i

    if i == 0:
        r, g, b = 4, int(f * 4), 0
    elif i == 1:
        r, g, b = int((1 - f) * 4), 4, 0
    elif i == 2:
        r, g, b = 0, 4, int(f * 4)
    elif i == 3:
        r, g, b = 0, int((1 - f) * 4), 4
    elif i == 4:
        r, g, b = int(f * 4), 0, 4
    else:
        r, g, b = 4, 0, int((1 - f) * 4)

    return (r, g, b)


def run_clock(sign, color=GREEN):
    """Run the clock display."""
    if hasattr(sign, 'total_width'):
        width = sign.total_width
        height = sign.total_height
    else:
        width = sign.WIDTH
        height = sign.HEIGHT

    print(f"Display: {width}x{height}")
    print("Press Ctrl+C to stop")

    # Choose font size based on display height
    if height >= 32:
        font_large = get_font(16)
        font_small = get_font(12)
        y_date = 2
        y_time = 17
    else:
        font_large = get_font(12)
        font_small = font_large
        y_date = 1
        y_time = 1  # Single line mode

    try:
        while True:
            now = datetime.now()

            # Rainbow: cycle through hue based on minute (0-59 = full rainbow)
            hue = now.minute / 60.0
            rainbow_color = hue_to_rgb(hue)

            sign.clear()

            if height >= 32:
                # Two line mode: date on top, time below
                date_str = now.strftime("%a %b %d")
                time_str = now.strftime("%H:%M:%S")

                draw_text_solid(sign, 2, y_date, date_str, rainbow_color, font_small)
                draw_text_solid(sign, 2, y_time, time_str, rainbow_color, font_large)
            else:
                # Single line mode: "Sat Mar 14  16:00"
                datetime_str = now.strftime("%a %b %d  %H:%M")
                draw_text_solid(sign, 1, y_date, datetime_str, rainbow_color, font_large)

            sign.send()
            print(f"\r{now.strftime('%a %b %d  %H:%M:%S')}", end="", flush=True)

            time.sleep(1)

    except KeyboardInterrupt:
        print("\nStopping...")
        sign.clear()
        sign.send()


def main():
    parser = argparse.ArgumentParser(description='Clock Display for LED Sign')
    parser.add_argument('--ip', help='IP address of single LED sign')
    parser.add_argument('--config', '-c', default=DEFAULT_CONFIG, help='Config file path')
    parser.add_argument('--color', choices=['green', 'cyan', 'white'], default='green',
                        help='Clock color')

    args = parser.parse_args()

    colors = {'green': GREEN, 'cyan': CYAN, 'white': WHITE}
    color = colors[args.color]

    if args.ip:
        sign = LEDSign(args.ip)
        print(f"Single display: {args.ip}")
    else:
        if not os.path.exists(args.config):
            print(f"Config not found: {args.config}")
            print("Use --ip for single display")
            sys.exit(1)
        panels = load_config(args.config)
        print(f"Loaded {len(panels)} display(s)")
        sign = LEDSignArray(panels)

    try:
        run_clock(sign, color)
    finally:
        sign.close()


if __name__ == "__main__":
    main()
