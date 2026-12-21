"""AppIndicator tray app. Depends on protocol/ and transport/ only."""

from __future__ import annotations

import argparse
import os
import sys
import threading
import time
from typing import Optional

from .. import __version__
from ..device import Quantum910
from ..log import log as _log
from ..protocol.packets import BatterySample, MuteSample
from ..transport.hidraw import HidrawBatteryReader, find_hidraw_device
from ..transport.pyusb import PyUsbBatteryReader
from ..transport.usbhid import HidV1Link
from .cache import CACHE_SOURCE, format_age as _format_age, load_cached_battery, save_cached_battery
from .controls import TrayControls
from .icons import battery_icon_name, ensure_number_icon, number_icon_dir as _number_icon_dir
from .notify import Notifier

# Passive reports (08 xx) only arrive when the level changes: query actively when older than this.
FEATURE_POLL_SECONDS = 30.0


def _import_appindicator():
    """
    AppIndicator naming varies by distro:
    - Ubuntu/Debian often provide AppIndicator3
    - Some distros provide AyatanaAppIndicator3
    """
    try:
        import gi  # type: ignore

        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk, GLib  # type: ignore

        try:
            gi.require_version("AppIndicator3", "0.1")
            from gi.repository import AppIndicator3 as AppIndicator  # type: ignore
        except Exception:
            gi.require_version("AyatanaAppIndicator3", "0.1")
            from gi.repository import AyatanaAppIndicator3 as AppIndicator  # type: ignore

        return Gtk, GLib, AppIndicator
    except Exception as e:
        print("Erro: dependências do tray não encontradas (PyGObject/AppIndicator).", file=sys.stderr)
        print(f"Detalhe: {e}", file=sys.stderr)
        print("\nPython em uso:", file=sys.stderr)
        print(f"  Executável: {sys.executable}", file=sys.stderr)
        print(f"  Versão: {sys.version.split()[0]}", file=sys.stderr)
        print("\nInstale (Debian/Ubuntu):", file=sys.stderr)
        print("  sudo apt install -y python3-gi gir1.2-ayatanaappindicator3-0.1", file=sys.stderr)
        print("  # ou: gir1.2-appindicator3-0.1", file=sys.stderr)
        print("\nDica:", file=sys.stderr)
        print("  Se você usa pyenv/conda/venv, rode com o Python do sistema:", file=sys.stderr)
        print("    /usr/bin/python3 ./jbl_quantum910_tray.py", file=sys.stderr)
        sys.exit(1)


