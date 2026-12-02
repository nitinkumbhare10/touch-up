"""Main application window."""

from __future__ import annotations

import os
import tempfile
import tkinter.messagebox as mb

import customtkinter as ctk

from ..media import format_time, probe
from ..models import Project
from ..template import load_template as read_template, save_template as write_template
from .dialogs import ask_open_file, ask_save_file
from .preview import PreviewPanel
from .tabs import AUDIO_TYPES, BgmTab, EndTab, ExportTab, OverlaysTab, TextTab, VIDEO_TYPES
from .widgets import (
    ACCENT, BG, BORDER, GREEN, MUTED, PANEL, PANEL_2, TEXT, badge, caption, title,
)

NAV = [
    ("overlays", "◉", "Overlays"),
    ("text", "T", "Text"),
    ("end", "▣", "End Card"),
    ("bgm", "♪", "BGM"),
    ("export", "▶", "Export"),
]


class TouchUpApp(ctk.CTk):
    def __init__(self):
        super().__init__(className="TouchUp-Studio")
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        self.title("TouchUp Studio — Video Overlay Suite")
        screen_w, screen_h = self.winfo_screenwidth(), self.winfo_screenheight()
        # Leave room for the WM titlebar and the desktop panel so the whole UI
        # (including the footer) stays on screen on small 1366x768 laptops.
        width = min(1400, max(1024, screen_w - 80))
        height = min(900, max(600, screen_h - 130))
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 2 - 10)
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.minsize(1024, 600)
        self.configure(fg_color=BG)
        self._fullscreen = False

        self.project = Project()
        self.temp_dir = os.path.join(tempfile.gettempdir(), "touchup_studio")
        os.makedirs(self.temp_dir, exist_ok=True)
        self.current_tab = "overlays"
        self._build()

        self.bind("<space>", self._space)
        self.bind("<Control-o>", lambda _e: self.import_video())
        self.bind("<Control-t>", self._add_text)
        self.bind("<Control-s>", lambda _e: self.save_template())
        self.bind("<Control-l>", lambda _e: self.load_template())
        self.bind("<F11>", lambda _e: self.toggle_fullscreen())
        self.bind("<Escape>", lambda _e: self._leave_fullscreen())
        self.protocol("WM_DELETE_WINDOW", self._close)

    # ------------------------------------------------------------------ layout
    def _build(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        sidebar = ctk.CTkFrame(self, width=228, corner_radius=0, fg_color="#0e141d")
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)
        sidebar.grid_rowconfigure(3, weight=1)
        ctk.CTkFrame(sidebar, height=4, corner_radius=0, fg_color=ACCENT).place(
            x=0, y=0, relwidth=1
        )

        brand = ctk.CTkFrame(sidebar, fg_color="transparent")
        brand.grid(row=0, column=0, sticky="ew", padx=18, pady=(22, 14))
        ctk.CTkLabel(
            brand, text="TOUCHUP", font=ctk.CTkFont(size=19, weight="bold"), text_color=TEXT
        ).pack(anchor="w")
        ctk.CTkLabel(
            brand, text="VIDEO STUDIO  ·  LINUX", font=ctk.CTkFont(size=9), text_color=ACCENT
        ).pack(anchor="w")

        ctk.CTkLabel(
            sidebar, text="WORKSPACE", font=ctk.CTkFont(size=10, weight="bold"), text_color=MUTED
        ).grid(row=1, column=0, sticky="w", padx=20, pady=(10, 6))

        nav_frame = ctk.CTkFrame(sidebar, fg_color="transparent")
        nav_frame.grid(row=2, column=0, sticky="ew", padx=12)
        self.nav_buttons = {}
        for key, icon, label in NAV:
            btn = ctk.CTkButton(
                nav_frame, text=f"  {icon}    {label}", height=42, corner_radius=10,
                fg_color="transparent", hover_color=PANEL_2,
                text_color="#a8b5c6", anchor="w",
                font=ctk.CTkFont(size=13, weight="bold"),
                command=lambda k=key: self.show_tab(k),
            )
            btn.pack(fill="x", pady=3)
            self.nav_buttons[key] = btn

        info = ctk.CTkFrame(sidebar, fg_color=PANEL, corner_radius=12, border_width=1, border_color=BORDER)
        info.grid(row=3, column=0, sticky="sw", padx=12, pady=12)
        ctk.CTkLabel(info, text="PROJECT", font=ctk.CTkFont(size=10, weight="bold"), text_color=MUTED).pack(anchor="w", padx=12, pady=(10, 4))
        self.project_label = ctk.CTkLabel(info, text="No video imported", font=ctk.CTkFont(size=11, weight="bold"), text_color=TEXT, wraplength=180, justify="left")
        self.project_label.pack(anchor="w", padx=12)
        self.project_meta = ctk.CTkLabel(info, text="—", font=ctk.CTkFont(size=10), text_color=MUTED, justify="left")
        self.project_meta.pack(anchor="w", padx=12, pady=(4, 12))

        ctk.CTkButton(
            sidebar, text="Help / Shortcuts", height=32, corner_radius=9, fg_color="transparent",
            text_color=MUTED, font=ctk.CTkFont(size=11), command=self.show_help,
        ).grid(row=5, column=0, sticky="ew", padx=12, pady=(0, 14))

        templates = ctk.CTkFrame(sidebar, fg_color="transparent")
        templates.grid(row=4, column=0, sticky="ew", padx=12, pady=(0, 4))
        templates.grid_columnconfigure((0, 1), weight=1)
        ctk.CTkButton(
            templates, text="Save Template", height=30, corner_radius=9, fg_color=PANEL_2,
            hover_color=BORDER, font=ctk.CTkFont(size=11), command=self.save_template,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 3))
        ctk.CTkButton(
            templates, text="Load Template", height=30, corner_radius=9, fg_color=PANEL_2,
            hover_color=BORDER, font=ctk.CTkFont(size=11), command=self.load_template,
        ).grid(row=0, column=1, sticky="ew", padx=(3, 0))

        # main column
        main = ctk.CTkFrame(self, fg_color=BG)
        main.grid(row=0, column=1, sticky="nsew")
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(main, fg_color=PANEL, corner_radius=14, border_width=1, border_color=BORDER, height=74)
        header.grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 10))
        header.grid_propagate(False)
        ctk.CTkButton(
            header, text="Import Main Video", width=176, height=40, corner_radius=10,
            fg_color=ACCENT, hover_color="#376fd4", font=ctk.CTkFont(size=12, weight="bold"),
            command=self.import_video,
        ).pack(side="left", padx=14)
        self.header_file = ctk.CTkLabel(header, text="Koi video import nahi kiya gaya", font=ctk.CTkFont(size=12), text_color=MUTED, anchor="w")
        self.header_file.pack(side="left", padx=10, fill="x", expand=True)
        ctk.CTkLabel(
            header, text="Ctrl+O", font=ctk.CTkFont(size=10), text_color=MUTED,
            fg_color=PANEL_2, corner_radius=7, padx=8, pady=3,
        ).pack(side="right", padx=(0, 14))
        self.header_badge = badge(header, "NO MEDIA", MUTED, side="right", padx=(0, 14))
        self.max_btn = ctk.CTkButton(
            header, text="⛶", width=34, height=34, corner_radius=8, fg_color=PANEL_2,
            hover_color=BORDER, font=ctk.CTkFont(size=14), command=self.toggle_fullscreen,
        )
        self.max_btn.pack(side="right", padx=(0, 8))

        content = ctk.CTkFrame(main, fg_color="transparent")
        content.grid(row=1, column=0, sticky="nsew", padx=16)
        content.grid_columnconfigure(0, weight=1, minsize=430)
        content.grid_columnconfigure(1, weight=1, minsize=430)
        content.grid_rowconfigure(0, weight=1)

        self.tabs_frame = ctk.CTkFrame(content, fg_color=PANEL, corner_radius=14, border_width=1, border_color=BORDER)
        self.tabs_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.tabs_frame.grid_columnconfigure(0, weight=1)
        self.tabs_frame.grid_rowconfigure(0, weight=1)

        right = ctk.CTkFrame(content, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(0, weight=1)
        self.preview = PreviewPanel(right, self)
        self.preview.grid(row=0, column=0, sticky="nsew")

        self.overlays_tab = OverlaysTab(self.tabs_frame, self)
        self.text_tab = TextTab(self.tabs_frame, self)
        self.end_tab = EndTab(self.tabs_frame, self)
        self.bgm_tab = BgmTab(self.tabs_frame, self)
        self.export_tab = ExportTab(self.tabs_frame, self)
        for tab in (self.overlays_tab, self.text_tab, self.end_tab, self.bgm_tab, self.export_tab):
            tab.grid(row=0, column=0, sticky="nsew")
        self.show_tab("overlays")

        footer = ctk.CTkFrame(main, fg_color=PANEL, corner_radius=10, height=34)
        footer.grid(row=2, column=0, sticky="ew", padx=16, pady=(10, 14))
        self.footer_label = ctk.CTkLabel(
            footer, text="Ready  •  Import a video to begin", font=ctk.CTkFont(size=10), text_color=MUTED, anchor="w"
        )
        self.footer_label.pack(side="left", padx=12)
        self.footer_right = ctk.CTkLabel(
            footer, text="ffmpeg engine  ·  GTK file chooser",
            font=ctk.CTkFont(size=10), text_color=MUTED,
        )
        self.footer_right.pack(side="right", padx=12)

    # ------------------------------------------------------------------- tabs
    def show_tab(self, key: str):
        self.current_tab = key
        order = {
            "overlays": self.overlays_tab, "text": self.text_tab, "end": self.end_tab,
            "bgm": self.bgm_tab, "export": self.export_tab,
        }
        for name, tab in order.items():
            if name == key:
                tab.tkraise()
                if hasattr(tab, "refresh"):
                    tab.refresh()
        for name, btn in self.nav_buttons.items():
            btn.configure(fg_color=ACCENT if name == key else "transparent", text_color=TEXT if name == key else "#a8b5c6")

    # ---------------------------------------------------------------- actions
    def import_video(self):
        path = ask_open_file("Main video choose karein", VIDEO_TYPES, parent=self)
        if not path:
            return
        info = probe(path)
        if not info.width or info.height == 0 or info.duration <= 0:
            mb.showerror("Video read nahi hua", "Ye file video nahi lag rahi. Doosri file try karein.", parent=self)
            return
        self.project.media = info
        self.project.overlays.clear()
        self.project.texts.clear()
        self.overlays_tab.refresh()
        self.text_tab.refresh()
        self.export_tab.output_var.set(os.path.splitext(path)[0] + "_touchup.mp4")
        self.header_file.configure(text=os.path.basename(path), text_color=TEXT)
        self.project_label.configure(text=os.path.basename(path))
        self.project_meta.configure(
            text=f"{info.width}x{info.height}  ·  {info.fps:g} fps\n{format_time(info.duration)}"
            + ("  ·  audio ✔" if info.has_audio else "  ·  no audio")
        )
        self.footer_label.configure(text=f"Loaded  •  {os.path.basename(path)}  •  {format_time(info.duration)}")
        self.header_badge.configure(text="READY", text_color=GREEN)
        self.preview.project_changed()
        self.refresh_all()

    def save_template(self):
        default = "touchup-template.json"
        if self.project.has_media:
            default = os.path.splitext(os.path.basename(self.project.media.path))[0] + "-template.json"
        path = ask_save_file(
            "Template save karein", ".json",
            [("TouchUp template", "*.json"), ("All files", "*.*")],
            initialfile=default, parent=self,
        )
        if not path:
            return
        try:
            write_template(path, self.project)
        except Exception as exc:
            mb.showerror("Template save nahi hua", str(exc), parent=self)
            return
        self.footer_label.configure(text=f"Template saved  •  {os.path.basename(path)}")
        mb.showinfo(
            "Template saved",
            "Settings save ho gayi:\n" + path +
            "\n\nKisi bhi naye video ke saath Load Template use karein.",
            parent=self,
        )

    def load_template(self):
        if not self.project.has_media:
            mb.showwarning(
                "Pehle video import karein",
                "Template load karne se pehle main video import karein.", parent=self,
            )
            return
        path = ask_open_file(
            "TouchUp template choose karein",
            [("TouchUp template", "*.json"), ("All files", "*.*")],
            parent=self,
        )
        if not path:
            return
        try:
            overlays, texts, end, bgm = read_template(path, self.temp_dir)
        except Exception as exc:
            mb.showerror("Template load nahi hua", str(exc), parent=self)
            return
        self.project.overlays = overlays
        self.project.texts = texts
        self.project.end = end
        self.project.bgm = bgm
        self.overlays_tab.refresh()
        self.text_tab.refresh()
        self.end_tab.sync()
        self.bgm_tab.sync()
        self.preview.project_changed()
        self.text_tab.refresh_summary()
        self.export_tab.refresh_summary()
        self.show_tab("overlays")
        self.footer_label.configure(text=f"Template loaded  •  {os.path.basename(path)}")

    def refresh_all(self):
        self.preview.draw_timeline()
        self.preview.render_preview()
        self.text_tab.refresh_summary()
        self.export_tab.refresh_summary()

    def on_overlay_moved(self, overlay_id: str):
        self.overlays_tab.on_overlay_moved(overlay_id)
        self.preview.draw_timeline()
        self.preview.render_preview()

    def on_text_moved(self, text_id: str):
        self.text_tab.on_text_moved(text_id)
        self.preview.draw_timeline()
        self.preview.render_preview()

    def _add_text(self, _event=None):
        self.show_tab("text")
        self.text_tab.add_text()
        return "break"

    def show_help(self):
        mb.showinfo(
            "TouchUp Studio — Help",
            "1) Import Main Video: koi bhi ratio (16:9 / 9:16 / square).\n"
            "2) Overlays: channel logo (PNG), subscribe button ya green-screen video add karein.\n"
            "   • Logo/subscribe: full video ya custom time range; anchor preset ya X/Y %.\n"
            "   • Green screen: start/end, anchor, scale %, chroma similarity/blend, clip audio.\n"
            "   • Preview me overlay ko drag karke position badlein; X/Y/Size sliders bhi hain.\n"
            "3) Text: kisi bhi time range par text add karein — font, size, rang, stroke,\n"
            "   box aur position (preview me drag) sab aapke control me.\n"
            "4) End Card: video/image ko end me append karein, ya video ke end par overlay karein.\n"
            "5) BGM: full video ya custom range, loop, volume, fade in/out aur audio ducking.\n"
            "6) Export: quality choose karke Render dabayein.\n\n"
            "Template: sidebar se Save Template — sirf video chhod kar sab settings\n"
            "(overlays, text, end card, BGM) save hoti hain. Naye video ke saath\n"
            "Load Template se wahi setup wapas milta hai.\n\n"
            "Timeline: +/− ya mouse wheel se zoom, Fit se poora video, Shift+wheel se pan.\n"
            "Preview: 'Go to' me time likh kar Enter — exact time par jump.\n\n"
            "Shortcuts: Space = play/pause, Ctrl+O = import, Ctrl+T = naya text,\n"
            "Ctrl+S = template save, Ctrl+L = template load,\n"
            "F11 ya ⛶ = maximize/restore, Esc = maximize se bahar.",
            parent=self,
        )

    def toggle_fullscreen(self):
        self._fullscreen = not self._fullscreen
        self.attributes("-fullscreen", self._fullscreen)
        self.max_btn.configure(text="▣" if self._fullscreen else "⛶")
        return "break"

    def _leave_fullscreen(self, _event=None):
        if self._fullscreen:
            self.toggle_fullscreen()
        return "break"

    def _space(self, event):
        widget = self.focus_get()
        if isinstance(widget, (ctk.CTkEntry, ctk.CTkTextbox)):
            return
        self.preview.toggle_play()
        return "break"

    def _close(self):
        if self.export_tab.worker and self.export_tab.worker.is_alive():
            if not mb.askokcancel("Render chal raha hai", "Render abort karke band karein?", parent=self):
                return
            self.export_tab.worker.cancel()
        self.destroy()
