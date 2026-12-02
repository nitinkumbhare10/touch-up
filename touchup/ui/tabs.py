"""The four feature tabs."""

from __future__ import annotations

import os
import shlex
import subprocess
import tkinter.messagebox as mb

import customtkinter as ctk

from ..media import FFMPEG, format_time, list_fonts, make_subscribe_png, parse_time, probe
from ..models import Bgm, EndCard, Overlay, TextItem
from ..render import RenderWorker, build_render_command
from .dialogs import ask_open_file, ask_save_file
from .widgets import (
    ACCENT, AMBER, BORDER, CYAN, GREEN, MUTED, ORANGE, PANEL, PANEL_2, PURPLE, RED, TEXT,
    ColorEntry, ValueEntry, ValueSlider, card, caption, dot, title,
)

VIDEO_TYPES = [
    ("Video files", "*.mp4 *.mkv *.mov *.avi *.webm *.m4v *.flv *.wmv"),
    ("All files", "*.*"),
]
AUDIO_TYPES = [
    ("Audio files", "*.mp3 *.wav *.m4a *.aac *.ogg *.flac *.opus"),
    ("All files", "*.*"),
]
IMAGE_TYPES = [
    ("Images", "*.png *.jpg *.jpeg *.webp *.bmp"),
    ("All files", "*.*"),
]
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
END_TYPES = [
    ("Video or image", "*.mp4 *.mkv *.mov *.avi *.webm *.m4v *.flv *.wmv *.png *.jpg *.jpeg *.webp *.bmp"),
    ("All files", "*.*"),
]
FONT_TYPES = [
    ("Font files", "*.ttf *.otf *.ttc"),
    ("All files", "*.*"),
]


class BaseTab(ctk.CTkFrame):
    def __init__(self, master, app, heading: str, subtitle: str):
        super().__init__(master, fg_color="transparent")
        self.app = app
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=18, pady=(16, 10))
        title(head, heading, size=20)
        caption(head, subtitle, pady=(3, 0))
        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=18, pady=(0, 14))

    def _default_range(self, length: float = 4.0) -> tuple[float, float]:
        """A sensible starting range around the current playhead."""
        duration = max(0.0, self.app.project.media.duration)
        t = min(max(0.0, self.app.preview.t), duration)
        start = min(t, max(0.0, duration - length))
        end = min(duration, start + length) if duration > 0 else length
        return round(start, 2), round(max(end, start + 0.5), 2)


# ============================================================== Overlays ======
ANCHORS = {
    "Top-Left": (0.0, 0.0),
    "Top-Center": (0.5, 0.0),
    "Top-Right": (1.0, 0.0),
    "Center": (0.5, 0.5),
    "Bottom-Left": (0.0, 1.0),
    "Bottom-Center": (0.5, 1.0),
    "Bottom-Right": (1.0, 1.0),
}
ANCHOR_NAMES = list(ANCHORS) + ["Custom"]


def anchor_name(overlay) -> str:
    for name, (x, y) in ANCHORS.items():
        if abs(overlay.x - x) < 0.01 and abs(overlay.y - y) < 0.01:
            return name
    return "Custom"


def _check_media(path: str, parent, what: str, audio: bool = False) -> bool:
    """Reject empty/corrupt files at the picker instead of failing in ffmpeg."""
    size = os.path.getsize(path) if path and os.path.exists(path) else 0
    info = probe(path) if size > 0 else None
    if info is None:
        good = False
    elif audio:
        good = info.duration > 0 or info.has_audio
    else:
        good = info.width > 0
    if not good:
        reason = " (0 bytes)" if size == 0 else ""
        mb.showerror(
            f"{what} read nahi hui",
            f"{os.path.basename(path)}{reason} readable nahi hai.\n"
            "Doosri file choose karein.",
            parent=parent,
        )
    return good


