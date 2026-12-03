# Fantech Helios XD3 — Linux Configurator (GUI & CLI)

🌐 **Bahasa:** [English](README.md) | **Bahasa Indonesia**

Konfigurator native Linux untuk mouse wireless **Fantech Helios XD3** (sensor PAW3335, USB VID `0x25A7`, PID `0xFA55` wireless 2.4 GHz / `0xFA56` kabel USB). Dibangun langsung di atas Linux `/dev/hidraw*` tanpa Wine atau virtual machine.

## Fitur Utama

- **USB Polling Rate**: `125 Hz`, `250 Hz`, `500 Hz`, dan `1000 Hz`.
- **DPI Stages (PAW3335)**: 6 stage (`100–16000 DPI`, kelipatan `100`), jumlah stage aktif (`1–6`), dan kustomisasi warna LED tiap stage.
- **Button Remapping**: Ubah fungsi tombol **Side Front** (`forward`), **Side Rear** (`back`), **Top DPI** (`dpi`), serta `left`, `right`, dan `middle` ke aksi mouse, DPI/RGB control, rapid-fire, media keys, atau kombinasi keyboard shortcut.
- **RGB & DPI LED Control**: Mode `steady`, `breathing`, `streaming`, dan `off`, lengkap dengan *brightness* (`1–10`), *effect speed* (`1–10`), dan live silhouette preview.
- **Auto-Sync Hardware DPI**: Saat menekan tombol DPI fisik pada mouse, GUI otomatis membaca perubahan stage aktif dan menyinkronkan data EEPROM.
- **Tersimpan Permanen di Mouse**: Semua perubahan ditulis langsung ke EEPROM onboard mouse.

---

## Screenshots GUI

### Performance & DPI
![Performance & DPI](screenshots/performance-dpi.png)

### Button Remapping
![Buttons](screenshots/buttons.png)

### RGB Lighting
![RGB Lighting](screenshots/rgb-lighting.png)

---

## Persiapan Awal (First Run)

### 1. Clone & Kebutuhan Sistem

- **CLI (`helios_xd3.py`)**: Hanya butuh **Python 3** (memakai library standar Linux, tanpa dependensi eksternal).
- **GUI (`helios_xd3_gui.py`)**: Membutuhkan **Python 3** dan **PySide6** (`>= 6.5.0`).

```bash
git clone https://github.com/GitterBois/fantech-helios-xd3-linux.git
cd fantech-helios-xd3-linux
pip install -r requirements.txt
```

### 2. Izin Akses `/dev/hidraw*` (Tanpa `sudo`)

Agar aplikasi bisa mengakses mouse tanpa hak `root`, pasang aturan `udev` sekali saja:

```bash
sudo tee /etc/udev/rules.d/99-fantech-helios-xd3.rules <<'EOF'
SUBSYSTEM=="hidraw", ATTRS{idVendor}=="25a7", ATTRS{idProduct}=="fa55", MODE="0666"
SUBSYSTEM=="hidraw", ATTRS{idVendor}=="25a7", ATTRS{idProduct}=="fa56", MODE="0666"
EOF
sudo udevadm control --reload-rules && sudo udevadm trigger
```

> **Tips:** Jika belum memasang aturan di atas dan langsung membuka GUI, banner dengan tombol **Install udev Rule** (`pkexec`) akan muncul otomatis ketika izin akses ditolak.

### 3. Uji Koneksi Pertama Kali

Pastikan dongle 2.4 GHz atau kabel USB mouse terhubung. Pada mode wireless 2.4 GHz, mouse masuk mode hemat daya setelah beberapa detik diam—gunakan `-w 15` lalu gerakkan mouse sedikit:

```bash
python3 helios_xd3.py -w 15 status
```

---

## Menjalankan GUI

```bash
python3 helios_xd3_gui.py
```

Ringkasan kontrol di GUI (*Fantech Helios XD3 Studio*):
- **Sidebar & Toolbar Bawah**:
  - **Device & Battery**: Path `/dev/hidraw*` dan persentase baterai.
  - **Wake wait**: Durasi tunggu mouse bangun dari sleep wireless (`0–30s`, default `15s`).
  - **Read from Mouse**: Membaca ulang konfigurasi terbaru dari EEPROM mouse.
  - **Auto-read on mouse DPI**: Sinkronisasi otomatis saat tombol DPI fisik di mouse ditekan.
  - **Apply This Tab** / **Apply All to Mouse**: Menulis pengaturan ke EEPROM mouse.
- **Tab `Performance & DPI`**: Polling rate (`125`–`1000 Hz`), jumlah stage aktif (`1–6`), slider/input DPI (`100–16000`), klik kotak `S1`–`S6` untuk mengganti warna indikator DPI, dan tombol **Load Factory DPI Defaults**.
- **Tab `Buttons`**: Dropdown aksi preset untuk 6 tombol (`forward`, `back`, `dpi`, `left`, `right`, `middle`), input custom `Keyboard Shortcut...` (contoh `ctrl+c`, `alt+tab`, `f5`, `fire:50,3`), serta tombol **Restore Default Buttons**. Minimal 1 tombol dijaga tetap berfungsi sebagai `Left Click`.
- **Tab `RGB Lighting`**: Pengaturan Main RGB (`Steady`, `Breathing`, `Streaming`, `OFF`), color swatch/picker, brightness, effect speed, serta DPI Indicator LED.

