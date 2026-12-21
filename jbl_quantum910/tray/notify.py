"""Desktop notifications via org.freedesktop.Notifications (no extra package needed)."""

from __future__ import annotations

from ..log import log as _log

_APP_NAME = "JBL Quantum910"


class Notifier:
    """Sends notifications and replaces the previous one instead of stacking them."""

    def __init__(self, Gio, GLib):
        self._Gio = Gio
        self._GLib = GLib
        self._last_id = 0
        self._bus = None

    def send(self, summary: str, body: str = "", icon: str = "audio-headset") -> None:
        """Fire-and-forget: a missing notification daemon must never break the tray."""
        try:
            if self._bus is None:
                self._bus = self._Gio.bus_get_sync(self._Gio.BusType.SESSION, None)
            params = self._GLib.Variant(
                "(susssasa{sv}i)",
                (_APP_NAME, self._last_id, icon, summary, body, [], {}, 5000),
            )
            self._bus.call(
                "org.freedesktop.Notifications",
                "/org/freedesktop/Notifications",
                "org.freedesktop.Notifications",
                "Notify",
                params,
                self._GLib.VariantType("(u)"),
                self._Gio.DBusCallFlags.NONE,
                2000,
                None,
                self._on_reply,
            )
        except Exception as e:  # noqa: BLE001
            _log(f"Notificação falhou: {e}")

    def _on_reply(self, bus, result) -> None:
        try:
            self._last_id = bus.call_finish(result).unpack()[0]
        except Exception as e:  # noqa: BLE001
            _log(f"Notificação falhou: {e}")
