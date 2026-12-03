#!/usr/bin/env python3
"""
Modern PySide6 configurator GUI for Fantech Helios XD3 wireless mouse.
Reuses helios_xd3.py for Linux hidraw EEPROM communication.
"""

from __future__ import annotations

import math
import os
import select
import shlex
import subprocess
import sys
import threading
import time
from typing import Callable, Optional, Tuple

from PySide6 import QtCore, QtGui, QtWidgets

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import helios_xd3 as hx


UDEV_RULE_CONTENT = (
    'SUBSYSTEM=="hidraw", ATTRS{idVendor}=="25a7", ATTRS{idProduct}=="fa55", MODE="0666"\n'
    'SUBSYSTEM=="hidraw", ATTRS{idVendor}=="25a7", ATTRS{idProduct}=="fa56", MODE="0666"\n'
)
UDEV_RULE_PATH = "/etc/udev/rules.d/99-fantech-helios-xd3.rules"

DEFAULT_DPI_VALUES = [400, 800, 1200, 2400, 3200, 6400]
DEFAULT_DPI_COLORS: list[Tuple[int, int, int]] = [
    (255, 0, 0),
    (0, 0, 255),
    (0, 255, 0),
    (255, 255, 0),
    (0, 255, 255),
    (255, 0, 255),
]

BUTTON_DEFS: list[Tuple[str, str, str, str]] = [
    ("forward", "Side Button Front", "Default: Forward", "SIDE"),
    ("back", "Side Button Rear", "Default: Back", "SIDE"),
    ("dpi", "Top DPI Button", "Default: DPI Cycle", "TOP"),
    ("left", "Left Click", "Default: Left Click", "MAIN"),
    ("right", "Right Click", "Default: Right Click", "MAIN"),
    ("middle", "Middle Scroll Click", "Default: Middle Click", "MAIN"),
]

DEFAULT_BUTTON_ACTIONS: dict[str, str] = {
    "left": "left",
    "right": "right",
    "middle": "middle",
    "back": "back",
    "forward": "forward",
    "dpi": "dpi_cycle",
}

ACTION_CHOICES: list[Tuple[str, str]] = [
    ("Left Click", "left"),
    ("Right Click", "right"),
    ("Middle Click", "middle"),
    ("Back (Side Rear)", "back"),
    ("Forward (Side Front)", "forward"),
    ("Double Click", "double_click"),
    ("Triple Click", "triple_click"),
    ("Fire / Rapid Click (40ms, 5x)", "fire:40,5"),
    ("DPI Cycle", "dpi_cycle"),
    ("DPI +", "dpi_plus"),
    ("DPI -", "dpi_minus"),
    ("Polling Rate Switch", "polling_switch"),
    ("RGB Toggle On/Off", "rgb_toggle"),
    ("RGB Mode Switch", "rgb_mode"),
    ("Media: Play / Pause", "media:play_pause"),
    ("Media: Volume Up", "media:vol_up"),
    ("Media: Volume Down", "media:vol_down"),
    ("Media: Mute", "media:mute"),
    ("Media: Next Track", "media:next_track"),
    ("Media: Previous Track", "media:prev_track"),
    ("Media: Stop", "media:stop"),
    ("Keyboard Shortcut...", "__custom_key__"),
    ("Disabled", "disabled"),
]

SWATCH_COLORS: list[Tuple[str, Tuple[int, int, int]]] = [
    ("Crimson", (255, 0, 40)),
    ("Orange", (255, 110, 0)),
    ("Amber", (255, 210, 0)),
    ("Emerald", (0, 230, 100)),
    ("Cyan", (0, 235, 255)),
    ("Cobalt", (0, 105, 255)),
    ("Violet", (135, 45, 255)),
    ("Magenta", (255, 0, 200)),
    ("Rose", (255, 80, 150)),
    ("Ice White", (245, 248, 255)),
]

STUDIO_QSS = """
* {
    font-family: "Inter", "Segoe UI", "Noto Sans", sans-serif;
}
QMainWindow, QWidget#Root {
    background-color: #0d1016;
    color: #e5e9f0;
    font-size: 13px;
}
QFrame#Sidebar {
    background-color: #12161f;
    border-right: 1px solid #1f2633;
}
QFrame#Card {
    background-color: #151a24;
    border: 1px solid #222a38;
    border-radius: 12px;
}
QFrame#SubCard {
    background-color: #10141c;
    border: 1px solid #1e2532;
    border-radius: 10px;
}
QFrame#BottomBar {
    background-color: #12161f;
    border-top: 1px solid #1f2633;
}
QFrame#PermBanner {
    background-color: #2d161e;
    border: 1px solid #7f1d2e;
    border-radius: 10px;
}
QLabel {
    background: transparent;
}
QLabel#SectionTitle {
    font-size: 15px;
    font-weight: 700;
    color: #f3f6fc;
}
QLabel#Muted {
    color: #8792a6;
    font-size: 12px;
}
QLabel#Pill {
    background-color: #1b2230;
    border: 1px solid #283246;
    border-radius: 10px;
    padding: 3px 10px;
    color: #cbd5e1;
    font-size: 12px;
    font-weight: 600;
}
QLabel#ValuePill {
    background-color: #1b2230;
    border: 1px solid #283246;
    border-radius: 6px;
    padding: 3px 8px;
    color: #f1f5f9;
    font-family: monospace;
    font-size: 12px;
    font-weight: 600;
}
QPushButton {
    background-color: #1d2432;
    border: 1px solid #2c364a;
    border-radius: 8px;
    padding: 7px 14px;
    color: #e2e8f0;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #252e40;
    border-color: #3e4b66;
}
QPushButton:pressed {
    background-color: #171d29;
}
QPushButton:disabled {
    background-color: #131720;
    border-color: #1d2330;
    color: #4f5869;
}
QPushButton#NavBtn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 9px;
    text-align: left;
    padding: 10px 14px;
    color: #94a3b8;
    font-size: 13px;
    font-weight: 600;
}
QPushButton#NavBtn:hover {
    background-color: #19202d;
    color: #e2e8f0;
}
QPushButton#NavBtn:checked {
    background-color: #1f2737;
    border-color: #2f3b52;
    border-left: 3px solid #ff2e4c;
    color: #ffffff;
}
QPushButton#TileBtn {
    background-color: #11151e;
    border: 1px solid #232b3b;
    border-radius: 10px;
    padding: 10px 8px;
    color: #94a3b8;
    font-weight: 600;
}
QPushButton#TileBtn:hover {
    background-color: #181e2b;
    border-color: #344058;
    color: #e2e8f0;
}
QPushButton#TileBtn:checked {
    background-color: #231620;
    border: 1.5px solid #ff2e4c;
    color: #ffffff;
}
QPushButton#SmallPillBtn {
    background-color: #11151e;
    border: 1px solid #232b3b;
    border-radius: 7px;
    padding: 5px 10px;
    color: #94a3b8;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#SmallPillBtn:checked {
    background-color: #231620;
    border: 1px solid #ff2e4c;
    color: #ffffff;
}
QPushButton#PrimaryBtn {
    background-color: #ff2e4c;
    border: 1px solid #ff4762;
    border-radius: 9px;
    padding: 9px 22px;
    color: #ffffff;
    font-weight: 700;
}
QPushButton#PrimaryBtn:hover {
    background-color: #ff445f;
}
QPushButton#PrimaryBtn:disabled {
    background-color: #4b1a25;
    border-color: #5e2230;
    color: #9ca3af;
}
QLineEdit, QSpinBox {
    background-color: #10141c;
    border: 1px solid #283142;
    border-radius: 7px;
    padding: 5px 8px;
    color: #f1f5f9;
    font-weight: 600;
}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {
    border-color: #ff2e4c;
}
QComboBox {
    background-color: #10141c;
    border: 1px solid #283142;
    border-radius: 7px;
    padding: 6px 10px;
    color: #f1f5f9;
    font-weight: 600;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}
QComboBox QAbstractItemView {
    background-color: #161b24;
    border: 1px solid #2d3748;
    color: #f1f5f9;
    selection-background-color: #ff2e4c;
    selection-color: #ffffff;
    outline: 0;
}
QSpinBox::up-button, QSpinBox::down-button {
    width: 18px;
    background-color: #1a202d;
    border: none;
}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {
    background-color: #273044;
}
QSlider::groove:horizontal {
    height: 6px;
    background: #222938;
    border-radius: 3px;
}
QSlider::sub-page:horizontal {
    background: #ff2e4c;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #ffffff;
    border: 2px solid #ff2e4c;
    width: 15px;
    height: 15px;
    margin: -5px 0;
    border-radius: 8px;
}
QSlider::handle:horizontal:disabled {
    background: #475569;
    border-color: #334155;
}
QSlider::sub-page:horizontal:disabled {
    background: #334155;
}
QScrollArea, QScrollArea > QWidget > QWidget {
    border: none;
    background-color: #0d1016;
}
"""


