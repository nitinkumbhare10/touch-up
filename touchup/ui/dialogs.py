"""Native GTK file choosers (Linux Mint / Cinnamon), with a Tk fallback.

Tk's own file dialog looks dated and ignores the system theme.  When `zenity`
is available (it is by default on Linux Mint) we use it, which opens the same
GTK file chooser that Nemo and other Mint apps use.  The dialog is attached to
the TouchUp window so it behaves like a proper modal file manager.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tkinter.filedialog as fd

TIMEOUT = 1800  # seconds the chooser may stay open

_CONFIG_DIR = os.path.join(
    os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
    "touchup-studio",
)
_LAST_DIR_FILE = os.path.join(_CONFIG_DIR, "lastdir.json")


def _zenity() -> str:
    return shutil.which("zenity") or ""


# ------------------------------------------------------------------ last folder
def _default_dir() -> str:
    for candidate in ("~/Videos", "~/Downloads", "~"):
        path = os.path.expanduser(candidate)
        if os.path.isdir(path):
            return path
    return os.path.expanduser("~")


def last_dir() -> str:
    """Last folder the user picked a file from (falls back to Videos/Home)."""
    try:
        with open(_LAST_DIR_FILE, "r", encoding="utf-8") as handle:
            path = json.load(handle).get("dir", "")
        if path and os.path.isdir(path):
            return path
    except Exception:
        pass
    return _default_dir()


def _remember(path: str) -> None:
    folder = os.path.dirname(os.path.abspath(path))
    if not os.path.isdir(folder):
        return
    try:
        os.makedirs(_CONFIG_DIR, exist_ok=True)
        with open(_LAST_DIR_FILE, "w", encoding="utf-8") as handle:
            json.dump({"dir": folder}, handle)
    except Exception:
        pass


# ------------------------------------------------------------------ zenity glue
def _filters(filetypes) -> list[str]:
    """Convert Tk filetype tuples into zenity filter strings."""
    out: list[str] = []
    for label, patterns in filetypes or []:
        cleaned = []
        for pattern in str(patterns).split():
            pattern = pattern.strip()
            if pattern in ("*.*", "*"):
                cleaned.append("*")
            elif pattern:
                cleaned.append(pattern)
        if cleaned:
            out.append(f"{label} | {' '.join(cleaned)}")
    return out


def _parent_window(parent) -> str:
    """X11 window id for zenity --attach, or '' when not available."""
    if parent is None or os.environ.get("WAYLAND_DISPLAY"):
        return ""
    try:
        return str(int(parent.winfo_toplevel().winfo_id()))
    except Exception:
        return ""


def _run(cmd: list[str]) -> str:
    try:
        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=TIMEOUT,
        )
    except Exception:
        return ""
    if result.returncode != 0:
        return ""
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    return lines[0].strip() if lines else ""


def _base_cmd(title: str, parent) -> list[str]:
    cmd = [_zenity(), "--file-selection", f"--title={title}", "--modal"]
    window = _parent_window(parent)
    if window:
        cmd.append(f"--attach={window}")
    return cmd


# ---------------------------------------------------------------------- public
def ask_open_file(
    title: str = "File choose karein",
    filetypes=None,
    initialdir: str = "",
    parent=None,
) -> str:
    """Open the native GTK/open dialog and return the selected path ('' if cancelled)."""
    start = initialdir or last_dir()
    zenity = _zenity()
    if zenity:
        cmd = _base_cmd(title, parent)
        if start:
            cmd.append(f"--filename={os.path.join(start, '')}")
        for item in _filters(filetypes):
            cmd.append(f"--file-filter={item}")
        path = _run(cmd)
        if path:
            _remember(path)
        return path
    path = fd.askopenfilename(
        title=title, filetypes=filetypes, initialdir=start,
        parent=parent.winfo_toplevel() if parent is not None else None,
    ) or ""
    if path:
        _remember(path)
    return path


def _parse_color(text: str) -> str:
    """Accept zenity's rgb(r,g,b) or a hex colour and return '#RRGGBB'."""
    text = (text or "").strip()
    if text.startswith("#"):
        value = text[1:]
        if len(value) == 3:
            value = "".join(ch * 2 for ch in value)
        if len(value) == 6:
            try:
                int(value, 16)
                return f"#{value.upper()}"
            except ValueError:
                return ""
        return ""
    if text.startswith("rgb(") and text.endswith(")"):
        try:
            parts = [int(round(float(p))) for p in text[4:-1].split(",")]
        except ValueError:
            return ""
        if len(parts) == 3 and all(0 <= p <= 255 for p in parts):
            return "#%02X%02X%02X" % tuple(parts)
    return ""


def pick_color(initial: str = "#FFFFFF", title: str = "Color choose karein", parent=None) -> str:
    """Native GTK colour picker (zenity) with a Tk fallback; returns '' if cancelled."""
    zenity = _zenity()
    if zenity:
        cmd = [zenity, "--color-selection", f"--title={title}", "--modal",
               f"--color={initial or '#FFFFFF'}"]
        window = _parent_window(parent)
        if window:
            cmd.append(f"--attach={window}")
        chosen = _parse_color(_run(cmd))
        if chosen:
            return chosen
        return ""
    from tkinter.colorchooser import askcolor
    chosen = askcolor(
        color=initial, parent=parent.winfo_toplevel() if parent is not None else None,
    )[1]
    return (chosen or "").upper()


def ask_save_file(
    title: str = "Save karein",
    defaultextension: str = "",
    filetypes=None,
    initialfile: str = "",
    parent=None,
) -> str:
    """Open the native GTK/save dialog and return the chosen path ('' if cancelled)."""
    zenity = _zenity()
    if zenity:
        cmd = _base_cmd(title, parent)
        cmd.append("--save")
        cmd.append("--confirm-overwrite")
        if initialfile:
            cmd.append(f"--filename={initialfile}")
        elif last_dir():
            cmd.append(f"--filename={os.path.join(last_dir(), 'output.mp4')}")
        for item in _filters(filetypes):
            cmd.append(f"--file-filter={item}")
        path = _run(cmd)
        if path and defaultextension and not os.path.splitext(path)[1]:
            path += defaultextension
        if path:
            _remember(path)
        return path
    path = fd.asksaveasfilename(
        title=title, defaultextension=defaultextension, filetypes=filetypes,
        initialfile=initialfile, initialdir=last_dir(),
        parent=parent.winfo_toplevel() if parent is not None else None,
    ) or ""
    if path:
        _remember(path)
    return path
