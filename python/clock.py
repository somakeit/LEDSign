#!/usr/bin/env python3
"""
Simple Clock Display for LED Sign

Usage:
    python clock.py 192.168.1.100

For multiple panels (2x1 array = 128x16):
    python clock.py 192.168.1.100 192.168.1.101
"""

import sys
import time
from datetime import datetime
from ledsign import LEDSign, LEDSignArray, WHITE, RED, GREEN, YELLOW, CYAN

try:
    from PIL import ImageFont
except ImportError:
    print("PIL not found. Install with: pip install Pillow")
    sys.exit(1)


def run_single_panel(ip: str):
    """Run clock on a single 64x16 panel."""
    print(f"Connecting to {ip}...")
    sign = LEDSign(ip)

    # Try to load a nice font, fall back to default
    font = None
    try:
        # Try common font paths
        for font_path in [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/TTF/DejaVuSans.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
        ]:
            try:
                font = ImageFont.truetype(font_path, 12)
                break
            except:
                continue
    except:
        pass

    print("Running clock. Press Ctrl+C to stop.")

    try:
        while True:
            now = datetime.now()
            time_str = now.strftime("%H:%M:%S")

            sign.clear()
            sign.draw_text(4, 4, time_str, WHITE, font)
            sign.send()

            # Update every 100ms for smooth seconds
            time.sleep(0.1)

    except KeyboardInterrupt:
        print("\nStopping...")
        sign.clear()
        sign.send()
        sign.close()


def run_multi_panel(ips: list):
    """Run clock on multiple panels arranged horizontally."""
    print(f"Connecting to {len(ips)} panels...")

    # Arrange panels horizontally
    panels = [(ip, i * 64, 0) for i, ip in enumerate(ips)]
    array = LEDSignArray(panels)

    print(f"Total resolution: {array.total_width}x{array.total_height}")

    font = None
    try:
        for font_path in [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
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

    print("Running clock. Press Ctrl+C to stop.")

    try:
        while True:
            now = datetime.now()

            # With more space, show date too
            time_str = now.strftime("%H:%M:%S")
            date_str = now.strftime("%a %d %b")

            array.clear()

            # Center the time
            array.draw_text(4, 0, time_str, CYAN, font)

            # Show date if we have enough width
            if array.total_width >= 128:
                array.draw_text(70, 2, date_str, YELLOW, font)

            array.send()
            time.sleep(0.1)

    except KeyboardInterrupt:
        print("\nStopping...")
        array.clear()
        array.send()
        array.close()


def main():
    if len(sys.argv) < 2:
        print("Usage: python clock.py <ip> [ip2] [ip3] ...")
        print("Example: python clock.py 192.168.1.100")
        print("Example: python clock.py 192.168.1.100 192.168.1.101")
        sys.exit(1)

    ips = sys.argv[1:]

    if len(ips) == 1:
        run_single_panel(ips[0])
    else:
        run_multi_panel(ips)


if __name__ == "__main__":
    main()
