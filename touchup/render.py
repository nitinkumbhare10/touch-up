"""Builds and runs one FFmpeg command from a Project."""

from __future__ import annotations

import os
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from typing import Callable, List, Optional

from .media import (
    FFMPEG,
    chromakey_hex,
    find_font_path,
    make_text_png,
    probe,
    safe_number,
)
from .models import Project

QUALITY = {
    "Fast": ("ultrafast", "28"),
    "Balanced": ("veryfast", "23"),
    "High": ("medium", "18"),
}


@dataclass
class BuildResult:
    cmd: List[str]
    filter_complex: str
    duration: float


def build_render_command(project: Project, output: str, quality: str = "Balanced") -> BuildResult:
    """Translate the whole project into a single ffmpeg command."""
    if not project.has_media:
        raise ValueError("Pehle main video import karein (Import Main Video).")
    if not output:
        raise ValueError("Output file path enter karein.")

    src = project.media
    width, height = int(src.width) or 1920, int(src.height) or 1080
    fps = src.fps if 1 <= src.fps <= 120 else 30.0
    main_duration = max(0.1, src.duration)
    preset, crf = QUALITY.get(quality, QUALITY["Balanced"])

    inputs: List[str] = ["-i", src.path]
    filters: List[str] = ["[0:v]fps=%g,setsar=1,format=yuv420p[base]" % fps]
    current = "[base]"
    input_index = 1

    # ---------------- overlays (subscribe buttons + green screen clips) --------
    for overlay in project.overlays:
        if not overlay.enabled or overlay.duration <= 0 or not os.path.exists(overlay.source or ""):
            continue

        duration = overlay.duration
        out_w = max(2, min(width, int(round(safe_number(overlay.size, 0.18) * width))))
        out_h = max(2, min(height, int(round(out_w / max(0.05, safe_number(overlay.aspect, 3.2, 0.05))))))
        vlabel = f"[{input_index}:v]"
        olabel = f"[ov{overlay.id}]"

        if overlay.kind == "subscribe":
            inputs += ["-loop", "1", "-framerate", "%g" % fps, "-i", overlay.source]
            chain = (
                f"{vlabel}trim=duration={duration:.3f},setpts=PTS-STARTPTS,"
                f"scale={out_w}:{out_h},format=rgba"
            )
        else:
            inputs += ["-i", overlay.source]
            start_src = safe_number(overlay.src_start)
            chain = (
                f"{vlabel}trim=start={start_src:.3f}:end={start_src + duration:.3f},"
                f"setpts=PTS-STARTPTS,"
                f"chromakey=color={chromakey_hex(overlay.key_color)}:"
                f"similarity={safe_number(overlay.similarity, 0.22):.3f}:"
                f"blend={safe_number(overlay.blend, 0.08):.3f},"
                f"scale={out_w}:{out_h},format=rgba"
            )

        fade = min(safe_number(overlay.fade), duration / 3.0)
        if fade > 0.01:
            chain += f",fade=t=in:st=0:d={fade:.3f}:alpha=1"
            chain += f",fade=t=out:st={duration - fade:.3f}:d={fade:.3f}:alpha=1"

        filters.append(chain + olabel)

        x = int(max(0, min(width - out_w, round(safe_number(overlay.x, 0.5) * width - out_w / 2))))
        y = int(max(0, min(height - out_h, round(safe_number(overlay.y, 0.85) * height - out_h / 2))))
        next_label = f"[mix{input_index}]"
        filters.append(
            f"{current}{olabel}overlay=x={x}:y={y}:"
            f"enable='between(t,{overlay.start:.3f},{overlay.end:.3f})':format=auto{next_label}"
        )
        current = next_label
        input_index += 1

    # ---------------- timed text overlays -------------------------------------
    for text_index, item in enumerate(project.texts):
        if not item.enabled or item.duration <= 0 or not (item.text or "").strip():
            continue

        text_dir = os.path.join(tempfile.gettempdir(), "touchup_studio")
        os.makedirs(text_dir, exist_ok=True)
        text_file = os.path.join(text_dir, f"text_{item.id}.png")
        font_path = find_font_path(item.font, item.bold, item.font_path)
        font_size = max(10, int(round(height * safe_number(item.size, 0.06, 0.005))))
        text_w, text_h = make_text_png(
            text_file, item.text, font_path, font_size,
            item.color, int(item.stroke), bool(item.box),
            max_width=max(64, int(width * 0.88)),
        )
        out_w, out_h = min(width, text_w), min(height, text_h)

        duration = item.duration
        inputs += ["-loop", "1", "-framerate", "%g" % fps, "-i", text_file]
        chain = f"[{input_index}:v]trim=duration={duration:.3f},setpts=PTS-STARTPTS,format=rgba"
        fade = min(safe_number(item.fade), duration / 3.0)
        if fade > 0.01:
            chain += f",fade=t=in:st=0:d={fade:.3f}:alpha=1"
            chain += f",fade=t=out:st={duration - fade:.3f}:d={fade:.3f}:alpha=1"
        tlabel = f"[txt{text_index}]"
        filters.append(chain + tlabel)

        x = int(max(0, min(width - out_w, round(item.x * width - out_w / 2))))
        y = int(max(0, min(height - out_h, round(item.y * height - out_h / 2))))
        next_label = f"[txtmix{text_index}]"
        filters.append(
            f"{current}{tlabel}overlay=x={x}:y={y}:"
            f"enable='between(t,{item.start:.3f},{item.end:.3f})':format=auto{next_label}"
        )
        current = next_label
        input_index += 1

    # ---------------- end card (appended video) --------------------------------
    end = project.end
    end_duration = 0.0
    end_has_audio = False
    end_audio_index = -1
    end_stream = None

    if end.enabled and end.path and os.path.exists(end.path):
        info = probe(end.path)
        wanted = end.duration if end.duration > 0 else info.duration
        usable = max(0.0, info.duration - safe_number(end.start))
        if min(wanted, usable) >= 0.05:
            end_stream = info
            end_duration = min(wanted, usable)
            inputs += ["-i", end.path]
            ev = f"[{input_index}:v]"
            chain = (
                f"{ev}trim=start={safe_number(end.start):.3f}:"
                f"end={safe_number(end.start) + end_duration:.3f},setpts=PTS-STARTPTS,"
                f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,"
                f"setsar=1,fps=%g,format=yuv420p[endv]" % fps
            )
            filters.append(chain)
            filters.append(f"{current}[endv]concat=n=2:v=1:a=0[withEnd]")
            current = "[withEnd]"
            end_has_audio = info.has_audio
            end_audio_index = input_index
            input_index += 1

    total_duration = main_duration + end_duration
    video_label = current

    # ---------------- audio bed -------------------------------------------------
    audio_labels: List[str] = []

    if src.has_audio:
        filters.append(f"[0:a]atrim=duration={main_duration:.3f},asetpts=PTS-STARTPTS[a0]")
        audio_labels.append("[a0]")

    bgm = project.bgm
    if bgm.enabled and bgm.path and os.path.exists(bgm.path):
        if bgm.loop:
            inputs += ["-stream_loop", "-1"]
        inputs += ["-i", bgm.path]
        bstart = safe_number(bgm.src_start)
        bdur = max(0.1, safe_number(bgm.duration, 10.0, 0.1))
        timeline_start = safe_number(bgm.timeline_start)
        volume = max(0.0, min(4.0, safe_number(bgm.volume, 0.5)))
        chain = (
            f"[{input_index}:a]atrim=start={bstart:.3f}:end={bstart + bdur:.3f},"
            f"asetpts=PTS-STARTPTS,volume={volume:.3f}"
        )
        if timeline_start > 0.001:
            delay_ms = int(round(timeline_start * 1000))
            chain += f",adelay={delay_ms}|{delay_ms}"
        fade_in = min(safe_number(bgm.fade_in), bdur / 2.0)
        fade_out = min(safe_number(bgm.fade_out), bdur / 2.0)
        if fade_in > 0.01:
            chain += f",afade=t=in:st={timeline_start:.3f}:d={fade_in:.3f}"
        if fade_out > 0.01:
            chain += (
                f",afade=t=out:st={timeline_start + bdur - fade_out:.3f}:d={fade_out:.3f}"
            )
        filters.append(chain + "[bgma]")
        audio_labels.append("[bgma]")
        input_index += 1

    if end_has_audio and end.use_audio and end_audio_index >= 0:
        delay_ms = int(round(main_duration * 1000))
        filters.append(
            f"[{end_audio_index}:a]atrim=start={safe_number(end.start):.3f}:"
            f"end={safe_number(end.start) + end_duration:.3f},asetpts=PTS-STARTPTS,"
            f"adelay={delay_ms}|{delay_ms}[enda]"
        )
        audio_labels.append("[enda]")

    if not audio_labels:
        inputs += [
            "-f", "lavfi", "-t", f"{total_duration:.3f}", "-i",
            "anullsrc=channel_layout=stereo:sample_rate=44100",
        ]
        filters.append(f"[{input_index}:a]anull[a0]")
        audio_labels.append("[a0]")

    if len(audio_labels) == 1:
        filters.append(f"{audio_labels[0]}apad,atrim=duration={total_duration:.3f}[aout]")
    else:
        filters.append(
            "".join(audio_labels)
            + f"amix=inputs={len(audio_labels)}:duration=longest:normalize=0,"
            f"apad,atrim=duration={total_duration:.3f}[aout]"
        )

    filter_complex = ";".join(filters)

    cmd = [FFMPEG, "-y", *inputs]
    cmd += [
        "-filter_complex", filter_complex,
        "-map", video_label,
        "-map", "[aout]",
        "-c:v", "libx264",
        "-preset", preset,
        "-crf", crf,
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-movflags", "+faststart",
        "-t", f"{total_duration:.3f}",
        "-progress", "pipe:1",
        "-nostats",
        "-loglevel", "error",
        output,
    ]
    return BuildResult(cmd=cmd, filter_complex=filter_complex, duration=total_duration)


