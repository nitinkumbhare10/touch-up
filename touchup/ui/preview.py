"""Preview player with draggable overlays/text and a zoomable timeline."""

from __future__ import annotations

import math
import os
import queue
import subprocess
import threading
import time
import tkinter as tk

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageTk

from ..media import (
    FFMPEG, find_font_path, format_time, grab_frame, load_font, parse_time, probe, text_layout,
)
from .widgets import (
    ACCENT, AMBER, BORDER, CYAN, GREEN, MUTED, ORANGE, PANEL, PANEL_2, PURPLE, RED, TEXT, caption,
)

RESAMPLE = getattr(Image, "Resampling", Image).LANCZOS
PLAY_FPS = 24
PLAY_MAX_WIDTH = 960
PLAY_MIN_WIDTH = 480

TL_LEFT = 34
TL_RIGHT = 8
TL_RULER = 19
TL_ROWS = (
    ("VID", 23, "#0d1622"),
    ("TXT", 40, "#1c1408"),
    ("BGM", 57, "#171026"),
)
TL_ROW_H = 13
TL_HEIGHT = 82
TICK_STEPS = (
    0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1200,
)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


class PreviewPanel(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color=PANEL, corner_radius=14, border_width=1, border_color=BORDER)
        self.app = app
        self.t = 0.0
        self.playing = False
        self.zoom = 1.0
        self.view_start = 0.0
        self._image = None
        self._photo = None
        self._box = (0, 0, 1, 1)
        self._fetch_seq = 0
        self._frame_queue: queue.Queue = queue.Queue()
        self._poll_id = None
        self._drag_id = None
        self._drag_kind = ""
        self._text_boxes: dict[str, tuple[float, float, float, float]] = {}
        self._text_hits: dict[str, tuple[float, float, float, float]] = {}
        self._overlay_hits: dict[str, tuple[float, float, float, float]] = {}

        # streaming playback
        self._stream_proc = None
        self._stream_serial = 0
        self._stream_frames = 0
        self._play_queue: queue.Queue = queue.Queue()
        self._poll_play_id = None
        self._tl_dragging = False
        self._hover_time = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 4))
        ctk.CTkLabel(
            header, text="PREVIEW", font=ctk.CTkFont(size=11, weight="bold"), text_color=MUTED
        ).pack(side="left")
        self.res_chip = ctk.CTkLabel(
            header, text="No video", font=ctk.CTkFont(size=11), text_color=MUTED,
            fg_color=PANEL_2, corner_radius=8, padx=8, pady=2,
        )
        self.res_chip.pack(side="right")

        holder = ctk.CTkFrame(self, fg_color="#05080d", corner_radius=10)
        holder.grid(row=1, column=0, sticky="nsew", padx=12, pady=4)
        holder.grid_columnconfigure(0, weight=1)
        holder.grid_rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(holder, bg="#05080d", highlightthickness=0, bd=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Configure>", lambda _e: self.render_preview())

        transport = ctk.CTkFrame(self, fg_color="transparent")
        transport.grid(row=2, column=0, sticky="ew", padx=12, pady=(6, 2))
        self.play_btn = ctk.CTkButton(
            transport, text="▶", width=42, height=32, corner_radius=9,
            font=ctk.CTkFont(size=15), command=self.toggle_play,
        )
        self.play_btn.pack(side="left", padx=(0, 6))
        for label, delta in (("⏮", -1.0), ("◀", -1 / 30), ("▶", 1 / 30), ("⏭", 1.0)):
            ctk.CTkButton(
                transport, text=label, width=30, height=30, corner_radius=8,
                fg_color=PANEL_2, hover_color=BORDER, font=ctk.CTkFont(size=12),
                command=lambda d=delta: self.set_time(self.t + d),
            ).pack(side="left", padx=2)
        self.time_label = ctk.CTkLabel(
            transport, text="00:00.00 / 00:00.00", font=ctk.CTkFont(size=13, weight="bold"),
            text_color=TEXT,
        )
        self.time_label.pack(side="left", padx=(10, 4))

        self.start_var = ctk.StringVar(value="00:00.00")
        ctk.CTkLabel(
            transport, text="Go to", font=ctk.CTkFont(size=11), text_color=MUTED
        ).pack(side="left", padx=(8, 2))
        self.seek_entry = ctk.CTkEntry(
            transport, textvariable=self.start_var, width=88, height=30,
            font=ctk.CTkFont(size=12), fg_color=PANEL_2, border_color=BORDER,
        )
        self.seek_entry.pack(side="left", padx=2)
        self.seek_entry.bind("<Return>", self._seek_typed)
        self.seek_entry.bind("<KP_Enter>", self._seek_typed)

        # ---- timeline toolbar -------------------------------------------------
        tools = ctk.CTkFrame(self, fg_color="transparent")
        tools.grid(row=3, column=0, sticky="ew", padx=12, pady=(4, 2))
        ctk.CTkLabel(
            tools, text="TIMELINE", font=ctk.CTkFont(size=10, weight="bold"), text_color=MUTED
        ).pack(side="left")
        self.zoom_label = ctk.CTkLabel(
            tools, text="1.0×", font=ctk.CTkFont(size=11, weight="bold"), text_color=AMBER,
        )
        self.zoom_label.pack(side="right", padx=(4, 2))
        ctk.CTkButton(
            tools, text="+", width=30, height=24, corner_radius=7, fg_color=PANEL_2,
            hover_color=BORDER, font=ctk.CTkFont(size=14), command=lambda: self._zoom_to(self.zoom * 1.5),
        ).pack(side="right", padx=2)
        ctk.CTkButton(
            tools, text="−", width=30, height=24, corner_radius=7, fg_color=PANEL_2,
            hover_color=BORDER, font=ctk.CTkFont(size=14), command=lambda: self._zoom_to(self.zoom / 1.5),
        ).pack(side="right", padx=2)
        ctk.CTkButton(
            tools, text="Fit", width=44, height=24, corner_radius=7, fg_color=PANEL_2,
            hover_color=BORDER, font=ctk.CTkFont(size=11), command=self.fit_timeline,
        ).pack(side="right", padx=2)

        self.timeline = tk.Canvas(
            self, bg="#0b111a", height=TL_HEIGHT, highlightthickness=0, bd=0,
        )
        self.timeline.grid(row=4, column=0, sticky="ew", padx=12, pady=(0, 2))
        self.timeline.bind("<ButtonPress-1>", self._on_timeline_press)
        self.timeline.bind("<B1-Motion>", self._on_timeline_press)
        self.timeline.bind("<ButtonRelease-1>", self._on_timeline_release)
        self.timeline.bind("<Motion>", self._on_timeline_motion)
        self.timeline.bind("<Leave>", self._on_timeline_leave)
        self.timeline.bind("<Button-4>", self._on_timeline_wheel)
        self.timeline.bind("<Button-5>", self._on_timeline_wheel)
        self.timeline.bind("<MouseWheel>", self._on_timeline_wheel)
        self.timeline.bind("<Configure>", lambda _e: self.draw_timeline())

        self.tl_scroll = ctk.CTkScrollbar(
            self, orientation="horizontal", height=10, command=self._on_scroll,
            button_color=BORDER, button_hover_color="#42566e", fg_color="transparent",
        )
        self.tl_scroll.grid(row=5, column=0, sticky="ew", padx=12, pady=(0, 2))

        hint = ctk.CTkFrame(self, fg_color="transparent")
        hint.grid(row=6, column=0, sticky="ew", padx=12, pady=(0, 8))
        self.hint_label = caption(
            hint, "Drag text/overlay to move  ·  Wheel = zoom, Shift+Wheel = pan  ·  click/drag timeline = seek"
        )
        ctk.CTkButton(
            hint, text="Clear cache", width=78, height=24, fg_color="transparent",
            text_color=MUTED, hover_color=PANEL_2, font=ctk.CTkFont(size=10),
            command=self.clear_cache,
        ).pack(side="right")
        self._poll_id = self.after(60, self._poll_frames)

    # ------------------------------------------------------------------ project
    def project_changed(self):
        self._stop_stream()
        self.playing = False
        self.play_btn.configure(text="▶")
        self.t = 0.0
        self.zoom = 1.0
        self.view_start = 0.0
        self._image = None
        self._photo = None
        self._text_boxes.clear()
        self._text_hits.clear()
        self._overlay_hits.clear()
        self._fetch_seq += 1
        media = self.app.project.media
        self.res_chip.configure(
            text=(f"{media.width}x{media.height}  ·  {media.fps:g}fps" if media.path else "No video")
        )
        self.start_var.set(format_time(0))
        self.draw_timeline()
        self.render_preview()
        self._request_frame()

    def _seek_typed(self, _event=None):
        total = max(0.0, self.app.project.total_duration)
        seconds = parse_time(self.start_var.get(), self.t)
        self.set_time(min(max(0.0, seconds), total) if total else 0.0)
        self.focus_set()
        return "break"

    def clear_cache(self):
        self._fetch_seq += 1
        if self.playing:
            self._start_stream()
        else:
            self._request_frame()

    # ------------------------------------------------------------------ playback
    def toggle_play(self):
        if not self.app.project.has_media:
            return
        if self.playing:
            self._pause_playback()
            return
        total = max(0.1, self.app.project.total_duration)
        if self.t >= total - 0.05:
            self.t = 0.0
        self.playing = True
        self.play_btn.configure(text="❚❚")
        self._start_stream()

    def _pause_playback(self):
        self.playing = False
        self.play_btn.configure(text="▶")
        self._stop_stream()
        self._on_time_changed()
        self._request_frame()

    def _source_at(self, t: float):
        """(path, local_time) for a timeline position, or None."""
        project = self.app.project
        if not project.has_media:
            return None
        main_duration = max(0.1, project.media.duration)
        if t < main_duration:
            return project.media.path, max(0.0, t)
        end = project.end
        if (end.enabled and end.path and os.path.exists(end.path)
                and end.mode == "append" and t - main_duration <= end.duration
                and not end.path.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp"))):
            return end.path, max(0.0, end.start + (t - main_duration))
        return None

    def _stream_size(self, path: str) -> tuple[int, int]:
        project = self.app.project
        info = project.media if path == project.media.path else probe(path)
        source_w = max(2, int(info.width or 1280))
        source_h = max(2, int(info.height or 720))
        target = int(self.canvas.winfo_width() or 640)
        width = min(source_w, max(PLAY_MIN_WIDTH, min(PLAY_MAX_WIDTH, target)))
        height = int(round(width * source_h / source_w))
        height = max(2, height + (height % 2))
        return width, height

    def _stop_stream(self):
        self._stream_serial += 1
        proc = self._stream_proc
        self._stream_proc = None
        if proc is not None:
            try:
                proc.kill()
            except Exception:
                pass
        while True:
            try:
                self._play_queue.get_nowait()
            except queue.Empty:
                break

    def _start_stream(self):
        self._stop_stream()
        spec = self._source_at(self.t)
        if spec is None:
            self._finish_playback()
            return
        path, local = spec
        width, height = self._stream_size(path)
        serial = self._stream_serial
        start_t = self.t
        self._stream_frames = 0
        queue_ref = self._play_queue

        def worker():
            frame_bytes = width * height * 3
            cmd = [
                FFMPEG, "-v", "error", "-re", "-ss", f"{max(0.0, local):.3f}", "-i", path,
                "-an", "-sn", "-vf", f"scale={width}:{height},format=rgb24",
                "-r", str(PLAY_FPS), "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
            ]
            try:
                proc = subprocess.Popen(
                    cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    bufsize=frame_bytes * 2,
                )
            except Exception:
                queue_ref.put((serial, None, None))
                return
            if serial != self._stream_serial:
                try:
                    proc.kill()
                except Exception:
                    pass
                return
            self._stream_proc = proc
            index = 0
            while self.playing and serial == self._stream_serial:
                data = proc.stdout.read(frame_bytes)
                if not data or len(data) < frame_bytes:
                    break
                image = Image.frombytes("RGB", (width, height), data)
                queue_ref.put((serial, start_t + index / PLAY_FPS, image))
                index += 1
            try:
                proc.stdout.close()
            except Exception:
                pass
            try:
                proc.kill()
            except Exception:
                pass
            if self._stream_proc is proc:
                self._stream_proc = None
            queue_ref.put((serial, None, None))

        threading.Thread(target=worker, daemon=True).start()
        if self._poll_play_id is None:
            self._poll_play_id = self.after(30, self._poll_play)

    def _poll_play(self):
        self._poll_play_id = None
        if not self.playing:
            return
        latest = None
        ended = False
        while True:
            try:
                serial, frame_time, image = self._play_queue.get_nowait()
            except queue.Empty:
                break
            if serial != self._stream_serial:
                continue
            if image is None:
                ended = True
                break
            latest = (frame_time, image)
        if latest is not None:
            self._stream_frames += 1
            frame_time, image = latest
            self.t = min(max(0.0, self.app.project.total_duration), frame_time)
            self._image = image
            self._on_time_changed()
        if ended:
            self._on_stream_end()
            return
        self._poll_play_id = self.after(30, self._poll_play)

    def _on_stream_end(self):
        if not self.playing:
            return
        total = max(0.1, self.app.project.total_duration)
        if self._stream_frames == 0:
            self._finish_playback()
            return
        if self.t >= total - 0.06:
            self.t = total
            self._finish_playback()
            return
        self.t = min(total, self.t + 1.0 / PLAY_FPS)
        self._start_stream()

    def _finish_playback(self):
        self.playing = False
        self.play_btn.configure(text="▶")
        self._stop_stream()
        self._on_time_changed()
        self._request_frame()

    def set_time(self, value: float):
        total = max(0.0, self.app.project.total_duration)
        self.t = _clamp(float(value), 0.0, total)
        self._sync()

    def _sync(self):
        self._on_time_changed()
        if self.playing:
            self._start_stream()
        else:
            self._request_frame()

    def _on_time_changed(self):
        total = max(0.0, self.app.project.total_duration)
        self.time_label.configure(text=f"{format_time(self.t)} / {format_time(total)}")
        if self.focus_get() is not self.seek_entry:
            self.start_var.set(format_time(self.t))
        if self.zoom > 1.0:
            self._ensure_visible()
        self.draw_timeline()
        self.render_preview()

    def _ensure_visible(self):
        total = max(0.1, self.app.project.total_duration)
        vis = total / self.zoom
        margin = vis * 0.08
        if self.t < self.view_start + margin:
            self.view_start = self.t - margin
        elif self.t > self.view_start + vis - margin:
            self.view_start = self.t - vis + margin
        self._clamp_view(total)

    # ------------------------------------------------------------------ frames
    def _request_frame(self):
        project = self.app.project
        if not project.has_media:
            return
        spec = self._source_at(min(self.t, max(0.0, project.media.duration - 0.04)))
        if spec is None:
            return
        path, local = spec
        width = int(self.canvas.winfo_width() or 720)
        width = max(480, min(1600, width))
        quant = round(local * 12) / 12
        self._fetch_seq += 1
        sequence = self._fetch_seq

        def work():
            image = grab_frame(path, quant, width=width)
            self._frame_queue.put((sequence, image))

        threading.Thread(target=work, daemon=True).start()

    def _poll_frames(self):
        """Move extracted frames onto the Tk thread safely."""
        while True:
            try:
                sequence, image = self._frame_queue.get_nowait()
            except queue.Empty:
                break
            self._show(sequence, image)
        self._poll_id = self.after(60, self._poll_frames)

    def _show(self, sequence: int, image):
        if sequence != self._fetch_seq:
            return
        if image is not None:
            self._image = image
        self.render_preview()

    # ------------------------------------------------------------------ drawing
    def render_preview(self):
        self.canvas.delete("all")
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        if w < 20 or h < 20:
            return
        if not self.app.project.has_media:
            self.canvas.create_text(
                w / 2, h / 2, text="Import a video to see the preview",
                fill=MUTED, font=("DejaVu Sans", 13),
            )
            return
        if self._image is None:
            self.canvas.create_text(
                w / 2, h / 2, text="Loading frame…", fill=MUTED, font=("DejaVu Sans", 12),
            )
            return

        img = self._image
        media = self.app.project.media
        scale = min(w / img.width, h / img.height)
        dw, dh = max(1, int(img.width * scale)), max(1, int(img.height * scale))
        x0, y0 = (w - dw) // 2, (h - dh) // 2
        frame = img.resize((dw, dh), RESAMPLE) if (dw, dh) != img.size else img.copy()
        frame = frame.convert("RGBA")

        # ---- timed text, drawn at display resolution (crisp) ----------------
        self._text_boxes.clear()
        self._text_hits.clear()
        draw = ImageDraw.Draw(frame)
        main_duration = max(0.1, media.duration)
        preview_time = min(self.t, main_duration - 0.01)
        for item in self.app.project.texts:
            if not item.enabled or not (item.text or "").strip():
                continue
            if not (item.start <= preview_time <= item.end):
                continue
            font_size = max(8, int(item.size * dh))
            font = load_font(find_font_path(item.font, item.bold, item.font_path), font_size)
            stroke = int(round(item.stroke * dh / max(1, media.height)))
            stroke = max(1, min(8, stroke)) if item.stroke else 0
            layout = text_layout(item.text, font, font_size, max(48, int(dw * 0.88)), stroke)
            bw, bh = layout["width"], layout["height"]
            left = int(_clamp(item.x * dw - bw / 2, 0, max(0, dw - bw)))
            top = int(_clamp(item.y * dh - bh / 2, 0, max(0, dh - bh)))
            if item.box:
                draw.rounded_rectangle(
                    (left, top, left + bw, top + bh), radius=min(14, bh // 4),
                    fill=(0, 0, 0, 118), outline=(255, 255, 255, 48), width=1,
                )
            y = top + layout["pad_y"]
            for line, (_line_w, line_h) in zip(layout["lines"], layout["sizes"]):
                x = left + (bw - _line_w) // 2 + stroke
                draw.text(
                    (x, y + stroke), line, font=font, fill=item.color,
                    stroke_width=stroke, stroke_fill="#000000",
                )
                y += line_h + layout["gap"]
            self._text_boxes[item.id] = (left, top, bw, bh)
            self._text_hits[item.id] = (x0 + left, y0 + top, x0 + left + bw, y0 + top + bh)

        self._photo = ImageTk.PhotoImage(frame)
        self.canvas.create_image(w / 2, h / 2, image=self._photo)
        self._box = (x0, y0, dw, dh)
        self._overlay_hits.clear()

        for overlay in self.app.project.overlays:
            show = overlay.full or (overlay.start <= preview_time <= overlay.end)
            if not overlay.enabled or not show:
                continue
            color = {"subscribe": RED, "green": GREEN}.get(overlay.kind, ACCENT)
            ow = max(8, overlay.size * dw)
            oh = max(5, ow / max(0.05, overlay.aspect))
            left = x0 + overlay.x * (dw - ow)
            top = y0 + overlay.y * (dh - oh)
            self._overlay_hits[overlay.id] = (left, top, left + ow, top + oh)
            self.canvas.create_rectangle(
                left, top, left + ow, top + oh, outline=color, width=2, dash=(5, 3),
                tags=("ov", overlay.id),
            )
            name = overlay.label if overlay.kind == "subscribe" else overlay.title
            self.canvas.create_text(
                left + 2, max(8, top - 9), text=name, fill=color, anchor="w",
                font=("DejaVu Sans", 9, "bold"), tags=("ov", overlay.id),
            )

        # selection boxes for the text overlays (drawn after the frame)
        for item_id, (left, top, bw, bh) in self._text_boxes.items():
            rl, rt = x0 + left, y0 + top
            rr, rb = x0 + left + bw, y0 + top + bh
            self.canvas.create_rectangle(
                rl, rt, rr, rb, outline=ORANGE, width=2, dash=(5, 3),
                tags=("txt", item_id),
            )
            self.canvas.create_text(
                rl + 3, max(8, rt - 9), text="TEXT", fill=ORANGE, anchor="w",
                font=("DejaVu Sans", 9, "bold"), tags=("txt", item_id),
            )

    # ------------------------------------------------------------------ timeline
    def _timeline_metrics(self):
        w = self.timeline.winfo_width()
        total = max(0.1, self.app.project.total_duration)
        vis = total / self.zoom
        left, right = TL_LEFT, max(TL_LEFT + 10, w - TL_RIGHT)
        span = max(1, right - left)
        return w, total, vis, left, right, span

    def _clamp_view(self, total: float):
        vis = total / self.zoom
        self.zoom = _clamp(self.zoom, 1.0, max(1.0, total * 200.0))
        vis = total / self.zoom
        self.view_start = _clamp(self.view_start, 0.0, max(0.0, total - vis))

    def fit_timeline(self):
        self.zoom = 1.0
        self.view_start = 0.0
        self.draw_timeline()

    def _zoom_to(self, new_zoom: float, anchor_frac: float | None = None):
        total = max(0.1, self.app.project.total_duration)
        old_vis = total / self.zoom
        if anchor_frac is None:
            anchor_frac = _clamp((self.t - self.view_start) / max(1e-6, old_vis), 0.0, 1.0)
        anchor_time = self.view_start + anchor_frac * old_vis
        self.zoom = _clamp(new_zoom, 1.0, max(1.0, total * 200.0))
        vis = total / self.zoom
        self.view_start = anchor_time - anchor_frac * vis
        self._clamp_view(total)
        self.draw_timeline()

    def _on_scroll(self, *args):
        total = max(0.1, self.app.project.total_duration)
        vis = total / self.zoom
        if args and args[0] == "moveto":
            self.view_start = float(args[1]) * total
        elif args and args[0] == "scroll":
            amount = int(args[1])
            self.view_start += amount * vis * 0.1
        self._clamp_view(total)
        self.draw_timeline()

    def _on_timeline_wheel(self, event):
        total = max(0.1, self.app.project.total_duration)
        vis = total / self.zoom
        if event.state & 0x1:  # shift → pan
            direction = 1 if (getattr(event, "num", 0) == 4 or getattr(event, "delta", 0) > 0) else -1
            self.view_start -= direction * vis * 0.12
            self._clamp_view(total)
            self.draw_timeline()
            return
        wheel_up = getattr(event, "num", 0) == 4 or getattr(event, "delta", 0) > 0
        factor = 1.4 if wheel_up else 1 / 1.4
        w, total, vis, left, right, span = self._timeline_metrics()
        frac = _clamp((event.x - left) / span, 0.0, 1.0)
        self._zoom_to(self.zoom * factor, frac)

    def _on_timeline_press(self, event):
        self._tl_dragging = True
        self._seek_from_x(event.x)

    def _on_timeline_release(self, _event):
        self._tl_dragging = False

    def _on_timeline_motion(self, event):
        _w, total, vis, left, right, span = self._timeline_metrics()
        time_at = _clamp(self.view_start + (event.x - left) / span * vis, 0.0, total)
        if self._tl_dragging:
            self.set_time(time_at)
        else:
            self._hover_time = time_at
            self.draw_timeline()

    def _on_timeline_leave(self, _event):
        self._hover_time = None
        self.draw_timeline()

    def _seek_from_x(self, x: float):
        _w, total, vis, left, right, span = self._timeline_metrics()
        time_at = _clamp(self.view_start + (x - left) / span * vis, 0.0, total)
        self.set_time(time_at)

    def _nice_step(self, vis: float) -> float:
        for step in TICK_STEPS:
            if vis / step <= 10:
                return step
        return TICK_STEPS[-1]

    @staticmethod
    def _tick_label(seconds: float, step: float) -> str:
        if step < 1:
            return f"{seconds:0.2f}s"
        minutes, sec = divmod(int(round(seconds)), 60)
        if minutes >= 60:
            hours, minutes = divmod(minutes, 60)
            return f"{hours}:{minutes:02d}:{sec:02d}"
        return f"{minutes}:{sec:02d}"

    def draw_timeline(self):
        canvas = self.timeline
        canvas.delete("all")
        w, total, vis, left, right, span = self._timeline_metrics()
        if w < 60:
            return
        self._clamp_view(total)
        vis = total / self.zoom
        left, right = TL_LEFT, max(TL_LEFT + 10, w - TL_RIGHT)
        span = max(1, right - left)

        def x_of(seconds: float) -> float:
            return left + (seconds - self.view_start) / vis * span

        canvas.create_rectangle(0, 0, w, TL_HEIGHT, fill="#0b111a", outline="")

        # ruler ticks
        step = self._nice_step(vis)
        start = math.floor(self.view_start / step) * step
        end = self.view_start + vis
        guard = 0
        while start <= end + step * 0.5 and guard < 200:
            guard += 1
            x = x_of(start)
            if left - 1 <= x <= right + 1:
                canvas.create_line(x, TL_RULER - 6, x, TL_RULER - 1, fill="#46586e")
                canvas.create_text(
                    x + 3, 2, text=self._tick_label(start, step), anchor="nw",
                    fill=MUTED, font=("DejaVu Sans", 8),
                )
            start += step
        canvas.create_line(left, TL_RULER - 1, right, TL_RULER - 1, fill="#243244")

        # row backgrounds + labels
        for label, top, base in TL_ROWS:
            canvas.create_rectangle(left, top, right, top + TL_ROW_H, fill=base, outline="")
            canvas.create_text(
                5, top + TL_ROW_H / 2, text=label, anchor="w", fill=MUTED,
                font=("DejaVu Sans", 7, "bold"),
            )
        canvas.create_text(
            5, TL_RULER - 9, text="TIME", anchor="w", fill="#5b6d84",
            font=("DejaVu Sans", 7, "bold"),
        )

        def bar(start_s: float, end_s: float, top: int, fill: str):
            a = max(left, x_of(start_s))
            b = min(right, x_of(end_s))
            if b > a:
                canvas.create_rectangle(
                    a, top, max(a + 1.5, b), top + TL_ROW_H, fill=fill, outline=""
                )

        project = self.app.project
        bar(0, project.media.duration, TL_ROWS[0][1], "#1d334d")
        for overlay in project.overlays:
            if overlay.enabled:
                color = {"subscribe": RED, "green": GREEN}.get(overlay.kind, ACCENT)
                start = 0.0 if overlay.full else overlay.start
                end = project.media.duration if overlay.full else overlay.end
                bar(start, end, TL_ROWS[0][1], color)
        if project.end.enabled and project.end.path:
            if project.end.mode == "overlay":
                bar(
                    max(0.0, project.media.duration - project.end.duration),
                    project.media.duration, TL_ROWS[0][1], CYAN,
                )
            else:
                bar(project.media.duration, total, TL_ROWS[0][1], CYAN)
        for item in project.texts:
            if item.enabled and item.duration > 0:
                bar(item.start, item.end, TL_ROWS[1][1], ORANGE)
        if project.bgm.enabled and project.bgm.path:
            if project.bgm.full:
                bar(0, project.media.duration, TL_ROWS[2][1], PURPLE)
            else:
                bar(
                    project.bgm.timeline_start,
                    project.bgm.timeline_start + project.bgm.duration,
                    TL_ROWS[2][1], PURPLE,
                )

        # playhead
        px = x_of(self.t)
        if left - 3 <= px <= right + 3:
            canvas.create_line(px, TL_RULER - 3, px, TL_HEIGHT - 12, fill=AMBER, width=2)
            canvas.create_polygon(
                (px - 5, TL_RULER - 5), (px + 5, TL_RULER - 5), (px, TL_RULER + 2),
                fill=AMBER, outline="",
            )

        # hover time tooltip
        if self._hover_time is not None and not self._tl_dragging:
            hx = _clamp(x_of(self._hover_time), left, right)
            label = format_time(self._hover_time)
            tid = canvas.create_text(
                hx, TL_HEIGHT - 6, text=label, anchor="s", fill=TEXT,
                font=("DejaVu Sans", 8, "bold"),
            )
            bbox = canvas.bbox(tid)
            if bbox:
                bg = canvas.create_rectangle(
                    bbox[0] - 4, bbox[1] - 2, bbox[2] + 4, bbox[3] + 2,
                    fill="#1b2432", outline=BORDER,
                )
                canvas.tag_lower(bg, tid)
            canvas.create_line(hx, TL_RULER - 1, hx, TL_HEIGHT - 14, fill="#6c7f96", dash=(2, 3))

        # zoom label + scrollbar
        self.zoom_label.configure(text=f"{self.zoom:.1f}×" if self.zoom < 10 else f"{self.zoom:.0f}×")
        try:
            self.tl_scroll.set(self.view_start / total, min(1.0, (self.view_start + vis) / total))
        except Exception:
            pass

    # ------------------------------------------------------------------ dragging
    def _hit_test(self, x: float, y: float, pad: float = 5.0):
        """Return (kind, id) for the text/overlay under the cursor, topmost first."""
        for kind, boxes in (("txt", self._text_hits), ("ov", self._overlay_hits)):
            for item_id, (left, top, right, bottom) in reversed(list(boxes.items())):
                if left - pad <= x <= right + pad and top - pad <= y <= bottom + pad:
                    return kind, item_id
        return "", ""

    def _on_press(self, event):
        self._drag_kind, self._drag_id = self._hit_test(event.x, event.y)
        if self.playing:
            self.toggle_play()

    def _on_drag(self, event):
        if not self._drag_id:
            return
        x0, y0, dw, dh = self._box
        nx = round(_clamp((event.x - x0) / max(1, dw), 0.0, 1.0), 4)
        ny = round(_clamp((event.y - y0) / max(1, dh), 0.0, 1.0), 4)
        if self._drag_kind == "txt":
            item = self.app.project.find_text(self._drag_id)
            if not item:
                return
            item.x, item.y = nx, ny
            self.render_preview()
            self.app.on_text_moved(item.id)
            return
        overlay = self.app.project.find_overlay(self._drag_id)
        if not overlay:
            return
        ow = max(8, overlay.size * dw)
        oh = max(5, ow / max(0.05, overlay.aspect))
        overlay.x = round(_clamp((event.x - x0 - ow / 2) / max(1, dw - ow), 0.0, 1.0), 4)
        overlay.y = round(_clamp((event.y - y0 - oh / 2) / max(1, dh - oh), 0.0, 1.0), 4)
        self.render_preview()
        self.app.on_overlay_moved(overlay.id)

    def _on_release(self, _event):
        self._drag_id = None
        self._drag_kind = ""