class OverlaysTab(BaseTab):
    def __init__(self, master, app):
        super().__init__(master, app, "Overlays", "Channel logo, subscribe button ya green-screen animation — kisi bhi timestamp par, kisi bhi jagah.")
        self.cards: dict[str, dict] = {}

        bar = ctk.CTkFrame(self.body, fg_color="transparent")
        bar.pack(fill="x", pady=(0, 10))
        ctk.CTkButton(
            bar, text="+  Logo", width=92, height=36, corner_radius=10, fg_color=ACCENT,
            hover_color="#376fd4", font=ctk.CTkFont(size=12, weight="bold"),
            command=self.add_logo,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            bar, text="+  Subscribe", width=116, height=36, corner_radius=10, fg_color=RED,
            hover_color="#d92e4d", font=ctk.CTkFont(size=12, weight="bold"),
            command=self.add_subscribe,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            bar, text="+  Green Screen", width=136, height=36, corner_radius=10, fg_color=GREEN,
            hover_color="#1ba85a", text_color="#062112",
            font=ctk.CTkFont(size=12, weight="bold"), command=self.add_green,
        ).pack(side="left")
        caption(self.body, "Position preview me drag karke bhi badli ja sakti hai.", pady=(0, 6))

        self.scroller = ctk.CTkScrollableFrame(
            self.body, fg_color="transparent", label_text="Timeline overlays",
            label_font=ctk.CTkFont(size=11), label_text_color=MUTED,
        )
        self.scroller.pack(fill="both", expand=True)
        self.empty = ctk.CTkLabel(
            self.scroller, text="Abhi koi overlay nahi.\nUpar se Channel Logo, Subscribe ya Green Screen add karein.",
            font=ctk.CTkFont(size=13), text_color=MUTED, justify="center",
        )
        self.refresh()

    # ---------------------------------------------------------------- actions
    def _main_duration(self) -> float:
        return max(0.1, self.app.project.media.duration)

    def add_subscribe(self):
        if not self.app.project.has_media:
            mb.showwarning("Pehle video import karein", "Main video import karne ke baad overlay add karein.", parent=self)
            return
        start, end = self._default_range()
        index = len([o for o in self.app.project.overlays if o.kind == "subscribe"]) + 1
        path = os.path.join(self.app.temp_dir, f"subscribe_{index}_{os.getpid()}.png")
        make_subscribe_png(path, "SUBSCRIBE")
        overlay = Overlay(
            kind="subscribe", source=path, start=start, end=end,
            x=0.5, y=0.82, size=0.22, aspect=720 / 225,
        )
        self._add(overlay)

    def add_logo(self):
        if not self.app.project.has_media:
            mb.showwarning("Pehle video import karein", "Main video import karne ke baad logo add karein.", parent=self)
            return
        path = ask_open_file("Channel logo (PNG) choose karein", IMAGE_TYPES, parent=self)
        if not path or not _check_media(path, self, "Channel logo"):
            return
        info = probe(path)
        aspect = (info.width / info.height) if info.width and info.height else 1.0
        overlay = Overlay(
            kind="logo", source=path, full=True,
            start=0.0, end=self._main_duration(),
            x=1.0, y=0.0, size=0.12, aspect=aspect, label="Logo",
        )
        self._add(overlay)

    def add_green(self):
        if not self.app.project.has_media:
            mb.showwarning("Pehle video import karein", "Main video import karne ke baad overlay add karein.", parent=self)
            return
        path = ask_open_file("Green-screen video choose karein", VIDEO_TYPES, parent=self)
        if not path or not _check_media(path, self, "Green-screen video"):
            return
        info = probe(path)
        aspect = (info.width / info.height) if info.width and info.height else 16 / 9
        start, end = self._default_range(min(4.0, info.duration or 4.0))
        overlay = Overlay(
            kind="green", source=path, start=start, end=end,
            x=0.5, y=0.5, size=0.4, aspect=aspect,
            use_audio=info.has_audio,
        )
        self._add(overlay)

    def _add(self, overlay: Overlay):
        self.app.project.overlays.append(overlay)
        self.refresh()
        self.app.refresh_all()

    # ---------------------------------------------------------------- rebuild
    def refresh(self):
        for widget in list(self.scroller.winfo_children()):
            if widget is not self.empty:
                widget.destroy()
        self.cards.clear()
        overlays = self.app.project.overlays
        self.empty.pack_forget() if overlays else self.empty.pack(pady=40)
        for overlay in overlays:
            self._build_card(overlay)

    def on_overlay_moved(self, overlay_id: str):
        refs = self.cards.get(overlay_id)
        if not refs:
            return
        overlay = self.app.project.find_overlay(overlay_id)
        if not overlay:
            return
        refs["x"].set(overlay.x * 100)
        refs["y"].set(overlay.y * 100)
        if "anchor" in refs:
            refs["anchor"].set(anchor_name(overlay))

    def _build_card(self, overlay: Overlay):
        is_green = overlay.kind == "green"
        accent = {"subscribe": RED, "green": GREEN}.get(overlay.kind, ACCENT)
        f = card(self.scroller)
        f.pack(fill="x", padx=4, pady=6)
        f.grid_columnconfigure(0, weight=1)

        head = ctk.CTkFrame(f, fg_color="transparent")
        head.pack(fill="x", padx=12, pady=(10, 2))
        dot(head, accent, size=10)
        ctk.CTkLabel(
            head, text=overlay.title, font=ctk.CTkFont(size=13, weight="bold"), text_color=accent
        ).pack(side="left")
        switch = ctk.CTkSwitch(
            head, text="On", font=ctk.CTkFont(size=11), fg_color=PANEL_2,
            progress_color=accent, command=lambda: self._toggle(overlay, switch),
        )
        switch.select() if overlay.enabled else switch.deselect()
        switch.pack(side="right", padx=6)
        ctk.CTkButton(
            head, text="✕", width=28, height=24, corner_radius=7,
            fg_color="transparent", text_color=MUTED, hover_color="#3a1c25",
            font=ctk.CTkFont(size=13), command=lambda: self._delete(overlay),
        ).pack(side="right")

        refs: dict = {}
        self.cards[overlay.id] = refs

        # source
        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=3)
        src_label = ctk.CTkLabel(row, text="Video" if is_green else "Image", font=ctk.CTkFont(size=11), text_color=MUTED, width=48, anchor="w")
        src_label.pack(side="left")
        src_var = ctk.StringVar(value=os.path.basename(overlay.source) or "—")
        src_entry = ctk.CTkEntry(row, textvariable=src_var, state="readonly", height=28, font=ctk.CTkFont(size=11), fg_color=PANEL_2, border_color=BORDER)
        src_entry.pack(side="left", fill="x", expand=True, padx=4)
        ctk.CTkButton(
            row, text="Browse", width=66, height=26, corner_radius=7, fg_color=PANEL_2,
            font=ctk.CTkFont(size=10), command=lambda: self._browse_source(overlay, src_var),
        ).pack(side="left", padx=2)

        if overlay.kind == "subscribe":
            row = ctk.CTkFrame(f, fg_color="transparent")
            row.pack(fill="x", padx=12, pady=3)
            text_var = ctk.StringVar(value=overlay.label)
            ctk.CTkLabel(row, text="Text", font=ctk.CTkFont(size=11), text_color=MUTED, width=48, anchor="w").pack(side="left")
            e = ctk.CTkEntry(row, textvariable=text_var, width=130, height=28, font=ctk.CTkFont(size=11), fg_color=PANEL_2, border_color=BORDER)
            e.pack(side="left", padx=4)
            color_var = ctk.StringVar(value=overlay.color)
            ctk.CTkLabel(row, text="Color", font=ctk.CTkFont(size=11), text_color=MUTED).pack(side="left", padx=(6, 4))
            ctk.CTkEntry(row, textvariable=color_var, width=76, height=28, font=ctk.CTkFont(size=11), fg_color=PANEL_2, border_color=BORDER).pack(side="left", padx=2)
            ctk.CTkButton(
                row, text="Apply", width=58, height=26, corner_radius=7, fg_color=ACCENT,
                font=ctk.CTkFont(size=10),
                command=lambda: self._regen_button(overlay, text_var.get(), color_var.get(), src_var),
            ).pack(side="left", padx=4)

        # full video vs custom time range
        if not is_green:
            row = ctk.CTkFrame(f, fg_color="transparent")
            row.pack(fill="x", padx=12, pady=(3, 0))
            full_var = ctk.BooleanVar(value=overlay.full)
            refs["full"] = full_var
            ctk.CTkSwitch(
                row, text="Full video", variable=full_var, font=ctk.CTkFont(size=11),
                progress_color=accent,
                command=lambda: self._set_full(overlay, full_var.get(), refs),
            ).pack(side="left")
            caption(row, "  (off = custom time range)", side="left")

        # time range
        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=3)
        refs["start"] = ValueEntry(row, "Start", format_time(overlay.start), lambda v: self._set_time(overlay, "start", v, refs), width=84)
        refs["start"].pack(side="left")
        refs["end"] = ValueEntry(row, "End", format_time(overlay.end), lambda v: self._set_time(overlay, "end", v, refs), width=84)
        refs["end"].pack(side="left", padx=(8, 4))
        ctk.CTkButton(
            row, text="From", width=48, height=26, corner_radius=7, fg_color=PANEL_2,
            font=ctk.CTkFont(size=10), command=lambda: self._grab_time(overlay, "start", refs),
        ).pack(side="left", padx=2)
        ctk.CTkButton(
            row, text="To", width=40, height=26, corner_radius=7, fg_color=PANEL_2,
            font=ctk.CTkFont(size=10), command=lambda: self._grab_time(overlay, "end", refs),
        ).pack(side="left", padx=2)
        if overlay.full:
            for key in ("start", "end"):
                refs[key].entry.configure(state="disabled")

        # anchor preset
        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=3)
        ctk.CTkLabel(row, text="Anchor", font=ctk.CTkFont(size=11), text_color=MUTED, width=48, anchor="w").pack(side="left")
        menu = ctk.CTkOptionMenu(
            row, values=ANCHOR_NAMES, width=150, height=26, fg_color=PANEL_2,
            button_color=accent, font=ctk.CTkFont(size=11),
            command=lambda v: self._set_anchor(overlay, v, refs),
        )
        menu.set(anchor_name(overlay))
        menu.pack(side="left", padx=4)
        refs["anchor"] = menu

        # position
        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=3)
        refs["x"] = ValueSlider(row, "X %", overlay.x * 100, 0, 100, lambda v: self._set_pos(overlay, "x", v / 100), width=120, digits=0)
        refs["x"].pack(side="left")
        refs["y"] = ValueSlider(row, "Y %", overlay.y * 100, 0, 100, lambda v: self._set_pos(overlay, "y", v / 100), width=120, digits=0)
        refs["y"].pack(side="left", padx=6)

        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=3)
        low, high = (5, 50) if overlay.kind == "logo" else (5, 100)
        refs["size"] = ValueSlider(row, "Size %", overlay.size * 100, low, high, lambda v: self._set_pos(overlay, "size", v / 100), width=120, digits=0)
        refs["size"].pack(side="left")
        ValueSlider(row, "Fade", overlay.fade, 0, 1.5, lambda v: self._set_attr(overlay, "fade", v), width=120, digits=2).pack(side="left", padx=6)

        if is_green:
            row = ctk.CTkFrame(f, fg_color="transparent")
            row.pack(fill="x", padx=12, pady=(3, 4))
            ValueEntry(row, "Key", overlay.key_color, lambda v: self._set_attr(overlay, "key_color", v), width=76).pack(side="left")
            ValueSlider(row, "Similar", overlay.similarity, 0, 0.6, lambda v: self._set_attr(overlay, "similarity", v), width=100, digits=2).pack(side="left", padx=6)
            ValueSlider(row, "Blend", overlay.blend, 0, 0.5, lambda v: self._set_attr(overlay, "blend", v), width=90, digits=2).pack(side="left", padx=6)

            row = ctk.CTkFrame(f, fg_color="transparent")
            row.pack(fill="x", padx=12, pady=(0, 4))
            audio_var = ctk.BooleanVar(value=overlay.use_audio)
            ctk.CTkSwitch(
                row, text="Use clip audio / SFX", variable=audio_var, font=ctk.CTkFont(size=11),
                progress_color=accent,
                command=lambda: self._set_bool(overlay, "use_audio", audio_var),
            ).pack(side="left")
            ValueEntry(row, "Clip from", overlay.src_start, lambda v: self._set_attr(overlay, "src_start", parse_time(v, overlay.src_start)), width=76).pack(side="left", padx=(12, 0))

        caption(
            f,
            f"Active {format_time(0 if overlay.full else overlay.start)} → "
            f"{format_time(self._main_duration() if overlay.full else overlay.end)}"
            + ("  ·  Full video" if overlay.full else ""),
            padx=12, pady=(2, 10),
        )

    # ---------------------------------------------------------------- handlers
    def _toggle(self, overlay, switch):
        overlay.enabled = bool(switch.get())
        self.app.refresh_all()

    def _delete(self, overlay):
        self.app.project.overlays.remove(overlay)
        self.refresh()
        self.app.refresh_all()

    def _browse_source(self, overlay, var):
        types = VIDEO_TYPES if overlay.kind == "green" else IMAGE_TYPES
        path = ask_open_file("File choose karein", types, parent=self)
        if not path or not _check_media(path, self, overlay.title):
            return
        info = probe(path)
        overlay.source = path
        if info.width and info.height:
            overlay.aspect = info.width / info.height
        var.set(os.path.basename(path))
        self.refresh()
        self.app.refresh_all()

    def _regen_button(self, overlay, text, color, var):
        overlay.label = text or "SUBSCRIBE"
        overlay.color = color or "#FF0033"
        make_subscribe_png(overlay.source, overlay.label, overlay.color)
        var.set(os.path.basename(overlay.source))
        self.app.refresh_all()

    def _set_full(self, overlay, value, refs):
        overlay.full = bool(value)
        if overlay.full:
            overlay.start = 0.0
            overlay.end = self._main_duration()
            refs["start"].set(format_time(0))
            refs["end"].set(format_time(overlay.end))
        state = "disabled" if overlay.full else "normal"
        refs["start"].entry.configure(state=state)
        refs["end"].entry.configure(state=state)
        self.app.refresh_all()

    def _set_anchor(self, overlay, value, refs):
        if value in ANCHORS:
            overlay.x, overlay.y = ANCHORS[value]
            refs["x"].set(overlay.x * 100)
            refs["y"].set(overlay.y * 100)
            self.app.refresh_all()

    def _set_time(self, overlay, which, value, refs):
        seconds = parse_time(value, getattr(overlay, which))
        seconds = min(seconds, self._main_duration())
        setattr(overlay, which, round(seconds, 2))
        overlay.full = False
        if "full" in refs:
            refs["full"].set(False)
        self.app.refresh_all()

    def _grab_time(self, overlay, which, refs):
        overlay.full = False
        if "full" in refs:
            refs["full"].set(False)
        refs["start"].entry.configure(state="normal")
        refs["end"].entry.configure(state="normal")
        setattr(overlay, which, round(self.app.preview.t, 2))
        refs[which].set(format_time(getattr(overlay, which)))
        self.app.refresh_all()

    def _set_pos(self, overlay, attr, value):
        setattr(overlay, attr, round(value, 4))
        if "anchor" in self.cards.get(overlay.id, {}):
            self.cards[overlay.id]["anchor"].set(anchor_name(overlay))
        self.app.refresh_all()

    def _set_attr(self, overlay, attr, value):
        setattr(overlay, attr, value)
        self.app.refresh_all()

    def _set_bool(self, overlay, attr, var):
        setattr(overlay, attr, bool(var.get()))
        self.app.refresh_all()

