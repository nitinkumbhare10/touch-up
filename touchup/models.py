"""Data model for a TouchUp project."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import List


def new_id() -> str:
    return uuid.uuid4().hex[:8]


@dataclass
class MediaInfo:
    path: str = ""
    width: int = 0
    height: int = 0
    duration: float = 0.0
    fps: float = 30.0
    has_audio: bool = False
    audio_duration: float = 0.0

    @property
    def aspect(self) -> float:
        return self.width / max(1, self.height) if self.width else 16 / 9


@dataclass
class Overlay:
    """A subscribe button or a green-screen clip placed on the timeline."""

    id: str = field(default_factory=new_id)
    kind: str = "subscribe"  # "subscribe" | "green"
    source: str = ""
    start: float = 0.0
    end: float = 5.0
    x: float = 0.5  # centre position, fraction of frame width
    y: float = 0.85  # centre position, fraction of frame height
    size: float = 0.18  # width as a fraction of frame width
    aspect: float = 3.2  # source width / height
    label: str = "SUBSCRIBE"
    fade: float = 0.25
    enabled: bool = True

    # green-screen only
    key_color: str = "#00FF00"
    similarity: float = 0.22
    blend: float = 0.08
    src_start: float = 0.0  # offset inside the overlay clip

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)

    @property
    def title(self) -> str:
        return "Subscribe Button" if self.kind == "subscribe" else "Green Screen"


@dataclass
class TextItem:
    """A timed piece of text drawn anywhere on the frame."""

    id: str = field(default_factory=new_id)
    text: str = "YOUR TEXT"
    start: float = 0.0
    end: float = 5.0
    x: float = 0.5  # centre position, fraction of frame width
    y: float = 0.18  # centre position, fraction of frame height
    size: float = 0.06  # font height as a fraction of frame height
    font: str = "DejaVu Sans"  # family name, or "Custom"
    font_path: str = ""  # explicit font file (browse), overrides family
    bold: bool = False
    color: str = "#FFFFFF"
    stroke: int = 2  # outline width in pixels
    box: bool = False  # translucent backing box
    fade: float = 0.25
    enabled: bool = True

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


@dataclass
class EndCard:
    """A video appended at the very end of the main video."""

    path: str = ""
    start: float = 0.0  # trim start inside the end-card clip
    end: float = 0.0  # trim end inside the end-card clip
    use_audio: bool = False
    enabled: bool = False

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


@dataclass
class Bgm:
    """Background music mixed under the video."""

    path: str = ""
    loop: bool = True
    src_start: float = 0.0  # where to start inside the music file
    timeline_start: float = 0.0  # where it enters on the video timeline
    duration: float = 10.0  # how long it plays
    volume: float = 0.5
    fade_in: float = 0.5
    fade_out: float = 0.8
    enabled: bool = False


@dataclass
class Project:
    media: MediaInfo = field(default_factory=MediaInfo)
    overlays: List[Overlay] = field(default_factory=list)
    texts: List[TextItem] = field(default_factory=list)
    end: EndCard = field(default_factory=EndCard)
    bgm: Bgm = field(default_factory=Bgm)

    @property
    def has_media(self) -> bool:
        return bool(self.media.path)

    @property
    def total_duration(self) -> float:
        extra = self.end.duration if (self.end.enabled and self.end.path) else 0.0
        return self.media.duration + extra

    def find_overlay(self, overlay_id: str):
        for overlay in self.overlays:
            if overlay.id == overlay_id:
                return overlay
        return None

    def find_text(self, text_id: str):
        for item in self.texts:
            if item.id == text_id:
                return item
        return None
