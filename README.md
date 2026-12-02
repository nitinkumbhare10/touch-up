# TouchUp Studio

Linux ke liye CustomTkinter + FFmpeg se bana video editing tool. YouTube ke **9:16 (Shorts)** ya **16:9** — kisi bhi ratio ki video par subscribe button, green-screen animation, **timed text**, end video aur BGM laga sakein.

## Features

### 1. Overlays
- **Subscribe Button** — built-in styled red button (text/color badal sakte hain) ya apni PNG image.
- **Green Screen Video** — green background apne aap hat jata hai (chroma key), sirf animation dikhti hai aur uske niche original video.
- Start / End timestamp (`00:05.5` ya `5.5` dono chalte hain), playhead se "From ⏱ / To ⏱" button.
- Position: preview me overlay ko **drag** karein ya X% / Y% / Size% sliders.
- Fade in/out, green key color, similarity aur blend adjust.
- Ratio-independent: sab kuch frame ke percentage me hota hai, 16:9 ho ya 9:16.

### 2. Text (naya)
- Kisi bhi **time range** par text — `Start` / `End` timestamp ya playhead se "From ⏱ / To ⏱".
- Kisi bhi jagah position — preview me text ko **drag** karein, ya X% / Y% sliders.
- **Font** system fonts ki list se choose karein, apni `.ttf/.otf/.ttc` file browse karein, aur Bold toggle.
- Size, color (native GTK color picker), outline/stroke, translucent box, fade in/out.
- Multi-line text auto word-wrap hota hai; har text ka apna timeline row (orange) dikhta hai.

### 3. End Card / Video Binding
- Video ke **sabse end** me koi bhi video append karein.
- Us video ka startTime/endTime choose kar sakte hain.
- Source ratio alag ho to black bars (pad) ke saath main video ke resolution par fit hota hai.
- Optional: end video ki audio bhi mix karein.

### 4. BGM
- Apni audio file (mp3/wav/m4a...) background me loop me chalayein.
- Music file me se **kahan se** shuru karna hai (`Music from`), video me **kahan** enter kare (`Video at`), **kitni der** chalana hai (`Play for`).
- Volume (0–2x), fade in, fade out. Original video audio bani rehti hai, BGM uske neeche mix hoti hai.

### 5. Export
- Fast / Balanced / High quality, MP4 (H.264 + AAC), progress bar aur cancel option.

## Install (Linux / Ubuntu-Debian)

```bash
chmod +x install.sh run.sh
./install.sh
./run.sh
```

Agar aap manually install karna chahte hain:

```bash
sudo apt install python3 python3-tk python3-venv ffmpeg zenity
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

## AppImage (portable — kuch install karne ki zaroorat nahi)

Sab kuch bundled hai: Python + tkinter, FFmpeg/ffprobe, aur app khud. Na sudo, na apt.

```bash
./packaging/build_appimage.sh
# -> dist/TouchUp-Studio-1.0.0-x86_64.AppImage
```

Chalane ke liye:

```bash
chmod +x TouchUp-Studio-1.0.0-x86_64.AppImage
./TouchUp-Studio-1.0.0-x86_64.AppImage
```

Ya seedha Desktop par rakh kar double-click karein. Build ke liye pehli baar network
chahiye; downloads `~/.cache/touchup-build` me cache ho jate hain.

AppImage ke andar **Xft-enabled Tk 8.6** bundle hota hai (Ubuntu ke `libtk8.6`,
`libtcl8.6`, `python3-tk` packages). Bundled portable Python ka apna Tk 9 Xft ke bagair
build hota hai, jis se fonts pixelated dikhte the — is liye build script Tk 8.6 use karta
hai. Isse text fontconfig se aata hai aur antialiased/crisp render hota hai.

File chooser Linux Mint ka native GTK dialog hota hai (`zenity` ke zariye) — Mint par
ye pehle se installed hota hai. Agar kisi system par zenity na ho to app Tk ka simple
dialog use kar leti hai (kaam same, look purana).

## Use kaise karein

1. **Import Main Video** se video load karein.
2. **Overlays** tab me button ya green video add karein → timestamp set karein → preview me drag karke position fix karein.
3. **Text** tab me `+ Add Text` → likhein, font/time/position set karein (ya `Ctrl+T`).
4. **End Card** me final video choose karke "Append this video at the end" on karein.
5. **BGM** me audio choose karke loop / time / volume set karein.
6. **Export** me output path aur quality select karke **Render Video** dabayein.

**Shortcuts:** `Space` = play/pause, `Ctrl+O` = import video, `Ctrl+T` = naya text,
`F11` / `⛶` = maximize/restore, `Esc` = maximize se bahar.

**Preview player:** Import ke baad `▶` se video chalti hai (real-time, muted preview).
Transport me `Go to` box hai — wahan `00:12.50` likh kar Enter dabayein, playhead seedha
us exact time par chala jayega.

**Timeline (scroll + stretch):** neeche wali timeline poori video dikhati hai. `+` / `−`
buttons ya mouse wheel se zoom karein (jitna zoom, utni precise seeking), `Fit` se poora
video, `Shift + wheel` se left/right pan, aur timeline par click/drag karke seek karein.
Har tab ka content scrollable hai — chhoti screen par bhi kuch clip nahi hota.

File choose karte waqt Linux Mint ka native **GTK file chooser** khulta hai (zenity ke
zariye — wahi dialog jo Nemo aur baaki Mint apps use karte hain), aur aakhri folder
yaad rehta hai.

## Technical

- UI: CustomTkinter (modern dark theme), antialiased **Xft Tk 8.6** fonts
- Preview: FFmpeg real-time frame streaming + Tkinter canvas overlay dragging
- Rendering: single FFmpeg filter_complex graph
  - `chromakey` → green removal
  - `overlay + enable='between(t,...)'` → timed overlays
  - PIL-rendered transparent PNG + `overlay + enable='between(t,...)'` → timed text
  - `concat` → end video binding
  - `aloop/stream_loop + adelay + amix + volume + afade` → BGM
- Koi external Python video library (MoviePy etc.) nahi chahiye — bas FFmpeg.

## Files

```
main.py                 entry point
requirements.txt        Python dependencies
install.sh / run.sh     installer aur launcher
packaging/
  build_appimage.sh     self-contained AppImage builder (no sudo)
  AppRun                AppImage launcher script
  touchup-studio.desktop  desktop entry
  mkicon.py             app icon generator
touchup/
  models.py             project data
  media.py              ffprobe, frame grab, font discovery, text/subscribe PNGs
  render.py             ffmpeg command builder + render worker
  ui/
    app.py              main window
    preview.py          preview player + draggable overlays/text + timeline
    dialogs.py          native GTK (zenity) file choosers + last-folder memory
    tabs.py             Overlays / Text / End Card / BGM / Export tabs
    widgets.py          styled UI helpers
```