# ==================================================================== Text ====
class TextTab(BaseTab):
    def __init__(self, master, app):
        super().__init__(
            master, app, "Text Overlays",
            "Kisi bhi time se kisi bhi time tak text — font, size, rang aur position aapki pasand se.",
        )
        self.cards: dict[str, dict] = {}
        self.fonts = list_fonts()
        self.font_names = [f["family"] for f in self.fonts] or ["DejaVu Sans"]
        self.font_names.append("Custom…")

        bar = ctk.CTkFrame(self.body, fg_color="transparent")
        bar.pack(fill="x", pady=(0, 8))
        ctk.CTkButton(
            bar, text="+  Add Text", height=36, corner_radius=10, fg_color=ORANGE,
            hover_color="#e58c2f", text_color="#241503",
            font=ctk.CTkFont(size=12, weight="bold"), command=self.add_text,
        ).pack(side="left")
        caption(bar, "  →  Preview me drag karke bhi position set karein.", side="left")
        self.summary = ctk.CTkLabel(bar, text="", font=ctk.CTkFont(size=10), text_color=MUTED)
        self.summary.pack(side="right")

        self.scroller = ctk.CTkScrollableFrame(
            self.body, fg_color="transparent", label_text="Timed text",
            label_font=ctk.CTkFont(size=11), label_text_color=MUTED,
        )
        self.scroller.pack(fill="both", expand=True)
        self.empty = ctk.CTkLabel(
            self.scroller,
            text="Abhi koi text nahi.\n'Add Text' dabayein — phir font, time aur position set karein.",
            font=ctk.CTkFont(size=13), text_color=MUTED, justify="center",
        )
        self.refresh()

    # ---------------------------------------------------------------- actions
    def add_text(self):
        if not self.app.project.has_media:
            mb.showwarning("Pehle video import karein", "Main video import karne ke baad text add karein.", parent=self)
            return
        start, end = self._default_range(3.0)
        default_font = next(
            (name for name in ("Inter", "Noto Sans", "Roboto", "Liberation Sans", "DejaVu Sans")
             if name in self.font_names),
            self.font_names[0] if self.font_names else "DejaVu Sans",
        )
        item = TextItem(
            text="YOUR TEXT", start=start, end=end, x=0.5, y=0.18,
            size=0.06, font=default_font, color="#FFFFFF", stroke=2, fade=0.25,
        )
        self.app.project.texts.append(item)
        self.refresh()
        self.app.refresh_all()

    def refresh(self):
        for widget in list(self.scroller.winfo_children()):
            if widget is not self.empty:
                widget.destroy()
        self.cards.clear()
        texts = self.app.project.texts
        self.empty.pack_forget() if texts else self.empty.pack(pady=40)
        for item in texts:
            self._build_card(item)
        self.refresh_summary()

    def refresh_summary(self):
        active = len([t for t in self.app.project.texts if t.enabled])
        self.summary.configure(text=f"{active} active  /  {len(self.app.project.texts)} total")

    def on_text_moved(self, text_id: str):
        refs = self.cards.get(text_id)
        if not refs:
            return
        item = self.app.project.find_text(text_id)
        if not item:
            return
        refs["x"].set(item.x * 100)
        refs["y"].set(item.y * 100)

    # ---------------------------------------------------------------- rebuild
    def _build_card(self, item: TextItem):
        f = card(self.scroller)
        f.pack(fill="x", padx=4, pady=6)
        f.grid_columnconfigure(0, weight=1)

        head = ctk.CTkFrame(f, fg_color="transparent")
        head.pack(fill="x", padx=12, pady=(10, 2))
        dot(head, ORANGE, size=10)
        ctk.CTkLabel(
            head, text="Text Overlay", font=ctk.CTkFont(size=13, weight="bold"), text_color=ORANGE
        ).pack(side="left")
        switch = ctk.CTkSwitch(
            head, text="On", font=ctk.CTkFont(size=11), fg_color=PANEL_2,
            progress_color=ORANGE, command=lambda: self._toggle(item, switch),
        )
        switch.select() if item.enabled else switch.deselect()
        switch.pack(side="right", padx=6)
        ctk.CTkButton(
            head, text="✕", width=28, height=24, corner_radius=7, fg_color="transparent",
            text_color=MUTED, hover_color="#3a1c25", font=ctk.CTkFont(size=13),
            command=lambda: self._delete(item),
        ).pack(side="right")

        refs: dict = {}
        self.cards[item.id] = refs

        # text content
        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=3)
        ctk.CTkLabel(row, text="Text", font=ctk.CTkFont(size=11), text_color=MUTED,
                     width=48, anchor="w").pack(side="left")
        text_var = ctk.StringVar(value=item.text)
        ctk.CTkEntry(
            row, textvariable=text_var, height=30, font=ctk.CTkFont(size=12),
            fg_color=PANEL_2, border_color=BORDER,
        ).pack(side="left", fill="x", expand=True, padx=4)
        text_var.trace_add("write", lambda *_: self._set_attr(item, "text", text_var.get()))

        # font family + custom file + bold
        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=3)
        ctk.CTkLabel(row, text="Font", font=ctk.CTkFont(size=11), text_color=MUTED,
                     width=48, anchor="w").pack(side="left")
        file_label = ctk.CTkLabel(
            row, text=os.path.basename(item.font_path) if item.font_path else "",
            font=ctk.CTkFont(size=10), text_color=MUTED, anchor="w",
        )
        menu = ctk.CTkOptionMenu(
            row, values=self.font_names, width=168, height=28, fg_color=PANEL_2,
            button_color=ORANGE, font=ctk.CTkFont(size=11),
            command=lambda v: self._choose_font(item, v, menu, file_label),
        )
        menu.set("Custom…" if item.font_path else
                 (item.font if item.font in self.font_names else self.font_names[0]))
        menu.pack(side="left", padx=4)
        file_label.pack(side="left", padx=2)
        ctk.CTkButton(
            row, text="Browse", width=66, height=26, corner_radius=7, fg_color=PANEL_2,
            font=ctk.CTkFont(size=10),
            command=lambda: self._browse_font(item, menu, file_label),
        ).pack(side="left", padx=2)
        bold_var = ctk.BooleanVar(value=item.bold)
        ctk.CTkSwitch(
            row, text="Bold", variable=bold_var, font=ctk.CTkFont(size=10),
            progress_color=ORANGE, command=lambda: self._set_bool(item, "bold", bold_var),
        ).pack(side="left", padx=6)

        # colour + outline + backing box
        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=3)
        ColorEntry(row, "Color", item.color, lambda v: self._set_attr(item, "color", v), width=88).pack(side="left")
        ValueSlider(
            row, "Stroke", item.stroke, 0, 8,
            lambda v: self._set_attr(item, "stroke", int(round(v))), width=100, digits=0,
        ).pack(side="left", padx=6)
        box_var = ctk.BooleanVar(value=item.box)
        ctk.CTkSwitch(
            row, text="Box", variable=box_var, font=ctk.CTkFont(size=10),
            progress_color=ORANGE, command=lambda: self._set_bool(item, "box", box_var),
        ).pack(side="left", padx=8)

        # time range
        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=3)
        refs["start"] = ValueEntry(row, "Start", format_time(item.start),
                                   lambda v: self._set_time(item, "start", v), width=84)
        refs["start"].pack(side="left")
        refs["end"] = ValueEntry(row, "End", format_time(item.end),
                                 lambda v: self._set_time(item, "end", v), width=84)
        refs["end"].pack(side="left", padx=(8, 4))
        ctk.CTkButton(row, text="From", width=48, height=26, corner_radius=7, fg_color=PANEL_2,
                      font=ctk.CTkFont(size=10), command=lambda: self._grab_time(item, "start", refs)).pack(side="left", padx=2)
        ctk.CTkButton(row, text="To", width=40, height=26, corner_radius=7, fg_color=PANEL_2,
                      font=ctk.CTkFont(size=10), command=lambda: self._grab_time(item, "end", refs)).pack(side="left", padx=2)

        # position + size + fade
        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=3)
        refs["x"] = ValueSlider(row, "X %", item.x * 100, 0, 100,
                                lambda v: self._set_pos(item, "x", v / 100), width=120, digits=0)
        refs["x"].pack(side="left")
        refs["y"] = ValueSlider(row, "Y %", item.y * 100, 0, 100,
                                lambda v: self._set_pos(item, "y", v / 100), width=120, digits=0)
        refs["y"].pack(side="left", padx=6)

        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=3)
        ValueSlider(row, "Size", item.size * 100, 2, 20,
                    lambda v: self._set_pos(item, "size", v / 100), width=120, digits=1).pack(side="left")
        ValueSlider(row, "Fade", item.fade, 0, 1.5,
                    lambda v: self._set_attr(item, "fade", v), width=120, digits=2).pack(side="left", padx=6)

        caption(
            f, f"Font: {os.path.basename(item.font_path) if item.font_path else item.font}"
               f"  ·  Active {format_time(item.start)} → {format_time(item.end)}",
            padx=12, pady=(2, 10),
        )

    # ---------------------------------------------------------------- handlers
    def _toggle(self, item, switch):
        item.enabled = bool(switch.get())
        self.app.refresh_all()
        self.refresh_summary()

    def _delete(self, item):
        self.app.project.texts.remove(item)
        self.refresh()
        self.app.refresh_all()

    def _choose_font(self, item, value, menu, label):
        if value == "Custom…":
            self._browse_font(item, menu, label)
            return
        item.font = value
        item.font_path = ""
        label.configure(text="")
        self.app.refresh_all()

    def _browse_font(self, item, menu, label):
        path = ask_open_file("Font file choose karein", FONT_TYPES, parent=self)
        if not path:
            if item.font_path:
                menu.set(item.font if item.font in self.font_names else "Custom…")
            return
        item.font_path = path
        item.font = "Custom"
        menu.set("Custom…")
        label.configure(text=os.path.basename(path))
        self.app.refresh_all()

    def _set_bool(self, item, attr, var):
        setattr(item, attr, bool(var.get()))
        self.app.refresh_all()

    def _set_attr(self, item, attr, value):
        setattr(item, attr, value)
        self.app.refresh_all()

    def _set_time(self, item, which, value):
        seconds = parse_time(value, getattr(item, which))
        duration = max(0.0, self.app.project.media.duration)
        if duration > 0:
            seconds = min(seconds, duration)
        setattr(item, which, round(seconds, 2))
        self.app.refresh_all()

    def _grab_time(self, item, which, refs):
        setattr(item, which, round(self.app.preview.t, 2))
        refs[which].set(format_time(getattr(item, which)))
        self.app.refresh_all()

    def _set_pos(self, item, attr, value):
        setattr(item, attr, round(value, 4))
        self.app.refresh_all()


