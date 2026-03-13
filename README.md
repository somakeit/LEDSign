# LED Sign

Network-controlled LED panel driver for London Hackspace LED Tiles V2 (MBI5034-based, 64x16 RGB).

The ESP32 connects to WiFi and receives frames over UDP from a Python controller. On boot, the display shows its IP address for easy connection.

## Hardware

### Panel Specs

- **Resolution**: 64×16 pixels (1024 RGB LEDs)
- **Colors**: 3-bit (8 colors) - LEDs are on/off, brightness via PWM
- **Driver ICs**: MBI5034 (16-bit shift registers)
- **Scan**: 1/4 scan multiplexing
- **Power**: ~7A @ 5V per panel

Reference: https://wiki.london.hackspace.org.uk/view/LED_tiles_V2

### Wiring

#### ESP32-C3

| GPIO | Signal | Function |
|------|--------|----------|
| 2 | D1 | Data (top 8 rows) |
| 3 | D2 | Data (bottom 8 rows) |
| 4 | CLK | Clock |
| 5 | LAT | Latch |
| 6 | OE | Output Enable |
| 7 | A0 | Address bit 0 |
| 8 | A1 | Address bit 1 |

#### Standard ESP32

| GPIO | Signal | Function |
|------|--------|----------|
| 25 | D1 | Data (top 8 rows) |
| 26 | D2 | Data (bottom 8 rows) |
| 23 | CLK | Clock |
| 22 | LAT | Latch |
| 21 | OE | Output Enable |
| 19 | A0 | Address bit 0 |
| 18 | A1 | Address bit 1 |

### Power

- Use a 5V 10A+ power supply connected directly to the panel
- Connect all 8 Vcc pins on the panel
- Share ground between PSU, panel, and ESP32
- **Do not** power the panel through the ESP32

## ESP32 Setup

### 1. Configure WiFi

Edit `src/main.cpp`:

```cpp
const char WIFI_SSID[] = "YourNetwork";
const char WIFI_PASS[] = "YourPassword";
```

### 2. Build & Upload

Requires [PlatformIO](https://platformio.org/).

```bash
# ESP32-C3
pio run -e esp32c3 -t upload

# Standard ESP32
pio run -e esp32dev -t upload
```

### 3. Connect

Open serial monitor to see status:

```bash
pio device monitor
```

On successful connection, the panel displays its IP address.

### Serial Commands

| Key | Action |
|-----|--------|
| `t` | Test pattern |
| `c` | Clear display |
| `s` | Show stats |
| `i` | Show IP on display |
| `0-9` | Set brightness |
| `+/-` | Adjust brightness |

## Python Controller

### Install

```bash
cd python
pip install -r requirements.txt
```

### Basic Usage

```python
from ledsign import LEDSign, WHITE, RED, GREEN

sign = LEDSign("192.168.1.100")

# Draw pixels
sign.clear()
sign.set_pixel(0, 0, RED)
sign.draw_text(4, 4, "Hi!", WHITE)
sign.send()

# Adjust brightness (0-255)
sign.brightness = 128
```

### Scripts

```bash
# Test connection
python test.py 192.168.1.100

# Clock display
python clock.py 192.168.1.100

# Screen capture (mirror your monitor)
python screencap.py 192.168.1.100
python screencap.py 192.168.1.100 --region 100,100,128,32

# Demos (matrix, fire, plasma, pong, etc.)
python demos.py 192.168.1.100 matrix
python demos.py 192.168.1.100 fire
python demos.py 192.168.1.100 pong
```

### Available Demos

| Demo | Description |
|------|-------------|
| `matrix` | Matrix rain effect |
| `fire` | Animated fire |
| `plasma` | Plasma waves |
| `life` | Conway's Game of Life |
| `starfield` | Flying through stars |
| `wave` | Sine waves |
| `clock` | Color-changing clock |
| `scroller` | Scrolling text |
| `spectrum` | Fake audio spectrum |
| `pong` | Self-playing pong |

### Multi-Panel Support

```python
from ledsign import LEDSignArray

# 2x1 array (128x16)
panels = [
    ("192.168.1.100", 0, 0),
    ("192.168.1.101", 64, 0),
]
array = LEDSignArray(panels)

array.clear()
array.draw_text(10, 4, "Wide Display!", WHITE)
array.send()
```

## Protocol

### Frame Packet (388 bytes)

```
Bytes 0-1:   Magic "LS"
Bytes 2-3:   Frame number (uint16 LE)
Bytes 4-387: Pixel data (384 bytes)
```

Pixels are packed at 3 bits each (R=bit0, G=bit1, B=bit2), row-major order.

### Brightness Packet (4 bytes)

```
Bytes 0-1: Magic "LB"
Byte 2:    Brightness (0-255)
Byte 3:    Reserved
```

### UDP Port

Default: `5000`

## How It Works

### ESP32 Firmware

1. **Boot**: Connects to WiFi, displays IP address on panel
2. **Refresh Loop**: Timer ISR runs at 400Hz, cycling through 4 row banks
3. **Network**: Main loop polls UDP for incoming frames
4. **Brightness**: OE pin PWM controls global brightness

### Panel Data Format

The panel uses 1/4 scan multiplexing. Each refresh cycle:

1. Disable output (OE high)
2. Clock 384 bits into shift registers (D1 for top half, D2 for bottom)
3. Set address lines (A0, A1) to select row pair
4. Latch data
5. Enable output (OE low)

Data is organized as 8 groups of 48 bits:
```
For each 8-pixel group:
  [8 bits Blue, Row A ]
  [8 bits Blue, Row B ]
  [8 bits Green, Row A]
  [8 bits Green, Row B]
  [8 bits Red, Row A  ]
  [8 bits Red, Row B  ]
```

Row mapping per bank:
| Bank | D1 Rows | D2 Rows |
|------|---------|---------|
| 0 | 0, 4 | 8, 12 |
| 1 | 1, 5 | 9, 13 |
| 2 | 2, 6 | 10, 14 |
| 3 | 3, 7 | 11, 15 |

## Colors

| Color | R | G | B | Value |
|-------|---|---|---|-------|
| Black | 0 | 0 | 0 | 0 |
| Red | 1 | 0 | 0 | 1 |
| Green | 0 | 1 | 0 | 2 |
| Yellow | 1 | 1 | 0 | 3 |
| Blue | 0 | 0 | 1 | 4 |
| Magenta | 1 | 0 | 1 | 5 |
| Cyan | 0 | 1 | 1 | 6 |
| White | 1 | 1 | 1 | 7 |

## Troubleshooting

### WiFi Won't Connect

- ESP32 only supports 2.4GHz
- Check password (special characters are OK)
- Ensure router uses WPA2 (not WPA3)

### No Display Output

- Check wiring, especially ground
- Verify 5V power to panel
- Run test pattern via serial (`t`)

### Wrong Colors/Garbled

- Check CLK/LAT/OE connections
- Ensure adequate power supply

## References

- [LED Tiles V2 Wiki](https://wiki.london.hackspace.org.uk/view/LED_tiles_V2)
- [JonRussell00/LEDpanels](https://github.com/JonRussell00/LEDpanels) - Original Arduino implementation

## License

MIT
