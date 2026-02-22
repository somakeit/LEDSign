# ESP32 LED Sign Driver

Network-controlled driver for London Hackspace LED Tiles V2 (MBI5034-based 64x16 RGB panels) using ESP32 or ESP32-C3.

Receives frames over UDP from a Python controller (e.g., on a Raspberry Pi), making it easy to display clocks, text, animations, and more.

## Hardware

### LED Panel Specifications

- **Resolution**: 64×16 RGB pixels (1024 LEDs)
- **Driver ICs**: MBI5034 (16-bit shift registers)
- **Scan type**: 1/4 scan (4 address combinations)
- **Color depth**: 3-bit (8 colors) - LEDs are on/off only
- **Power**: ~7A @ 5V per panel

Reference: https://wiki.london.hackspace.org.uk/view/LED_tiles_V2

### Wiring

#### ESP32-C3

| ESP32-C3 | Panel Signal | Function |
|----------|--------------|----------|
| GPIO2 | D1 | Data line 1 (top 8 rows) |
| GPIO3 | D2 | Data line 2 (bottom 8 rows) |
| GPIO4 | CLK | Clock |
| GPIO5 | LAT | Latch |
| GPIO6 | OE | Output Enable (active LOW) |
| GPIO7 | A0 | Address bit 0 |
| GPIO8 | A1 | Address bit 1 |
| GND | GND | Ground |

#### Standard ESP32

| ESP32 | Panel Signal | Function |
|-------|--------------|----------|
| GPIO25 | D1 | Data line 1 (top 8 rows) |
| GPIO26 | D2 | Data line 2 (bottom 8 rows) |
| GPIO23 | CLK | Clock |
| GPIO22 | LAT | Latch |
| GPIO21 | OE | Output Enable (active LOW) |
| GPIO19 | A0 | Address bit 0 |
| GPIO18 | A1 | Address bit 1 |
| GND | GND | Ground |

### Power Supply

**Important**: Do not power the panel through the ESP32.

- Connect a 5V 10A+ power supply directly to the panel's power connector
- All 8 Vcc pins on the panel must be connected
- Connect PSU ground to both the panel and ESP32 GND

## Building & Uploading

### Prerequisites

