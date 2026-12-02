"""Save/load every project setting except the main video, as a JSON template."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, fields

from .media import make_subscribe_png
from .models import Bgm, EndCard, Overlay, TextItem

TEMPLATE_VERSION = 1
APP_MARKER = "TouchUp Studio"


def _pick(cls, data: dict):
    """Rebuild a dataclass, ignoring fields an older/newer template lacks."""
    names = {field.name for field in fields(cls)}
    return cls(**{key: value for key, value in (data or {}).items() if key in names})


def save_template(path: str, project) -> str:
    payload = {
        "app": APP_MARKER,
        "version": TEMPLATE_VERSION,
        "overlays": [asdict(overlay) for overlay in project.overlays],
        "texts": [asdict(item) for item in project.texts],
        "end": asdict(project.end),
        "bgm": asdict(project.bgm),
    }
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
    return path


def _is_generated_subscribe(overlay: Overlay, temp_dir: str) -> bool:
    source = os.path.abspath(overlay.source or "")
    return (
        os.path.dirname(source) == os.path.abspath(temp_dir)
        and os.path.basename(source).startswith("subscribe_")
    )


def load_template(path: str, temp_dir: str):
    """Return (overlays, texts, end, bgm) from a template file."""
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict) or data.get("app") != APP_MARKER:
        raise ValueError("Ye TouchUp template file nahi lagti.")

    overlays = []
    for raw in data.get("overlays", []):
        overlay = _pick(Overlay, raw)
        # Generated button art lives in /tmp and may be gone next session.
        if overlay.kind == "subscribe" and _is_generated_subscribe(overlay, temp_dir):
            overlay.source = os.path.join(
                temp_dir, f"subscribe_{overlay.id}_{os.getpid()}.png"
            )
            make_subscribe_png(overlay.source, overlay.label, overlay.color)
        overlays.append(overlay)

    return (
        overlays,
        [_pick(TextItem, raw) for raw in data.get("texts", [])],
        _pick(EndCard, data.get("end", {})),
        _pick(Bgm, data.get("bgm", {})),
    )
