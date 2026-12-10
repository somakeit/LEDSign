from core.gfx import draw_marquee
from core.plugin import Param, Plugin


class Text(Plugin):
    """Permanent text: centred if it fits, otherwise scrolling."""

    name = "text"
    label = "Text"
    description = "Show a line of text permanently. It scrolls if it is wider than the display."
    PARAMS = [
        Param("text", "str", "Hello!", label="Text"),
        Param("color", "color", "#ffffff", label="Text colour"),
        Param("background", "color", "#000000", label="Background"),
        Param("speed", "float", 30, label="Scroll speed", help="Pixels per second", min=1, max=500),
    ]

    def __init__(self, ctx):
        super().__init__(ctx)
        self._start = None

    def activate(self):
        self._start = None

    def on_params_changed(self, old):
        if old.get("text") != self.params["text"]:
            self._start = None      # restart the scroll for new text

    def render(self, img, t):
        if self._start is None:
            self._start = t
        img.paste(self.color("background"), (0, 0, img.width, img.height))
        font = self.ctx.fonts.fit(img.height)
        draw_marquee(img, self.params["text"], font, self.color("color"),
                     t - self._start, self.params["speed"])
