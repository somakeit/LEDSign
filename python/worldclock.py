#!/usr/bin/env python3
"""
World Clock for LED Sign

Cycles through multiple timezones, displaying the time and location.

Usage:
    python worldclock.py [options]

Options:
    --config FILE   Config file (default: displays.json)
    --ip IP         Override config with single IP
    --delay N       Seconds to show each timezone (default: 5)
    --timezones     Comma-separated timezone list (default: built-in list)
    --list          Show available timezone names and exit

Examples:
    python worldclock.py
    python worldclock.py --delay 10
    python worldclock.py --ip 192.168.1.100
    python worldclock.py --timezones "America/New_York,Europe/London,Asia/Tokyo"
    python worldclock.py --list
"""

import sys
import time
import argparse
import json
import os
from datetime import datetime

DEFAULT_CONFIG = os.path.join(os.path.dirname(__file__), 'displays.json')

try:
    from zoneinfo import ZoneInfo, available_timezones
    # Test that timezone data is available (needed on Windows)
    ZoneInfo("UTC")
except ImportError:
    print("Python 3.9+ required")
    sys.exit(1)
except Exception:
    print("Timezone data not found. Install with: pip install tzdata")
    sys.exit(1)

from ledsign import LEDSign, LEDSignArray, BLACK, WHITE, YELLOW, CYAN, GREEN, RED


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

# Default timezones with short display names
DEFAULT_ZONES = [
    ("Europe/London", "London"),
    ("America/New_York", "New York"),
    ("America/Los_Angeles", "LA"),
    ("Asia/Tokyo", "Tokyo"),
    ("Australia/Sydney", "Sydney"),
]


def get_font(size=10):
    """Try to load a thin TrueType font."""
    try:
        from PIL import ImageFont
        # Use regular (non-bold) fonts for thin 1-pixel strokes
        for font_path in [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/consola.ttf",  # Consolas - thin monospace
            "/System/Library/Fonts/Helvetica.ttc",
        ]:
            try:
                return ImageFont.truetype(font_path, size)
            except:
                continue
    except:
        pass
    return None


def list_timezones():
    """Print common timezones grouped by region."""
    zones = sorted(available_timezones())

    regions = {}
    for tz in zones:
        if '/' in tz:
            region = tz.split('/')[0]
            if region not in regions:
                regions[region] = []
            regions[region].append(tz)

    print("Available timezones:\n")
    for region in sorted(regions.keys()):
        if region in ['America', 'Europe', 'Asia', 'Australia', 'Pacific']:
            print(f"  {region}:")
            for tz in regions[region][:15]:  # Show first 15 per region
                print(f"    {tz}")
            if len(regions[region]) > 15:
                print(f"    ... and {len(regions[region]) - 15} more")
            print()

    print("Use full timezone names like 'America/New_York' or 'Europe/London'")


def parse_timezones(tz_string: str) -> list:
    """Parse comma-separated timezone string into list of (zone, name) tuples."""
    zones = []
    for tz in tz_string.split(','):
        tz = tz.strip()
        if not tz:
            continue

        # Validate timezone
        try:
            ZoneInfo(tz)
        except Exception as e:
            print(f"Warning: Invalid timezone '{tz}', skipping")
            continue

        # Generate short name from timezone
        if '/' in tz:
            name = tz.split('/')[-1].replace('_', ' ')
        else:
            name = tz

        zones.append((tz, name))

    return zones


def main():
    parser = argparse.ArgumentParser(description='World clock for LED sign')
    parser.add_argument('--config', '-c', default=DEFAULT_CONFIG,
                        help=f'Config file (default: displays.json)')
    parser.add_argument('--ip', help='Override config with single IP')
    parser.add_argument('--delay', type=int, default=5,
                        help='Seconds per timezone (default: 5)')
    parser.add_argument('--timezones', type=str, default=None,
                        help='Comma-separated timezone list')
    parser.add_argument('--list', action='store_true',
                        help='List available timezones')

    args = parser.parse_args()

    if args.list:
        list_timezones()
        return

    # Initialize display(s)
    if args.ip:
        sign = LEDSign(args.ip)
        width = LEDSign.WIDTH
        height = LEDSign.HEIGHT
    else:
        if not os.path.exists(args.config):
            print(f"Config file not found: {args.config}")
            print("Create displays.json or use --ip to specify display")
            sys.exit(1)

        config = load_config(args.config)
        panels = config['panels']
        print(f"Loaded {len(panels)} display(s) from {args.config}")

        if len(panels) == 1 and panels[0][1] == 0 and panels[0][2] == 0:
            sign = LEDSign(panels[0][0])
            width = LEDSign.WIDTH
            height = LEDSign.HEIGHT
        else:
            sign = LEDSignArray(panels)
            width = sign.total_width
            height = sign.total_height

        # Set brightness
        brightness = config['brightness']
        if hasattr(sign, 'set_brightness'):
            sign.set_brightness(brightness)
        else:
            sign.brightness = brightness
        print(f"Brightness: {brightness}")

    # Parse timezones
    if args.timezones:
        zones = parse_timezones(args.timezones)
        if not zones:
            print("Error: No valid timezones specified")
            sys.exit(1)
    else:
        zones = DEFAULT_ZONES

    print(f"World Clock - {len(zones)} timezones, {args.delay}s each")
    print(f"Display size: {width}x{height}")
    for tz, name in zones:
        print(f"  - {name} ({tz})")
    print()

    # Scale font size based on display height
    font_size = max(8, height // 2)
    font = get_font(font_size)
    small_font = get_font(font_size // 2)

    # Colors for each timezone (cycle through)
    colors = [WHITE, YELLOW, CYAN, GREEN, RED]

    current_zone = 0
    zone_start_time = time.time()

    print("Press Ctrl+C to stop")

    try:
        while True:
            tz_id, tz_name = zones[current_zone]
            color = colors[current_zone % len(colors)]

            # Get current time in this timezone
            tz = ZoneInfo(tz_id)
            now = datetime.now(tz)
            time_str = now.strftime("%H:%M:%S")

            # Draw display
            sign.clear()

            # Calculate positions based on display size
            # Location name at top, centered
            display_name = tz_name[:16]  # Allow longer names on bigger display
            name_x = 2
            name_y = 0

            # Time below, larger and centered
            time_x = 2
            time_y = height // 2 - 2

            sign.draw_text(name_x, name_y, display_name, color, small_font)
            sign.draw_text(time_x, time_y, time_str, color, font)

            sign.send()

            # Check if time to switch zones
            elapsed = time.time() - zone_start_time
            if elapsed >= args.delay:
                current_zone = (current_zone + 1) % len(zones)
                zone_start_time = time.time()
                print(f"Switching to: {zones[current_zone][1]}")

            time.sleep(0.1)

    except KeyboardInterrupt:
        print("\n\nStopping...")
        sign.clear()
        sign.send()
        sign.close()


if __name__ == "__main__":
    main()
