"""Small styled helpers used by every tab."""

from __future__ import annotations

import customtkinter as ctk

BG = "#0b0f16"
PANEL = "#141b26"
PANEL_2 = "#1b2432"
BORDER = "#2a3646"
TEXT = "#e8eef7"
MUTED = "#8c9bad"
ACCENT = "#4c8dff"
RED = "#ff4767"
GREEN = "#2fd673"
PURPLE = "#b46cff"
CYAN = "#22d3ee"
AMBER = "#fbbf24"
ORANGE = "#ff9f43"


def title(parent, text: str, size: int = 18, color: str = TEXT, **pack_kw):
    label = ctk.CTkLabel(parent, text=text, font=ctk.CTkFont(size=size, weight="bold"), text_color=color)
    label.pack(anchor="w", **pack_kw)
    return label


def caption(parent, text: str, **pack_kw):
    label = ctk.CTkLabel(
        parent, text=text, font=ctk.CTkFont(size=11), text_color=MUTED, justify="left"
    )
    label.pack(anchor="w", **pack_kw)
    return label


def card(master, **kwargs):
    frame = ctk.CTkFrame(
        master,
        fg_color=kwargs.pop("fg_color", PANEL),
        corner_radius=14,
        border_width=1,
        border_color=kwargs.pop("border_color", BORDER),
        **kwargs,
    )
    return frame


def badge(parent, text: str, color: str = ACCENT, **pack_kw):
    """Small coloured status chip."""
    label = ctk.CTkLabel(
        parent, text=text, font=ctk.CTkFont(size=10, weight="bold"),
        text_color=color, fg_color=PANEL_2, corner_radius=8, padx=9, pady=3,
    )
    label.pack(**pack_kw)
    return label


class ValueEntry(ctk.CTkFrame):
    """Label + editable entry with a change callback."""

    def __init__(
        self,
        master,
        label: str,
        value,
        on_change=None,
        width: int = 96,
        label_width: int = 74,
        height: int = 30,
    ):
        super().__init__(master, fg_color="transparent")
        ctk.CTkLabel(
            self, text=label, font=ctk.CTkFont(size=11), text_color=MUTED, width=label_width,
            anchor="w",
        ).pack(side="left")
        self.var = ctk.StringVar(value=str(value))
        self.entry = ctk.CTkEntry(
            self, textvariable=self.var, width=width, height=height,
            font=ctk.CTkFont(size=12), border_color=BORDER, fg_color=PANEL_2,
        )
        self.entry.pack(side="left", padx=(0, 4))
        self.on_change = on_change
        self._silent = False
        if on_change:
            self.var.trace_add("write", lambda *_: self._changed())

    def _changed(self):
        if self._silent:
            return
        try:
            self.on_change(self.var.get())
        except Exception:
            pass

    def set(self, value):
        self._silent = True
        try:
            self.var.set(str(value))
        finally:
            self._silent = False

    def get(self) -> str:
        return self.var.get()


class ValueSlider(ctk.CTkFrame):
    """Label + slider + live numeric value."""

    def __init__(
        self,
        master,
        label: str,
        value: float,
        from_: float,
        to: float,
        on_change=None,
        width: int = 190,
        digits: int = 2,
        label_width: int = 74,
    ):
        super().__init__(master, fg_color="transparent")
        self.from_ = from_
        self.to = to
        self.digits = digits
        ctk.CTkLabel(
            self, text=label, font=ctk.CTkFont(size=11), text_color=MUTED, width=label_width,
            anchor="w",
        ).pack(side="left")
        self.value_label = ctk.CTkLabel(
            self, text=f"{value:.{digits}f}", font=ctk.CTkFont(size=11, weight="bold"),
            text_color=ACCENT, width=44,
        )
        self.value_label.pack(side="right")
        self.slider = ctk.CTkSlider(
            self, from_=from_, to=to, number_of_steps=int((to - from_) * 100),
            command=self._changed, width=width, height=16,
            progress_color=ACCENT, button_color=TEXT,
        )
        self.slider.set(value)
        self.slider.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.on_change = on_change

    def _changed(self, value):
        self.value_label.configure(text=f"{float(value):.{self.digits}f}")
        if self.on_change:
            try:
                self.on_change(float(value))
            except Exception:
                pass

    def get(self) -> float:
        return float(self.slider.get())

    def set(self, value: float):
        self.slider.set(max(self.from_, min(self.to, float(value))))
        self.value_label.configure(text=f"{float(value):.{self.digits}f}")


class ColorEntry(ctk.CTkFrame):
    """Label + colour swatch (native picker) + editable hex entry."""

    def __init__(
        self,
        master,
        label: str,
        value: str = "#FFFFFF",
        on_change=None,
        width: int = 92,
        label_width: int = 58,
    ):
        super().__init__(master, fg_color="transparent")
        ctk.CTkLabel(
            self, text=label, font=ctk.CTkFont(size=11), text_color=MUTED,
            width=label_width, anchor="w",
        ).pack(side="left")
        self.var = ctk.StringVar(value=str(value))
        self.swatch = ctk.CTkButton(
            self, text="", width=28, height=26, corner_radius=7,
            fg_color=str(value), hover_color=str(value),
            border_width=1, border_color="#5b6b80", command=self._pick,
        )
        self.swatch.pack(side="left", padx=(0, 4))
        self.entry = ctk.CTkEntry(
            self, textvariable=self.var, width=width, height=28,
            font=ctk.CTkFont(size=11), fg_color=PANEL_2, border_color=BORDER,
        )
        self.entry.pack(side="left")
        self.on_change = on_change
        self.var.trace_add("write", lambda *_: self._changed())

    def _pick(self):
        from .dialogs import pick_color
        chosen = pick_color(self.var.get(), "Text color choose karein", parent=self)
        if chosen:
            self.var.set(chosen)

    def _changed(self):
        value = self.var.get().strip() or "#FFFFFF"
        try:
            self.swatch.configure(fg_color=value, hover_color=value)
        except Exception:
            pass
        if self.on_change:
            try:
                self.on_change(value)
            except Exception:
                pass

    def set(self, value: str):
        self.var.set(str(value))

    def get(self) -> str:
        return self.var.get()


def dot(parent, color: str = ACCENT, size: int = 9, **pack_kw):
    """Small colour marker for card headers (cleaner than emoji glyphs)."""
    frame = ctk.CTkFrame(
        parent, width=size, height=size, corner_radius=max(2, size // 2), fg_color=color
    )
    frame.pack_propagate(False)
    frame.pack(side="left", padx=(0, 8), **pack_kw)
    return frame
