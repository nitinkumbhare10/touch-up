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

IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".bmp")


@dataclass
class BuildResult:
    cmd: List[str]
    filter_complex: str
    duration: float


def _is_image(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in IMAGE_SUFFIXES


def _readable(path: str, role: str, video: bool = True) -> str:
    """Fail early with the file name when a picker got an empty/corrupt file."""
    name = os.path.basename(path or "") or "(no file)"
    if not path or not os.path.exists(path):
        raise ValueError(f"{role} file nahi mili: {name}")
    if os.path.getsize(path) <= 0:
        raise ValueError(
            f"{role} file khaali/corrupt hai (0 bytes): {name}\n"
            "Us file ko dobara choose karein ya delete karein."
        )
    info = probe(path)
    if video and not info.width:
        raise ValueError(f"{role} readable image/video nahi hai: {name}")
    if not video and info.duration <= 0 and not info.has_audio:
        raise ValueError(f"{role} readable audio nahi hai: {name}")
    return path


def _audio_norm(label: str) -> str:
    """Common sample rate / layout so every audio stream can be mixed."""
    return (
        f"{label}aresample=48000,"
        "aformat=sample_fmts=fltp:channel_layouts=stereo"
    )


def build_render_command(project: Project, output: str, quality: str = "Balanced") -> BuildResult:
    """Translate the whole project into a single ffmpeg command."""
    if not project.has_media:
        raise ValueError("Pehle main video import karein (Import Main Video).")
    if not output:
        raise ValueError("Output file path enter karein.")

    src = project.media
    _readable(src.path, "Main video")
    width, height = int(src.width) or 1920, int(src.height) or 1080
    fps = src.fps if 1 <= src.fps <= 120 else 30.0
    main_duration = max(0.1, src.duration)
    preset, crf = QUALITY.get(quality, QUALITY["Balanced"])

    inputs: List[str] = ["-i", src.path]
    input_index = 1

    def add_input(*args: str) -> int:
        nonlocal input_index
        inputs.extend(args)
        index = input_index
        input_index += 1
        return index

    # Main video is normalised once; every later stage works at W x H.
    filters: List[str] = [
        f"[0:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,"
        f"setsar=1,fps={fps:g},format=yuv420p[v0]"
    ]
    current = "[v0]"
    overlay_audio: List[str] = []

    # ---------------- logos, subscribe buttons and green-screen clips ---------
    for overlay in project.overlays:
        if not overlay.enabled:
            continue
        _readable(overlay.source, overlay.title)
        start = 0.0 if overlay.full else max(0.0, overlay.start)
        end = main_duration if overlay.full else min(main_duration, overlay.end)
        duration = max(0.0, end - start)
        if duration <= 0.01:
            continue

        info = probe(overlay.source)
        out_w = max(2, min(width, int(round(safe_number(overlay.size, 0.18) * width))))
        out_aspect = overlay.aspect if overlay.aspect > 0 else (info.aspect if info.width else 3.2)
        out_h = max(2, min(height, int(round(out_w / max(0.05, out_aspect)))))
        olabel = f"[ov{overlay.id}]"
        fade = min(safe_number(overlay.fade), duration / 3.0)
        fade_chain = ""
        if fade > 0.01:
            fade_chain = (
                f",fade=t=in:st=0:d={fade:.3f}:alpha=1"
                f",fade=t=out:st={duration - fade:.3f}:d={fade:.3f}:alpha=1"
            )
        shift = f",setpts=PTS+{start:.3f}/TB"

        if overlay.kind == "green":
            index = add_input("-i", overlay.source)
            src_start = safe_number(overlay.src_start)
            chain = (
                f"[{index}:v]trim=start={src_start:.3f}:end={src_start + duration:.3f},"
                f"setpts=PTS-STARTPTS,"
                f"chromakey=color={chromakey_hex(overlay.key_color)}:"
                f"similarity={safe_number(overlay.similarity, 0.12):.3f}:"
                f"blend={safe_number(overlay.blend, 0.02):.3f},"
                f"format=rgba,scale={out_w}:{out_h}"
                f"{fade_chain}{shift}{olabel}"
            )
            filters.append(chain)

            if overlay.use_audio and info.has_audio:
                delay_ms = int(round(start * 1000))
                alabel = f"[ova{overlay.id}]"
                filters.append(
                    _audio_norm(
                        f"[{index}:a]atrim=start={src_start:.3f}:end={src_start + duration:.3f},"
                        f"asetpts=PTS-STARTPTS,"
                    )
                    + f",adelay={delay_ms}|{delay_ms}{alabel}"
                )
                overlay_audio.append(alabel)
        else:
            # PNG logo or generated subscribe button: a still image, looped.
            index = add_input("-loop", "1", "-framerate", f"{fps:g}", "-i", overlay.source)
            filters.append(
                f"[{index}:v]trim=end={duration:.3f},setpts=PTS-STARTPTS,"
                f"scale={out_w}:{out_h},format=rgba"
                f"{fade_chain}{shift}{olabel}"
            )

        next_label = f"[mix{overlay.id}]"
        filters.append(
            f"{current}{olabel}overlay="
            f"x=(W-w)*{safe_number(overlay.x, 0.5):.4f}:"
            f"y=(H-h)*{safe_number(overlay.y, 0.85):.4f}:"
            f"enable='between(t,{start:.3f},{end:.3f})':eof_action=pass:format=auto"
            f"{next_label}"
        )
        current = next_label

    # ---------------- timed text overlays -------------------------------------
    for text_index, item in enumerate(project.texts):
        if not item.enabled or item.duration <= 0 or not (item.text or "").strip():
            continue
        start = max(0.0, item.start)
        end = min(main_duration, item.end)
        duration = max(0.0, end - start)
        if duration <= 0.01:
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
        index = add_input("-loop", "1", "-framerate", f"{fps:g}", "-i", text_file)

        fade = min(safe_number(item.fade), duration / 3.0)
        fade_chain = ""
        if fade > 0.01:
            fade_chain = (
                f",fade=t=in:st=0:d={fade:.3f}:alpha=1"
                f",fade=t=out:st={duration - fade:.3f}:d={fade:.3f}:alpha=1"
            )
        tlabel = f"[txt{text_index}]"
        filters.append(
            f"[{index}:v]trim=end={duration:.3f},setpts=PTS-STARTPTS,"
            f"scale={out_w}:{out_h},format=rgba{fade_chain}"
            f",setpts=PTS+{start:.3f}/TB{tlabel}"
        )
        # TextItem x/y are the centre of the box (preview draws it the same way).
        x = max(0, min(width - out_w, round(item.x * width - out_w / 2)))
        y = max(0, min(height - out_h, round(item.y * height - out_h / 2)))
        next_label = f"[txtmix{text_index}]"
        filters.append(
            f"{current}{tlabel}overlay=x={x}:y={y}:"
            f"enable='between(t,{start:.3f},{end:.3f})':eof_action=pass:format=auto"
            f"{next_label}"
        )
        current = next_label

    # ---------------- end card -------------------------------------------------
    end = project.end
    end_audio = ""  # filter label with the end-card audio
    total_duration = main_duration
    if end.enabled:
        _readable(end.path, "End card")
        info = probe(end.path)
        image = _is_image(end.path)
        wanted = safe_number(end.duration, 5.0, 0.1)
        if image:
            wanted = min(wanted, 600.0)
        else:
            source_avail = max(0.0, info.duration - safe_number(end.start))
            if source_avail <= 0.05:
                wanted = 0.0
            else:
                wanted = min(wanted, source_avail)

        if wanted > 0.05:
            end_index = (
                add_input("-loop", "1", "-framerate", f"{fps:g}", "-t", f"{wanted:.3f}",
                          "-i", end.path)
                if image else add_input("-i", end.path)
            )
            if image:
                trim = f"trim=end={wanted:.3f},"
                audio_trim = ""
            else:
                trim = (
                    f"trim=start={safe_number(end.start):.3f}:"
                    f"end={safe_number(end.start) + wanted:.3f},"
                )
                audio_trim = (
                    f"atrim=start={safe_number(end.start):.3f}:"
                    f"end={safe_number(end.start) + wanted:.3f},"
                )
            norm = (
                f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,"
                f"setsar=1,fps={fps:g},format=yuv420p"
            )

            if end.mode == "overlay":
                overlay_start = max(0.0, main_duration - wanted)
                filters.append(
                    f"[{end_index}:v]{trim}setpts=PTS-STARTPTS,{norm}"
                    f",setpts=PTS+{overlay_start:.3f}/TB[endov]"
                )
                next_label = "[withEnd]"
                filters.append(
                    f"{current}[endov]overlay="
                    f"x=(W-w)/2:y=(H-h)/2:"
                    f"enable='between(t,{overlay_start:.3f},{main_duration:.3f})':"
                    f"eof_action=pass:format=auto{next_label}"
                )
                current = next_label
                total_duration = main_duration
                if end.use_audio and info.has_audio and not image:
                    delay_ms = int(round(overlay_start * 1000))
                    filters.append(
                        _audio_norm(
                            f"[{end_index}:a]{audio_trim}asetpts=PTS-STARTPTS,"
                        )
                        + f",adelay={delay_ms}|{delay_ms}[enda]"
                    )
                    end_audio = "[enda]"
            else:
                filters.append(f"[{end_index}:v]{trim}setpts=PTS-STARTPTS,{norm}[endv]")
                filters.append(f"{current}[endv]concat=n=2:v=1:a=0[withEnd]")
                current = "[withEnd]"
                total_duration = main_duration + wanted
                if end.use_audio and info.has_audio and not image:
                    filters.append(
                        _audio_norm(
                            f"[{end_index}:a]{audio_trim}asetpts=PTS-STARTPTS,"
                        )
                        + "[enda]"
                    )
                else:
                    filters.append(
                        f"anullsrc=channel_layout=stereo:sample_rate=48000,"
                        f"atrim=duration={wanted:.3f},"
                        f"aformat=sample_fmts=fltp:channel_layouts=stereo[enda]"
                    )
                end_audio = "[enda]"

    # ---------------- main audio bed ------------------------------------------
    if src.has_audio:
        filters.append(
            _audio_norm(
                f"[0:a]atrim=duration={main_duration:.3f},asetpts=PTS-STARTPTS,"
            )
            + f",apad,atrim=duration={main_duration:.3f}[maina]"
        )
    else:
        filters.append(
            f"anullsrc=channel_layout=stereo:sample_rate=48000,"
            f"atrim=duration={main_duration:.3f},"
            f"aformat=sample_fmts=fltp:channel_layouts=stereo[maina]"
        )
    main_audio = "[maina]"

    # ---------------- background music ---------------------------------------
    bgm = project.bgm
    if bgm.enabled:
        _readable(bgm.path, "BGM", video=False)
        timeline_start = 0.0 if bgm.full else safe_number(bgm.timeline_start)
        if timeline_start < main_duration - 0.01:
            bgm_dur = (
                main_duration if bgm.full
                else max(0.1, safe_number(bgm.duration, 10.0, 0.1))
            )
            bgm_dur = min(bgm_dur, main_duration - timeline_start)
            source_start = safe_number(bgm.src_start)
            volume = max(0.0, min(4.0, safe_number(bgm.volume, 0.5)))
            index = add_input(
                *(("-stream_loop", "-1") if bgm.loop else ()), "-i", bgm.path
            )
            chain = _audio_norm(
                f"[{index}:a]atrim=start={source_start:.3f}:"
                f"end={source_start + bgm_dur:.3f},asetpts=PTS-STARTPTS,"
            ) + f",volume={volume:.3f}"

            fade_in = min(safe_number(bgm.fade_in), bgm_dur / 2.0)
            fade_out = min(safe_number(bgm.fade_out), bgm_dur / 2.0)
            if fade_in > 0.01:
                chain += f",afade=t=in:st=0:d={fade_in:.3f}"
            if fade_out > 0.01:
                chain += f",afade=t=out:st={bgm_dur - fade_out:.3f}:d={fade_out:.3f}"
            delay_ms = int(round(timeline_start * 1000))
            if delay_ms > 0:
                chain += f",adelay={delay_ms}|{delay_ms}"
            filters.append(chain + "[bgmraw]")

            if src.has_audio and bgm.ducking:
                # [0:a] is the sidechain key, so the music drops under speech.
                filters.append("[maina]asplit=2[mainmix][sidekey]")
                filters.append(
                    "[bgmraw][sidekey]sidechaincompress="
                    "threshold=0.02:ratio=6:attack=200:release=1000[bgmduck]"
                )
                filters.append(
                    "[mainmix][bgmduck]amix=inputs=2:duration=first:"
                    "dropout_transition=0:normalize=0[ducked]"
                )
                main_audio = "[ducked]"
            else:
                filters.append(
                    f"{main_audio}[bgmraw]amix=inputs=2:duration=first:"
                    f"dropout_transition=0:normalize=0[mainmix]"
                )
                main_audio = "[mainmix]"

    # ---------------- overlay clip audio (SFX on green-screen clips) ----------
    for audio_index, label in enumerate(overlay_audio):
        next_label = f"[sfxmix{audio_index}]"
        filters.append(
            f"{main_audio}{label}amix=inputs=2:duration=first:"
            f"dropout_transition=0:normalize=0{next_label}"
        )
        main_audio = next_label

    # ---------------- final audio --------------------------------------------
    if end_audio:
        if end.mode == "overlay":
            filters.append(
                f"{main_audio}{end_audio}amix=inputs=2:duration=first:"
                f"dropout_transition=0:normalize=0[aout]"
            )
        else:
            filters.append(f"{main_audio}{end_audio}concat=n=2:v=0:a=1[aout]")
    else:
        filters.append(
            f"{main_audio}apad,atrim=duration={total_duration:.3f}[aout]"
        )

    filter_complex = ";".join(filters)

    cmd = [FFMPEG, "-y", *inputs]
    cmd += [
        "-filter_complex", filter_complex,
        "-map", current,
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