class WorkerThread(QtCore.QThread):
    """Runs blocking HID operations off the Qt main thread."""

    finished_ok = QtCore.Signal(object)
    failed = QtCore.Signal(str, bool)

    def __init__(self, fn: Callable[[], object], parent: Optional[QtCore.QObject] = None) -> None:
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:
        try:
            self.finished_ok.emit(self._fn())
        except PermissionError as exc:
            self.failed.emit(str(exc), True)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc), False)


class DeviceMonitorThread(QtCore.QThread):
    """Listens for unsolicited HID 0x09 / cmd 0x0A events (e.g. physical DPI button)."""

    hw_event = QtCore.Signal(dict)

    def __init__(self, parent: Optional[QtCore.QObject] = None) -> None:
        super().__init__(parent)
        self._stop_event = threading.Event()

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        fd: Optional[int] = None
        try:
            dev_path = hx.find_hidraw_device()
            fd = os.open(dev_path, os.O_RDONLY | os.O_NONBLOCK)
            while not self._stop_event.is_set():
                r, _, _ = select.select([fd], [], [], 0.15)
                if not r or self._stop_event.is_set():
                    continue
                try:
                    data = os.read(fd, 64)
                except BlockingIOError:
                    continue
                ev = hx.parse_hardware_event(data)
                if ev is not None:
                    self.hw_event.emit(ev)
        except (FileNotFoundError, PermissionError, OSError):
            return
        finally:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass


class MousePreviewWidget(QtWidgets.QWidget):
    """Live animated top-down silhouette preview of the Helios XD3 RGB zone."""

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(210, 290)
        self._mode = "steady"
        self._color = QtGui.QColor(255, 0, 64)
        self._brightness = 10
        self._speed = 5

        self._anim_timer = QtCore.QTimer(self)
        self._anim_timer.timeout.connect(self.update)
        self._anim_timer.start(33)

    def set_lighting(self, mode: str, rgb: Tuple[int, int, int], brightness: int, speed: int) -> None:
        self._mode = mode
        self._color = QtGui.QColor(*rgb)
        self._brightness = brightness
        self._speed = speed
        self.update()

    def _current_glow(self) -> QtGui.QColor:
        if self._mode == "off":
            return QtGui.QColor(35, 42, 54, 90)
        br = max(0.12, self._brightness / 10.0)
        t = time.monotonic()
        if self._mode == "streaming":
            hue = (t * (0.12 + self._speed * 0.055)) % 1.0
            c = QtGui.QColor.fromHsvF(hue, 0.95, 1.0)
            c.setAlphaF(br)
            return c
        if self._mode == "breathing":
            freq = 0.25 + self._speed * 0.11
            pulse = 0.15 + 0.85 * (0.5 - 0.5 * math.cos(t * freq * math.pi * 2))
            c = QtGui.QColor(self._color)
            c.setAlphaF(br * pulse)
            return c
        c = QtGui.QColor(self._color)
        c.setAlphaF(br)
        return c

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:  # noqa: N802
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()
        cx, cy = w / 2.0, h / 2.0
        mw, mh = 118.0, 212.0
        left, top = cx - mw / 2.0, cy - mh / 2.0

        glow = self._current_glow()

        # Ambient underglow halo
        if self._mode != "off":
            halo_grad = QtGui.QRadialGradient(cx, cy + 44, 110)
            c_outer = QtGui.QColor(glow)
            c_outer.setAlpha(int(glow.alpha() * 0.42))
            c_fade = QtGui.QColor(glow)
            c_fade.setAlpha(0)
            halo_grad.setColorAt(0.0, c_outer)
            halo_grad.setColorAt(1.0, c_fade)
            p.setPen(QtCore.Qt.PenStyle.NoPen)
            p.setBrush(halo_grad)
            p.drawEllipse(QtCore.QPointF(cx, cy + 36), 108, 128)

        # Mouse shell path
        body = QtGui.QPainterPath()
        body.addRoundedRect(QtCore.QRectF(left, top, mw, mh), 54, 58)

        shell_grad = QtGui.QLinearGradient(left, top, left, top + mh)
        shell_grad.setColorAt(0.0, QtGui.QColor("#232938"))
        shell_grad.setColorAt(0.5, QtGui.QColor("#1a1f2b"))
        shell_grad.setColorAt(1.0, QtGui.QColor("#141821"))
        p.setBrush(shell_grad)
        p.setPen(QtGui.QPen(QtGui.QColor("#333d52"), 1.6))
        p.drawPath(body)

        # Button split + scroll wheel
        p.setPen(QtGui.QPen(QtGui.QColor("#0f131b"), 1.5))
        p.drawLine(QtCore.QPointF(cx, top + 4), QtCore.QPointF(cx, top + 68))
        p.drawLine(QtCore.QPointF(left + 8, top + 72), QtCore.QPointF(left + mw - 8, top + 72))

        wheel_rect = QtCore.QRectF(cx - 7, top + 24, 14, 30)
        p.setBrush(QtGui.QColor("#0d1016"))
        p.setPen(QtGui.QPen(QtGui.QColor("#3d4963"), 1.2))
        p.drawRoundedRect(wheel_rect, 5, 5)

        # DPI button + tiny DPI indicator LED
        dpi_rect = QtCore.QRectF(cx - 4, top + 61, 8, 13)
        p.setBrush(QtGui.QColor("#283142"))
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.drawRoundedRect(dpi_rect, 3, 3)

        # Rear glowing RGB strip (Helios XD3 bottom arc)
        arc_rect = QtCore.QRectF(left + 12, top + mh - 66, mw - 24, 54)
        p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        pen_glow = QtGui.QPen(glow, 6.0, QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap)
        p.setPen(pen_glow)
        p.drawArc(arc_rect, 200 * 16, 140 * 16)

        # Fantech-style glowing logo mark on palm rest
        logo_rect = QtCore.QRectF(cx - 12, cy + 28, 24, 24)
        p.setPen(QtGui.QPen(glow, 2.2))
        p.drawEllipse(logo_rect)
        p.setBrush(glow)
        p.drawEllipse(QtCore.QPointF(cx, cy + 40), 4, 4)


