"""Plugin base class and parameter declarations.

See daemon/README.md ("Writing a plugin") for a walkthrough.
"""

from __future__ import annotations

import copy
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from PIL import Image

from .colors import RGB, parse_color, to_hex
from .gfx import Fonts

PARAM_TYPES = ("str", "int", "float", "bool", "color", "choice", "list")


@dataclass
class Param:
    """Declares one user-settable parameter of a plugin.

    The web UI builds its form from these, and the API validates incoming
    values with them, so a plugin only ever sees clean values.

    type:
        str     free text
        int     whole number (min/max optional)
        float   number (min/max optional)
        bool    on/off
        color   stored as "#rrggbb"; accepts names, hex, "r,g,b" or [r,g,b]
        choice  one of `choices`
        list    list of strings; `choices` are offered as suggestions only
                (validate them in Plugin.validate if they must match)
    """

    name: str
    type: str
    default: Any
    label: str = ""
    help: str = ""
    choices: Optional[List[Any]] = None
    min: Optional[float] = None
    max: Optional[float] = None

    def __post_init__(self):
        if self.type not in PARAM_TYPES:
            raise ValueError(f"Param {self.name}: unknown type {self.type!r}")
        if not self.label:
            self.label = self.name.replace("_", " ").capitalize()

    def coerce(self, value: Any) -> Any:
        """Validate/convert a value, raising ValueError with a helpful message."""
        t = self.type
        try:
            if t == "str":
                return "" if value is None else str(value)
            if t == "bool":
                if isinstance(value, bool):
                    return value
                if isinstance(value, (int, float)) and value in (0, 1):
                    return bool(value)
                if isinstance(value, str) and value.strip().lower() in ("true", "1", "yes", "on", "false", "0", "no", "off"):
                    return value.strip().lower() in ("true", "1", "yes", "on")
                raise ValueError("expected true/false")
            if t in ("int", "float"):
                if isinstance(value, bool):
                    raise ValueError("expected a number")
                num = float(value)
                if t == "int":
                    if not num.is_integer():
                        raise ValueError("expected a whole number")
                    num = int(num)
                if self.min is not None and num < self.min:
                    raise ValueError(f"must be >= {self.min:g}")
                if self.max is not None and num > self.max:
                    raise ValueError(f"must be <= {self.max:g}")
                return num
            if t == "color":
                return to_hex(parse_color(value))
            if t == "choice":
                if value not in (self.choices or []):
                    raise ValueError(f"must be one of {self.choices}")
                return value
            if t == "list":
                if isinstance(value, str):
                    value = re.split(r"[\n,]", value)
                if not isinstance(value, (list, tuple)):
                    raise ValueError("expected a list")
                return [str(v).strip() for v in value if str(v).strip()]
        except ValueError as e:
            raise ValueError(f"{self.name}: {e}") from None
        raise AssertionError(t)

    def to_dict(self) -> Dict[str, Any]:
        d = {"name": self.name, "type": self.type, "default": self.default,
             "label": self.label, "help": self.help}
        for key in ("choices", "min", "max"):
            if getattr(self, key) is not None:
                d[key] = getattr(self, key)
        return d


@dataclass
class PluginContext:
    """Services the daemon hands to every plugin."""
    fonts: Fonts
    width: int            # full display size (the area a plugin gets may be smaller)
    height: int
    log: logging.Logger = field(default_factory=lambda: logging.getLogger("plugin"))


class Plugin:
    """Base class for display plugins.

    Subclass it in a module inside daemon/plugins/ and set `name`. The
    daemon finds it automatically at start-up.
    """

    #: Unique id used in the API, e.g. "worldclock". Required.
    name: str = ""
    #: Human friendly name for the web UI.
    label: str = ""
    #: One-line description for the web UI.
    description: str = ""
    #: Declared parameters (see Param).
    PARAMS: List[Param] = []

    def __init__(self, ctx: PluginContext):
        self.ctx = ctx
        self.log = logging.getLogger(f"plugin.{self.name}")
        self.params: Dict[str, Any] = {p.name: copy.deepcopy(p.default) for p in self.PARAMS}

    # ----- hooks to override ------------------------------------------------

    def validate(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Cross-check a complete, already type-coerced set of params.
        Raise ValueError to reject; return the (possibly adjusted) params."""
        return params

    def on_params_changed(self, old: Dict[str, Any]) -> None:
        """Called after self.params has been replaced with new values."""

    def activate(self) -> None:
        """Called when the plugin becomes the active one."""

    def deactivate(self) -> None:
        """Called when another plugin is selected (or the daemon stops)."""

    def render(self, img: Image.Image, t: float) -> None:
        """Draw one frame into `img`.

        img: a black RGB image the size of the content area (the display
             minus any border). Draw with Pillow and the core.gfx helpers.
        t:   time.monotonic() seconds; use it for animation. Use
             datetime.now() for wall-clock time.
        Called from the render thread at the daemon's frame rate; keep it fast.
        """
        raise NotImplementedError

    # ----- helpers ----------------------------------------------------------

    def color(self, key: str) -> RGB:
        """A color param as an (r, g, b) tuple."""
        return parse_color(self.params[key])

    def update_params(self, values: Dict[str, Any]) -> None:
        """Merge `values` into the current params (validate everything first)."""
        schema = {p.name: p for p in self.PARAMS}
        unknown = set(values) - set(schema)
        if unknown:
            raise ValueError(f"Unknown parameter(s) for {self.name}: {', '.join(sorted(unknown))}")
        new = dict(self.params)
        for key, value in values.items():
            new[key] = schema[key].coerce(value)
        new = self.validate(new)
        old, self.params = self.params, new
        self.on_params_changed(old)

    def describe(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "label": self.label or self.name,
            "description": self.description,
            "schema": [p.to_dict() for p in self.PARAMS],
            "params": copy.deepcopy(self.params),
        }