class BatteryTrayApp:
    HIDRAW_RESCAN_SECONDS = 10.0
    CACHE_SAVE_SECONDS = 60.0

    def __init__(self, refresh_seconds: float, prefer_pyusb: bool, number_icon: bool = True):
        self.refresh_seconds = max(0.2, refresh_seconds)
        self.prefer_pyusb = prefer_pyusb
        self.number_icon = number_icon

        self.Gtk, self.GLib, self.AppIndicator = _import_appindicator()
        from gi.repository import Gio  # type: ignore

        self.notifier = Notifier(Gio, self.GLib)

        # Start from the last saved reading so a restart doesn't show "?" until
        # the headset happens to send a new battery report.
        self.last_sample: Optional[BatterySample] = load_cached_battery()
        self.last_mute_sample: Optional[MuteSample] = None
        self._last_label: Optional[str] = None
        self._last_icon: Optional[str] = None
        self._last_logged_error: Optional[str] = None
        self._last_logged_percent: Optional[int] = None
        self._is_muted: bool = False
        self._was_stale: Optional[bool] = None
        # Feature 0x68: headset <-> dongle radio link. None until the first successful read.
        self._wireless: Optional[bool] = None
        self._last_cache_save = 0.0
        self._reading = threading.Lock()
        self.settings = None

        self.hidraw_reader: Optional[HidrawBatteryReader] = None
        self._last_hidraw_scan = 0.0
        self._rescan_hidraw()
        self.pyusb_reader = PyUsbBatteryReader()

        self.indicator = self.AppIndicator.Indicator.new(
            "jbl-quantum910-battery",
            "battery-missing-symbolic",
            self.AppIndicator.IndicatorCategory.HARDWARE,
        )
        self.indicator.set_status(self.AppIndicator.IndicatorStatus.ACTIVE)
        self._icon_dir = _number_icon_dir()
        if self.number_icon:
            os.makedirs(self._icon_dir, exist_ok=True)
            self.indicator.set_icon_theme_path(self._icon_dir)
        try:
            self.indicator.set_title("JBL Quantum910 Wireless (fone)")
        except Exception:
            pass

        self.menu = self._build_menu()
        self.indicator.set_menu(self.menu)

        self._render()
        hidraw = self.hidraw_reader.path if self.hidraw_reader else None
        _log(f"Tray iniciado (v{__version__}). prefer_pyusb={self.prefer_pyusb} hidraw={hidraw!s}")
        if self.last_sample is not None:
            age = _format_age(max(0.0, time.time() - self.last_sample.ts))
            _log(f"Último valor salvo: {self.last_sample.percent}% (há {age})")

        self.GLib.timeout_add(int(self.refresh_seconds * 1000), self._tick)

    def _build_menu(self):
        menu = self.Gtk.Menu()

        # Header: makes clear this entry is the headset (and shows its current state).
        self.item_status = self.Gtk.MenuItem(label="🎧 JBL Quantum910 Wireless")
        self.item_status.set_sensitive(False)
        menu.append(self.item_status)
        menu.append(self.Gtk.SeparatorMenuItem())

        item_settings = self.Gtk.MenuItem(label="⚙ Configurações…")
        item_settings.connect("activate", lambda *_: self._open_settings())
        menu.append(item_settings)

        item_refresh = self.Gtk.MenuItem(label="Atualizar agora")
        item_refresh.connect("activate", lambda *_: self._tick())
        menu.append(item_refresh)

        item_sep = self.Gtk.SeparatorMenuItem()
        menu.append(item_sep)

        # Settings (ANC, sidetone, auto power off, lighting) via HIDV1 feature reports.
        self.controls = TrayControls(self.Gtk, self.GLib, self._pyusb_device, _log)
        self.controls.attach(menu, position=4, only=("anc",))

        item_quit = self.Gtk.MenuItem(label="Sair")
        item_quit.connect("activate", lambda *_: self._quit())
        menu.append(item_quit)

        menu.show_all()
        return menu

    def _open_settings(self):
        if self.settings is None:
            from gi.repository import Gdk  # type: ignore

            from .settings_window import SettingsWindow

            self.settings = SettingsWindow(self.Gtk, Gdk, self.GLib, self.controls, lambda: (None, self._is_muted))
        self.settings.show()

    def _pyusb_device(self):
        """The claimed pyusb device (or None when the headset is not ready / hidraw mode)."""
        reader = self.pyusb_reader
        return getattr(reader, "_device", None) if getattr(reader, "_claimed", False) else None

    def _read_battery_feature(self) -> Optional[BatterySample]:
        """Read battery via HIDV1 Feature 0x49 on the already-claimed pyusb device."""
        dev = self._pyusb_device()
        if dev is None:
            return None
        try:
            percent = Quantum910(HidV1Link.from_device(dev)).battery()
        except Exception as e:  # noqa: BLE001
            _log(f"Leitura ativa da bateria falhou: {e}")
            return None
        if not 0 <= percent <= 100:
            return None
        return BatterySample(percent=percent, source="feature", raw_hex=f"49 {percent:02x}", ts=time.time())

    def _quit(self):
        try:
            if self.hidraw_reader:
                self.hidraw_reader.close()
            self.pyusb_reader.close()
        finally:
            self.Gtk.main_quit()
        return False  # remove GLib signal source

    def _rescan_hidraw(self) -> None:
        """(Re)discover the hidraw node, e.g. when the headset is plugged in after startup."""
        self._last_hidraw_scan = time.monotonic()
        path = find_hidraw_device()
        if self.hidraw_reader is not None and self.hidraw_reader.path == path:
            return
        if self.hidraw_reader is not None:
            self.hidraw_reader.close()
        self.hidraw_reader = HidrawBatteryReader(path) if path else None
        if path:
            _log(f"hidraw detectado: {path}")

    def _readers(self):
        readers = [self.hidraw_reader, self.pyusb_reader]
        if self.prefer_pyusb:
            readers.reverse()
        return [r for r in readers if r is not None]

    def _last_error(self) -> Optional[str]:
        """Return an error only when no reader is healthy (one working source is enough)."""
        errors = [reader.last_error for reader in self._readers()]
        if not errors or not all(errors):
            return None
        return errors[0]

    def _read_wireless_connection(self) -> Optional[bool]:
        """Feature 0x68: 1 = headset linked to the dongle, 0 = headset off / out of range."""
        dev = self._pyusb_device()
        if dev is None:
            return None
        try:
            return bool(Quantum910(HidV1Link.from_device(dev)).get("wireless_connection"))
        except Exception:  # noqa: BLE001
            return None

    def _read_mic_feature(self) -> Optional[MuteSample]:
        """Mic mute state via HIDV1 Feature 0x67 (passive 0x06 reports only arrive on changes)."""
        dev = self._pyusb_device()
        if dev is None:
            return None
        try:
            value = Quantum910(HidV1Link.from_device(dev)).get("mic_state")
        except Exception:  # noqa: BLE001
            return None
        # [hardware] Feature 0x67: 1 = microphone active, 0 = muted (opposite of report 0x06).
        return MuteSample(muted=not bool(value), source="feature", raw_hex=f"67 {int(value):02x}", ts=time.time())

    def _read_all_once(self) -> tuple[Optional[BatterySample], Optional[MuteSample], Optional[bool]]:
        """
        Read battery and mute in a single pass per reader, so mute packets are not
        discarded by a separate battery-only read. Also returns the headset link state.
        """
        hidraw_broken = self.hidraw_reader is None or self.hidraw_reader.last_error is not None
        if hidraw_broken and time.monotonic() - self._last_hidraw_scan >= self.HIDRAW_RESCAN_SECONDS:
            self._rescan_hidraw()

        battery_sample: Optional[BatterySample] = None
        mute_sample: Optional[MuteSample] = None
        for reader in self._readers():
            battery, mute = reader.poll_all()
            battery_sample = battery_sample or battery
            mute_sample = mute_sample or mute
            if battery_sample is not None:
                break
        wireless = self._read_wireless_connection()
        if wireless is False:
            # Headset is off: the dongle only echoes its last cached values, so don't poll them.
            return None, None, False
        if battery_sample is None:
            last = self.last_sample
            if last is None or time.time() - last.ts > FEATURE_POLL_SECONDS:
                battery_sample = self._read_battery_feature()
        if mute_sample is None:
            mute_sample = self._read_mic_feature()
        return battery_sample, mute_sample, wireless

    def _tick(self):
        """Timer: do the (blocking) USB reads off the GTK thread so the menu stays responsive."""
        if not self._reading.acquire(blocking=False):
            return True  # previous read still running

        def work():
            try:
                result = self._read_all_once()
            except Exception as e:  # noqa: BLE001
                _log(f"Erro na leitura: {e}")
                result = (None, None, None)
            finally:
                self._reading.release()
            self.GLib.idle_add(self._apply_reads, *result)

        threading.Thread(target=work, daemon=True).start()
        return True  # keep timer

    def _apply_wireless(self, wireless: Optional[bool]) -> None:
        """Track the headset link and notify on power-on / power-off (never on the first reading)."""
        if wireless is None or wireless == self._wireless:
            return
        previous, self._wireless = self._wireless, wireless
        _log("Fone ligado (link sem fio ativo)" if wireless else "Fone desligado (sem link sem fio)")
        if previous is None:
            return  # first reading at startup: just record the state
        if wireless:
            self._last_logged_percent = None  # re-log the battery once the headset reports again
            self.notifier.send("Fone ligado", "JBL Quantum910 conectado ao dongle.")
        else:
            self.notifier.send("Fone desligado", "JBL Quantum910 sem link com o dongle.")

    def _apply_reads(self, battery_sample, mute_sample, wireless=None):
        self._apply_wireless(wireless)
        if battery_sample is not None:
            self.last_sample = battery_sample
            percent_changed = self._last_logged_percent != battery_sample.percent
            if percent_changed:
                _log(f"Bateria: {battery_sample.percent}% (fonte={battery_sample.source}, dados={battery_sample.raw_hex})")
                self._last_logged_percent = battery_sample.percent
                self._last_logged_error = None
            # Keep the saved timestamp fresh (not only on change) so the age shown after a restart is real.
            if percent_changed or battery_sample.ts - self._last_cache_save >= self.CACHE_SAVE_SECONDS:
                save_cached_battery(battery_sample)
                self._last_cache_save = battery_sample.ts
        else:
            err = self._last_error()
            if err and err != self._last_logged_error:
                _log(f"Sem leitura. Erro: {err}")
                self._last_logged_error = err

        if mute_sample is not None:
            self.last_mute_sample = mute_sample
            if mute_sample.muted != self._is_muted:
                self._is_muted = mute_sample.muted
                status = "🔇 MUTADO" if self._is_muted else "🎤 DESMUTADO"
                _log(f"Microfone {status} (fonte={mute_sample.source}, dados={mute_sample.raw_hex})")

        self._render()
        self.controls.maybe_refresh()
        return False  # one-shot idle callback

    def _is_stale(self) -> bool:
        """
        True when the headset is unreachable, so the shown value may be outdated.
        Not time-based: the headset only reports battery on connect and when the value
        changes, so a long gap between reports is normal.
        """
        if self._wireless is False:
            return self.last_sample is not None
        return self.last_sample is not None and self._last_error() is not None

    def _icon_name(self, percent: Optional[int], stale: bool) -> str:
        if self.number_icon and percent is not None:
            try:
                return ensure_number_icon(percent, self._is_muted, self._icon_dir, stale)
            except OSError as e:
                _log(f"Erro ao gerar ícone com número: {e}")
        return battery_icon_name(percent, self._is_muted)

    def _render(self):
        percent = self.last_sample.percent if self.last_sample else None
        stale = self._is_stale()
        if stale != self._was_stale and self._was_stale is not None:
            _log("Fone inacessível: valor da bateria pode estar desatualizado" if stale else "Fone acessível novamente")
        self._was_stale = stale
        icon = self._icon_name(percent, stale)
        if icon != self._last_icon:
            self.indicator.set_icon_full(icon, "JBL Quantum910 Wireless (fone)")
            self._last_icon = icon

        err = self._last_error()
        if percent is not None:
            label = f"🎧 {percent}%{' 🔇' if self._is_muted else ''}"
        elif err:
            label = "ERR"
        else:
            label = "--%"

        if label != self._last_label:
            try:
                self.indicator.set_label(label, "")
                self._last_label = label
            except Exception as e:
                # Some tray implementations don't support set_label
                _log(f"Erro ao atualizar label: {e}")

        mute_status = "🔇 MUTADO" if self._is_muted else "🎤 Ativo"
        if self.last_sample:
            state = "🔇 mutado" if self._is_muted else "🎤 ativo"
            old = " · desatualizado" if stale else ""
            self.item_status.set_label(f"🎧 JBL Quantum910 · 🔋 {self.last_sample.percent}% · {state}{old}")
        else:
            self.item_status.set_label("🎧 JBL Quantum910 · sem leitura ainda")
        if self.last_sample:
            age = _format_age(max(0.0, time.time() - self.last_sample.ts))
            if stale:
                note = " (pode estar DESATUALIZADO: fone sem comunicação)"
            elif self.last_sample.source == CACHE_SOURCE:
                note = " (último valor salvo, aguardando nova leitura)"
            else:
                note = ""
            tip = (
                f"🎧 Fone JBL Quantum910: {self.last_sample.percent}%{note}\nMicrofone: {mute_status}\n"
                f"Fonte: {self.last_sample.source}\nAtualizado há: {age}\nDados: {self.last_sample.raw_hex}"
            )
        else:
            extra = f"\nErro: {err}" if err else ""
            tip = (
                f"JBL Quantum910: sem leitura ainda\nMicrofone: {mute_status}{extra}\n"
                "O fone só informa a bateria ao conectar e quando o valor muda."
            )
        # Some implementations show tooltip via icon description:
        try:
            self.indicator.set_icon_desc(tip)
        except Exception:
            pass

    def run(self):
        # Python signal handlers don't run while Gtk.main() blocks in C; let GLib handle them.
        import signal

        for sig in (signal.SIGINT, signal.SIGTERM):
            self.GLib.unix_signal_add(self.GLib.PRIORITY_DEFAULT, sig, self._quit)
        self.Gtk.main()


def main() -> int:
    parser = argparse.ArgumentParser(description="JBL Quantum910 tray battery monitor (AppIndicator)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--refresh", type=float, default=1.0, help="Intervalo de atualização em segundos (default: 1.0)")
    parser.add_argument(
        "--prefer-pyusb",
        action="store_true",
        help="(padrão) Tenta pyusb primeiro",
    )
    parser.add_argument(
        "--prefer-hidraw",
        action="store_true",
        help="Prefere hidraw primeiro (pode funcionar sem 'claim interface')",
    )
    parser.add_argument(
        "--pyusb-detach-kernel",
        action="store_true",
        help="(compat) Ignorado: o comportamento padrão já tenta detach best-effort como no jbl_battery_simple.py",
    )
    parser.add_argument(
        "--no-number-icon",
        action="store_true",
        help="Usa os ícones de bateria do tema em vez do ícone com o número da porcentagem",
    )
    args = parser.parse_args()

    app = BatteryTrayApp(
        refresh_seconds=args.refresh,
        prefer_pyusb=(not args.prefer_hidraw),
        number_icon=not args.no_number_icon,
    )
    app.run()
    return 0