---

## Referensi CLI (`helios_xd3.py`)

Format umum:

```bash
python3 helios_xd3.py [-d DEVICE] [-t TIMEOUT] [-w WAIT] <subcommand> ...
```

| Opsi Global | Keterangan | Default |
|---|---|---|
| `-d, --device` | Path device hidraw (mis. `/dev/hidraw1`) | Deteksi otomatis (`0x25A7`) |
| `-t, --timeout` | Timeout respons HID per paket (detik) | `1.5` |
| `-w, --wait` | Waktu tunggu mouse bangun dari sleep wireless (detik) | `0` |

### Contoh Perintah CLI

```bash
# 1. Baca semua pengaturan EEPROM saat ini
python3 helios_xd3.py -w 15 status

# 2. Ubah USB polling rate (125 | 250 | 500 | 1000)
python3 helios_xd3.py -w 15 polling 1000

# 3. Atur Main RGB LED (steady | breathing | streaming | off)
python3 helios_xd3.py -w 15 led steady -c "#FF0000" -b 10
python3 helios_xd3.py -w 15 led steady -c green -b 3
python3 helios_xd3.py -w 15 led breathing -c "#00FFFF" -b 8 -s 4
python3 helios_xd3.py -w 15 led streaming -b 10 -s 6
python3 helios_xd3.py -w 15 led off

# 4. Atur DPI Indicator LED (steady | breathing | off)
python3 helios_xd3.py -w 15 dpi-led steady -b 10
python3 helios_xd3.py -w 15 dpi-led breathing -b 7 -s 3
python3 helios_xd3.py -w 15 dpi-led off

# 5. Atur DPI stage (1-6, nilai 100-16000 kelipatan 100) & warnanya
python3 helios_xd3.py -w 15 dpi 2 1600
python3 helios_xd3.py -w 15 dpi 3 1200 1000 --count 4
python3 helios_xd3.py -w 15 dpi-color 1 "#FF0000"
python3 helios_xd3.py -w 15 dpi-color 2 cyan

# 6. Remap tombol (left | right | middle | back | forward | dpi)
python3 helios_xd3.py -w 15 button forward key:ctrl+c
python3 helios_xd3.py -w 15 button back media:vol_up
python3 helios_xd3.py -w 15 button dpi rgb_toggle
python3 helios_xd3.py -w 15 button forward fire:40,5
python3 helios_xd3.py -w 15 button dpi disabled
```

<details>
<summary>Daftar lengkap warna & aksi tombol CLI</summary>

- **Nama warna**: `red`, `green`, `blue`, `cyan`, `magenta`, `yellow`, `white`, `orange`, `purple`, `pink`, `off` (atau `#RRGGBB` / `R,G,B`).
- **Aksi mouse & fungsi hardware**: `left`, `right`, `middle`, `back`, `forward`, `double_click`, `triple_click`, `fire`, `fire:<interval_ms>,<count>` (`1..255`), `dpi_cycle`, `dpi_plus`, `dpi_minus`, `polling_switch`, `rgb_toggle`, `rgb_mode`, `disabled` (tambahkan `--force` bila ingin melepas satu-satunya tombol `left`).
- **Media keys (`media:<nama>`)**: `play_pause`, `stop`, `prev_track`, `next_track`, `vol_up`, `vol_down`, `mute`, `media_player`, `mail`, `calculator`, `explorer`, `browser_search`, `browser_home`.
- **Keyboard shortcut (`key:<kombinasi>` atau langsung `<kombinasi>`)**: Modifier `ctrl`, `shift`, `alt`, `win`/`super` + hingga 3 tombol (`a`–`z`, `0`–`9`, `f1`–`f12`, `enter`, `esc`, `backspace`, `tab`, `space`, `insert`, `delete`, `home`, `end`, `pageup`, `pagedown`, `up`, `down`, `left`, `right`, `printscreen`, `scrolllock`, `pause`, `capslock`, `minus`, `equal`, `lbracket`, `rbracket`, `backslash`, `semicolon`, `quote`, `grave`, `comma`, `period`, `slash`).

</details>

---

## Troubleshooting

- **`PermissionError` saat membuka `/dev/hidraw*`**:
  Pasang aturan `udev` pada bagian *Persiapan Awal*, lalu cabut-pasang dongle/kabel USB atau jalankan `sudo udevadm trigger`.
- **`Mouse is asleep / offline` atau timeout saat wireless**:
  Tambahkan `-w 15` di CLI (atau pastikan *Wake wait* di GUI `>= 10s`), lalu gerakkan mouse atau klik sekali selama proses baca/tulis berlangsung.
- **Mouse tidak terdeteksi (`FileNotFoundError`)**:
  Jalankan `lsusb | grep -i 25a7` untuk memastikan perangkat terbaca sebagai `25a7:fa55` atau `25a7:fa56`.

---

## Struktur Proyek

```text
fantech-helios-xd3-linux/
├── helios_xd3.py        # CLI & library hidraw
├── helios_xd3_gui.py    # GUI PySide6
├── screenshots/         # Screenshot tampilan GUI
├── requirements.txt
├── LICENSE
├── README.md            # Dokumentasi English
└── README.id.md         # Dokumentasi Bahasa Indonesia
```

## Lisensi

Dirilis di bawah [MIT License](LICENSE).
