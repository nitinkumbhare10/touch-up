"""Small FFmpeg/FFprobe helpers used by the GUI: probing, frames, button art."""

from __future__ import annotations

import io
import json
import math
import os
import re
import shutil
import subprocess
from functools import lru_cache
from typing import Optional

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .models import MediaInfo


FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"


def format_time(seconds: float) -> str:
    seconds = max(0.0, float(seconds or 0.0))
    minutes, sec = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{int(hours):02d}:{int(minutes):02d}:{sec:05.2f}"
    return f"{int(minutes):02d}:{sec:05.2f}"


def parse_time(value: str, default: float = 0.0) -> float:
    """Accept seconds, mm:ss or hh:mm:ss."""
    value = (value or "").strip()
    if not value:
        return default
    try:
        parts = value.split(":")
        if len(parts) == 1:
            return max(0.0, float(parts[0]))
        result = 0.0
        for part in parts:
            result = result * 60 + float(part)
        return max(0.0, result)
    except ValueError:
        return default


def run_quiet(cmd: list[str], timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout,
    )


def probe(path: str) -> MediaInfo:
    """Read resolution / duration / fps / audio presence with ffprobe."""
    info = MediaInfo(path=path)
    if not path or not os.path.exists(path):
        return info

    cmd = [
        FFPROBE,
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=codec_type,width,height,avg_frame_rate,duration,side_data_list,tags",
        "-of",
        "json",
        path,
    ]
    try:
        result = run_quiet(cmd, timeout=30)
        data = json.loads(result.stdout or "{}")
    except Exception:
        return info

    for stream in data.get("streams", []):
        if stream.get("codec_type") == "video" and not info.width:
            info.width = int(stream.get("width") or info.width)
            info.height = int(stream.get("height") or info.height)
            # Phone videos are often 1920x1080 with a 90° rotation tag.
            # FFmpeg autorotates while decoding, so report the displayed size.
            rotation = 0
            for side in stream.get("side_data_list", []) or []:
                if side.get("rotation") is not None:
                    try:
                        rotation = int(float(side["rotation"])) % 360
                    except (TypeError, ValueError):
                        rotation = 0
            if not rotation:
                try:
                    rotation = int(float((stream.get("tags") or {}).get("rotate", 0))) % 360
                except (TypeError, ValueError):
                    rotation = 0
            if rotation in (90, 270):
                info.width, info.height = info.height, info.width
            rate = str(stream.get("avg_frame_rate") or "30/1")
            try:
                num, den = rate.split("/")
                fps = float(num) / float(den) if float(den) else 30.0
            except (ValueError, ZeroDivisionError):
                fps = 30.0
            info.fps = fps if 1 <= fps <= 240 else 30.0
        elif stream.get("codec_type") == "audio":
            info.has_audio = True
            try:
                info.audio_duration = float(stream.get("duration") or 0.0)
            except ValueError:
                pass

    try:
        info.duration = float(data.get("format", {}).get("duration") or 0.0)
    except (TypeError, ValueError):
        info.duration = 0.0
    return info


def grab_frame(path: str, timestamp: float, width: int = 640) -> Optional[Image.Image]:
    """Extract one frame as a PIL image."""
    if not path or not os.path.exists(path):
        return None
    timestamp = max(0.0, timestamp)
    cmd = [
        FFMPEG,
        "-v",
        "error",
        "-ss",
        f"{timestamp:.3f}",
        "-i",
        path,
        "-frames:v",
        "1",
        "-vf",
        f"scale={max(64, width)}:-2",
        "-f",
        "image2pipe",
        "-vcodec",
        "png",
        "pipe:1",
    ]
    try:
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
        if result.returncode != 0 or not result.stdout:
            return None
        return Image.open(io.BytesIO(result.stdout)).convert("RGB")
    except Exception:
        return None


def _font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    names = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
    ]
    for name in names:
        if os.path.exists(name):
            return ImageFont.truetype(name, size)
    return ImageFont.load_default(size=size)


