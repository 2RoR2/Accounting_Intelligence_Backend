"""Agent routes, found by folder (plan 9.2, AG-04): every module here that defines ``register(router, handlers)`` is
imported and registered, in name order. AG-04 adds ``actions.py``; AG-05 adds ``policy.py``.
"""
from __future__ import annotations

import importlib
import pkgutil


def register(router, handlers):
    for info in sorted(pkgutil.iter_modules(__path__), key=lambda info: info.name):
        if info.name.startswith("_"):
            continue
        module = importlib.import_module(f"{__name__}.{info.name}")
        if callable(getattr(module, "register", None)):
            module.register(router, handlers)
