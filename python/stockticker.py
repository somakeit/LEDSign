#!/usr/bin/env python3
"""
Stock Market Ticker Demo for LED Sign

Displays a scrolling stock ticker with simulated market data.
Stocks show symbol, price, and change with color coding:
  - Green: price up
  - Red: price down
  - Yellow: unchanged

Usage:
    python stockticker.py                          # Use displays.json config
    python stockticker.py --ip=192.168.1.100       # Single display
    python stockticker.py --config=my_config.json  # Custom config
"""

import sys
import time
import math
import random
import argparse
import json
import os
from dataclasses import dataclass
from typing import List, Optional
from ledsign import LEDSign, LEDSignArray, BLACK, RED, GREEN, YELLOW, WHITE

DEFAULT_CONFIG = os.path.join(os.path.dirname(__file__), 'displays.json')

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    print("Pillow required: pip install Pillow")
    sys.exit(1)


@dataclass
class Stock:
    """Represents a stock with price data."""
    symbol: str
    price: float
    change: float
    change_pct: float

    @property
    def direction(self) -> int:
        """Returns 1 for up, -1 for down, 0 for unchanged."""
        if self.change > 0.01:
            return 1
        elif self.change < -0.01:
            return -1
        return 0


class StockTicker:
    """Stock market ticker display."""

    # Sample stocks with realistic starting prices
    SAMPLE_STOCKS = [
        ("AAPL", 178.50),
        ("MSFT", 378.25),
        ("GOOGL", 141.80),
        ("AMZN", 178.75),
        ("NVDA", 875.30),
        ("META", 485.60),
        ("TSLA", 175.40),
        ("BRK.B", 408.15),
        ("JPM", 195.80),
        ("V", 279.45),
        ("UNH", 525.30),
        ("XOM", 106.75),
        ("JNJ", 156.90),
        ("WMT", 165.25),
        ("PG", 162.80),
    ]

    def __init__(self, panels: list = None, ips: list = None, layout: str = 'horizontal'):
        """Initialize the stock ticker display."""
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

        # Initialize stocks
        self.stocks: List[Stock] = []
        for symbol, base_price in self.SAMPLE_STOCKS:
            # Add some random variation to starting prices
            price = base_price * random.uniform(0.98, 1.02)
            change = random.uniform(-5, 5)
            change_pct = (change / price) * 100
            self.stocks.append(Stock(symbol, price, change, change_pct))

        # Load font
        self.font = self._load_font()

        # Scroll position
        self.scroll_x = self.width

        # Pre-render ticker text width
        self.ticker_width = self._calculate_ticker_width()

        self.running = True

    def _load_font(self) -> Optional[ImageFont.FreeTypeFont]:
        """Load a suitable font for the display."""
        font_paths = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "C:/Windows/Fonts/consola.ttf",
            "C:/Windows/Fonts/consolab.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "/System/Library/Fonts/Menlo.ttc",
            "/System/Library/Fonts/Helvetica.ttc",
        ]

        for font_path in font_paths:
            try:
                return ImageFont.truetype(font_path, 12)
            except:
                continue

        return None

    def _calculate_ticker_width(self) -> int:
        """Calculate the total width of the ticker string."""
        ticker_text = self._build_ticker_string()

        img = Image.new('1', (4000, self.height), 0)
        draw = ImageDraw.Draw(img)

        if self.font:
            bbox = draw.textbbox((0, 0), ticker_text, font=self.font)
            return bbox[2] - bbox[0]
        else:
            return len(ticker_text) * 6

    def _build_ticker_string(self) -> str:
        """Build the full ticker string with all stocks."""
        parts = []
        for stock in self.stocks:
            if stock.direction > 0:
                arrow = "+"
            elif stock.direction < 0:
                arrow = ""  # Minus sign is included in change
            else:
                arrow = " "

            part = f"{stock.symbol} ${stock.price:.2f} {arrow}{stock.change:.2f} ({stock.change_pct:+.1f}%)"
            parts.append(part)

        return "  ***  ".join(parts) + "  ***  "

    def _update_prices(self):
        """Simulate price changes."""
        for stock in self.stocks:
            # Random walk with mean reversion
            volatility = random.uniform(0.001, 0.005)
            change = random.gauss(0, stock.price * volatility)

            # Apply change
            stock.price = max(1.0, stock.price + change)
            stock.change += change
            stock.change_pct = (stock.change / stock.price) * 100

            # Occasionally reset the daily change (simulates new day)
            if random.random() < 0.001:
                stock.change = 0
                stock.change_pct = 0

    def _render_ticker(self):
        """Render the ticker to the display."""
        self.sign.clear()

        # Create image for text rendering
        img = Image.new('RGB', (self.width, self.height), (0, 0, 0))
        draw = ImageDraw.Draw(img)

        # Render each stock with appropriate color
        x_pos = int(self.scroll_x)

        for i, stock in enumerate(self.stocks):
            # Determine color
            if stock.direction > 0:
                color = (0, 255, 0)  # Green
            elif stock.direction < 0:
                color = (255, 0, 0)  # Red
            else:
                color = (255, 255, 0)  # Yellow

            # Build text parts
            symbol_text = f"{stock.symbol} "
            price_text = f"${stock.price:.2f} "

            if stock.direction > 0:
                change_text = f"+{stock.change:.2f} ({stock.change_pct:+.1f}%)"
            else:
                change_text = f"{stock.change:.2f} ({stock.change_pct:+.1f}%)"

            separator = "  ***  " if i < len(self.stocks) - 1 else "  ***  "

            # Calculate text widths
            if self.font:
                sym_bbox = draw.textbbox((0, 0), symbol_text, font=self.font)
                sym_width = sym_bbox[2] - sym_bbox[0]

                price_bbox = draw.textbbox((0, 0), price_text, font=self.font)
                price_width = price_bbox[2] - price_bbox[0]

                change_bbox = draw.textbbox((0, 0), change_text, font=self.font)
                change_width = change_bbox[2] - change_bbox[0]

                sep_bbox = draw.textbbox((0, 0), separator, font=self.font)
                sep_width = sep_bbox[2] - sep_bbox[0]
            else:
                sym_width = len(symbol_text) * 6
                price_width = len(price_text) * 6
                change_width = len(change_text) * 6
                sep_width = len(separator) * 6

            # Draw symbol in white
            if self.font:
                draw.text((x_pos, 2), symbol_text, fill=(255, 255, 255), font=self.font)
            else:
                draw.text((x_pos, 2), symbol_text, fill=(255, 255, 255))
            x_pos += sym_width

            # Draw price in white
            if self.font:
                draw.text((x_pos, 2), price_text, fill=(255, 255, 255), font=self.font)
            else:
                draw.text((x_pos, 2), price_text, fill=(255, 255, 255))
            x_pos += price_width

            # Draw change in color
            if self.font:
                draw.text((x_pos, 2), change_text, fill=color, font=self.font)
            else:
                draw.text((x_pos, 2), change_text, fill=color)
            x_pos += change_width

            # Draw separator in dim color
            if self.font:
                draw.text((x_pos, 2), separator, fill=(100, 100, 100), font=self.font)
            else:
                draw.text((x_pos, 2), separator, fill=(100, 100, 100))
            x_pos += sep_width

        # Convert image to display buffer
        self.sign.load_image(img, threshold=80, dither=False)
        self.sign.send()

    def run(self, scroll_speed: float = 2.0, update_interval: float = 1.0):
        """
        Run the stock ticker.

        Args:
            scroll_speed: Pixels per frame to scroll
            update_interval: Seconds between price updates
        """
        print(f"Running stock ticker... Press Ctrl+C to stop")
        print(f"Display size: {self.width}x{self.height}")
        print(f"Tracking {len(self.stocks)} stocks")

        last_update = time.time()
        frame_time = 0.03  # ~30 FPS

        try:
            while self.running:
                # Update prices periodically
                now = time.time()
                if now - last_update > update_interval:
                    self._update_prices()
                    self.ticker_width = self._calculate_ticker_width()
                    last_update = now

                # Render
                self._render_ticker()

                # Scroll
                self.scroll_x -= scroll_speed
                if self.scroll_x < -self.ticker_width:
                    self.scroll_x = self.width

                time.sleep(frame_time)

        except KeyboardInterrupt:
            print("\nStopping...")
            self.sign.clear()
            self.sign.send()
            if hasattr(self.sign, 'close'):
                self.sign.close()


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
        description='Stock Market Ticker for LED Sign',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
    python stockticker.py                              # Use displays.json config
    python stockticker.py --config=my_displays.json    # Use custom config
    python stockticker.py --ip=192.168.1.100           # Single display
    python stockticker.py --ip=192.168.1.100,192.168.1.101 --layout=horizontal
    python stockticker.py --speed=3                    # Faster scrolling
        """
    )
    parser.add_argument('--config', '-c', default=DEFAULT_CONFIG,
                        help=f'Config file path (default: {DEFAULT_CONFIG})')
    parser.add_argument('--ip', help='IP address(es), comma-separated (overrides config)')
    parser.add_argument('--layout', choices=['horizontal', 'vertical', 'grid'],
                        default='horizontal', help='Layout for multiple displays')
    parser.add_argument('--speed', type=float, default=2.0,
                        help='Scroll speed in pixels per frame (default: 2.0)')
    parser.add_argument('--update', type=float, default=1.0,
                        help='Price update interval in seconds (default: 1.0)')

    args = parser.parse_args()

    if args.ip:
        ips = [ip.strip() for ip in args.ip.split(',')]
        print(f"Initializing {len(ips)} display(s) from command line...")
        ticker = StockTicker(ips=ips, layout=args.layout)
    else:
        if not os.path.exists(args.config):
            print(f"Config file not found: {args.config}")
            print("Create displays.json or use --ip to specify displays")
            sys.exit(1)

        config = load_config(args.config)
        print(f"Loaded {len(config['panels'])} display(s) from {args.config}")
        ticker = StockTicker(panels=config['panels'])

        brightness = config['brightness']
        if hasattr(ticker.sign, 'set_brightness'):
            ticker.sign.set_brightness(brightness)
        else:
            ticker.sign.brightness = brightness
        print(f"Brightness: {brightness}")

    ticker.run(scroll_speed=args.speed, update_interval=args.update)


if __name__ == "__main__":
    main()
