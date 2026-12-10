"""Finds Plugin subclasses in the plugins package."""

from __future__ import annotations

import importlib
import inspect
import logging
import pkgutil
from typing import Dict, Type

from .plugin import Plugin

log = logging.getLogger(__name__)


def discover(package: str = "plugins") -> Dict[str, Type[Plugin]]:
    """Import every module in `package` (skipping names starting with "_")
    and collect the Plugin subclasses defined in them, keyed by name."""
    found: Dict[str, Type[Plugin]] = {}
    pkg = importlib.import_module(package)
    for info in sorted(pkgutil.iter_modules(pkg.__path__), key=lambda i: i.name):
        if info.name.startswith("_"):
            continue
        modname = f"{package}.{info.name}"
        try:
            module = importlib.import_module(modname)
        except Exception:
            log.exception("Failed to load plugin module %s", modname)
            continue
        for obj in vars(module).values():
            if (inspect.isclass(obj) and issubclass(obj, Plugin) and obj is not Plugin
                    and obj.__module__ == modname and obj.name):
                if obj.name in found:
                    log.error("Duplicate plugin name %r in %s, ignoring", obj.name, modname)
                    continue
                found[obj.name] = obj
                log.info("Loaded plugin %s (%s)", obj.name, modname)
    return found
