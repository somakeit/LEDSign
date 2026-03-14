#!/usr/bin/env python3
"""
GIF Player for LED Sign

Plays animated GIFs on the LED sign display.

Usage:
    python gifplayer.py image.gif                    # Use displays.json
    python gifplayer.py image.gif --ip=192.168.1.100 # Single display
    python gifplayer.py image.gif --loop=3           # Play 3 times
"""

import sys
import time
import argparse
import json
import os
from PIL import Image
from ledsign import LEDSign, LEDSignArray

DEFAULT_CONFIG = os.path.join(os.path.dirname(__file__), 'displays.json')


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


def play_gif(sign, gif_path, loops=0, speed=1.0, scale_mode='fit'):
    """
    Play a GIF on the display.

    Args:
        sign: LEDSign or LEDSignArray
        gif_path: Path to GIF file
        loops: Number of loops (0 = infinite)
        speed: Speed multiplier (1.0 = normal, 2.0 = double speed)
        scale_mode: 'fit' (letterbox), 'fill' (crop), or 'stretch'
    """
    # Get display dimensions
    if hasattr(sign, 'total_width'):
        width = sign.total_width
        height = sign.total_height
    else:
        width = sign.WIDTH
        height = sign.HEIGHT

    print(f"Display size: {width}x{height}")
    print(f"Loading GIF: {gif_path}")
    print(f"Scale mode: {scale_mode}")

    # Open GIF
    gif = Image.open(gif_path)
    gif_width, gif_height = gif.size

    # Calculate scaling based on mode
    if scale_mode == 'stretch':
        new_width, new_height = width, height
        offset_x, offset_y = 0, 0
    else:
        # Calculate aspect ratios
        display_ratio = width / height
        gif_ratio = gif_width / gif_height

        if scale_mode == 'fit':
            # Fit inside, letterbox
            if gif_ratio > display_ratio:
                # GIF is wider - fit to width
                new_width = width
                new_height = int(width / gif_ratio)
            else:
                # GIF is taller - fit to height
                new_height = height
                new_width = int(height * gif_ratio)
        else:  # fill
            # Fill and crop
            if gif_ratio > display_ratio:
                # GIF is wider - fit to height, crop sides
                new_height = height
                new_width = int(height * gif_ratio)
            else:
                # GIF is taller - fit to width, crop top/bottom
                new_width = width
                new_height = int(width / gif_ratio)

        # Center offset
        offset_x = (width - new_width) // 2
        offset_y = (height - new_height) // 2

    # Extract frames
    frames = []
    durations = []

    try:
        while True:
            # Convert frame to RGB and resize
            resized = gif.convert('RGB').resize((new_width, new_height), Image.Resampling.LANCZOS)

            # Create canvas with black background
            frame = Image.new('RGB', (width, height), (0, 0, 0))

            # Paste resized image (crop if needed for 'fill' mode)
            if scale_mode == 'fill' and (new_width > width or new_height > height):
                # Crop to fit
                crop_x = (new_width - width) // 2
                crop_y = (new_height - height) // 2
                cropped = resized.crop((crop_x, crop_y, crop_x + width, crop_y + height))
                frame.paste(cropped, (0, 0))
            else:
                frame.paste(resized, (max(0, offset_x), max(0, offset_y)))

            frames.append(frame)

            # Get frame duration (in ms), default 100ms
            duration = gif.info.get('duration', 100)
            durations.append(duration / 1000.0 / speed)

            gif.seek(gif.tell() + 1)
    except EOFError:
        pass

    print(f"Loaded {len(frames)} frames")
    print(f"Press Ctrl+C to stop")

    loop_count = 0
    frame_count = 0

    try:
        while loops == 0 or loop_count < loops:
            for i, frame in enumerate(frames):
                pixels = frame.load()

                # Convert to display buffer
                for y in range(height):
                    for x in range(width):
                        r, g, b = pixels[x, y]
                        # Scale 8-bit to 5 levels (0-4)
                        r5 = (r + 32) // 64
                        g5 = (g + 32) // 64
                        b5 = (b + 32) // 64
                        sign.set_pixel(x, y, (r5, g5, b5))

                sign.send()
                frame_count += 1

                # Wait for frame duration
                time.sleep(durations[i])

            loop_count += 1
            if loops > 0:
                print(f"Loop {loop_count}/{loops}")

    except KeyboardInterrupt:
        print(f"\nStopped after {frame_count} frames")

    # Clear display
    sign.clear()
    sign.send()


def main():
    parser = argparse.ArgumentParser(description='GIF Player for LED Sign')
    parser.add_argument('gif', help='Path to GIF file')
    parser.add_argument('--ip', help='IP address of single LED sign')
    parser.add_argument('--config', '-c', default=DEFAULT_CONFIG, help='Config file path')
    parser.add_argument('--loop', type=int, default=0, help='Number of loops (0 = infinite)')
    parser.add_argument('--speed', type=float, default=1.0, help='Speed multiplier')
    parser.add_argument('--scale', choices=['fit', 'fill', 'stretch'], default='fit',
                        help='Scale mode: fit (letterbox), fill (crop), stretch')

    args = parser.parse_args()

    if not os.path.exists(args.gif):
        print(f"GIF file not found: {args.gif}")
        sys.exit(1)

    if args.ip:
        sign = LEDSign(args.ip)
    else:
        if not os.path.exists(args.config):
            print(f"Config file not found: {args.config}")
            print("Use --ip to specify a single display")
            sys.exit(1)
        panels, brightness = load_config(args.config)
        print(f"Loaded {len(panels)} display(s)")
        sign = LEDSignArray(panels)

    play_gif(sign, args.gif, loops=args.loop, speed=args.speed, scale_mode=args.scale)
    sign.close()


if __name__ == "__main__":
    main()
