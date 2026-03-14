#!/usr/bin/env python3
"""FPS Test for LED Sign - measures network and rendering performance."""

import sys
import time
import argparse
import json
import os
from ledsign import LEDSign, LEDSignArray

DEFAULT_CONFIG = os.path.join(os.path.dirname(__file__), 'displays.json')


def load_config(config_path: str):
    with open(config_path, 'r') as f:
        config = json.load(f)
    return [(d['ip'], d.get('x', 0), d.get('y', 0)) for d in config['displays']]


def test_fps(sign, name, duration, render=False):
    """Run FPS test."""
    print(f"\n{name} ({duration}s)...")

    if hasattr(sign, 'total_width'):
        width, height = sign.total_width, sign.total_height
    else:
        width, height = sign.WIDTH, sign.HEIGHT

    buffer = sign.buffer
    frames = 0
    offset = 0
    start = time.perf_counter()

    try:
        while time.perf_counter() - start < duration:
            if render:
                for y in range(height):
                    row = buffer[y]
                    for x in range(width):
                        level = (x + offset) % 5
                        row[x] = (level, level, level)
                offset = (offset + 1) % 5

            sign.send()
            frames += 1

            if frames % 100 == 0:
                elapsed = time.perf_counter() - start
                print(f"\r  {frames} frames ({frames/elapsed:.1f} fps)", end="", flush=True)

    except KeyboardInterrupt:
        pass

    elapsed = time.perf_counter() - start
    fps = frames / elapsed
    print(f"\r  {frames} frames in {elapsed:.1f}s = {fps:.1f} fps ({1000/fps:.2f} ms/frame)")
    return fps


def test_synced(sign, duration):
    """Test synced mode."""
    if not hasattr(sign, 'send_synced'):
        return None

    print(f"\nBroadcast sync ({duration}s)...")
    sign.set_sync_mode(True)
    time.sleep(0.1)

    width, height = sign.total_width, sign.total_height
    buffer = sign.buffer
    frames = 0
    offset = 0
    start = time.perf_counter()

    try:
        while time.perf_counter() - start < duration:
            for y in range(height):
                row = buffer[y]
                for x in range(width):
                    level = (x + offset) % 5
                    row[x] = (level, level, level)
            offset = (offset + 1) % 5

            sign.send_synced()
            frames += 1

            if frames % 50 == 0:
                elapsed = time.perf_counter() - start
                print(f"\r  {frames} frames ({frames/elapsed:.1f} fps)", end="", flush=True)

    except KeyboardInterrupt:
        pass

    sign.set_sync_mode(False)
    elapsed = time.perf_counter() - start
    fps = frames / elapsed
    print(f"\r  {frames} frames in {elapsed:.1f}s = {fps:.1f} fps ({1000/fps:.2f} ms/frame)")
    return fps


def main():
    parser = argparse.ArgumentParser(description='FPS Test for LED Sign')
    parser.add_argument('--ip', help='IP address of single LED sign')
    parser.add_argument('--config', '-c', default=DEFAULT_CONFIG, help='Config file path')
    parser.add_argument('--duration', '-d', type=int, default=5, help='Test duration (seconds)')

    args = parser.parse_args()

    if args.ip:
        sign = LEDSign(args.ip)
        print(f"Testing: {args.ip} (64x16)")
    else:
        if not os.path.exists(args.config):
            print(f"Config not found: {args.config}")
            sys.exit(1)
        panels = load_config(args.config)
        sign = LEDSignArray(panels)
        print(f"Testing: {len(panels)} panels ({sign.total_width}x{sign.total_height})")

    print("=" * 50)

    net_fps = test_fps(sign, "Network only", args.duration, render=False)
    render_fps = test_fps(sign, "Render + send", args.duration, render=True)
    sync_fps = test_synced(sign, args.duration)

    print("\n" + "=" * 50)
    print("SUMMARY")
    print("=" * 50)
    print(f"Network only:  {net_fps:6.1f} fps ({1000/net_fps:5.2f} ms)")
    print(f"With render:   {render_fps:6.1f} fps ({1000/render_fps:5.2f} ms)")
    if sync_fps:
        print(f"With sync:     {sync_fps:6.1f} fps ({1000/sync_fps:5.2f} ms)")
    print(f"\nRender overhead: {1000/render_fps - 1000/net_fps:.2f} ms")

    sign.clear()
    sign.send()
    sign.close()


if __name__ == "__main__":
    main()
