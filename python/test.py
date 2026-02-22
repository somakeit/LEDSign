#!/usr/bin/env python3
"""
Test script for LED Sign

Cycles through colors and patterns to verify connection.

Usage:
    python test.py 192.168.1.100
"""

import sys
import time
from ledsign import LEDSign, BLACK, RED, GREEN, BLUE, YELLOW, CYAN, MAGENTA, WHITE


def main():
    if len(sys.argv) < 2:
        print("Usage: python test.py <ip>")
        print("Example: python test.py 192.168.1.100")
        sys.exit(1)

    ip = sys.argv[1]
    print(f"Connecting to {ip}...")

    sign = LEDSign(ip)

    colors = [
        (RED, "Red"),
        (GREEN, "Green"),
        (BLUE, "Blue"),
        (YELLOW, "Yellow"),
        (CYAN, "Cyan"),
        (MAGENTA, "Magenta"),
        (WHITE, "White"),
    ]

    try:
        # Test 1: Solid colors
        print("\n--- Test 1: Solid Colors ---")
        for color, name in colors:
            print(f"  {name}")
            sign.clear(color)
            sign.send()
            time.sleep(0.5)

        # Test 2: Vertical stripes
        print("\n--- Test 2: Vertical Stripes ---")
        sign.clear()
        for x in range(sign.WIDTH):
            color = colors[x % len(colors)][0]
            for y in range(sign.HEIGHT):
                sign.set_pixel(x, y, color)
        sign.send()
        time.sleep(1)

        # Test 3: Horizontal stripes
        print("\n--- Test 3: Horizontal Stripes ---")
        sign.clear()
        for y in range(sign.HEIGHT):
            color = colors[y % len(colors)][0]
            for x in range(sign.WIDTH):
                sign.set_pixel(x, y, color)
        sign.send()
        time.sleep(1)

        # Test 4: Checkerboard
        print("\n--- Test 4: Checkerboard ---")
        sign.clear()
        for y in range(sign.HEIGHT):
            for x in range(sign.WIDTH):
                if (x + y) % 2 == 0:
                    sign.set_pixel(x, y, WHITE)
        sign.send()
        time.sleep(1)

        # Test 5: Moving line
        print("\n--- Test 5: Moving Line ---")
        for x in range(sign.WIDTH):
            sign.clear()
            for y in range(sign.HEIGHT):
                sign.set_pixel(x, y, CYAN)
            sign.send()
            time.sleep(0.03)

        # Test 6: Text
        print("\n--- Test 6: Text ---")
        sign.clear()
        sign.draw_text(2, 4, "Hello!", YELLOW)
        sign.send()
        time.sleep(1)

        # Test 7: Frame rate test
        print("\n--- Test 7: Frame Rate (100 frames) ---")
        start = time.time()
        for i in range(100):
            sign.clear()
            x = i % sign.WIDTH
            sign.draw_rect(x, 0, 8, sign.HEIGHT, GREEN)
            sign.send()
        elapsed = time.time() - start
        fps = 100 / elapsed
        print(f"  {fps:.1f} FPS ({elapsed:.2f}s for 100 frames)")

        # Clear at end
        print("\n--- Done! ---")
        sign.clear()
        sign.send()

    except KeyboardInterrupt:
        print("\nInterrupted")

    finally:
        sign.close()


if __name__ == "__main__":
    main()
