#!/usr/bin/env python3
"""
LED Sign daemon: drives the panels and serves a web UI + HTTP API.

Usage:
    python ledsignd.py                         # uses config.json if present, else defaults
    python ledsignd.py --config /etc/ledsign.json
    python ledsignd.py --virtual 128x32        # no hardware, preview in the browser only

Then open http://<host>:8080/  (API docs at /docs)
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from core.api import create_app            # noqa: E402
from core.engine import Engine             # noqa: E402
from core.gfx import Fonts                 # noqa: E402
from core.plugin import PluginContext      # noqa: E402
from core.registry import discover         # noqa: E402
from core.transport import UDPTransport, VirtualTransport  # noqa: E402

log = logging.getLogger("ledsignd")

DEFAULTS = {
    "host": "0.0.0.0",
    "port": 8080,
    "fps": 30,
    "displays_file": "../python/displays.json",
    "displays": None,
    "brightness": None,
    "udp_port": 5000,
    "sync": False,
    "protocol": "L5",
    "gamma": 2.2,
    "keepalive": 1.0,
    "panel_key": None,
    "font": None,
    "state_file": "state.json",
    "default_plugin": "worldclock",
    "api_key": None,
    "log_level": "info",
}


def resolve(path: str, base: str) -> str:
    return path if os.path.isabs(path) else os.path.normpath(os.path.join(base, path))


def load_config(path: str | None) -> tuple[dict, str]:
    """Returns (config, directory relative paths are resolved against)."""
    config = dict(DEFAULTS)
    base = HERE
    if path is None and os.path.exists(os.path.join(HERE, "config.json")):
        path = os.path.join(HERE, "config.json")
    if path:
        with open(path, "r", encoding="utf-8") as f:
            user = json.load(f)
        unknown = set(user) - set(DEFAULTS) - {k for k in user if k.startswith("_")}
        if unknown:
            print(f"Warning: unknown config keys ignored: {', '.join(sorted(unknown))}", file=sys.stderr)
        config.update({k: v for k, v in user.items() if k in DEFAULTS})
        base = os.path.dirname(os.path.abspath(path))
    return config, base


def load_panels(config: dict, base: str) -> tuple[list, int | None]:
    """Panels as [(ip, x, y)] from config['displays'] or the displays file."""
    displays, brightness = config["displays"], None
    if displays is None:
        displays_file = resolve(config["displays_file"], base)
        with open(displays_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        displays, brightness = data["displays"], data.get("brightness")
        log.info("Loaded %d panel(s) from %s", len(displays), displays_file)
    return [(d["ip"], d.get("x", 0), d.get("y", 0)) for d in displays], brightness


def main() -> None:
    parser = argparse.ArgumentParser(description="LED sign daemon")
    parser.add_argument("--config", "-c", help="Config file (default: daemon/config.json if it exists)")
    parser.add_argument("--host", help="Override listen address")
    parser.add_argument("--port", type=int, help="Override HTTP port")
    parser.add_argument("--virtual", metavar="WxH", help="No hardware; simulate a WxH display (e.g. 128x32)")
    args = parser.parse_args()

    config, base = load_config(args.config)
    logging.basicConfig(level=config["log_level"].upper(),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if args.virtual:
        w, h = (int(v) for v in args.virtual.lower().split("x"))
        transport = VirtualTransport(w, h, protocol=config["protocol"], gamma=config["gamma"])
        file_brightness = None
        log.info("Virtual %dx%d display (nothing is sent to hardware)", w, h)
    else:
        panels, file_brightness = load_panels(config, base)
        transport = UDPTransport(panels, port=config["udp_port"], sync=config["sync"],
                                 protocol=config["protocol"], gamma=config["gamma"],
                                 key=config["panel_key"], keepalive=config["keepalive"])
        log.info("Display %dx%d from %d panel(s)", transport.width, transport.height, len(panels))

    fonts = Fonts(config["font"])
    ctx = PluginContext(fonts=fonts, width=transport.width, height=transport.height)
    plugins = {}
    for name, cls in discover("plugins").items():
        try:
            plugins[name] = cls(ctx)
        except Exception:
            log.exception("Plugin %s failed to initialise", name)
    if not plugins:
        sys.exit("No plugins loaded")

    brightness = config["brightness"] if config["brightness"] is not None else (file_brightness or 128)
    engine = Engine(transport, plugins, fonts,
                    state_file=resolve(config["state_file"], base) if config["state_file"] else None,
                    fps=config["fps"], brightness=brightness, default_plugin=config["default_plugin"])
    engine.load_state()
    engine.start()

    app = create_app(engine, os.path.join(HERE, "web"), api_key=config["api_key"] or None)

    import uvicorn
    try:
        uvicorn.run(app, host=args.host or config["host"], port=args.port or config["port"],
                    log_level=config["log_level"].lower())
    finally:
        log.info("Shutting down")
        engine.stop()


if __name__ == "__main__":
    main()
