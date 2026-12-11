# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [1.0.0] - 2026-12-11

First public release.

### Added
- Hardware and wiring guide for the TPMS1 header.
- `oled-temps` systemd service driving a 128x64 SSD1306/SSD1309 OLED over the
  BC-250's PIIX4 SMBus, with partial-screen updates (the bus can't do I2C block writes).
- Built-in screens: boot splash, HUD, System, Trend, plus automatic Now Playing,
  in-game and session-summary screens for Steam and non-Steam games.
- Full-screen over-temperature warning with configurable text and threshold.
- Load-driven mood face, spinning fan, peak-hold load bars.
- Brightness, idle dimming, night-time sleep window and burn-in pixel shift.
- **OLED Control** desktop app (Qt): screen rotation, display and warning settings,
  and a drag-and-drop editor for custom screens with a live preview.
- `install.sh` / `uninstall.sh`, `tools/find_oled.py` bus finder,
  `tools/render_previews.py` for screenshots without hardware.
