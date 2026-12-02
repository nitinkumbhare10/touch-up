#!/usr/bin/env python3
"""TouchUp Studio - Linux video overlay / green screen / BGM tool."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def check_dependencies():
    missing = []
    for module, hint in (
        ("tkinter", "sudo apt install python3-tk"),
        ("customtkinter", "pip install customtkinter"),
        ("PIL", "pip install pillow"),
    ):
        try:
            __import__(module)
        except ImportError:
            missing.append(f"  - {module}  ->  {hint}")
    return missing


def main():
    missing = check_dependencies()
    if missing:
        print("Missing dependencies:\n" + "\n".join(missing))
        print("\nAlso make sure ffmpeg is installed:  sudo apt install ffmpeg")
        sys.exit(1)

    import shutil

    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        print("ffmpeg / ffprobe not found. Install with:  sudo apt install ffmpeg")
        sys.exit(1)

    from touchup.ui.app import TouchUpApp

    app = TouchUpApp()
    app.mainloop()


if __name__ == "__main__":
    main()
