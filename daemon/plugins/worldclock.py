from datetime import datetime

from PIL import Image

from core.colors import parse_color
from core.gfx import cap_extent, descender, draw_text_at, draw_text_box, line_extent
from core.plugin import Param, Plugin

try:
    from zoneinfo import ZoneInfo, available_timezones
    ZoneInfo("UTC")
    ALL_ZONES = sorted(z for z in available_timezones() if "/" in z or z == "UTC")
except Exception as e:  # pragma: no cover - missing tzdata on Windows
    raise ImportError("Time zone data not found: pip install tzdata") from e

PALETTE = ["#ffffff", "#ffff00", "#00ffff", "#00ff00", "#ff8000", "#ff00ff"]
SLIDE_SECONDS = 0.5
NAME_SAMPLE = "Los Angeles"   # sizes the name line; longer names shrink to fit


def cap_height(font):
    top, baseline = cap_extent(font)
    return baseline - top


def default_label(tz: str) -> str:
    return tz.rsplit("/", 1)[-1].replace("_", " ")


class WorldClock(Plugin):
    name = "worldclock"
    label = "World Clock"
    description = "Cycles through a list of time zones, showing the place name and its local time."
    PARAMS = [
        Param("timezones", "list",
              ["Europe/London", "America/New_York", "America/Los_Angeles", "Asia/Tokyo", "Australia/Sydney"],
              label="Time zones",
              help='IANA names, e.g. "Europe/Paris". Add "=Label" to rename: "America/Los_Angeles=LA".',
              choices=ALL_ZONES),
        Param("seconds_per_zone", "int", 5, label="Seconds per zone", min=1, max=3600),
        Param("hour_24", "bool", True, label="24-hour clock"),
        Param("show_seconds", "bool", True, label="Show seconds"),
        Param("cycle_colors", "bool", True, label="Different colour per zone"),
        Param("color", "color", "#ffffff", label="Colour", help="Used when 'different colour per zone' is off"),
        Param("transition", "choice", "slide", label="Transition", choices=["slide", "cut"]),
    ]

    def __init__(self, ctx):
        super().__init__(ctx)
        self._zones = []
        self._start = None
        self.on_params_changed({})

    @staticmethod
    def _parse(entry):
        tz, _, label = entry.partition("=")
        return tz.strip(), label.strip()

    def validate(self, params):
        if not params["timezones"]:
            raise ValueError("timezones: at least one time zone is required")
        bad = []
        for entry in params["timezones"]:
            tz, _ = self._parse(entry)
            try:
                ZoneInfo(tz)
            except Exception:
                bad.append(tz)
        if bad:
            raise ValueError(f"timezones: unknown time zone(s): {', '.join(bad)}")
        return params

    def on_params_changed(self, old):
        self._zones = []
        for entry in self.params["timezones"]:
            tz, label = self._parse(entry)
            self._zones.append((ZoneInfo(tz), label or default_label(tz)))
        if old.get("timezones") != self.params["timezones"]:
            self._start = None

    def activate(self):
        self._start = None

    def _time_format(self):
        fmt = "%H:%M" if self.params["hour_24"] else "%I:%M"
        if self.params["show_seconds"]:
            fmt += ":%S"
        sample = "00:00:00" if self.params["show_seconds"] else "00:00"
        if not self.params["hour_24"]:
            fmt += " %p"
            sample += " PM"
        return fmt, sample

    def _draw_zone(self, index, size, phase=0.0):
        img = Image.new("RGB", size)
        w, h = size
        tz, label = self._zones[index]
        fmt, sample = self._time_format()
        time_str = datetime.now(tz).strftime(fmt)
        if not self.params["hour_24"] and time_str.startswith("0"):
            time_str = time_str[1:]
        if self.params["cycle_colors"]:
            color = parse_color(PALETTE[index % len(PALETTE)])
        else:
            color = self.color("color")

        fonts = self.ctx.fonts
        if h >= 20:
            # Two lines, place name above a larger time, centred as one block.
            # The layout is sized from a reference name, not the current one,
            # so the time stays the same size and position from zone to zone.
            name_target = max(5, h * 3 // 10)
            ref_font = fonts.fit_caps(name_target, NAME_SAMPLE, max_width=w - 2)
            name_cap = cap_height(ref_font)
            gap = descender(ref_font) + 1              # room for the name's g/y/p
            time_font = fonts.fit_caps(h - 2 - name_cap - gap, sample, max_width=w - 2)
            time_cap = cap_height(time_font)
            top = (h - (name_cap + gap + time_cap)) // 2

            # A name longer than the reference gets a smaller font, sitting on
            # the same baseline.
            name_font = min(ref_font, fonts.fit_caps(name_target, label, max_width=w - 2),
                            key=lambda f: f.size)
            draw_text_at(img, label, name_font, color, top + name_cap - cap_height(name_font), 0, w)
            draw_text_at(img, time_str, time_font, color, top + name_cap + gap, 0, w)
        else:
            # Short display: one line, "Tokyo 21:04" if that is readable,
            # otherwise the name for a moment and then the time on its own.
            font = fonts.fit(h, f"{label} {sample}", max_width=w - 2)
            top, bottom = line_extent(font)
            if bottom - top >= h * 0.7:
                draw_text_box(img, f"{label} {time_str}", font, color)
            else:
                name_time = min(1.5, self.params["seconds_per_zone"] * 0.3)
                if phase < name_time:
                    draw_text_box(img, label, fonts.fit(h, label, max_width=w - 2), color)
                else:   # digits have no descenders, so they can use the full height
                    draw_text_box(img, time_str, fonts.fit_caps(h - 2, sample, max_width=w - 2), color)
        return img

    def render(self, img, t):
        if self._start is None:
            self._start = t
        n = len(self._zones)
        per = self.params["seconds_per_zone"]
        elapsed = t - self._start
        index = int(elapsed // per) % n
        phase = elapsed % per
        current = self._draw_zone(index, img.size, phase)

        if (self.params["transition"] == "slide" and n > 1 and elapsed >= per
                and phase < min(SLIDE_SECONDS, per / 2)):
            p = phase / min(SLIDE_SECONDS, per / 2)
            p = 1 - (1 - p) ** 3                    # ease out
            offset = int(round(p * img.height))
            previous = self._draw_zone((index - 1) % n, img.size, per)
            img.paste(previous, (0, -offset))
            img.paste(current, (0, img.height - offset))
        else:
            img.paste(current, (0, 0))