# =============================================================== End card =====
class EndTab(BaseTab):
    def __init__(self, master, app):
        super().__init__(master, app, "End Card / Video Binding", "Video ya image ko end me append karein, ya video ke aakhri hisse par overlay karein.")
        self.scroller = ctk.CTkScrollableFrame(
            self.body, fg_color="transparent", label_text="End card settings",
            label_font=ctk.CTkFont(size=11), label_text_color=MUTED,
        )
        self.scroller.pack(fill="both", expand=True)
        self.card_frame = card(self.scroller)
        self.card_frame.pack(fill="x", padx=4, pady=4)
        self.card_frame.grid_columnconfigure(0, weight=1)

        top = ctk.CTkFrame(self.card_frame, fg_color="transparent")
        top.pack(fill="x", padx=14, pady=(14, 6))
        title(top, "End screen", size=14, color=CYAN)
        self.info = ctk.CTkLabel(top, text="No file selected", font=ctk.CTkFont(size=11), text_color=MUTED)
        self.info.pack(side="right")

        row = ctk.CTkFrame(self.card_frame, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=6)
        self.path_var = ctk.StringVar(value="")
        e = ctk.CTkEntry(row, textvariable=self.path_var, state="readonly", height=32, font=ctk.CTkFont(size=11), fg_color=PANEL_2, border_color=BORDER)
        e.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(row, text="Choose Media", width=120, height=32, corner_radius=9, fg_color=CYAN, text_color="#052027", font=ctk.CTkFont(size=11, weight="bold"), command=self.choose).pack(side="left")

        row = ctk.CTkFrame(self.card_frame, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=6)
        ctk.CTkLabel(row, text="Mode", font=ctk.CTkFont(size=11), text_color=MUTED, width=74, anchor="w").pack(side="left")
        self.mode_var = ctk.StringVar(value="Append after video")
        self.mode_menu = ctk.CTkOptionMenu(
            row, values=["Append after video", "Overlay at end"], width=160, height=28,
            fg_color=PANEL_2, button_color=CYAN, font=ctk.CTkFont(size=11),
            variable=self.mode_var, command=self._mode,
        )
        self.mode_menu.pack(side="left")

        row = ctk.CTkFrame(self.card_frame, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=6)
        self.duration_entry = ValueEntry(row, "Duration", 5, self._set_duration, width=84)
        self.duration_entry.pack(side="left")
        self.start_entry = ValueEntry(row, "Clip start", 0, self._set_start, width=84)
        self.start_entry.pack(side="left", padx=(8, 0))
        caption(row, "  (seconds / mm:ss)", side="left")

        row = ctk.CTkFrame(self.card_frame, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=(6, 14))
        self.enable_var = ctk.BooleanVar(value=False)
        ctk.CTkSwitch(row, text="Enable end card", variable=self.enable_var, font=ctk.CTkFont(size=12), progress_color=CYAN, command=self._toggle).pack(side="left")
        self.audio_var = ctk.BooleanVar(value=False)
        ctk.CTkSwitch(row, text="Use its audio", variable=self.audio_var, font=ctk.CTkFont(size=12), progress_color=ACCENT, command=self._audio).pack(side="left", padx=18)

        note = card(self.scroller)
        note.pack(fill="x", padx=4, pady=10)
        caption(note, "• Append: end screen main video ke baad judta hai (image ho to silent stereo audio bhi banti hai).\n"
                     "• Overlay at end: end screen video ke aakhri seconds par upar se dikhta hai.\n"
                     "• Video ko main video ke resolution/fps par scale + pad kiya jata hai.", padx=14, pady=12)

    def choose(self):
        path = ask_open_file("End screen choose karein", END_TYPES, parent=self)
        if not path or not _check_media(path, self, "End screen"):
            return
        info = probe(path)
        end = self.app.project.end
        end.path = path
        end.start = 0.0
        image = os.path.splitext(path)[1].lower() in IMAGE_SUFFIXES
        end.duration = 5.0 if image or info.duration <= 0 else min(info.duration, 10.0)
        end.enabled = True
        self.path_var.set(path)
        self.enable_var.set(True)
        self.audio_var.set(end.use_audio)
        self.start_entry.set(format_time(0))
        self.duration_entry.set(format_time(end.duration))
        self._show_info()
        self.app.refresh_all()

    def _show_info(self):
        end = self.app.project.end
        if not end.path:
            self.info.configure(text="No file selected")
            return
        info = probe(end.path)
        if not info.width:
            self.info.configure(text="File missing/corrupt")
            return
        image = os.path.splitext(end.path)[1].lower() in IMAGE_SUFFIXES
        self.info.configure(
            text=(f"Image · {info.width}x{info.height}" if image else
                  f"{info.width}x{info.height} · {format_time(info.duration)} · "
                  f"{'audio ✔' if info.has_audio else 'no audio'}")
        )

    def sync(self):
        end = self.app.project.end
        self.path_var.set(end.path)
        self.mode_var.set("Overlay at end" if end.mode == "overlay" else "Append after video")
        self.duration_entry.set(format_time(end.duration))
        self.start_entry.set(format_time(end.start))
        self.enable_var.set(end.enabled)
        self.audio_var.set(end.use_audio)
        self._show_info()

    def _mode(self, value):
        self.app.project.end.mode = "overlay" if value == "Overlay at end" else "append"
        self.app.refresh_all()

    def _set_duration(self, value):
        self.app.project.end.duration = max(0.1, parse_time(value, self.app.project.end.duration))
        self.app.refresh_all()

    def _set_start(self, value):
        self.app.project.end.start = parse_time(value, self.app.project.end.start)
        self.start_entry.set(format_time(self.app.project.end.start))
        self.app.refresh_all()

    def _toggle(self):
        self.app.project.end.enabled = bool(self.enable_var.get())
        self.app.refresh_all()

    def _audio(self):
        self.app.project.end.use_audio = bool(self.audio_var.get())
        self.app.refresh_all()


