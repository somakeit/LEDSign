from core.plugin import Param, Plugin


class Blank(Plugin):
    """Fills the content area with one colour (black by default), e.g. to show just the border."""

    name = "blank"
    label = "Blank / Solid colour"
    description = "Fill the display with a single colour. Black = off (the border still shows)."
    PARAMS = [
        Param("color", "color", "#000000", label="Colour"),
    ]

    def render(self, img, t):
        img.paste(self.color("color"), (0, 0, img.width, img.height))
