# Fantech Helios XD3 — Linux Configurator (GUI & CLI)

🌐 **Language:** **English** | [Bahasa Indonesia](README.id.md)

A native Linux configurator for the **Fantech Helios XD3** wireless gaming mouse (PAW3335 sensor, USB VID `0x25A7`, PID `0xFA55` 2.4 GHz wireless / `0xFA56` wired USB). Communicates directly via Linux `/dev/hidraw*` without Wine or a Windows VM.

## Key Features

- **USB Polling Rate**: `125 Hz`, `250 Hz`, `500 Hz`, and `1000 Hz`.
- **DPI Stages (PAW3335)**: 6 stages (`100–16000 DPI`, step `100`), configurable active stage count (`1–6`), and per-stage DPI indicator LED colors.
- **Button Remapping**: Rebind **Side Front** (`forward`), **Side Rear** (`back`), **Top DPI** (`dpi`), as well as `left`, `right`, and `middle` to mouse actions, DPI/RGB toggles, rapid-fire macros, media keys, or keyboard shortcuts.
- **RGB & DPI LED Control**: `steady`, `breathing`, `streaming`, and `off` modes with brightness (`1–10`), effect speed (`1–10`), and a live silhouette preview.
- **Auto-Sync Hardware DPI**: Pressing the physical DPI button on the mouse automatically updates the active stage and syncs EEPROM settings in the GUI.
- **Onboard EEPROM Persistence**: All settings are saved directly to the mouse's onboard memory and persist without background software running.

---

## GUI Screenshots

### Performance & DPI
![Performance & DPI](screenshots/performance-dpi.png)

### Button Remapping
![Buttons](screenshots/buttons.png)

### RGB Lighting
![RGB Lighting](screenshots/rgb-lighting.png)

---

## First Run Setup

### 1. Clone & Requirements

- **CLI (`helios_xd3.py`)**: Requires **Python 3** only (uses pure Python standard library modules, no external packages needed).
- **GUI (`helios_xd3_gui.py`)**: Requires **Python 3** and **PySide6** (`>= 6.5.0`).

```bash
git clone https://github.com/GitterBois/fantech-helios-xd3-linux.git
cd fantech-helios-xd3-linux
pip install -r requirements.txt
```

### 2. `/dev/hidraw*` Permissions (Run Without `sudo`)

By default on Linux, `/dev/hidraw*` devices require `root` permissions. Install a `udev` rule once so both the GUI and CLI can run as a normal user:

```bash
sudo tee /etc/udev/rules.d/99-fantech-helios-xd3.rules <<'EOF'
SUBSYSTEM=="hidraw", ATTRS{idVendor}=="25a7", ATTRS{idProduct}=="fa55", MODE="0666"
SUBSYSTEM=="hidraw", ATTRS{idVendor}=="25a7", ATTRS{idProduct}=="fa56", MODE="0666"
EOF
sudo udevadm control --reload-rules && sudo udevadm trigger
```

> **Tip:** If you launch the GUI before adding the udev rule, a permission banner with an **Install udev Rule** button (`pkexec`) appears automatically when access is denied.

### 3. First Connection Test

Make sure the 2.4 GHz USB receiver or USB cable is plugged in. In wireless mode, the mouse enters power-saving sleep after a few seconds of inactivity—use `-w 15` and move the mouse slightly:

```bash
python3 helios_xd3.py -w 15 status
```

---

## Using the GUI

```bash
python3 helios_xd3_gui.py
```

Overview of controls in *Fantech Helios XD3 Studio*:
- **Sidebar & Bottom Bar**:
  - **Device & Battery**: Shows the detected `/dev/hidraw*` device path and battery percentage.
  - **Wake wait**: Maximum seconds to wait for the wireless mouse to wake from sleep (`0–30s`, default `15s`).
  - **Read from Mouse**: Reads the latest configuration from the mouse EEPROM.
  - **Auto-read on mouse DPI**: Automatically syncs the GUI when the physical DPI button is pressed.
  - **Apply This Tab** / **Apply All to Mouse**: Writes the current tab or all tabs to EEPROM.
- **Tab `Performance & DPI`**: Polling rate (`125`–`1000 Hz`), active DPI stages (`1–6`), per-stage DPI sliders/spinboxes (`100–16000`), clickable `S1`–`S6` badges to change indicator colors, and **Load Factory DPI Defaults**.
- **Tab `Buttons`**: Preset action dropdowns for all 6 buttons (`forward`, `back`, `dpi`, `left`, `right`, `middle`), inline input for `Keyboard Shortcut...` (e.g., `ctrl+c`, `alt+tab`, `f5`, `fire:50,3`), and **Restore Default Buttons**. A built-in guard ensures at least one button remains mapped to `Left Click`.
- **Tab `RGB Lighting`**: Main RGB mode (`Steady`, `Breathing`, `Streaming`, `OFF`), hex input, color picker/swatches, brightness, effect speed, and DPI Indicator LED settings.