def make_subscribe_png(
    path: str,
    label: str = "SUBSCRIBE",
    accent: str = "#FF0033",
) -> str:
    """Generate a clean YouTube-style subscribe button PNG with alpha."""
    W, H = 720, 225
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))

    # soft shadow
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle((18, 26, W - 18, H - 16), radius=48, fill=(0, 0, 0, 150))
    shadow = shadow.filter(ImageFilter.GaussianBlur(14))
    canvas.alpha_composite(shadow)

    draw = ImageDraw.Draw(canvas)
    r, g, b = _hex_rgb(accent)

    # subtle vertical gradient
    body = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bd = ImageDraw.Draw(body)
    for y in range(18, H - 28):
        t = (y - 18) / max(1, H - 46)
        shade = (int(r * (1 - 0.18 * t)), int(g * (1 - 0.18 * t)), int(b * (1 - 0.18 * t)))
        bd.line((24, y, W - 24, y), fill=(*shade, 255))
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle((24, 18, W - 24, H - 28), radius=42, fill=255)
    canvas.paste(body, (0, 0), mask)

    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle(
        (24, 18, W - 24, H - 28), radius=42, outline=(255, 255, 255, 70), width=3
    )

    # bell icon
    bell = [
        (104, 101), (118, 80), (118, 66), (128, 58), (138, 66),
        (138, 80), (152, 101), (152, 113), (104, 113),
    ]
    draw.polygon(bell, fill=(255, 255, 255, 255))
    draw.ellipse((126, 116, 140, 130), fill=(255, 255, 255, 255))
    draw.rounded_rectangle((120, 132, 146, 139), radius=3, fill=(255, 255, 255, 255))

    text = (label or "SUBSCRIBE").strip() or "SUBSCRIBE"
    font_size = 74
    font = _font(font_size)
    max_w = W - 210
    while font_size > 22 and draw.textbbox((0, 0), text, font=font)[2] > max_w:
        font_size -= 2
        font = _font(font_size)
    box = draw.textbbox((0, 0), text, font=font)
    tw, th = box[2] - box[0], box[3] - box[1]
    draw.text(
        (180 + (max_w - tw) / 2, (H - 10 - th) / 2 - box[1]),
        text,
        font=font,
        fill=(255, 255, 255, 255),
    )

    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    canvas.save(path)
    return path


def _hex_rgb(value: str) -> tuple[int, int, int]:
    value = (value or "#FF0033").strip().lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    try:
        return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
    except ValueError:
        return (255, 0, 51)


def chromakey_hex(color: str) -> str:
    r, g, b = _hex_rgb(color)
    return f"0x{r:02X}{g:02X}{b:02X}"


# --------------------------------------------------------------------- fonts
_FONT_SUFFIXES = {
    "regular", "normal", "book", "medium", "standard", "bold", "italic",
    "oblique", "bolditalic", "italicbold", "semibold", "demibold", "extrabold",
    "ultrabold", "black", "light", "thin",
}


def font_search_dirs() -> list[str]:
    """Directories scanned for usable .ttf/.otf font files."""
    dirs: list[str] = []
    bundled = os.environ.get("TOUCHUP_FONTS_DIR", "")
    if bundled:
        dirs.append(bundled)
    dirs += [
        "/usr/share/fonts",
        os.path.expanduser("~/.local/share/fonts"),
        os.path.expanduser("~/.fonts"),
    ]
    return [d for d in dirs if d and os.path.isdir(d)]


def _font_family(name: str) -> str:
    stem = os.path.splitext(name)[0]
    # variable-font axis suffix, e.g. UbuntuSans[wdth,wght]
    stem = re.sub(r"\[[^\]]*\]", "", stem)
    parts = re.split(r"[-_ ]+", stem)
    words = [p for p in parts if p.lower() not in _FONT_SUFFIXES]
    family = " ".join(words) or stem
    # DejaVuSans -> DejaVu Sans (but keep the brand spelling intact)
    family = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", family)
    family = family.replace("Deja Vu", "DejaVu")
    return re.sub(r"\s+", " ", family).strip()


@lru_cache(maxsize=1)
def _scan_fonts() -> tuple[dict, ...]:
    families: dict[str, dict] = {}
    for root in font_search_dirs():
        for dirpath, _dirs, files in os.walk(root):
            for name in files:
                if not name.lower().endswith((".ttf", ".otf")):
                    continue
                # Static files are far more reliable for FFmpeg drawtext.
                if "[" in name:
                    continue
                path = os.path.join(dirpath, name)
                lower = name.lower()
                family = _font_family(name)
                bold = "bold" in lower
                italic = "italic" in lower or "oblique" in lower
                key = "bolditalic" if bold and italic else "bold" if bold else "italic" if italic else "regular"
                entry = families.setdefault(family, {"family": family, "regular": "", "bold": ""})
                current = entry.get(key) or ""
                if not current or len(path) < len(current):
                    entry[key] = path

    result = []
    for family in sorted(families, key=str.lower):
        entry = families[family]
        if entry["regular"] or entry["bold"]:
            result.append({
                "family": family,
                "regular": entry["regular"] or entry["bold"],
                "bold": entry["bold"] or entry["regular"],
            })
    return tuple(result)


