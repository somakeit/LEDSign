"""HTTP API and web UI (FastAPI). Interactive docs are served at /docs."""

from __future__ import annotations

import io
import os
import secrets
from typing import Any, Dict, List, Literal, Optional, Union

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field
from PIL import Image

from .engine import Engine

Color = Union[str, List[int]]
COLOR_HELP = 'A colour: "#ff8000", "#f80", "orange", "255,128,0" or [255, 128, 0]. Snapped to the nearest colour the panels can show.'


class BrightnessIn(BaseModel):
    value: int = Field(..., ge=0, le=255, description="Panel brightness 0-255")


class ProtocolIn(BaseModel):
    protocol: Literal["L5", "L6"] = Field(..., description="L5: 5 levels per channel, works with any firmware. L6: 32 levels, needs the BCM firmware")


class TestStripIn(BaseModel):
    enabled: bool = Field(..., description="Show red/green/blue/white gradient ramps on the bottom row of every panel")


class BorderIn(BaseModel):
    enabled: Optional[bool] = Field(None, description="Show the border")
    color: Optional[Color] = Field(None, description=COLOR_HELP)
    width: Optional[int] = Field(None, ge=1, le=4, description="Border thickness in LEDs")


class PluginIn(BaseModel):
    name: str = Field(..., description="Plugin id, e.g. 'worldclock'")
    params: Dict[str, Any] = Field(default_factory=dict, description="Parameters to set before activating")


class MessageIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)
    color: Color = Field("#ffffff", description=COLOR_HELP)
    background: Color = Field("#000000", description=COLOR_HELP)
    duration: float = Field(10, gt=0, le=86400, description="Seconds to show the message")
    speed: float = Field(30, gt=0, le=500, description="Scroll speed in pixels/second (only used if the text is too wide)")
    interrupt: bool = Field(False, description="Replace the current message and queue instead of waiting")


def create_app(engine: Engine, web_dir: str, api_key: Optional[str] = None) -> FastAPI:
    app = FastAPI(title="LED Sign Daemon", version="1.0",
                  description="Control the LED sign: border, plugins, messages and brightness.")

    @app.middleware("http")
    async def check_key(request: Request, call_next):
        if api_key and request.url.path.startswith("/api/"):
            given = request.headers.get("x-api-key") or request.query_params.get("key") or ""
            if not secrets.compare_digest(given, api_key):
                return JSONResponse({"detail": "Invalid or missing API key"}, status_code=401)
        return await call_next(request)

    def bad_request(e: Exception):
        raise HTTPException(status_code=400, detail=str(e).strip("'\""))

    # ----- web UI -------------------------------------------------------------

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(os.path.join(web_dir, "index.html"))

    # ----- state --------------------------------------------------------------

    @app.get("/api/state", summary="Everything at once: display size, brightness, border, active plugin, messages")
    def get_state():
        return engine.describe()

    @app.get("/api/frame.png", summary="The current frame as a PNG (as the panels show it)")
    def get_frame(scale: int = Query(1, ge=1, le=20)):
        img = engine.preview()
        if scale > 1:
            img = img.resize((img.width * scale, img.height * scale), Image.Resampling.NEAREST)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return Response(buf.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})

    # ----- brightness ---------------------------------------------------------

    @app.post("/api/brightness", summary="Set panel brightness (0-255)")
    def set_brightness(body: BrightnessIn):
        engine.set_brightness(body.value)
        return {"brightness": engine.brightness}

    # ----- test strip ---------------------------------------------------------

    @app.post("/api/test-strip", summary="Turn the gradient test strip on the bottom row of each panel on or off")
    def set_test_strip(body: TestStripIn):
        engine.set_test_strip(body.enabled)
        return {"test_strip": engine.test_strip}

    # ----- protocol -----------------------------------------------------------

    @app.post("/api/protocol", summary="Choose the frame format sent to the panels (L5 or L6)")
    def set_protocol(body: ProtocolIn):
        engine.set_protocol(body.protocol)
        return {"protocol": engine.transport.protocol}

    # ----- border -------------------------------------------------------------

    @app.get("/api/border", summary="Get the border (outer ring) settings")
    def get_border():
        return engine.describe()["border"]

    @app.post("/api/border", summary="Change the border; omitted fields are left as they are")
    def set_border(body: BorderIn):
        try:
            return engine.set_border(body.enabled, body.color, body.width)
        except ValueError as e:
            bad_request(e)

    # ----- plugins ------------------------------------------------------------

    @app.get("/api/plugins", summary="List plugins with their parameter schema and current values")
    def list_plugins():
        with engine.lock:
            return [dict(p.describe(), active=(n == engine.active)) for n, p in engine.plugins.items()]

    @app.get("/api/plugins/{name}", summary="One plugin's schema and current values")
    def get_plugin(name: str):
        with engine.lock:
            if name not in engine.plugins:
                raise HTTPException(404, f"No plugin named {name!r}")
            return dict(engine.plugins[name].describe(), active=(name == engine.active))

    @app.post("/api/plugin", summary="Make a plugin active, optionally setting parameters")
    def set_plugin(body: PluginIn):
        try:
            engine.set_plugin(body.name, body.params)
        except KeyError:
            raise HTTPException(404, f"No plugin named {body.name!r}")
        except ValueError as e:
            bad_request(e)
        return get_plugin(body.name)

    @app.post("/api/plugins/{name}/params", summary="Update some parameters of a plugin (active or not)")
    def set_plugin_params(name: str, params: Dict[str, Any] = Body(..., examples=[{"seconds_per_zone": 8}])):
        try:
            engine.update_plugin_params(name, params)
        except KeyError:
            raise HTTPException(404, f"No plugin named {name!r}")
        except ValueError as e:
            bad_request(e)
        return get_plugin(name)

    # ----- messages -----------------------------------------------------------

    @app.post("/api/message", summary="Show a message (queued behind any current message unless interrupt=true)")
    def post_message(body: MessageIn):
        try:
            return engine.post_message(body.text, body.color, body.background,
                                       body.duration, body.speed, body.interrupt)
        except ValueError as e:
            bad_request(e)

    @app.get("/api/message", summary="The current message and the queue")
    def get_messages():
        return engine.describe()["messages"]

    @app.delete("/api/message", summary="Remove the current message and everything queued")
    def clear_messages():
        engine.clear_messages()
        return {"cleared": True}

    return app
