"""Tray submenus that write headset settings (ANC, sidetone, auto power off, lighting).

Uses the pyusb handle the tray already owns. All USB writes run in a worker thread so the
GTK main loop never blocks while the headset settles.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable, Optional

from ..device import Quantum910
from ..protocol.hidv1 import AncMode, SidetoneLevel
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
]


class TrayControls:
    def __init__(self, gtk, glib, get_device: Callable[[], Any], log: Callable[[str], None]):
        self.Gtk, self.GLib, self._get_device, self._log = gtk, glib, get_device, log
        self._items: dict[str, list[tuple[Any, Any]]] = {}
        self._updating = False
        self._busy = threading.Lock()
        self._last_refresh = 0.0

    # -- menu ------------------------------------------------------------
    def attach(self, menu, position: int = 1) -> None:
        """Flat layout (header + radio items): some panels (COSMIC) do not render nested submenus."""
        for name, title, options in SECTIONS:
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
                got = d.set(name, value)
                self._log(f"Controle {name} -> {got!r}")
            except Exception as e:  # noqa: BLE001
                self._log(f"Controle {name} falhou: {e}")
                return
        self._refresh_now()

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