---

## CLI Reference (`helios_xd3.py`)

General usage:

```bash
python3 helios_xd3.py [-d DEVICE] [-t TIMEOUT] [-w WAIT] <subcommand> ...
```

| Global Option | Description | Default |
|---|---|---|
| `-d, --device` | Explicit hidraw device path (e.g. `/dev/hidraw1`) | Auto-detect (`0x25A7`) |
| `-t, --timeout` | HID response timeout per packet (seconds) | `1.5` |
| `-w, --wait` | Seconds to wait for wireless mouse wake-up | `0` |

### CLI Examples

```bash
# 1. Read all current EEPROM settings
python3 helios_xd3.py -w 15 status

# 2. Set USB polling rate (125 | 250 | 500 | 1000)
python3 helios_xd3.py -w 15 polling 1000

# 3. Configure Main RGB LED (steady | breathing | streaming | off)
python3 helios_xd3.py -w 15 led steady -c "#FF0000" -b 10
python3 helios_xd3.py -w 15 led steady -c green -b 3
python3 helios_xd3.py -w 15 led breathing -c "#00FFFF" -b 8 -s 4
python3 helios_xd3.py -w 15 led streaming -b 10 -s 6
python3 helios_xd3.py -w 15 led off

# 4. Configure DPI Indicator LED (steady | breathing | off)
python3 helios_xd3.py -w 15 dpi-led steady -b 10
python3 helios_xd3.py -w 15 dpi-led breathing -b 7 -s 3
python3 helios_xd3.py -w 15 dpi-led off

# 5. Set DPI stages (1-6, values 100-16000 step 100) & stage colors
python3 helios_xd3.py -w 15 dpi 2 1600
python3 helios_xd3.py -w 15 dpi 3 1200 1000 --count 4
python3 helios_xd3.py -w 15 dpi-color 1 "#FF0000"
python3 helios_xd3.py -w 15 dpi-color 2 cyan

# 6. Remap physical buttons (left | right | middle | back | forward | dpi)
python3 helios_xd3.py -w 15 button forward key:ctrl+c
python3 helios_xd3.py -w 15 button back media:vol_up
python3 helios_xd3.py -w 15 button dpi rgb_toggle
python3 helios_xd3.py -w 15 button forward fire:40,5
python3 helios_xd3.py -w 15 button dpi disabled
```

<details>
<summary>Full list of supported colors & button actions</summary>

- **Named colors**: `red`, `green`, `blue`, `cyan`, `magenta`, `yellow`, `white`, `orange`, `purple`, `pink`, `off` (also `#RRGGBB` or `R,G,B`).
- **Mouse & hardware actions**: `left`, `right`, `middle`, `back`, `forward`, `double_click`, `triple_click`, `fire`, `fire:<interval_ms>,<count>` (`1..255`), `dpi_cycle`, `dpi_plus`, `dpi_minus`, `polling_switch`, `rgb_toggle`, `rgb_mode`, `disabled` (pass `--force` only if intentionally unmapping the sole `left` click button).
- **Media keys (`media:<name>`)**: `play_pause`, `stop`, `prev_track`, `next_track`, `vol_up`, `vol_down`, `mute`, `media_player`, `mail`, `calculator`, `explorer`, `browser_search`, `browser_home`.
- **Keyboard shortcuts (`key:<combo>` or `<combo>`)**: Modifiers `ctrl`, `shift`, `alt`, `win`/`super` + up to 3 keys (`a`–`z`, `0`–`9`, `f1`–`f12`, `enter`, `esc`, `backspace`, `tab`, `space`, `insert`, `delete`, `home`, `end`, `pageup`, `pagedown`, `up`, `down`, `left`, `right`, `printscreen`, `scrolllock`, `pause`, `capslock`, `minus`, `equal`, `lbracket`, `rbracket`, `backslash`, `semicolon`, `quote`, `grave`, `comma`, `period`, `slash`).

</details>

---

## Troubleshooting

- **`PermissionError` opening `/dev/hidraw*`**:
  Install the `udev` rule from *First Run Setup*, then replug the USB receiver/cable or run `sudo udevadm trigger`.
- **`Mouse is asleep / offline` or timeout in wireless mode**:
  Pass `-w 15` to the CLI (or keep *Wake wait* in the GUI `>= 10s`), and nudge/move the mouse during reads or writes.
- **Device not found (`FileNotFoundError`)**:
  Run `lsusb | grep -i 25a7` to verify the receiver or mouse shows up as `25a7:fa55` or `25a7:fa56`.

---

## Project Structure

```text
fantech-helios-xd3-linux/
├── helios_xd3.py        # CLI & hidraw library
├── helios_xd3_gui.py    # PySide6 Studio GUI
├── screenshots/         # GUI screenshots
├── requirements.txt
├── LICENSE
├── README.md            # English documentation
└── README.id.md         # Indonesian documentation
```

## License

Released under the [MIT License](LICENSE).
