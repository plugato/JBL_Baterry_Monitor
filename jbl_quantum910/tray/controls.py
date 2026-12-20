"""Tray submenus that write headset settings (ANC, sidetone, auto power off, lighting).

Uses the pyusb handle the tray already owns. All USB writes run in a worker thread so the
GTK main loop never blocks while the headset settles.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable, Optional

from ..device import Quantum910
from ..protocol.hidv1 import DEFAULT_LED_SPEED, LED_COLORS, LED_SPEEDS, AncMode, LightingEffect, SidetoneLevel
from ..transport.usbhid import HidV1Link

REFRESH_SECONDS = 20.0

# (property, [(menu label, value to set, value as returned by Quantum910.get)])
SECTIONS = [
    ("anc", "Ruído (ANC)", [
        ("Desligado", AncMode.OFF, AncMode.OFF),
        ("Cancelamento de ruído", AncMode.ANC, AncMode.ANC),
        ("Talk-through (ambiente)", AncMode.TALK_THROUGH, AncMode.TALK_THROUGH),
    ]),
    ("sidetone", "Sidetone (ouvir a própria voz)", [
        ("Desligado", SidetoneLevel.OFF, SidetoneLevel.OFF),
        ("Baixo", SidetoneLevel.LOW, SidetoneLevel.LOW),
        ("Médio", SidetoneLevel.MEDIUM, SidetoneLevel.MEDIUM),
        ("Alto", SidetoneLevel.HIGH, SidetoneLevel.HIGH),
    ]),
    ("auto_power_off", "Desligar automaticamente", [
        ("Nunca", "off", 0), ("30 minutos", "30min", 6), ("1 hora", "1h", 12), ("2 horas", "2h", 24),
    ]),
    ("lighting_state", "Iluminação (LED)", [
        ("Desligada", 0, 0), ("Ligada", 1, 1),
    ]),
    ("led_color", "Cor do LED", [(n.capitalize(), rgb, rgb) for n, rgb in LED_COLORS.items()]),
    ("led_effect", "Efeito do LED", [
        ("Respirando", LightingEffect.BREATHING, LightingEffect.BREATHING),
        ("Sólido", LightingEffect.SOLID, LightingEffect.SOLID),
        ("Onda", LightingEffect.WAVE, LightingEffect.WAVE),
        ("Glitch", LightingEffect.GLITCH, LightingEffect.GLITCH),
        ("Giro horário", LightingEffect.SPIN_CLOCKWISE, LightingEffect.SPIN_CLOCKWISE),
        ("Giro anti-horário", LightingEffect.SPIN_COUNTER_CLOCKWISE, LightingEffect.SPIN_COUNTER_CLOCKWISE),
        ("Subida", LightingEffect.RISE, LightingEffect.RISE),
    ]),
    ("led_speed", "Velocidade da animação do LED", [(f"Nível {i + 1} (valor {s})", s, s) for i, s in enumerate(LED_SPEEDS)]),
]


class TrayControls:
    def __init__(self, gtk, glib, get_device: Callable[[], Any], log: Callable[[str], None]):
        self.Gtk, self.GLib, self._get_device, self._log = gtk, glib, get_device, log
        self._items: dict[str, list[tuple[Any, Any]]] = {}
        self._updating = False
        self._busy = threading.Lock()
        self._last_refresh = 0.0

    # -- menu ------------------------------------------------------------
    def attach(self, menu, position: int = 1, only=None) -> None:
        """Flat layout (header + radio items): some panels (COSMIC) do not render nested submenus."""
        for name, title, options in SECTIONS:
            if only is not None and name not in only:
                continue
            menu.insert(self.Gtk.SeparatorMenuItem(), position)
            position += 1
            header = self.Gtk.MenuItem(label=title)
            header.set_sensitive(False)
            menu.insert(header, position)
            position += 1
            group = None
            self._items[name] = []
            for label, set_value, read_value in options:
                item = (self.Gtk.RadioMenuItem(label="   " + label) if group is None
                        else self.Gtk.RadioMenuItem.new_with_label_from_widget(group, "   " + label))
                group = group or item
                item.connect("toggled", self._on_toggled, name, set_value)
                menu.insert(item, position)
                position += 1
                self._items[name].append((item, read_value))

    def _on_toggled(self, widget, name: str, value) -> None:
        if self._updating or not widget.get_active():
            return
        threading.Thread(target=self._apply, args=(name, value), daemon=True).start()

    # -- device access (worker thread) -------------------------------------
    def _device(self) -> Optional[Quantum910]:
        dev = self._get_device()
        return Quantum910(HidV1Link.from_device(dev)) if dev is not None else None

    def _apply(self, name: str, value) -> None:
        with self._busy:
            d = self._device()
            if d is None:
                self._log(f"Controle {name}: headset indisponível")
                return
            try:
                if name in ("led_color", "led_effect", "led_speed"):
                    led = d.get_led()
                    effect = led["effect"] if isinstance(led["effect"], LightingEffect) else LightingEffect.SOLID
                    rgb, speed = tuple(led["rgb"]), led["speed"] or DEFAULT_LED_SPEED
                    if name == "led_color":
                        rgb = tuple(value)
                    elif name == "led_effect":
                        effect = value
                    else:
                        speed = value
                    new = d.set_led(rgb, effect, speed)
                    got = {"led_color": new["rgb"], "led_effect": new["effect"], "led_speed": new["speed"]}[name]
                else:
                    got = d.set(name, value)
                self._log(f"Controle {name} -> {got!r}")
            except Exception as e:  # noqa: BLE001
                self._log(f"Controle {name} falhou: {e}")
                return
        self._refresh_now()

    def read_snapshot(self) -> dict:
        """Read everything the settings window shows (blocks while another write is running)."""
        with self._busy:
            d = self._device()
            if d is None:
                return {}
            out: dict = {}
            for name in ("battery", "firmware_version", "hardware_version", "wireless_connection", "bluetooth_state",
                         "mic_state", "game_chat_balance", "mic_noise_reduction", "mic_agc",
                         "anc", "sidetone", "auto_power_off", "lighting_state"):
                try:
                    out[name] = d.get(name)
                except Exception:  # noqa: BLE001
                    pass
            try:
                out["led"] = d.get_led()
            except Exception:  # noqa: BLE001
                pass
            return out

    def apply(self, name: str, value) -> None:
        """Public entry for other UI (settings window): write in a worker thread."""
        threading.Thread(target=self._apply, args=(name, value), daemon=True).start()

    def maybe_refresh(self) -> None:
        if time.monotonic() - self._last_refresh >= REFRESH_SECONDS and self._busy.acquire(blocking=False):
            self._busy.release()
            threading.Thread(target=self._refresh_now, daemon=True).start()

    def _refresh_now(self) -> None:
        self._last_refresh = time.monotonic()
        if not self._busy.acquire(blocking=False):
            return
        try:
            d = self._device()
            if d is None:
                return
            values = {}
            for name in self._items:
                try:
                    if name == "led_color":
                        values[name] = tuple(d.get_led()["rgb"])
                    elif name == "led_effect":
                        values[name] = d.get_led()["effect"]
                    elif name == "led_speed":
                        values[name] = d.get_led()["speed"]
                    else:
                        values[name] = d.get(name)
                except Exception:  # noqa: BLE001
                    pass
        finally:
            self._busy.release()
        self.GLib.idle_add(self._show, values)

    def _show(self, values: dict) -> bool:
        self._updating = True
        try:
            for name, cur in values.items():
                cur = cur["raw"] if isinstance(cur, dict) else cur
                for item, read_value in self._items[name]:
                    item.set_active(read_value == cur)
        finally:
            self._updating = False
        return False
