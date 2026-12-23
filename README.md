# Listener Sender v2.1 — Linux GUI AppImage (PipeWire & PulseAudio)

## What It Does
**Listener Sender for Linux** is a portable `x86_64` **AppImage** GUI application that captures Linux system audio (compatible with Kubuntu 26.04 LTS, Ubuntu, Arch, Fedora, Debian, and other desktop distros) and streams it wirelessly over local Wi-Fi to one or more iPad **Listener** docks.

## How It Works
1. **Auto-Discovery (`zeroconf` / Bonjour):** Automatically scans local Wi-Fi for `_listenerspeaker._tcp.local.` so you can click your iPad (or `Ctrl+Click` multiple iPads for Multi-Room sync) without typing IP addresses.
2. **PipeWire & PulseAudio Support:** Captures `@DEFAULT_MONITOR@` using `parec` (with automatic fallback to `pw-record`)—works out of the box on Kubuntu 26.04 LTS (`pipewire-pulse`) without extra drivers.
3. **Bandwidth Saver & Lossless Modes:** Toggle between **ADPCM 4:1** (`ADP1`, ~384 kbps) and **Lossless PCM** (`PCM1`, ~1.5 Mbps, 48 kHz Stereo 16-bit).
4. **Remote Control iPad:** Control your iPad's real Control Center system volume (`Vol -`, `Vol +`, slider, `Mute`) and switch 5-band EQ presets (*Flat, Bass Boost, Vocal, Warm, Treble*) directly from the Linux desktop window.
5. **Cross-Distro AppImage Build:** Built on `ubuntu-22.04` in GitHub Actions for broad `glibc` compatibility across both older and newer Linux distributions.

## Build & Release via GitHub CLI (`gh`)
Extract this archive to a local folder, then run:
```bash
git init
git add .
git commit -m "Initial commit Listener Sender Linux AppImage"
git branch -M main
gh repo create listener-sender-linux --public --source=. --remote=origin --push
git tag v2.1.0
git push origin v2.1.0
gh run watch
```

## Run on Kubuntu 26.04 LTS (or any Linux distro)
```bash
chmod +x ListenerSender-x86_64.AppImage
./ListenerSender-x86_64.AppImage
```
*(If FUSE2 is not installed on Ubuntu/Kubuntu, run `./ListenerSender-x86_64.AppImage --appimage-extract-and-run` or install `libfuse2t64`.)*