class RenderWorker(threading.Thread):
    """Runs ffmpeg off the GUI thread and reports progress."""

    def __init__(
        self,
        command: List[str],
        duration: float,
        on_progress: Callable[[float], None],
        on_done: Callable[[], None],
        on_error: Callable[[str], None],
    ):
        super().__init__(daemon=True)
        self.command = command
        self.duration = max(0.1, duration)
        self.on_progress = on_progress
        self.on_done = on_done
        self.on_error = on_error
        self.process: Optional[subprocess.Popen] = None
        self.cancelled = False
        self.error = ""
        self.progress = 0.0

    def run(self):
        try:
            self.process = subprocess.Popen(
                self.command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
            )
            assert self.process.stdout is not None
            for line in self.process.stdout:
                line = line.strip()
                if line.startswith("out_time_us="):
                    value = _number(line.split("=", 1)[1])
                    self.progress = min(1.0, value / 1_000_000.0 / self.duration)
                elif line.startswith("out_time_ms="):
                    value = _number(line.split("=", 1)[1])
                    self.progress = min(1.0, value / 1_000_000.0 / self.duration)
                if line.startswith("out_time"):
                    self.on_progress(self.progress)

            stderr = ""
            if self.process.stderr is not None:
                stderr = self.process.stderr.read().strip()
            code = self.process.wait()
            if self.cancelled:
                return
            if code == 0:
                self.progress = 1.0
                self.on_progress(1.0)
                self.on_done()
            else:
                self.error = stderr or f"ffmpeg exit code {code}"
                self.on_error(self.error)
        except Exception as exc:  # pragma: no cover - defensive
            self.error = str(exc)
            self.on_error(self.error)

    def cancel(self):
        self.cancelled = True
        if self.process and self.process.poll() is None:
            self.process.terminate()


def _number(value: str) -> float:
    try:
        return float(value)
    except ValueError:
        return 0.0
