# LED Sign Daemon

A long-running service that drives the LED panels and gives you:

- **A web page** to control the sign from any browser on your network, with a live view of what's on the panels.
- **A border**: a 1–4 LED ring around the edge, in any colour, drawn on top of whatever is showing.
- **Plugins**: the main content (World Clock, Text, Blank/Solid colour). You can add your own; see [Writing a plugin](#writing-a-plugin).
- **Messages**: show text in any colour for a set number of seconds. Text too wide for the display scrolls. Messages queue up and the plugin comes back when they finish.
- **An HTTP API** for all of the above, with interactive docs at `/docs`.

Settings (border, brightness, protocol, test strip, active plugin and plugin parameters) are saved to `state.json` and restored on restart. Messages are not saved.

```
daemon/
├── ledsignd.py            entry point
├── config.example.json    copy to config.json to change settings
├── core/                  engine, UDP transport, API, plugin base class
├── plugins/               one module per plugin (picked up automatically)
├── web/index.html         the control page
└── service/               systemd unit + Windows (NSSM) installer
```

## Running it

```bash
cd daemon
python -m venv .venv
.venv/bin/pip install -r requirements.txt        # Windows: .venv\Scripts\pip install -r requirements.txt
.venv/bin/python ledsignd.py
```

Open `http://<machine>:8080/`.

By default the panel layout is read from `../python/displays.json`, the same file the scripts in `python/` use, so nothing else needs setting up.

To try it without any hardware:

```bash
python ledsignd.py --virtual 128x32
```

Frames go only to the web page's live view.

### Configuration

Copy `config.example.json` to `config.json` (it's gitignored) and change what you need. Every key is optional.

| Key | Default | Meaning |
|---|---|---|
| `host` / `port` | `0.0.0.0` / `8080` | Where the web UI and API listen |
| `fps` | `30` | Frames per second rendered (1–60). A panel is only sent a frame when its picture changes, so this sets the top speed for animation and scrolling, not a constant rate |
| `displays_file` | `../python/displays.json` | Panel layout file (relative to the config file) |
| `displays` | `null` | Inline layout instead: `[{"ip": "...", "x": 0, "y": 0}, ...]` |
| `brightness` | from displays file, else 128 | Starting brightness (`state.json` overrides it after the first change) |
| `udp_port` | `5000` | Panel UDP port |
| `sync` | `false` | Use the panels' sync mode (buffer, then broadcast `LY`) |
| `protocol` | `L5` | Starting frame format. `L6` sends 32 levels per channel (needs the current firmware); `L5` sends 5 levels and works with any firmware. Can be switched live from the web page or `POST /api/protocol`; once switched, the saved choice in `state.json` overrides this |
| `panel_key` | `null` | Signs every UDP packet; must match `AUTH_KEY` in the firmware's `src/secrets.h`. Falls back to the `LEDSIGN_KEY` environment variable |
| `keepalive` | `1.0` | Seconds after which an unchanged panel is sent its frame again. Keeps panels off their IP screen (shown after 10 s without frames) and limits how long a lost packet can leave one out of date. Keep it well under 10 |
| `gamma` | `2.2` | `L6` only: gamma correction from 8-bit colour to the panels' linear levels. Higher = darker mid-tones |
| `font` | auto | Path to a `.ttf`. Default: DejaVu Sans / Arial / Pillow's built-in |
| `state_file` | `state.json` | Where settings are saved. `null` disables saving |
| `default_plugin` | `worldclock` | Plugin used when there's no saved state |
| `api_key` | `null` | If set, every `/api/*` call needs header `X-API-Key: <key>` (or `?key=`). The web page asks for it once. |
| `log_level` | `info` | `debug`, `info`, `warning`, … |

Command-line overrides: `--config FILE`, `--host`, `--port`, `--virtual WxH`.

### Installing as a service

**Linux / Raspberry Pi (systemd).** Edit `User` and the paths in `service/ledsignd.service`, then:

```bash
sudo cp service/ledsignd.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now ledsignd
journalctl -u ledsignd -f
```

**Windows.** Install [NSSM](https://nssm.cc), then run `service\install-windows.ps1` in an elevated PowerShell. Logs go to `daemon\ledsignd.log`.

The daemon renders `fps` times a second, but only sends a panel a frame when its part of the picture has changed. Otherwise it re-sends the frame every `keepalive` seconds (default 1), which stops the panels falling back to showing their IP address after 10 seconds without frames. With L6, a changed panel is always sent both halves, because the firmware only shows a frame once both have arrived.

On two panels, a clock or still picture uses about 2 KB/s with L5 and 4 KB/s with L6, compared with about 62 and 125 KB/s when every frame was sent. Scrolling text and animations still send every frame while they move. `GET /api/state` includes running `network` totals of packets and bytes sent.

The daemon also re-sends brightness every 10 seconds and sync mode every 2 seconds, so a panel that reboots picks both up again.

## API

Any colour can be given as `"#ff8000"`, `"#f80"`, `"orange"`, `"255,128,0"` or `[255, 128, 0]`. The panels have 5 levels per channel with `protocol: L5`, or 32 with `L6`, so colours are snapped to the nearest one.

| Method & path | Body | What it does |
|---|---|---|
| `GET /api/state` | | Display size, brightness, protocol, test strip, border, active plugin, messages, and packets/bytes sent |
| `POST /api/brightness` | `{"value": 0-255}` | Panel brightness |
| `POST /api/test-strip` | `{"enabled": bool}` | Gradient test strip on the bottom row of every panel: black-to-full ramps in red, green, blue and white, drawn over everything else. Use it to compare `L5` (5 steps) with `L6` (smooth) |
| `POST /api/protocol` | `{"protocol": "L5" \| "L6"}` | Frame format sent to the panels, from the next frame on. `L6` needs the BCM firmware on every panel |
| `GET /api/border` | | Border settings |
| `POST /api/border` | `{"enabled": bool, "color": colour, "width": 1-4}` | Change the border. All fields optional |
| `GET /api/plugins` | | Every plugin, with its parameter schema and current values |
| `GET /api/plugins/{name}` | | One plugin |
| `POST /api/plugin` | `{"name": "...", "params": {...}}` | Switch to a plugin, optionally setting params first. If a param is invalid, nothing changes |
| `POST /api/plugins/{name}/params` | `{"param": value, ...}` | Change some params of any plugin (active or not) |
| `POST /api/message` | see below | Show a message |
| `GET /api/message` | | Current message (with seconds remaining) and the queue |
| `DELETE /api/message` | | Clear the current message and the queue |
| `GET /api/frame.png?scale=N` | | What the panels are showing now, as a PNG |

Errors come back as HTTP 400 (bad value) or 404 (unknown plugin) with a `detail` message.

Message body:

```json
{
  "text": "Pizza's here!",
  "color": "#ff00ff",
  "background": "#000000",
  "duration": 15,
  "speed": 30,
  "interrupt": false
}
```

Only `text` is required. `duration` is how many seconds it shows, default 10. `speed` is the scroll speed in pixels per second, and only applies when the text is too wide to fit. `interrupt: true` drops the current and queued messages and shows this one straight away. Without it, the message waits its turn.

### Examples

```bash
SIGN=http://ledsign.local:8080

# Two-LED blue ring
curl -X POST $SIGN/api/border -H 'Content-Type: application/json' \
     -d '{"enabled": true, "width": 2, "color": "blue"}'

# Border off
curl -X POST $SIGN/api/border -H 'Content-Type: application/json' -d '{"enabled": false}'

# World clock with your own zones, 8 s each ("=Label" renames a zone)
curl -X POST $SIGN/api/plugin -H 'Content-Type: application/json' -d '{
  "name": "worldclock",
  "params": {"timezones": ["Europe/London=Home", "America/New_York=NYC", "Asia/Tokyo"],
             "seconds_per_zone": 8, "hour_24": true}
}'

# Red message for 20 seconds, shown now
curl -X POST $SIGN/api/message -H 'Content-Type: application/json' \
     -d '{"text": "Build failed!", "color": "red", "duration": 20, "interrupt": true}'
```

From Python:

```python
import requests
requests.post("http://ledsign.local:8080/api/message",
              json={"text": "Meeting in 5 min", "color": "yellow", "duration": 30})
```

Interactive docs, where you can try each call, are at `http://<machine>:8080/docs`.

## Built-in plugins

| Name | Params |
|---|---|
| `worldclock` | `timezones` (list of IANA names, optional `=Label`), `seconds_per_zone`, `hour_24`, `show_seconds`, `cycle_colors`, `color`, `transition` (`slide`/`cut`) |
| `text` | `text`, `color`, `background`, `speed`. Shown permanently; scrolls if too wide |
| `blank` | `color`: fills the display. Black gives an empty display with only the border |

`GET /api/plugins` always lists the current parameters, their types, limits and defaults.

## Writing a plugin

A plugin is a Python class in a file in `daemon/plugins/`. At start-up the daemon imports every module in that folder, except names starting with `_`, and registers each `Plugin` subclass that has a `name`. Restart the daemon after you add one. It then appears in the web page, with a settings form built from its `PARAMS`, and in the API.

### Minimal example

`plugins/countdown.py`:

```python
from datetime import datetime

from core.gfx import draw_text_box
from core.plugin import Param, Plugin


class Countdown(Plugin):
    name = "countdown"                          # id used in the API (required, unique)
    label = "Countdown"                         # shown in the web UI
    description = "Counts down to a date and time."
    PARAMS = [
        Param("title", "str", "Launch", label="Title"),
        Param("target", "str", "2027-01-01 00:00", label="Target",
              help="YYYY-MM-DD HH:MM, local time"),
        Param("color", "color", "#00ff00", label="Colour"),
    ]

    def validate(self, params):
        # Runs on every change, after each value has been converted to its type.
        # Raise ValueError to reject the change; the API returns the message as a 400.
        try:
            datetime.strptime(params["target"], "%Y-%m-%d %H:%M")
        except ValueError:
            raise ValueError("target: use the format YYYY-MM-DD HH:MM")
        return params

    def render(self, img, t):
        target = datetime.strptime(self.params["target"], "%Y-%m-%d %H:%M")
        secs = max(0, int((target - datetime.now()).total_seconds()))
        days, rem = divmod(secs, 86400)
        text = f"{days}d {rem // 3600:02}:{rem // 60 % 60:02}:{rem % 60:02}"

        w, h = img.size
        title_h = h * 2 // 5
        fonts = self.ctx.fonts
        draw_text_box(img, self.params["title"], fonts.fit(title_h - 1), self.color("color"), (0, 0, w, title_h))
        draw_text_box(img, text, fonts.fit(h - title_h, text, max_width=w), self.color("color"), (0, title_h, w, h))
```

You can then use it like any other plugin:

```bash
curl -X POST $SIGN/api/plugin -H 'Content-Type: application/json' \
     -d '{"name": "countdown", "params": {"title": "New Year", "target": "2027-01-01 00:00"}}'
```

### The Plugin class

| Member | What it's for |
|---|---|
| `name`, `label`, `description` | Id, display name and one-line description |
| `PARAMS` | List of `Param` objects. These drive the web form and validate API input |
| `self.params` | Current values (dict). Always complete and validated |
| `self.color(key)` | A colour param as an `(r, g, b)` tuple |
| `self.ctx.fonts` | Font loader (see below) |
| `self.ctx.width`, `self.ctx.height` | Full display size (the area you draw in may be smaller) |
| `self.log` | A `logging.Logger` |
| `render(img, t)` | **Required.** Draw one frame |
| `validate(params)` | Optional. Check a whole set of new params together; raise `ValueError` to reject |
| `on_params_changed(old)` | Optional. Runs after `self.params` changes. Rebuild caches or reset animations here |
| `activate()` / `deactivate()` | Optional. Run when the plugin is switched to or away from |

**`render(img, t)`**
- `img` is a new black Pillow `RGB` image the size of the **content area**: the display minus the border, so 124×28 for a 128×32 display with a 2-LED border. Draw on it with Pillow (`ImageDraw`, `paste`, …) or the helpers below. Always use `img.size` rather than assuming a size, because the user can change the border at any time.
- `t` is `time.monotonic()` in seconds. Use it for animation: save `t` on the first frame and work from the time since then. For clock time, use `datetime.now()`.
- Draw with normal 0–255 colours. They're snapped to the panels' levels (5 or 32 per channel) when the frame is sent.
- `render` is called on the render thread `fps` times a second (default 30), so keep it fast. Do slow work, such as fetching data from the web, in your own background thread, and have `render` draw the latest result. If `render` raises an exception, the error is logged (at most every 30 s) and "plugin error" is shown in place of the plugin.
- While a message is showing, `render` isn't called.

**Params** (`core.plugin.Param(name, type, default, label="", help="", choices=None, min=None, max=None)`):

| type | Python value | Web control | Notes |
|---|---|---|---|
| `str` | `str` | text box | |
| `int` / `float` | number | number box | `min`/`max` enforced |
| `bool` | `bool` | checkbox | also accepts `"true"`/`"on"`/`1` from the API |
| `color` | `"#rrggbb"` | colour picker | accepts any colour format; use `self.color(name)` for a tuple |
| `choice` | one of `choices` | drop-down | |
| `list` | `list[str]` | add/remove/reorder list | `choices` become autocomplete suggestions only; check them in `validate` if they must match. The API also accepts a comma- or newline-separated string |

The API applies a change in this order: it converts each value with its `Param`, then calls `validate()` on the complete set, then replaces `self.params` and calls `on_params_changed()`. If any step fails, nothing changes. Changes are saved to `state.json` and loaded again on restart.

**Drawing helpers** (`core.gfx`):

| Helper | Purpose |
|---|---|
| `self.ctx.fonts.fit(max_height, text=None, max_width=None)` | Largest font whose line fits `max_height`, and `text` fits `max_width` if given. Results are cached, so calling it every frame is fine |
| `self.ctx.fonts.get(size)` | The font at a given pixel size |
| `self.ctx.fonts.fit_caps(cap_height, text=None, max_width=None)` | Largest font whose capitals and digits are at most `cap_height` tall. Good for times and numbers, which have no descenders, so they can use the whole height |
| `draw_text_box(img, text, font, color, box=None, align="center")` | One line of text centred vertically in `box` (`x0, y0, x1, y1`). Capitals and digits are centred exactly; if descenders (g, y, p) would fall outside the box, the line moves up just enough to fit them |
| `draw_text_at(img, text, font, color, cap_top, x0=0, x1=None, align="center")` | One line with the top of its capitals at `y = cap_top`. Use it to stack lines yourself (see `plugins/worldclock.py`) |
| `cap_extent(font)`, `descender(font)` | `(cap top, baseline)` relative to the draw position, and how far descenders drop below the baseline |
| `draw_marquee(img, text, font, color, elapsed, speed, box=None)` | Centres text that fits; otherwise scrolls it right to left at `speed` px/s |
| `draw_text(img, (x, y), text, font, color)` | Text with its top-left at `(x, y)` |
| `text_width(font, text)` | Width in pixels |

All text is drawn without anti-aliasing. At the panels' resolution, smoothed edges look blurry.

### Tips
- Use `--virtual 128x32` (or `64x16` for a single panel) and the live view while you develop. A plugin that fails to import is logged at start-up and skipped; the daemon keeps running.
- Test small layouts too. A single 64×16 panel with a 2-LED border leaves only 60×12 pixels; `plugins/worldclock.py` shows one way to switch layout by height.
- Keep state that has to persist in `self.params`. Anything else is lost on restart.
