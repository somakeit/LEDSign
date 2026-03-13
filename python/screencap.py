#!/usr/bin/env python3
"""
Screen Capture to LED Sign

Captures a portion of your monitor and displays it on the LED sign.

Usage:
    python screencap.py [options]

Options:
    --config FILE       Config file (default: displays.json)
    --ip IP             Override config with single IP
    --region X,Y,W,H    Capture region (default: auto-scaled to display size)
    --scale N           Pixel scale ratio (default: 2)
    --monitor N         Monitor number (default: 1)
    --fps N             Target FPS (default: 30)
    --threshold N       Color threshold 0-255 (default: 100)

Examples:
    python screencap.py
    python screencap.py --scale 4
    python screencap.py --ip 192.168.1.100 --region 100,100,128,32
    python screencap.py --monitor 2 --fps 15
"""

import sys
import time
import argparse
import json
import os

DEFAULT_CONFIG = os.path.join(os.path.dirname(__file__), 'displays.json')

try:
    import mss
    import mss.tools
except ImportError:
    print("mss required: pip install mss")
    sys.exit(1)

from PIL import Image
from ledsign import LEDSign, LEDSignArray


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
    parser = argparse.ArgumentParser(description='Capture screen to LED sign')
    parser.add_argument('--config', '-c', default=DEFAULT_CONFIG,
                        help='Config file (default: displays.json)')
    parser.add_argument('--ip', help='Override config with single IP')
    parser.add_argument('--region', type=str, default=None,
                        help='Capture region as X,Y,W,H (e.g., 100,100,128,32)')
    parser.add_argument('--scale', type=int, default=2,
                        help='Pixel scale ratio (default: 2)')
    parser.add_argument('--monitor', type=int, default=1,
                        help='Monitor number (default: 1)')
    parser.add_argument('--fps', type=int, default=30,
                        help='Target FPS (default: 30)')
    parser.add_argument('--threshold', type=int, default=50,
                        help='Color threshold 0-255 (default: 50)')

    args = parser.parse_args()

    # Initialize display(s)
    if args.ip:
        sign = LEDSign(args.ip)
        display_width = LEDSign.WIDTH
        display_height = LEDSign.HEIGHT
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
            display_width = LEDSign.WIDTH
            display_height = LEDSign.HEIGHT
        else:
            sign = LEDSignArray(panels)
            display_width = sign.total_width
            display_height = sign.total_height

        # Set brightness
        brightness = config['brightness']
        if hasattr(sign, 'set_brightness'):
            sign.set_brightness(brightness)
        else:
            sign.brightness = brightness
        print(f"Brightness: {brightness}")
        time.sleep(0.1)  # Allow brightness command to be received

    print(f"Display size: {display_width}x{display_height}")
    frame_time = 1.0 / args.fps

    with mss.mss() as sct:
        # Get monitor info
        monitors = sct.monitors
        print(f"Found {len(monitors) - 1} monitor(s)")

        if args.monitor >= len(monitors):
            print(f"Monitor {args.monitor} not found")
            sys.exit(1)

        mon = monitors[args.monitor]
        print(f"Monitor {args.monitor}: {mon['width']}x{mon['height']} at ({mon['left']}, {mon['top']})")

        # Parse region or use default
        if args.region:
            try:
                x, y, w, h = map(int, args.region.split(','))
                region = {
                    'left': mon['left'] + x,
                    'top': mon['top'] + y,
                    'width': w,
                    'height': h
                }
            except ValueError:
                print("Invalid region format. Use: X,Y,W,H")
                sys.exit(1)
        else:
            # Default: use scale ratio based on display size
            region = {
                'left': mon['left'],
                'top': mon['top'],
                'width': display_width * args.scale,
                'height': display_height * args.scale
            }

        print(f"Capturing region: {region['width']}x{region['height']} at ({region['left']}, {region['top']})")
        print(f"Target FPS: {args.fps}, Threshold: {args.threshold}")
        print("Press Ctrl+C to stop")
        print()

        frame_count = 0
        start_time = time.time()
        last_fps_time = start_time

        try:
            while True:
                loop_start = time.time()

                # Capture screen region
                screenshot = sct.grab(region)

                # Convert to PIL Image
                img = Image.frombytes('RGB', screenshot.size, screenshot.bgra, 'raw', 'BGRX')

                # Send to display
                sign.load_image(img, threshold=args.threshold, dither=False)
                sign.send()

                frame_count += 1

                # Print FPS every second
                if time.time() - last_fps_time >= 1.0:
                    fps = frame_count / (time.time() - start_time)
                    print(f"\rFPS: {fps:.1f}  ", end='', flush=True)
                    last_fps_time = time.time()

                # Frame rate limiting
                elapsed = time.time() - loop_start
                if elapsed < frame_time:
                    time.sleep(frame_time - elapsed)

        except KeyboardInterrupt:
            print("\n\nStopping...")
            elapsed = time.time() - start_time
            print(f"Captured {frame_count} frames in {elapsed:.1f}s ({frame_count/elapsed:.1f} FPS)")
            sign.clear()
            sign.send()
            sign.close()


if __name__ == "__main__":
    main()
