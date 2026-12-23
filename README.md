# Listener Sender v2.2 — Linux Modern GUI AppImage (Speaker + iPad External Mic)

## What It Does
**Listener Sender v2.2** is a portable Linux `x86_64` **AppImage** with a modern KDE Plasma Breeze Dark GUI (CustomTkinter) that turns your iPad into both a **Wi-Fi Speaker Dock** and an **External Microphone** (with hardware Echo & Noise Cancellation on the iPad) for Kubuntu 26.04 LTS and other PipeWire/PulseAudio distros.

## New in v2.2
- **Modern KDE Breeze Dark UI:** Native Plasma 6 Breeze Dark palette (`#1B1E20`/`#232629`/`#3DAEE9`), crisp cards, and segmented EQ controls.
- **iPad External Mic (Virtual Mic on Linux):** Toggle **Aktifkan iPad External Mic** directly in the GUI to automatically create a PipeWire/PulseAudio virtual microphone (`iPad External Mic`), optionally set it as your default Linux input, adjust Mic Gain (50%–200%), and **automatically restore your original Linux default microphone** when stopped or closed.
- **Remote Control & Multi-Room:** Control real iPadOS Control Center volume, mute, and 5-band EQ presets while streaming to one or multiple iPads.

## Build & Release via GitHub CLI (`gh`)
```bash
git add .
git commit -m "Upgrade Linux AppImage to v2.2 (Modern UI + Virtual Mic)"
git push
git tag v2.2.0
git push origin v2.2.0
gh run watch
```