# ==================================================================== BGM =====
class BgmTab(BaseTab):
    def __init__(self, master, app):
        super().__init__(master, app, "Background Music", "Loop me BGM lagayein — full video ya custom range, volume, fades aur ducking ke saath.")
        self.scroller = ctk.CTkScrollableFrame(
            self.body, fg_color="transparent", label_text="Music settings",
            label_font=ctk.CTkFont(size=11), label_text_color=MUTED,
        )
        self.scroller.pack(fill="both", expand=True)
        f = card(self.scroller)
        f.pack(fill="x", padx=4, pady=4)

        top = ctk.CTkFrame(f, fg_color="transparent")
        top.pack(fill="x", padx=14, pady=(14, 6))
        title(top, "Music file", size=14, color=PURPLE)
        self.info = ctk.CTkLabel(top, text="No audio selected", font=ctk.CTkFont(size=11), text_color=MUTED)
        self.info.pack(side="right")

        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=6)
        self.path_var = ctk.StringVar(value="")
        e = ctk.CTkEntry(row, textvariable=self.path_var, state="readonly", height=32, font=ctk.CTkFont(size=11), fg_color=PANEL_2, border_color=BORDER)
        e.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(row, text="Choose Audio", width=120, height=32, corner_radius=9, fg_color=PURPLE, text_color="#1c0b2b", font=ctk.CTkFont(size=11, weight="bold"), command=self.choose).pack(side="left")

        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=6)
        self.enable_var = ctk.BooleanVar(value=False)
        ctk.CTkSwitch(row, text="Enable BGM", variable=self.enable_var, font=ctk.CTkFont(size=12), progress_color=PURPLE, command=self._toggle).pack(side="left")
        self.loop_var = ctk.BooleanVar(value=True)
        ctk.CTkSwitch(row, text="Loop", variable=self.loop_var, font=ctk.CTkFont(size=12), progress_color=ACCENT, command=self._loop).pack(side="left", padx=18)

        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=6)
        self.full_var = ctk.BooleanVar(value=False)
        ctk.CTkSwitch(row, text="Full video", variable=self.full_var, font=ctk.CTkFont(size=12), progress_color=PURPLE, command=self._full).pack(side="left")
        ctk.CTkLabel(row, text="Mix", font=ctk.CTkFont(size=11), text_color=MUTED).pack(side="left", padx=(18, 4))
        self.mix_var = ctk.StringVar(value="Fixed level")
        ctk.CTkOptionMenu(
            row, values=["Fixed level", "Audio ducking"], width=150, height=28,
            fg_color=PANEL_2, button_color=PURPLE, font=ctk.CTkFont(size=11),
            variable=self.mix_var, command=self._mix,
        ).pack(side="left")

        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=8)
        self.src_entry = ValueEntry(row, "Music from", 0, self._set_src, width=84)
        self.src_entry.pack(side="left")
        caption(row, "  (music file ke andar ka offset)", side="left")

        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=(0, 8))
        self.timeline_entry = ValueEntry(row, "Start at", 0, self._set_timeline, width=84)
        self.timeline_entry.pack(side="left")
        self.end_entry = ValueEntry(row, "End at", format_time(10), self._set_end, width=84)
        self.end_entry.pack(side="left", padx=(8, 0))

        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=8)
        self.volume_slider = ValueSlider(row, "Volume", 0.5, 0, 2, self._set_volume, width=170, digits=2)
        self.volume_slider.pack(side="left")
        self.fade_in_slider = ValueSlider(row, "Fade in", 0.5, 0, 5, self._set_fade_in, width=140, digits=2)
        self.fade_in_slider.pack(side="left", padx=10)
        self.fade_out_slider = ValueSlider(row, "Fade out", 0.8, 0, 5, self._set_fade_out, width=140, digits=2)
        self.fade_out_slider.pack(side="left")

        caption(f, "Loop on hone par music file apne aap repeat hoga.\n"
                   "Ducking: original awaaz aate hi BGM apne aap neeche ho jata hai (sidechain compression).", padx=14, pady=(4, 14))

        row = ctk.CTkFrame(self.scroller, fg_color="transparent")
        row.pack(fill="x", padx=4, pady=10)
        ctk.CTkButton(row, text="▶ Preview BGM", height=32, corner_radius=9, fg_color=PANEL_2, font=ctk.CTkFont(size=11), command=self.preview_audio).pack(side="left")
        ctk.CTkButton(row, text="■ Stop", height=32, corner_radius=9, fg_color="transparent", text_color=MUTED, font=ctk.CTkFont(size=11), command=self.stop_audio).pack(side="left", padx=8)
        self._player = None

    def _main_duration(self) -> float:
        return max(0.1, self.app.project.media.duration)

    def choose(self):
        path = ask_open_file("BGM audio choose karein", AUDIO_TYPES, parent=self)
        if not path or not _check_media(path, self, "BGM audio", audio=True):
            return
        info = probe(path)
        bgm = self.app.project.bgm
        bgm.path = path
        bgm.enabled = True
        self.path_var.set(path)
        self.enable_var.set(True)
        bgm.duration = min(10.0, info.duration or 10.0)
        self._sync_end()
        self._show_info()
        self.app.refresh_all()

    def _show_info(self):
        bgm = self.app.project.bgm
        if not bgm.path:
            self.info.configure(text="No audio selected")
            return
        info = probe(bgm.path)
        self.info.configure(
            text=(f"Audio · {format_time(info.duration)}"
                  if (info.duration > 0 or info.has_audio) else "File missing/corrupt")
        )

    def sync(self):
        bgm = self.app.project.bgm
        self.path_var.set(bgm.path)
        self.enable_var.set(bgm.enabled)
        self.loop_var.set(bgm.loop)
        self.full_var.set(bgm.full)
        self.mix_var.set("Audio ducking" if bgm.ducking else "Fixed level")
        self.src_entry.set(format_time(bgm.src_start))
        self.timeline_entry.set(format_time(bgm.timeline_start))
        self._sync_end()
        self.volume_slider.set(bgm.volume)
        self.fade_in_slider.set(bgm.fade_in)
        self.fade_out_slider.set(bgm.fade_out)
        state = "disabled" if bgm.full else "normal"
        self.timeline_entry.entry.configure(state=state)
        self.end_entry.entry.configure(state=state)
        self._show_info()

    def _toggle(self):
        self.app.project.bgm.enabled = bool(self.enable_var.get())
        self.app.refresh_all()

    def _loop(self):
        self.app.project.bgm.loop = bool(self.loop_var.get())

    def _sync_end(self):
        bgm = self.app.project.bgm
        self.end_entry.set(format_time(bgm.timeline_start + bgm.duration))

    def _full(self):
        bgm = self.app.project.bgm
        bgm.full = bool(self.full_var.get())
        if bgm.full:
            bgm.timeline_start = 0.0
            bgm.duration = self._main_duration()
            self.timeline_entry.set(format_time(0))
            self._sync_end()
        state = "disabled" if bgm.full else "normal"
        self.timeline_entry.entry.configure(state=state)
        self.end_entry.entry.configure(state=state)
        self.app.refresh_all()

    def _mix(self, value):
        self.app.project.bgm.ducking = value == "Audio ducking"
        self.app.refresh_all()

    def _set_src(self, value):
        self.app.project.bgm.src_start = parse_time(value, self.app.project.bgm.src_start)
        self.app.refresh_all()

    def _set_timeline(self, value):
        bgm = self.app.project.bgm
        bgm.full = False
        self.full_var.set(False)
        self.timeline_entry.entry.configure(state="normal")
        self.end_entry.entry.configure(state="normal")
        bgm.timeline_start = min(parse_time(value, bgm.timeline_start), self._main_duration())
        bgm.duration = min(bgm.duration, max(0.1, self._main_duration() - bgm.timeline_start))
        self._sync_end()
        self.app.refresh_all()

    def _set_end(self, value):
        bgm = self.app.project.bgm
        bgm.full = False
        self.full_var.set(False)
        self.end_entry.entry.configure(state="normal")
        self.timeline_entry.entry.configure(state="normal")
        end = min(parse_time(value, bgm.timeline_start + bgm.duration), self._main_duration())
        bgm.duration = max(0.1, end - bgm.timeline_start)
        self.app.refresh_all()

    def _set_volume(self, value):
        self.app.project.bgm.volume = value

    def _set_fade_in(self, value):
        self.app.project.bgm.fade_in = value

    def _set_fade_out(self, value):
        self.app.project.bgm.fade_out = value

    def preview_audio(self):
        bgm = self.app.project.bgm
        if not bgm.path:
            mb.showwarning("Audio nahi", "Pehle audio file choose karein.", parent=self)
            return
        self.stop_audio()
        try:
            self._player = subprocess.Popen(
                [FFMPEG, "-v", "error", "-ss", f"{bgm.src_start:.2f}", "-i", bgm.path,
                 "-t", "8", "-af", f"volume={bgm.volume:.2f}", "-f", "alsa", "default"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except Exception as exc:
            mb.showerror("Preview fail", str(exc), parent=self)

    def stop_audio(self):
        if self._player and self._player.poll() is None:
            self._player.terminate()
        self._player = None


# ================================================================== Export =====
class ExportTab(BaseTab):
    def __init__(self, master, app):
        super().__init__(master, app, "Export Video", "Sab settings ready? Render karein aur final MP4 save karein.")
        self.scroller = ctk.CTkScrollableFrame(
            self.body, fg_color="transparent", label_text="Render settings",
            label_font=ctk.CTkFont(size=11), label_text_color=MUTED,
        )
        self.scroller.pack(fill="both", expand=True)
        f = card(self.scroller)
        f.pack(fill="x", padx=4, pady=4)

        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=(14, 6))
        ctk.CTkLabel(row, text="Output file", font=ctk.CTkFont(size=11), text_color=MUTED, width=90, anchor="w").pack(side="left")
        self.output_var = ctk.StringVar(value="")
        e = ctk.CTkEntry(row, textvariable=self.output_var, height=32, font=ctk.CTkFont(size=11), fg_color=PANEL_2, border_color=BORDER, placeholder_text="~/Videos/touchup_output.mp4")
        e.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(row, text="Browse", width=72, height=32, corner_radius=8, fg_color=PANEL_2, font=ctk.CTkFont(size=11), command=self.browse_output).pack(side="left")

        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=6)
        ctk.CTkLabel(row, text="Quality", font=ctk.CTkFont(size=11), text_color=MUTED, width=90, anchor="w").pack(side="left")
        self.quality = ctk.CTkOptionMenu(row, values=["Fast", "Balanced", "High"], width=130, height=30, fg_color=PANEL_2, button_color=ACCENT, font=ctk.CTkFont(size=11))
        self.quality.set("Balanced")
        self.quality.pack(side="left")
        self.summary = ctk.CTkLabel(row, text="", font=ctk.CTkFont(size=11), text_color=MUTED)
        self.summary.pack(side="right")

        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=(10, 6))
        self.render_btn = ctk.CTkButton(row, text="Render Video", height=40, corner_radius=10, fg_color=ACCENT, hover_color="#376fd4", font=ctk.CTkFont(size=13, weight="bold"), command=self.render)
        self.render_btn.pack(side="left", fill="x", expand=True)
        self.cancel_btn = ctk.CTkButton(row, text="Cancel", width=86, height=40, corner_radius=10, fg_color="#3a2029", text_color="#ff9aab", font=ctk.CTkFont(size=12), state="disabled", command=self.cancel)
        self.cancel_btn.pack(side="left", padx=(8, 0))

        self.progress = ctk.CTkProgressBar(f, height=10, corner_radius=5, progress_color=ACCENT)
        self.progress.set(0)
        self.progress.pack(fill="x", padx=14, pady=10)
        self.status = ctk.CTkLabel(f, text="Ready.", font=ctk.CTkFont(size=11), text_color=MUTED, anchor="w")
        self.status.pack(fill="x", padx=14)

        log_frame = card(self.scroller)
        log_frame.pack(fill="x", padx=4, pady=10)
        title(log_frame, "Render log", size=13)
        self.log = ctk.CTkTextbox(log_frame, height=150, font=ctk.CTkFont(family="DejaVu Sans Mono", size=10), fg_color="#080c12", text_color="#9fb3c8", border_color=BORDER, border_width=1)
        self.log.pack(fill="both", expand=True, padx=12, pady=(8, 12))
        self.log.insert("1.0", "Waiting for render…\n")
        self.log.configure(state="disabled")

        ctk.CTkButton(self.scroller, text="Open output folder", height=32, corner_radius=9, fg_color=PANEL_2, font=ctk.CTkFont(size=11), command=self.open_folder).pack(anchor="w", padx=4)
        self.worker = None
        self._poll_id = None

    def browse_output(self):
        current = self.output_var.get().strip()
        path = ask_save_file(
            "Output save karein", ".mp4",
            [("MP4", "*.mp4"), ("All files", "*.*")],
            initialfile=current if os.path.isabs(current) else "", parent=self,
        )
        if path:
            self.output_var.set(path)

    def _write(self, text: str):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def render(self):
        if self.worker and self.worker.is_alive():
            return
        project = self.app.project
        if not project.has_media:
            mb.showwarning("Video nahi", "Pehle main video import karein.", parent=self)
            return
        output = self.output_var.get().strip() or os.path.expanduser("~/Videos/touchup_output.mp4")
        self.output_var.set(output)
        try:
            result = build_render_command(project, output, self.quality.get())
        except Exception as exc:
            self._write("✖ " + str(exc))
            mb.showerror("Render error", str(exc), parent=self)
            return

        self._write("$ " + " ".join(shlex.quote(part) for part in result.cmd))
        self._write("Duration: " + format_time(result.duration) + "  |  Overlays: " + str(len([o for o in project.overlays if o.enabled])))
        self._logged = False
        self.progress.set(0)
        self.status.configure(text="Rendering…", text_color=AMBER)
        self.render_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")

        # Callbacks stay side-effect free: Tk may only be touched from the GUI thread.
        self.worker = RenderWorker(
            result.cmd, result.duration,
            lambda p: None,
            lambda: None,
            lambda e: None,
        )
        self.worker.start()
        self._poll()

    def _poll(self):
        worker = self.worker
        if worker is None:
            return
        self.progress.set(worker.progress)
        self.status.configure(text=f"Rendering…  {int(worker.progress * 100)}%", text_color=AMBER)
        if worker.is_alive():
            self._poll_id = self.after(150, self._poll)
            return
        if not self._logged:
            self._logged = True
            if worker.error:
                self._write("✖ ffmpeg failed")
                for line in worker.error.strip().splitlines():
                    self._write("  " + line)
            elif worker.cancelled:
                self._write("Render cancelled.")
            else:
                self._write("✔ Render complete: " + (self.output_var.get() or ""))
        self.render_btn.configure(state="normal")
        self.cancel_btn.configure(state="disabled")
        if worker.error:
            self.progress.set(0)
            self.status.configure(text="Render failed — check log", text_color=RED)
        elif not worker.cancelled:
            self.progress.set(1.0)
            self.status.configure(text="Done ✔", text_color=GREEN)
            mb.showinfo("Render complete", "Video ready:\n" + (self.output_var.get() or ""), parent=self)
        else:
            self.status.configure(text="Cancelled", text_color=MUTED)

    def cancel(self):
        if self.worker:
            self.worker.cancel()
            self._write("Render cancelled.")

    def open_folder(self):
        path = os.path.dirname(self.output_var.get()) or os.path.expanduser("~/Videos")
        if os.path.isdir(path):
            subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            mb.showinfo("Folder nahi mila", path, parent=self)

    def refresh_summary(self):
        p = self.app.project
        if not p.has_media:
            self.summary.configure(text="")
            return
        parts = [f"{p.media.width}x{p.media.height}", format_time(p.total_duration)]
        if any(o.enabled for o in p.overlays):
            parts.append(f"{len([o for o in p.overlays if o.enabled])} overlays")
        if any(t.enabled for t in p.texts):
            parts.append(f"{len([t for t in p.texts if t.enabled])} texts")
        if p.end.enabled and p.end.path:
            parts.append("end card")
        if p.bgm.enabled and p.bgm.path:
            parts.append("bgm")
        self.summary.configure(text="  ·  ".join(parts))