class DpiStageRow(QtWidgets.QFrame):
    """Single DPI stage row with clickable stage color dot, slider, and spinbox."""

    color_clicked = QtCore.Signal(int)
    value_changed = QtCore.Signal(int, int)

    def __init__(self, stage_idx: int, initial_dpi: int, initial_color: Tuple[int, int, int]) -> None:
        super().__init__()
        self.setObjectName("SubCard")
        self.stage_idx = stage_idx
        self._color = initial_color

        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(12)

        self.stage_btn = QtWidgets.QPushButton(f"S{stage_idx + 1}")
        self.stage_btn.setFixedSize(38, 28)
        self.stage_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.stage_btn.clicked.connect(lambda: self.color_clicked.emit(self.stage_idx))
        lay.addWidget(self.stage_btn)

        self.slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.slider.setRange(1, 160)  # 100..16000 in 100 DPI steps
        self.slider.setValue(max(1, min(160, initial_dpi // 100)))
        lay.addWidget(self.slider, 1)

        self.spin = QtWidgets.QSpinBox()
        self.spin.setRange(100, 16000)
        self.spin.setSingleStep(100)
        self.spin.setSuffix(" DPI")
        self.spin.setFixedWidth(108)
        self.spin.setValue(initial_dpi)
        lay.addWidget(self.spin)

        self.active_tag = QtWidgets.QLabel("ACTIVE")
        self.active_tag.setFixedWidth(58)
        self.active_tag.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.active_tag.setStyleSheet(
            "background-color: #16302b; border: 1px solid #10b981; "
            "color: #34d399; border-radius: 6px; font-size: 10px; font-weight: 700; padding: 2px;"
        )
        self.active_tag.hide()
        lay.addWidget(self.active_tag)

        self.slider.valueChanged.connect(self._on_slider)
        self.spin.valueChanged.connect(self._on_spin)
        self.set_color(initial_color)

    def _on_slider(self, step_val: int) -> None:
        dpi = step_val * 100
        self.spin.blockSignals(True)
        self.spin.setValue(dpi)
        self.spin.blockSignals(False)
        self.value_changed.emit(self.stage_idx, dpi)

    def _on_spin(self, dpi: int) -> None:
        snapped = max(100, min(16000, round(dpi / 100) * 100))
        self.slider.blockSignals(True)
        self.slider.setValue(snapped // 100)
        self.slider.blockSignals(False)
        self.value_changed.emit(self.stage_idx, snapped)

    def set_dpi(self, dpi: int) -> None:
        snapped = max(100, min(16000, round(dpi / 100) * 100))
        self.slider.blockSignals(True)
        self.spin.blockSignals(True)
        self.slider.setValue(snapped // 100)
        self.spin.setValue(snapped)
        self.slider.blockSignals(False)
        self.spin.blockSignals(False)

    def dpi(self) -> int:
        return max(100, min(16000, round(self.spin.value() / 100) * 100))

    def set_color(self, rgb: Tuple[int, int, int]) -> None:
        self._color = rgb
        r, g, b = rgb
        luma = 0.299 * r + 0.587 * g + 0.114 * b
        fg = "#0f172a" if luma > 150 else "#ffffff"
        self.stage_btn.setStyleSheet(
            f"background-color: rgb({r},{g},{b}); color: {fg}; "
            "border: 1px solid rgba(255,255,255,0.28); border-radius: 7px; "
            "font-weight: 800; font-size: 11px; padding: 0;"
        )
        self.stage_btn.setToolTip(f"Stage {self.stage_idx + 1} color: #{r:02X}{g:02X}{b:02X} (click to edit)")

    def color(self) -> Tuple[int, int, int]:
        return self._color

    def set_stage_enabled(self, enabled: bool, is_active: bool) -> None:
        self.slider.setEnabled(enabled)
        self.spin.setEnabled(enabled)
        self.active_tag.setVisible(is_active and enabled)
        self.setStyleSheet(
            "" if enabled else "QFrame#SubCard { background-color: #0e1118; border-color: #181d27; opacity: 0.6; }"
        )


class ButtonAssignRow(QtWidgets.QFrame):
    """Single physical mouse button row with action preset dropdown + custom key/fire input."""

    def __init__(
        self,
        btn_key: str,
        title: str,
        subtitle: str,
        zone: str,
        default_action: str,
        parent: Optional[QtWidgets.QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.btn_key = btn_key
        self.setObjectName("SubCard")

        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(10)

        tag = QtWidgets.QLabel(zone)
        tag.setFixedWidth(48)
        tag.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        if zone in ("SIDE", "TOP"):
            tag.setStyleSheet(
                "background-color: rgba(255, 46, 76, 0.16); border: 1px solid #ff2e4c; "
                "color: #ff7589; border-radius: 6px; font-size: 10px; font-weight: 800; padding: 3px;"
            )
        else:
            tag.setStyleSheet(
                "background-color: #1c222e; border: 1px solid #2d3748; "
                "color: #94a3b8; border-radius: 6px; font-size: 10px; font-weight: 700; padding: 3px;"
            )
        lay.addWidget(tag)

        name_col = QtWidgets.QVBoxLayout()
        name_col.setSpacing(1)
        lbl = QtWidgets.QLabel(title)
        lbl.setStyleSheet("font-weight: 700; color: #f1f5f9; font-size: 13px;")
        sub = QtWidgets.QLabel(subtitle)
        sub.setObjectName("Muted")
        sub.setStyleSheet("font-size: 11px; color: #64748b;")
        name_col.addWidget(lbl)
        name_col.addWidget(sub)
        name_wrap = QtWidgets.QWidget()
        name_wrap.setLayout(name_col)
        name_wrap.setFixedWidth(165)
        lay.addWidget(name_wrap)

        self.combo = QtWidgets.QComboBox()
        for label, value in ACTION_CHOICES:
            self.combo.addItem(label, value)
        self.combo.setMinimumWidth(210)
        lay.addWidget(self.combo, 1)

        self.custom_edit = QtWidgets.QLineEdit()
        self.custom_edit.setPlaceholderText("e.g. ctrl+c, alt+tab, f5, fire:50,3")
        self.custom_edit.setMinimumWidth(185)
        lay.addWidget(self.custom_edit, 1)

        self.combo.currentIndexChanged.connect(self._on_combo_changed)
        self.set_action(default_action)

    def _on_combo_changed(self, _index: int) -> None:
        is_custom = self.combo.currentData() == "__custom_key__"
        self.custom_edit.setEnabled(is_custom)
        if not is_custom:
            self.custom_edit.clear()

    def set_action(self, action: str) -> None:
        """Select matching dropdown preset or populate the custom shortcut field."""
        norm = action.strip().lower()
        idx = self.combo.findData(norm)
        self.combo.blockSignals(True)
        if idx >= 0 and norm != "__custom_key__":
            self.combo.setCurrentIndex(idx)
            self.custom_edit.clear()
            self.custom_edit.setEnabled(False)
        else:
            custom_idx = self.combo.findData("__custom_key__")
            self.combo.setCurrentIndex(custom_idx)
            self.custom_edit.setEnabled(True)
            display = norm[4:] if norm.startswith("key:") else norm
            self.custom_edit.setText(display)
        self.combo.blockSignals(False)

    def action(self) -> str:
        """Return the configured action string for HeliosXD3.set_button()."""
        selected = self.combo.currentData()
        if selected != "__custom_key__":
            return str(selected)
        return self.custom_edit.text().strip().lower()


class HeliosMainWindow(QtWidgets.QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Fantech Helios XD3 Studio")
        self.resize(980, 720)
        self.setMinimumSize(820, 560)

        self._worker: Optional[WorkerThread] = None
        self._monitor: Optional[DeviceMonitorThread] = None
        self._auto_sync_timer = QtCore.QTimer(self)
        self._auto_sync_timer.setSingleShot(True)
        self._auto_sync_timer.setInterval(200)
        self._auto_sync_timer.timeout.connect(lambda: self.read_status(auto=True))

        self._main_color: Tuple[int, int, int] = (255, 0, 40)
        self._enabled_dpi_count = 6
        self._active_dpi_stage = 1

        self._build_ui()
        self._update_main_led_ui()
        self._update_dpi_led_ui()
        self._refresh_dpi_stage_states()
        self._refresh_device_badge()

        QtCore.QTimer.singleShot(150, lambda: self.read_status(auto=True))

    def _build_ui(self) -> None:
        root_widget = QtWidgets.QWidget()
        root_widget.setObjectName("Root")
        self.setCentralWidget(root_widget)

        outer = QtWidgets.QHBoxLayout(root_widget)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ================= LEFT SIDEBAR =================
        sidebar = QtWidgets.QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(220)
        sb_lay = QtWidgets.QVBoxLayout(sidebar)
        sb_lay.setContentsMargins(16, 20, 16, 16)
        sb_lay.setSpacing(8)

        brand = QtWidgets.QLabel("HELIOS XD3")
        brand.setStyleSheet("font-size: 18px; font-weight: 800; letter-spacing: 1px; color: #ffffff;")
        sub_brand = QtWidgets.QLabel("PAW3335 • WIRELESS / WIRED")
        sub_brand.setStyleSheet("font-size: 10px; font-weight: 700; letter-spacing: 1px; color: #ff2e4c;")
        sb_lay.addWidget(brand)
        sb_lay.addWidget(sub_brand)
        sb_lay.addSpacing(16)

        self.nav_group = QtWidgets.QButtonGroup(self)
        self.nav_perf_btn = QtWidgets.QPushButton("  Performance && DPI")
        self.nav_perf_btn.setObjectName("NavBtn")
        self.nav_perf_btn.setCheckable(True)
        self.nav_perf_btn.setChecked(True)

        self.nav_rgb_btn = QtWidgets.QPushButton("  RGB Lighting")
        self.nav_rgb_btn.setObjectName("NavBtn")
        self.nav_rgb_btn.setCheckable(True)

        self.nav_btn_btn = QtWidgets.QPushButton("  Buttons")
        self.nav_btn_btn.setObjectName("NavBtn")
        self.nav_btn_btn.setCheckable(True)

        self.nav_group.addButton(self.nav_perf_btn, 0)
        self.nav_group.addButton(self.nav_btn_btn, 1)
        self.nav_group.addButton(self.nav_rgb_btn, 2)
        self.nav_group.idClicked.connect(self._switch_page)

        sb_lay.addWidget(self.nav_perf_btn)
        sb_lay.addWidget(self.nav_btn_btn)
        sb_lay.addWidget(self.nav_rgb_btn)
        sb_lay.addStretch(1)

        # Device info card in sidebar
        dev_card = QtWidgets.QFrame()
        dev_card.setObjectName("Card")
        dc_lay = QtWidgets.QVBoxLayout(dev_card)
        dc_lay.setContentsMargins(12, 12, 12, 12)
        dc_lay.setSpacing(8)

        self.dev_lbl = QtWidgets.QLabel("Device: --")
        self.dev_lbl.setObjectName("Muted")
        self.dev_lbl.setWordWrap(True)
        dc_lay.addWidget(self.dev_lbl)

        self.battery_badge = QtWidgets.QLabel("Battery: --")
        self.battery_badge.setObjectName("Pill")
        dc_lay.addWidget(self.battery_badge)

        wait_row = QtWidgets.QHBoxLayout()
        wait_lbl = QtWidgets.QLabel("Wake wait:")
        wait_lbl.setObjectName("Muted")
        self.wait_spin = QtWidgets.QSpinBox()
        self.wait_spin.setRange(0, 30)
        self.wait_spin.setValue(15)
        self.wait_spin.setSuffix("s")
        self.wait_spin.setFixedWidth(68)
        wait_row.addWidget(wait_lbl)
        wait_row.addStretch(1)
        wait_row.addWidget(self.wait_spin)
        dc_lay.addLayout(wait_row)

        self.refresh_btn = QtWidgets.QPushButton("Read from Mouse")
        self.refresh_btn.clicked.connect(lambda: self.read_status(auto=False))
        dc_lay.addWidget(self.refresh_btn)

        self.auto_sync_chk = QtWidgets.QCheckBox("Auto-read on mouse DPI")
        self.auto_sync_chk.setChecked(True)
        self.auto_sync_chk.setStyleSheet("color: #94a3b8; font-size: 11px;")
        self.auto_sync_chk.toggled.connect(self._on_auto_sync_toggled)
        dc_lay.addWidget(self.auto_sync_chk)

        sb_lay.addWidget(dev_card)
        outer.addWidget(sidebar)

        # ================= RIGHT AREA =================
        right_col = QtWidgets.QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(0)

        # Permission banner (shown only when /dev/hidraw lacks access)
        self.perm_banner = QtWidgets.QFrame()
        self.perm_banner.setObjectName("PermBanner")
        perm_lay = QtWidgets.QHBoxLayout(self.perm_banner)
        perm_lay.setContentsMargins(14, 10, 14, 10)
        perm_lbl = QtWidgets.QLabel(
            "Permission denied on /dev/hidraw*. Install the udev rule once to configure without sudo."
        )
        perm_lbl.setWordWrap(True)
        self.fix_perm_btn = QtWidgets.QPushButton("Install udev Rule")
        self.fix_perm_btn.clicked.connect(self._install_udev_rule)
        perm_lay.addWidget(perm_lbl, 1)
        perm_lay.addWidget(self.fix_perm_btn)
        self.perm_banner.hide()

        banner_wrap = QtWidgets.QVBoxLayout()
        banner_wrap.setContentsMargins(20, 14, 20, 0)
        banner_wrap.addWidget(self.perm_banner)
        right_col.addLayout(banner_wrap)

        self.stack = QtWidgets.QStackedWidget()
        self.stack.addWidget(self._build_performance_page())
        self.stack.addWidget(self._build_buttons_page())
        self.stack.addWidget(self._build_lighting_page())
        right_col.addWidget(self.stack, 1)

        # Bottom action bar
        bottom = QtWidgets.QFrame()
        bottom.setObjectName("BottomBar")
        b_lay = QtWidgets.QHBoxLayout(bottom)
        b_lay.setContentsMargins(20, 12, 20, 12)
        b_lay.setSpacing(12)

        self.status_lbl = QtWidgets.QLabel("Ready")
        self.status_lbl.setObjectName("Muted")
        b_lay.addWidget(self.status_lbl, 1)

        self.apply_page_btn = QtWidgets.QPushButton("Apply This Tab")
        self.apply_page_btn.clicked.connect(self.apply_current_tab)
        b_lay.addWidget(self.apply_page_btn)

        self.apply_all_btn = QtWidgets.QPushButton("Apply All to Mouse")
        self.apply_all_btn.setObjectName("PrimaryBtn")
        self.apply_all_btn.clicked.connect(self.apply_all)
        b_lay.addWidget(self.apply_all_btn)

        right_col.addWidget(bottom)
        outer.addLayout(right_col, 1)

        self._set_main_color(self._main_color)

    def _build_performance_page(self) -> QtWidgets.QWidget:
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        page = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(page)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(16)

        # ---- Polling Rate Card ----
        poll_card = QtWidgets.QFrame()
        poll_card.setObjectName("Card")
        p_lay = QtWidgets.QVBoxLayout(poll_card)
        p_lay.setContentsMargins(16, 14, 16, 16)
        p_lay.setSpacing(10)

        p_hdr = QtWidgets.QHBoxLayout()
        p_title = QtWidgets.QLabel("USB Polling Rate")
        p_title.setObjectName("SectionTitle")
        p_sub = QtWidgets.QLabel("Report frequency sent over 2.4 GHz wireless or USB cable")
        p_sub.setObjectName("Muted")
        p_hdr.addWidget(p_title)
        p_hdr.addStretch(1)
        p_hdr.addWidget(p_sub)
        p_lay.addLayout(p_hdr)

        rate_row = QtWidgets.QHBoxLayout()
        rate_row.setSpacing(10)
        self.rate_group = QtWidgets.QButtonGroup(self)
        self.rate_buttons: dict[int, QtWidgets.QPushButton] = {}
        for rate, ms in [(125, "8 ms"), (250, "4 ms"), (500, "2 ms"), (1000, "1 ms")]:
            btn = QtWidgets.QPushButton(f"{rate} Hz\n{ms}")
            btn.setObjectName("TileBtn")
            btn.setCheckable(True)
            btn.setMinimumHeight(52)
            self.rate_group.addButton(btn, rate)
            self.rate_buttons[rate] = btn
            rate_row.addWidget(btn)
        self.rate_buttons[1000].setChecked(True)
        p_lay.addLayout(rate_row)
        lay.addWidget(poll_card)

        # ---- DPI Stages Card ----
        dpi_card = QtWidgets.QFrame()
        dpi_card.setObjectName("Card")
        d_lay = QtWidgets.QVBoxLayout(dpi_card)
        d_lay.setContentsMargins(16, 14, 16, 16)
        d_lay.setSpacing(10)

        d_hdr = QtWidgets.QHBoxLayout()
        d_title = QtWidgets.QLabel("DPI Stages (PAW3335)")
        d_title.setObjectName("SectionTitle")
        d_hdr.addWidget(d_title)
        d_hdr.addStretch(1)

        cnt_lbl = QtWidgets.QLabel("Enabled stages:")
        cnt_lbl.setObjectName("Muted")
        d_hdr.addWidget(cnt_lbl)

        self.count_group = QtWidgets.QButtonGroup(self)
        self.count_buttons: dict[int, QtWidgets.QPushButton] = {}
        for cnt in range(1, 7):
            cbtn = QtWidgets.QPushButton(str(cnt))
            cbtn.setObjectName("SmallPillBtn")
            cbtn.setCheckable(True)
            cbtn.setFixedSize(30, 26)
            self.count_group.addButton(cbtn, cnt)
            self.count_buttons[cnt] = cbtn
            d_hdr.addWidget(cbtn)
        self.count_buttons[6].setChecked(True)
        self.count_group.idClicked.connect(self._on_dpi_count_changed)
        d_lay.addLayout(d_hdr)

        d_hint = QtWidgets.QLabel(
            "Click a stage badge (S1–S6) to customize its DPI indicator color. Range: 100 – 16,000 DPI."
        )
        d_hint.setObjectName("Muted")
        d_lay.addWidget(d_hint)

        self.dpi_rows: list[DpiStageRow] = []
        for idx in range(6):
            row = DpiStageRow(idx, DEFAULT_DPI_VALUES[idx], DEFAULT_DPI_COLORS[idx])
            row.color_clicked.connect(self._pick_dpi_stage_color)
            self.dpi_rows.append(row)
            d_lay.addWidget(row)

        reset_row = QtWidgets.QHBoxLayout()
        reset_row.addStretch(1)
        reset_dpi_btn = QtWidgets.QPushButton("Load Factory DPI Defaults")
        reset_dpi_btn.clicked.connect(self._reset_factory_dpi)
        reset_row.addWidget(reset_dpi_btn)
        d_lay.addLayout(reset_row)

        lay.addWidget(dpi_card)
        lay.addStretch(1)
        scroll.setWidget(page)
        return scroll

    def _build_lighting_page(self) -> QtWidgets.QWidget:
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        page = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(page)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(16)

        # ---- Top Row: Preview + Main LED ----
        top_split = QtWidgets.QHBoxLayout()
        top_split.setSpacing(16)

        preview_card = QtWidgets.QFrame()
        preview_card.setObjectName("Card")
        preview_card.setFixedWidth(240)
        pv_lay = QtWidgets.QVBoxLayout(preview_card)
        pv_lay.setContentsMargins(12, 14, 12, 12)
        pv_title = QtWidgets.QLabel("Live Preview")
        pv_title.setObjectName("SectionTitle")
        pv_title.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.preview_widget = MousePreviewWidget()
        pv_lay.addWidget(pv_title)
        pv_lay.addWidget(self.preview_widget, 1)
        top_split.addWidget(preview_card)

        # Main RGB card
        led_card = QtWidgets.QFrame()
        led_card.setObjectName("Card")
        l_lay = QtWidgets.QVBoxLayout(led_card)
        l_lay.setContentsMargins(16, 14, 16, 16)
        l_lay.setSpacing(12)

        l_title = QtWidgets.QLabel("Main RGB Lighting")
        l_title.setObjectName("SectionTitle")
        l_lay.addWidget(l_title)

        # Mode tiles
        mode_row = QtWidgets.QHBoxLayout()
        mode_row.setSpacing(8)
        self.main_mode_group = QtWidgets.QButtonGroup(self)
        self.main_mode_buttons: dict[str, QtWidgets.QPushButton] = {}
        for idx, (label, key) in enumerate(
            [("Steady", "steady"), ("Breathing", "breathing"), ("Streaming", "streaming"), ("OFF", "off")]
        ):
            mbtn = QtWidgets.QPushButton(label)
            mbtn.setObjectName("TileBtn")
            mbtn.setCheckable(True)
            self.main_mode_group.addButton(mbtn, idx)
            self.main_mode_buttons[key] = mbtn
            mode_row.addWidget(mbtn)
        self.main_mode_buttons["steady"].setChecked(True)
        self.main_mode_group.idClicked.connect(lambda _id: self._update_main_led_ui())
        l_lay.addLayout(mode_row)

        # Color picker + Hex edit
        color_row = QtWidgets.QHBoxLayout()
        color_row.setSpacing(10)
        self.color_swatch_btn = QtWidgets.QPushButton()
        self.color_swatch_btn.setFixedSize(36, 32)
        self.color_swatch_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.color_swatch_btn.clicked.connect(self._pick_main_color)
        color_row.addWidget(self.color_swatch_btn)

        self.hex_input = QtWidgets.QLineEdit("#FF0028")
        self.hex_input.setFixedWidth(96)
        self.hex_input.setMaxLength(7)
        self.hex_input.editingFinished.connect(self._on_hex_edited)
        color_row.addWidget(self.hex_input)

        self.pick_color_btn = QtWidgets.QPushButton("Color Wheel...")
        self.pick_color_btn.clicked.connect(self._pick_main_color)
        color_row.addWidget(self.pick_color_btn)
        color_row.addStretch(1)
        l_lay.addLayout(color_row)

        # Swatch palette
        sw_row = QtWidgets.QHBoxLayout()
        sw_row.setSpacing(8)
        self.swatch_buttons: list[QtWidgets.QPushButton] = []
        for name, rgb in SWATCH_COLORS:
            sbtn = QtWidgets.QPushButton()
            sbtn.setFixedSize(22, 22)
            sbtn.setToolTip(name)
            sbtn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            sbtn.setStyleSheet(
                f"background-color: rgb({rgb[0]},{rgb[1]},{rgb[2]}); "
                "border: 1px solid rgba(255,255,255,0.28); border-radius: 11px; padding: 0;"
            )
            sbtn.clicked.connect(lambda _=False, c=rgb: self._set_main_color(c))
            sw_row.addWidget(sbtn)
            self.swatch_buttons.append(sbtn)
        sw_row.addStretch(1)
        l_lay.addLayout(sw_row)

        # Brightness & Speed sliders
        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)

        grid.addWidget(QtWidgets.QLabel("Brightness"), 0, 0)
        self.main_bright_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.main_bright_slider.setRange(1, 10)
        self.main_bright_slider.setValue(10)
        self.main_bright_val = QtWidgets.QLabel("100%")
        self.main_bright_val.setObjectName("ValuePill")
        self.main_bright_val.setFixedWidth(56)
        self.main_bright_val.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.main_bright_slider.valueChanged.connect(self._update_main_led_ui)
        grid.addWidget(self.main_bright_slider, 0, 1)
        grid.addWidget(self.main_bright_val, 0, 2)

        grid.addWidget(QtWidgets.QLabel("Effect Speed"), 1, 0)
        self.main_speed_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.main_speed_slider.setRange(1, 10)
        self.main_speed_slider.setValue(5)
        self.main_speed_val = QtWidgets.QLabel("5/10")
        self.main_speed_val.setObjectName("ValuePill")
        self.main_speed_val.setFixedWidth(56)
        self.main_speed_val.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.main_speed_slider.valueChanged.connect(self._update_main_led_ui)
        grid.addWidget(self.main_speed_slider, 1, 1)
        grid.addWidget(self.main_speed_val, 1, 2)

        l_lay.addLayout(grid)
        l_lay.addStretch(1)
        top_split.addWidget(led_card, 1)
        lay.addLayout(top_split)

        # ---- DPI Indicator LED Card ----
        dpi_led_card = QtWidgets.QFrame()
        dpi_led_card.setObjectName("Card")
        dl_lay = QtWidgets.QVBoxLayout(dpi_led_card)
        dl_lay.setContentsMargins(16, 14, 16, 16)
        dl_lay.setSpacing(10)

        dl_hdr = QtWidgets.QHBoxLayout()
        dl_title = QtWidgets.QLabel("DPI Indicator LED")
        dl_title.setObjectName("SectionTitle")
        dl_hdr.addWidget(dl_title)
        dl_hdr.addStretch(1)

        self.dpi_mode_group = QtWidgets.QButtonGroup(self)
        self.dpi_mode_buttons: dict[str, QtWidgets.QPushButton] = {}
        for idx, (label, key) in enumerate([("OFF", "off"), ("Steady", "steady"), ("Breathing", "breathing")]):
            dbtn = QtWidgets.QPushButton(label)
            dbtn.setObjectName("SmallPillBtn")
            dbtn.setCheckable(True)
            self.dpi_mode_group.addButton(dbtn, idx)
            self.dpi_mode_buttons[key] = dbtn
            dl_hdr.addWidget(dbtn)
        self.dpi_mode_buttons["off"].setChecked(True)
        self.dpi_mode_group.idClicked.connect(lambda _id: self._update_dpi_led_ui())
        dl_lay.addLayout(dl_hdr)

        dl_grid = QtWidgets.QGridLayout()
        dl_grid.setHorizontalSpacing(12)
        dl_grid.addWidget(QtWidgets.QLabel("Brightness"), 0, 0)
        self.dpi_bright_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.dpi_bright_slider.setRange(1, 10)
        self.dpi_bright_slider.setValue(10)
        self.dpi_bright_val = QtWidgets.QLabel("100%")
        self.dpi_bright_val.setObjectName("ValuePill")
        self.dpi_bright_val.setFixedWidth(56)
        self.dpi_bright_val.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.dpi_bright_slider.valueChanged.connect(self._update_dpi_led_ui)
        dl_grid.addWidget(self.dpi_bright_slider, 0, 1)
        dl_grid.addWidget(self.dpi_bright_val, 0, 2)

        dl_grid.addWidget(QtWidgets.QLabel("Speed"), 0, 3)
        self.dpi_speed_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.dpi_speed_slider.setRange(1, 10)
        self.dpi_speed_slider.setValue(3)
        self.dpi_speed_val = QtWidgets.QLabel("3/10")
        self.dpi_speed_val.setObjectName("ValuePill")
        self.dpi_speed_val.setFixedWidth(56)
        self.dpi_speed_val.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.dpi_speed_slider.valueChanged.connect(self._update_dpi_led_ui)
        dl_grid.addWidget(self.dpi_speed_slider, 0, 4)
        dl_grid.addWidget(self.dpi_speed_val, 0, 5)
        dl_lay.addLayout(dl_grid)

        lay.addWidget(dpi_led_card)
        lay.addStretch(1)
        scroll.setWidget(page)
        return scroll

    def _build_buttons_page(self) -> QtWidgets.QWidget:
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        body = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(body)
        lay.setContentsMargins(20, 14, 20, 16)
        lay.setSpacing(14)
        scroll.setWidget(body)

        card = QtWidgets.QFrame()
        card.setObjectName("Card")
        c_lay = QtWidgets.QVBoxLayout(card)
        c_lay.setContentsMargins(16, 14, 16, 16)
        c_lay.setSpacing(10)

        hdr = QtWidgets.QHBoxLayout()
        title_box = QtWidgets.QVBoxLayout()
        title_box.setSpacing(2)
        title = QtWidgets.QLabel("Button Remapping (Side, DPI & Main)")
        title.setObjectName("SectionTitle")
        hint = QtWidgets.QLabel(
            "Customize Side Front/Rear, Top DPI button, or main clicks to mouse actions, "
            "DPI/RGB controls, media keys, or keyboard shortcuts (e.g. ctrl+c, alt+tab, f5)."
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        title_box.addWidget(title)
        title_box.addWidget(hint)
        hdr.addLayout(title_box, 1)

        reset_btn = QtWidgets.QPushButton("Restore Default Buttons")
        reset_btn.clicked.connect(self._reset_default_buttons)
        hdr.addWidget(reset_btn)
        c_lay.addLayout(hdr)

        self.button_rows: dict[str, ButtonAssignRow] = {}
        for btn_key, title_txt, sub_txt, zone in BUTTON_DEFS:
            row = ButtonAssignRow(
                btn_key=btn_key,
                title=title_txt,
                subtitle=sub_txt,
                zone=zone,
                default_action=DEFAULT_BUTTON_ACTIONS[btn_key],
            )
            self.button_rows[btn_key] = row
            c_lay.addWidget(row)

        note = QtWidgets.QLabel(
            "Safety guard: at least one button must stay assigned to Left Click. "
            "Hardware stores remaps in onboard EEPROM (persists without software running)."
        )
        note.setObjectName("Muted")
        note.setWordWrap(True)
        c_lay.addWidget(note)

        lay.addWidget(card)
        lay.addStretch(1)
        return scroll

    def _reset_default_buttons(self) -> None:
        for btn_key, default_act in DEFAULT_BUTTON_ACTIONS.items():
            self.button_rows[btn_key].set_action(default_act)
        self.status_lbl.setText("Loaded default button layout (click Apply to write to mouse).")

    # ---- State & UI sync helpers ----

    def _switch_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)

    def _current_main_mode(self) -> str:
        for key, btn in self.main_mode_buttons.items():
            if btn.isChecked():
                return key
        return "steady"

    def _current_dpi_mode(self) -> str:
        for key, btn in self.dpi_mode_buttons.items():
            if btn.isChecked():
                return key
        return "off"

    def _refresh_device_badge(self) -> None:
        try:
            dev = hx.find_hidraw_device()
            self.dev_lbl.setText(f"Device: {dev} (0x25A7)")
        except FileNotFoundError:
            self.dev_lbl.setText("Device: Not detected")

    def _set_main_color(self, rgb: Tuple[int, int, int]) -> None:
        self._main_color = rgb
        r, g, b = rgb
        self.color_swatch_btn.setStyleSheet(
            f"background-color: rgb({r},{g},{b}); "
            "border: 1.5px solid rgba(255,255,255,0.35); border-radius: 8px; padding: 0;"
        )
        self.hex_input.blockSignals(True)
        self.hex_input.setText(f"#{r:02X}{g:02X}{b:02X}")
        self.hex_input.blockSignals(False)
        self._sync_preview()

    def _on_hex_edited(self) -> None:
        try:
            rgb = hx.parse_color(self.hex_input.text())
            self._set_main_color(rgb)
        except ValueError:
            self._set_main_color(self._main_color)

    def _sync_preview(self) -> None:
        self.preview_widget.set_lighting(
            self._current_main_mode(),
            self._main_color,
            self.main_bright_slider.value(),
            self.main_speed_slider.value(),
        )

    def _update_main_led_ui(self) -> None:
        mode = self._current_main_mode()
        has_color = mode in ("steady", "breathing")
        has_bright = mode in ("steady", "breathing", "streaming")
        has_speed = mode in ("breathing", "streaming")

        self.color_swatch_btn.setEnabled(has_color)
        self.hex_input.setEnabled(has_color)
        self.pick_color_btn.setEnabled(has_color)
        for sb in self.swatch_buttons:
            sb.setEnabled(has_color)

        self.main_bright_slider.setEnabled(has_bright)
        self.main_speed_slider.setEnabled(has_speed)
        self.main_bright_val.setText(f"{self.main_bright_slider.value() * 10}%")
        self.main_speed_val.setText(f"{self.main_speed_slider.value()}/10")
        self._sync_preview()

    def _update_dpi_led_ui(self) -> None:
        mode = self._current_dpi_mode()
        self.dpi_bright_slider.setEnabled(mode in ("steady", "breathing"))
        self.dpi_speed_slider.setEnabled(mode == "breathing")
        self.dpi_bright_val.setText(f"{self.dpi_bright_slider.value() * 10}%")
        self.dpi_speed_val.setText(f"{self.dpi_speed_slider.value()}/10")

    def _on_dpi_count_changed(self, count: int) -> None:
        self._enabled_dpi_count = count
        self._refresh_dpi_stage_states()

    def _refresh_dpi_stage_states(self) -> None:
        for idx, row in enumerate(self.dpi_rows):
            row.set_stage_enabled(idx < self._enabled_dpi_count, (idx + 1) == self._active_dpi_stage)

    def _reset_factory_dpi(self) -> None:
        self._enabled_dpi_count = 6
        self.count_buttons[6].setChecked(True)
        for idx, row in enumerate(self.dpi_rows):
            row.set_dpi(DEFAULT_DPI_VALUES[idx])
            row.set_color(DEFAULT_DPI_COLORS[idx])
        self._refresh_dpi_stage_states()
        self.status_lbl.setText("Loaded factory DPI defaults (click Apply to write to mouse).")

    def _pick_main_color(self) -> None:
        r, g, b = self._main_color
        c = QtWidgets.QColorDialog.getColor(QtGui.QColor(r, g, b), self, "Select Main RGB Color")
        if c.isValid():
            self._set_main_color((c.red(), c.green(), c.blue()))

    def _pick_dpi_stage_color(self, stage_idx: int) -> None:
        r, g, b = self.dpi_rows[stage_idx].color()
        c = QtWidgets.QColorDialog.getColor(
            QtGui.QColor(r, g, b), self, f"Select DPI Stage {stage_idx + 1} Color"
        )
        if c.isValid():
            self.dpi_rows[stage_idx].set_color((c.red(), c.green(), c.blue()))

    def _set_busy(self, busy: bool, msg: str = "") -> None:
        for w in (
            self.refresh_btn,
            self.apply_page_btn,
            self.apply_all_btn,
        ):
            w.setEnabled(not busy)
        if msg:
            self.status_lbl.setText(msg)

    def _start_monitor(self) -> None:
        if not self.auto_sync_chk.isChecked():
            return
        if self._worker is not None and self._worker.isRunning():
            return
        if self._monitor is not None and self._monitor.isRunning():
            return
        self._monitor = DeviceMonitorThread(self)
        self._monitor.hw_event.connect(self._on_hw_event)
        self._monitor.start()

    def _stop_monitor(self) -> None:
        if self._monitor is not None:
            if self._monitor.isRunning():
                self._monitor.stop()
                self._monitor.wait(600)
            self._monitor = None

    def _on_auto_sync_toggled(self, enabled: bool) -> None:
        if enabled:
            self._start_monitor()
        else:
            self._stop_monitor()

    def _on_hw_event(self, ev: dict) -> None:
        if "dpi_stage" in ev:
            stage = ev["dpi_stage"]
            self._active_dpi_stage = stage
            self._refresh_dpi_stage_states()
            dpi_val = self.dpi_rows[stage - 1].dpi()
            self.status_lbl.setText(f"Hardware DPI changed -> S{stage} ({dpi_val} DPI). Syncing...")
        if self.auto_sync_chk.isChecked() and ("dpi_stage" in ev or "rgb_toggled" in ev):
            self._auto_sync_timer.start()

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:  # noqa: N802
        self._auto_sync_timer.stop()
        self._stop_monitor()
        super().closeEvent(event)

    def _run_task(
        self,
        busy_msg: str,
        fn: Callable[[], object],
        on_done: Callable[[object], None],
        silent_err: bool = False,
    ) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        self._stop_monitor()
        self._set_busy(True, busy_msg)
        self._worker = WorkerThread(fn, self)

        def _ok(res: object) -> None:
            self._set_busy(False)
            self.perm_banner.hide()
            on_done(res)
            self._start_monitor()

        def _err(msg: str, is_perm: bool) -> None:
            first_line = msg.splitlines()[0] if msg else "Unknown error"
            self._set_busy(False, f"Error: {first_line}")
            if is_perm:
                self.perm_banner.show()
            if not silent_err:
                QtWidgets.QMessageBox.warning(self, "Helios XD3", msg)
            if not is_perm:
                self._start_monitor()

        self._worker.finished_ok.connect(_ok)
        self._worker.failed.connect(_err)
        self._worker.start()

    # ---- Hardware Operations ----

    def read_status(self, auto: bool = False) -> None:
        wait_s = 0.5 if auto else float(self.wait_spin.value())

        def _job() -> dict:
            with hx.HeliosXD3(wait_wake=wait_s) as mouse:
                batt = mouse.get_battery()
                rate = mouse.get_polling_rate()
                dpi_info = mouse.get_dpi_stages()
                led = mouse.get_main_led()
                dpi_led = mouse.get_dpi_led()
                dpi_colors = mouse.get_dpi_colors()
                buttons = mouse.get_buttons()
                return {
                    "dev": mouse.device_path,
                    "batt": batt,
                    "rate": rate,
                    "dpi_info": dpi_info,
                    "led": led,
                    "dpi_led": dpi_led,
                    "dpi_colors": dpi_colors,
                    "buttons": buttons,
                }

        def _done(res: object) -> None:
            data = res  # type: ignore[assignment]
            assert isinstance(data, dict)
            self.dev_lbl.setText(f"Connected: {data['dev']}")
            if data["batt"] is not None:
                self.battery_badge.setText(f"Battery: {data['batt'][0] * 10}%")
            if data["rate"] in self.rate_buttons:
                self.rate_buttons[data["rate"]].setChecked(True)

            dpi_info = data["dpi_info"]
            self._enabled_dpi_count = dpi_info["count"]
            self._active_dpi_stage = dpi_info["active_stage"]
            if self._enabled_dpi_count in self.count_buttons:
                self.count_buttons[self._enabled_dpi_count].setChecked(True)
            for idx, (dx, _dy) in enumerate(dpi_info["stages"]):
                self.dpi_rows[idx].set_dpi(dx)
                if idx < len(data["dpi_colors"]):
                    self.dpi_rows[idx].set_color(data["dpi_colors"][idx])
            self._refresh_dpi_stage_states()

            led = data["led"]
            if led["mode"] in self.main_mode_buttons:
                self.main_mode_buttons[led["mode"]].setChecked(True)
            self._set_main_color(led["color"])
            if led["brightness"]:
                self.main_bright_slider.setValue(led["brightness"])
            if led["speed"]:
                self.main_speed_slider.setValue(led["speed"])
            self._update_main_led_ui()

            dpi_led = data["dpi_led"]
            if dpi_led["mode"] in self.dpi_mode_buttons:
                self.dpi_mode_buttons[dpi_led["mode"]].setChecked(True)
            if dpi_led["brightness"]:
                self.dpi_bright_slider.setValue(dpi_led["brightness"])
            if 1 <= dpi_led["speed"] <= 10:
                self.dpi_speed_slider.setValue(dpi_led["speed"])
            self._update_dpi_led_ui()

            for btn_key, act in data["buttons"].items():
                if btn_key in self.button_rows:
                    self.button_rows[btn_key].set_action(act)

            self.status_lbl.setText("Synced all settings from mouse EEPROM.")

        self._run_task(
            "Reading mouse EEPROM (move mouse if sleeping)...",
            _job,
            _done,
            silent_err=auto,
        )

    def _collect_performance_state(self) -> tuple[int, list[Tuple[int, int]], int, list[Tuple[int, int, int]]]:
        rate = self.rate_group.checkedId()
        stages = [(row.dpi(), row.dpi()) for row in self.dpi_rows]
        colors = [row.color() for row in self.dpi_rows]
        return rate, stages, self._enabled_dpi_count, colors

    def _collect_lighting_state(self) -> tuple[str, Tuple[int, int, int], int, int, str, int, int]:
        return (
            self._current_main_mode(),
            self._main_color,
            self.main_bright_slider.value(),
            self.main_speed_slider.value(),
            self._current_dpi_mode(),
            self.dpi_bright_slider.value(),
            self.dpi_speed_slider.value(),
        )

    def _collect_buttons_state(self) -> dict[str, str]:
        buttons = {btn_key: row.action() for btn_key, row in self.button_rows.items()}
        if not any(act == "left" for act in buttons.values()):
            raise ValueError("Keep at least one mouse button assigned to Left Click.")
        for btn_key, act in buttons.items():
            if not act:
                raise ValueError(f"Enter a keyboard shortcut or choose an action for '{btn_key}'.")
            if act in hx.BUTTON_ACTIONS or act.startswith("raw:"):
                continue
            if act.startswith("fire:"):
                try:
                    parts = [int(x.strip(), 0) for x in act[5:].split(",")]
                except ValueError as exc:
                    raise ValueError(f"Invalid fire spec for '{btn_key}': {act!r}") from exc
                if len(parts) != 2 or not (1 <= parts[0] <= 255) or not (1 <= parts[1] <= 255):
                    raise ValueError(f"Use 'fire:<interval_ms>,<count>' (1..255) for '{btn_key}'.")
                continue
            hx.encode_key_sequence(act)
        return buttons

    @staticmethod
    def _apply_buttons_to_mouse(mouse: hx.HeliosXD3, buttons: dict[str, str]) -> int:
        # Write buttons assigned to 'left' first so swaps never leave zero left-click buttons.
        ordered = sorted(buttons.items(), key=lambda kv: 0 if kv[1] == "left" else 1)
        written = 0
        for btn_key, act in ordered:
            if act.startswith("raw:"):
                continue
            mouse.set_button(btn_key, act, allow_no_left=True)
            written += 1
        return written

    def apply_current_tab(self) -> None:
        wait_s = float(self.wait_spin.value())
        idx = self.stack.currentIndex()
        if idx == 0:
            rate, stages, count, colors = self._collect_performance_state()

            def _job() -> str:
                with hx.HeliosXD3(wait_wake=wait_s) as mouse:
                    mouse.set_polling_rate(rate)
                    mouse.set_dpi_stages(stages, enabled_count=count)
                    for idx_c, col in enumerate(colors):
                        mouse.set_dpi_color(idx_c + 1, col)
                return f"Applied Performance & DPI ({rate} Hz, {count} stages)."

            self._run_task(
                "Applying Polling Rate & DPI (move mouse if sleeping)...",
                _job,
                lambda res: self.status_lbl.setText(str(res)),
            )
        elif idx == 1:
            try:
                buttons = self._collect_buttons_state()
            except ValueError as exc:
                QtWidgets.QMessageBox.warning(self, "Invalid Button Mapping", str(exc))
                return

            def _job() -> str:
                with hx.HeliosXD3(wait_wake=wait_s) as mouse:
                    written = self._apply_buttons_to_mouse(mouse, buttons)
                return f"Applied button remappings ({written} buttons updated)."

            self._run_task(
                "Applying Button Mappings (move mouse if sleeping)...",
                _job,
                lambda res: self.status_lbl.setText(str(res)),
            )
        else:
            mode, color, bright, speed, dmode, dbright, dspeed = self._collect_lighting_state()

            def _job() -> str:
                with hx.HeliosXD3(wait_wake=wait_s) as mouse:
                    mouse.set_main_led(mode=mode, color=color, brightness=bright, speed=speed)
                    mouse.set_dpi_led(mode=dmode, brightness=dbright, speed=dspeed)
                return f"Applied RGB Lighting (Main={mode}, DPI LED={dmode})."

            self._run_task(
                "Applying RGB Lighting (move mouse if sleeping)...",
                _job,
                lambda res: self.status_lbl.setText(str(res)),
            )

    def apply_all(self) -> None:
        try:
            buttons = self._collect_buttons_state()
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(self, "Invalid Button Mapping", str(exc))
            return
        wait_s = float(self.wait_spin.value())
        rate, stages, count, colors = self._collect_performance_state()
        mode, color, bright, speed, dmode, dbright, dspeed = self._collect_lighting_state()

        def _job() -> str:
            with hx.HeliosXD3(wait_wake=wait_s) as mouse:
                mouse.set_polling_rate(rate)
                mouse.set_dpi_stages(stages, enabled_count=count)
                for idx_c, col in enumerate(colors):
                    mouse.set_dpi_color(idx_c + 1, col)
                self._apply_buttons_to_mouse(mouse, buttons)
                mouse.set_main_led(mode=mode, color=color, brightness=bright, speed=speed)
                mouse.set_dpi_led(mode=dmode, brightness=dbright, speed=dspeed)
            return f"Applied all settings ({rate} Hz, {count} DPI stages, Buttons, LED={mode})."

        self._run_task(
            "Applying all settings to mouse (move mouse if sleeping)...",
            _job,
            lambda res: self.status_lbl.setText(str(res)),
        )

    def _install_udev_rule(self) -> None:
        cmd = (
            f"printf '%s' {shlex.quote(UDEV_RULE_CONTENT)} > {UDEV_RULE_PATH} && "
            "udevadm control --reload-rules && udevadm trigger"
        )
        try:
            proc = subprocess.run(["pkexec", "sh", "-c", cmd], capture_output=True, text=True, check=False)
        except FileNotFoundError:
            QtWidgets.QMessageBox.warning(
                self,
                "pkexec not found",
                f"Run in terminal:\nsudo tee {UDEV_RULE_PATH} <<'EOF'\n{UDEV_RULE_CONTENT}EOF\n"
                "sudo udevadm control --reload-rules && sudo udevadm trigger",
            )
            return

        if proc.returncode == 0:
            self.perm_banner.hide()
            self.status_lbl.setText("udev rule installed. Reading mouse...")
            self.read_status(auto=True)
        else:
            QtWidgets.QMessageBox.warning(
                self,
                "udev setup failed",
                proc.stderr.strip() or "Authentication cancelled or failed.",
            )


def main() -> int:
    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName("Fantech Helios XD3 Studio")
    app.setStyle("Fusion")
    app.setStyleSheet(STUDIO_QSS)

    win = HeliosMainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