def list_fonts() -> list[dict]:
    """Group installed font files into families: family / regular / bold paths."""
    return list(_scan_fonts())


def find_font_path(family: str, bold: bool = False, custom: str = "") -> str:
    """Resolve a font family (+bold) or an explicit custom file to a path."""
    if custom and os.path.exists(custom):
        return custom
    wanted = (family or "").strip().lower()
    fonts = _scan_fonts()
    for entry in fonts:
        if entry["family"].lower() == wanted:
            return entry["bold" if bold else "regular"]
    for entry in fonts:
        if entry["family"].lower() == "dejavu sans":
            return entry["bold" if bold else "regular"]
    return fonts[0]["regular"] if fonts else ""


def filter_escape(value: str) -> str:
    """Escape a path/value for use inside an FFmpeg filtergraph."""
    return str(value).replace("\\", "\\\\").replace("'", "\\'").replace(":", "\\:")


def text_layout(
    text: str,
    font: ImageFont.FreeTypeFont,
    font_size: int,
    max_width: int,
    stroke: int = 0,
) -> dict:
    """Word-wrap text and return the exact transparent box metrics."""
    measure = ImageDraw.Draw(Image.new("L", (8, 8)))
    stroke = int(max(0, min(16, stroke)))
    lines: list[str] = []
    for raw in (text or "").splitlines() or [""]:
        words = raw.split()
        if not words:
            lines.append("")
            continue
        current = ""
        for word in words:
            trial = f"{current} {word}".strip()
            bbox = measure.textbbox((0, 0), trial, font=font, stroke_width=stroke)
            if bbox[2] - bbox[0] <= max_width or not current:
                current = trial
            else:
                lines.append(current)
                current = word
        lines.append(current)

    sizes = []
    for line in lines:
        bbox = measure.textbbox((0, 0), line or " ", font=font, stroke_width=stroke)
        sizes.append((bbox[2] - bbox[0] + 2 * stroke, bbox[3] - bbox[1] + 2 * stroke))

    pad_x, pad_y = 12 + stroke, 10 + stroke
    gap = max(2, int(font_size * 0.16))
    width = max(w for w, _ in sizes) + 2 * pad_x
    height = sum(h for _, h in sizes) + gap * (len(sizes) - 1) + 2 * pad_y
    return {
        "lines": lines, "sizes": sizes, "pad_x": pad_x, "pad_y": pad_y,
        "gap": gap, "width": max(16, width), "height": max(16, height),
    }


def load_font(path: str, size: int) -> ImageFont.FreeTypeFont:
    """Load a font file, falling back to a bundled/default face."""
    try:
        return ImageFont.truetype(path or "", max(10, int(size)))
    except Exception:
        return _font(max(10, int(size)))


def make_text_png(
    path: str,
    text: str,
    font_path: str,
    font_size: int,
    color: str = "#FFFFFF",
    stroke: int = 2,
    box: bool = False,
    max_width: int = 1200,
) -> tuple[int, int]:
    """Render timed text to a transparent PNG at final video pixel size."""
    font_size = max(10, int(font_size))
    font = load_font(font_path, font_size)
    stroke = int(max(0, min(16, stroke)))
    layout = text_layout(text, font, font_size, max_width, stroke)
    lines, sizes = layout["lines"], layout["sizes"]
    pad_x, pad_y, gap = layout["pad_x"], layout["pad_y"], layout["gap"]
    width, height = layout["width"], layout["height"]

    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    if box:
        draw.rounded_rectangle(
            (1, 1, width - 2, height - 2), radius=min(20, height // 4),
            fill=(0, 0, 0, 118), outline=(255, 255, 255, 48), width=1,
        )

    r, g, b = _hex_rgb(color)
    y = pad_y
    for line, (line_w, line_h) in zip(lines, sizes):
        x = (width - line_w) // 2 + stroke
        draw.text(
            (x, y + stroke), line, font=font, fill=(r, g, b, 255),
            stroke_width=stroke, stroke_fill=(0, 0, 0, 255),
        )
        y += line_h + gap

    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    canvas.save(path)
    return width, height


def safe_number(value, default: float = 0.0, minimum: float = 0.0) -> float:
    try:
        number = float(value)
        if math.isfinite(number):
            return max(minimum, number)
    except (TypeError, ValueError):
        pass
    return default