- [PlatformIO](https://platformio.org/) (VS Code extension or CLI)

### Build Commands

```bash
# For ESP32-C3
pio run -e esp32c3
pio run -e esp32c3 -t upload

# For standard ESP32
pio run -e esp32dev
pio run -e esp32dev -t upload

# Open serial monitor
pio device monitor
```

## Usage

### Serial Commands

Connect via serial monitor at 115200 baud. Send single characters:

| Command | Description |
|---------|-------------|
| `t` | Test pattern - 4 color bars (R, G, B, white) |
| `s` | Animated rainbow stripes |
| `r` | Row test - lights each row sequentially |
| `x` | Scrolling "HELLO ESP32" text |
| `q` | Quadrant test - cycles through 4 quadrants |
| `b` | Bit group test - diagnostic for data format |
| `c` | Clear display |
| `h` | Show help |

### Available Colors (3-bit RGB)

| Color | R | G | B |
|-------|---|---|---|
| Black | 0 | 0 | 0 |
| Red | 1 | 0 | 0 |
| Green | 0 | 1 | 0 |
| Blue | 0 | 0 | 1 |
| Yellow | 1 | 1 | 0 |
| Cyan | 0 | 1 | 1 |
| Magenta | 1 | 0 | 1 |
| White | 1 | 1 | 1 |

## Technical Details

### Panel Architecture

The panel uses a 1/4 scan multiplexing scheme:

- **D1**: Drives top 8 rows (0-7)
- **D2**: Drives bottom 8 rows (8-15)
- **A0, A1**: Select which row pair is active (4 combinations)
- **CLK**: Clocks data into shift registers
- **LAT**: Latches data to output drivers
- **OE**: Output enable (active LOW)

### Row Mapping

Each address (bank) loads two rows per data line:

| Bank (A1:A0) | D1 Rows | D2 Rows |
|--------------|---------|---------|
| 0 (00) | 0, 4 | 8, 12 |
| 1 (01) | 1, 5 | 9, 13 |
| 2 (10) | 2, 6 | 10, 14 |
| 3 (11) | 3, 7 | 11, 15 |

### Data Format

Each bank requires 384 bits (48 bytes) per data line, organized as 8 groups of 48 bits:

```
For each group (8 x-pixels):
  [8 bits Blue, Row A  ]  bits 0-7
  [8 bits Blue, Row B  ]  bits 8-15
  [8 bits Green, Row A ]  bits 16-23
  [8 bits Green, Row B ]  bits 24-31
  [8 bits Red, Row A   ]  bits 32-39
  [8 bits Red, Row B   ]  bits 40-47

8 groups × 48 bits = 384 bits per data line
```

### Refresh Sequence

1. Set OE=HIGH (disable output)
2. For each bank (address 0-3):
   - Clock out 384 bits on D1 and D2 simultaneously
   - Set address lines A0, A1
   - Pulse LAT (HIGH then LOW) to latch data
   - Set OE=LOW (enable output)
3. Repeat at ~400Hz for flicker-free display (~100 FPS full refresh)

### Code Structure

```
src/main.cpp
├── Frame buffer (frameR, frameG, frameB)
├── convertFrameToSerial() - Converts frame buffer to serial format
├── updateDisplay() - Timer ISR, clocks out data
├── setPixel() - Set individual pixel color
├── Drawing functions (drawTestPattern, drawText, etc.)
└── Serial command handler
```

## Customization

### Changing Pin Assignments

Edit the pin definitions at the top of `src/main.cpp`:

```cpp
#if CONFIG_IDF_TARGET_ESP32C3
    #define PIN_D1   2
    #define PIN_D2   3
    // ... etc
#else
    #define PIN_D1   25
    #define PIN_D2   26
    // ... etc
#endif
```

### Adding Custom Patterns

1. Create a new draw function:
```cpp
void drawMyPattern() {
    clearDisplay();
    // Use setPixel(x, y, r, g, b) to set pixels
    setPixel(0, 0, 1, 0, 0);  // Red pixel at (0,0)
    convertFrameToSerial();   // Must call after modifying frame buffer
}
```

2. Add to the mode enum and switch statements in `loop()`

### Adjusting Refresh Rate

The timer is configured in `setup()`:
```cpp
timerAlarm(refreshTimer, 2500, true, 0);  // 1MHz / 2500 = 400Hz
```

Lower values = faster refresh but more CPU usage.

## Troubleshooting

### No Serial Output (ESP32-C3)

Ensure USB CDC is enabled in `platformio.ini`:
```ini
build_flags =
    -DARDUINO_USB_MODE=1
    -DARDUINO_USB_CDC_ON_BOOT=1
```

### Wrong Colors

The color order might be swapped. Try changing the order in `convertFrameToSerial()` (swap Blue/Green/Red sections).

### Garbled Display

- Check wiring connections
- Verify clock signal integrity
- Try reducing refresh rate
- Ensure adequate power supply

### Only Part of Display Works

- Run row test (`r`) to identify which rows are affected
- Run quadrant test (`q`) to check physical layout
- Verify address line connections (A0, A1)

## Network Control

The ESP32 receives frames over UDP, allowing a central controller (Raspberry Pi, PC, etc.) to generate and send display content.

### Configuration

Edit `src/main.cpp` to set your WiFi credentials:

```cpp
const char* WIFI_SSID = "YOUR_WIFI_SSID";
const char* WIFI_PASS = "YOUR_WIFI_PASSWORD";
```

### Protocol

```
UDP Port: 5000

Packet format (388 bytes):
┌─────────────┬──────────────┬─────────────────────┐
│ Magic "LS"  │ Frame number │ Packed pixel data   │
│ (2 bytes)   │ (2 bytes LE) │ (384 bytes)         │
└─────────────┴──────────────┴─────────────────────┘

Pixel packing: 3 bits per pixel (R=bit0, G=bit1, B=bit2)
1024 pixels × 3 bits = 3072 bits = 384 bytes
```

### Serial Commands (Network Mode)

| Command | Description |
|---------|-------------|
| `t` | Show test pattern |
| `c` | Clear display |
| `s` | Show frame statistics |
| `i` | Show IP address |

## Python Controller

### Installation

```bash
cd python
pip install Pillow
```

### Quick Start

```python
from ledsign import LEDSign, WHITE, RED

# Connect to panel
sign = LEDSign("192.168.1.100")

# Draw something
sign.clear()
sign.draw_text(4, 4, "Hello!", WHITE)
sign.send()
```

### Example Scripts

```bash
# Test connection with color patterns
python test.py 192.168.1.100

# Run a clock
python clock.py 192.168.1.100

# Multiple panels (128×16 display)
python clock.py 192.168.1.100 192.168.1.101
```

### LEDSign API

```python
# Single panel (64×16)
sign = LEDSign(ip, port=5000)

sign.clear(color=BLACK)           # Clear to color
sign.set_pixel(x, y, color)       # Set single pixel
sign.draw_rect(x, y, w, h, color) # Draw rectangle
sign.draw_line(x0, y0, x1, y1, color)
sign.draw_text(x, y, text, color, font=None)
sign.load_image(pil_image)        # Load PIL Image
sign.send()                       # Send frame to display

# Colors: BLACK, RED, GREEN, BLUE, YELLOW, CYAN, MAGENTA, WHITE
```

### LEDSignArray API

```python
# Multiple panels arranged in a grid
panels = [
    ("192.168.1.100", 0, 0),    # Panel at x=0, y=0
    ("192.168.1.101", 64, 0),   # Panel at x=64, y=0
    ("192.168.1.102", 0, 16),   # Panel at x=0, y=16
    ("192.168.1.103", 64, 16),  # Panel at x=64, y=16
]
array = LEDSignArray(panels)

# Same drawing API, but on larger virtual canvas
array.clear()
array.draw_text(10, 10, "Big Display!", WHITE)
array.send()  # Sends to all panels
```

### Multi-Panel Layouts

```
1×8 (512×16):  Wide banner
┌───┬───┬───┬───┬───┬───┬───┬───┐
│ 0 │ 1 │ 2 │ 3 │ 4 │ 5 │ 6 │ 7 │
└───┴───┴───┴───┴───┴───┴───┴───┘

2×4 (256×32):  Clock + info
┌───┬───┬───┬───┐
│ 0 │ 1 │ 2 │ 3 │
├───┼───┼───┼───┤
│ 4 │ 5 │ 6 │ 7 │
└───┴───┴───┴───┘

4×2 (128×64):  Graphics display
┌───┬───┐
│ 0 │ 1 │
├───┼───┤
│ 2 │ 3 │
├───┼───┤
│ 4 │ 5 │
├───┼───┤
│ 6 │ 7 │
└───┴───┘
```

## References

- [LED Tiles V2 Wiki](https://wiki.london.hackspace.org.uk/view/LED_tiles_V2)
- [JonRussell00/LEDpanels](https://github.com/JonRussell00/LEDpanels) - Arduino reference implementation
- [MBI5034 Datasheet](https://www.mightex.com/mbi5034.pdf) - LED driver IC

## License

MIT License - Feel free to use and modify.
