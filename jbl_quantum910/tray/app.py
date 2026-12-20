"""AppIndicator tray app. Depends on protocol/ and transport/ only."""

from __future__ import annotations

import threading
import argparse
import sys
import time
from datetime import datetime
from typing import Optional

from ..protocol import BatterySample, MuteSample
from ..transport import HidrawBatteryReader, PyUsbBatteryReader, find_hidraw_device
from ..device import Quantum910
from ..transport.usbhid import HidV1Link
from .controls import TrayControls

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


def _log(msg: str) -> None:
    # Journald/systemd friendly: timestamp + flush
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


class BatteryTrayApp:
    def __init__(self, refresh_seconds: float, prefer_pyusb: bool, pyusb_detach: bool):
        self.refresh_seconds = max(0.2, refresh_seconds)
        self._reading = threading.Lock()
        self.prefer_pyusb = prefer_pyusb

        self.Gtk, self.GLib, self.AppIndicator = _import_appindicator()

        self.last_sample: Optional[BatterySample] = None
        self.last_mute_sample: Optional[MuteSample] = None
        self._last_label: Optional[str] = None
        self._last_logged_error: Optional[str] = None
        self._last_logged_percent: Optional[int] = None
        self._is_muted: bool = False

        hidraw = find_hidraw_device()
        self.hidraw_reader = HidrawBatteryReader(hidraw) if hidraw else None
        # Keep `pyusb_detach` for CLI compatibility, but the default behavior
        # now mirrors `jbl_battery_simple.py` (best-effort detach if active).
        self.pyusb_reader = PyUsbBatteryReader(timeout_ms=1000)

        self.indicator = self.AppIndicator.Indicator.new(
            "jbl-quantum910-battery",
            "battery-missing-symbolic",
            self.AppIndicator.IndicatorCategory.HARDWARE,
        )
        self.indicator.set_status(self.AppIndicator.IndicatorStatus.ACTIVE)

        self.menu = self._build_menu()
        self.indicator.set_menu(self.menu)

        # First render
        self._render()
        _log(f"Tray iniciado. prefer_pyusb={self.prefer_pyusb} hidraw={hidraw!s}")

        # Periodic updates
        self.GLib.timeout_add(int(self.refresh_seconds * 1000), self._tick)

    def _build_menu(self):
        menu = self.Gtk.Menu()

        item_refresh = self.Gtk.MenuItem(label="Atualizar agora")
        item_refresh.connect("activate", lambda *_: self._force_refresh())
        menu.append(item_refresh)

        item_sep = self.Gtk.SeparatorMenuItem()
        menu.append(item_sep)

        item_quit = self.Gtk.MenuItem(label="Sair")
        item_quit.connect("activate", lambda *_: self._quit())
        menu.append(item_quit)

        # Settings submenus (ANC, sidetone, auto power off). Needs the pyusb handle the tray owns.
        self.controls = TrayControls(self.Gtk, self.GLib, self._pyusb_device, _log)
        self.controls.attach(menu, position=1)

        menu.show_all()
        return menu

    def _pyusb_device(self):
        """The claimed pyusb device (or None when the headset is not ready / hidraw mode)."""
        reader = self.pyusb_reader
        return getattr(reader, "_device", None) if getattr(reader, "_claimed", False) else None

    def _quit(self):
        try:
            if self.hidraw_reader:
                self.hidraw_reader.close()
            self.pyusb_reader.close()
        finally:
            self.Gtk.main_quit()

    def _battery_icon_name(self, percent: Optional[int], is_muted: bool = False) -> str:
        """Get icon name based on battery level and mute status."""
        if is_muted:
            # Use microphone-muted icon when muted
            # Try multiple icon names for compatibility
            return "microphone-sensitivity-muted-symbolic"
            # Alternatives: "audio-input-microphone-muted-symbolic", "microphone-disabled-symbolic"
        
        if percent is None:
            return "battery-missing-symbolic"
        if percent >= 95:
            return "battery-full-symbolic"
        if percent >= 75:
            return "battery-good-symbolic"
        if percent >= 40:
            return "battery-medium-symbolic"
        if percent >= 15:
            return "battery-low-symbolic"
        return "battery-caution-symbolic"

    def _read_once(self) -> Optional[BatterySample]:
        # Choose reading order.
        readers = []
        if self.prefer_pyusb:
            readers = [("pyusb", self.pyusb_reader.poll), ("hidraw", (self.hidraw_reader.poll if self.hidraw_reader else None))]
        else:
            readers = [("hidraw", (self.hidraw_reader.poll if self.hidraw_reader else None)), ("pyusb", self.pyusb_reader.poll)]

        for _, fn in readers:
            if fn is None:
                continue
            sample = fn()
            if sample is not None:
                return sample
        return None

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

    def _read_all_once(self) -> tuple[Optional[BatterySample], Optional[MuteSample]]:
        """Read both battery and mute status from device."""
        # Priority: read battery using poll (original method that worked)
        # Then try to read mute separately if needed
        readers = []
        if self.prefer_pyusb:
            readers = [("pyusb", self.pyusb_reader.poll), ("hidraw", (self.hidraw_reader.poll if self.hidraw_reader else None))]
        else:
            readers = [("hidraw", (self.hidraw_reader.poll if self.hidraw_reader else None)), ("pyusb", self.pyusb_reader.poll)]

        battery_sample = None
        for _, fn in readers:
            if fn is None:
                continue
            try:
                battery_sample = fn()
                if battery_sample is not None:
                    break
            except Exception:
                continue
        
        # Passive reports (08 xx) only arrive when the level changes: query it actively when stale.
        if battery_sample is None:
            stale = self.last_sample is None or time.time() - self.last_sample.ts > FEATURE_POLL_SECONDS
            if stale:
                battery_sample = self._read_battery_feature()

        # Try to read mute using poll_all (non-blocking, won't interfere if no data)
        mute_sample = None
        try:
            # Only try hidraw for mute (less intrusive)
            if self.hidraw_reader:
                try:
                    _, mute = self.hidraw_reader.poll_all()
                    if mute is not None:
                        mute_sample = mute
                except Exception:
                    pass
            # Also try pyusb poll_all if hidraw didn't work
            if mute_sample is None:
                try:
                    _, mute = self.pyusb_reader.poll_all()
                    if mute is not None:
                        mute_sample = mute
                except Exception:
                    pass
        except Exception:
            pass
        
        return battery_sample, mute_sample

    def _force_refresh(self):
        def work():
            with self._reading:
                sample = self._read_once()
            if sample is not None:
                self.last_sample = sample
            self.GLib.idle_add(lambda: (self._render(), False)[1])

        threading.Thread(target=work, daemon=True).start()

    def _tick(self):
        """Timer: do the (blocking) USB reads off the GTK thread so the menu stays responsive."""
        if not self._reading.acquire(blocking=False):
            return True  # previous read still running

        def work():
            try:
                result = self._read_all_once()
            except Exception as e:  # noqa: BLE001
                _log(f"Erro na leitura: {e}")
                result = (None, None)
            finally:
                self._reading.release()
            self.GLib.idle_add(self._apply_reads, *result)

        threading.Thread(target=work, daemon=True).start()
        return True  # keep timer

    def _apply_reads(self, battery_sample, mute_sample):
        needs_render = False
        
        if battery_sample is not None:
            # Force render if battery changed
            if self.last_sample is None or self.last_sample.percent != battery_sample.percent:
                needs_render = True
            self.last_sample = battery_sample
            if self._last_logged_percent != battery_sample.percent:
                _log(f"Bateria: {battery_sample.percent}% (fonte={battery_sample.source}, dados={battery_sample.raw_hex})")
                self._last_logged_percent = battery_sample.percent
                self._last_logged_error = None
        else:
            # Surface pyusb errors (most common: permission / claim interface)
            err = getattr(self.pyusb_reader, "last_error", None)
            if err and err != self._last_logged_error:
                _log(f"Sem leitura. Erro pyusb: {err}")
                self._last_logged_error = err
            # Even if no new battery data, keep rendering with last known value
        
        if mute_sample is not None:
            old_muted = self._is_muted
            self.last_mute_sample = mute_sample
            if mute_sample.is_toggle:
                # O código 0x2f 0x02 é um toggle - alterna o estado
                self._is_muted = not self._is_muted
                status = "MUTADO" if self._is_muted else "DESMUTADO"
                emoji = "🔇" if self._is_muted else "🎤"
                _log(f"Microfone {emoji} {status} (toggle detectado, fonte={mute_sample.source}, dados={mute_sample.raw_hex})")
            else:
                # 0x2f 0x00 = estado desmutado
                self._is_muted = False
                _log(f"Microfone 🎤 DESMUTADO (estado recebido, fonte={mute_sample.source}, dados={mute_sample.raw_hex})")
            
            # Force render if mute state changed
            if old_muted != self._is_muted:
                needs_render = True
        
        # Always render, but force update if something changed
        if needs_render or (battery_sample is not None and self._last_label == "--%"):
            self._last_label = None  # Force label update
        self._render()
        self.controls.maybe_refresh()
        return False  # one-shot idle callback

    def _render(self):
        percent = self.last_sample.percent if self.last_sample else None
        icon = self._battery_icon_name(percent, self._is_muted)
        # Force icon update by setting it again
        self.indicator.set_icon_full(icon, "JBL Quantum910 Battery")
        # Also try setting status to force refresh
        self.indicator.set_status(self.AppIndicator.IndicatorStatus.ACTIVE)

        err = getattr(self.pyusb_reader, "last_error", None)
        if percent is not None:
            mute_indicator = " 🔇" if self._is_muted else ""
            label = f"{percent}%{mute_indicator}"
        elif err:
            label = "ERR"
        else:
            label = "--%"
        
        # Always update label if we have battery data or if label changed
        # Force update if we have data but label is still showing "--%"
        should_update = (
            label != self._last_label or 
            self._last_label is None or
            (percent is not None and self._last_label == "--%")
        )
        
        if should_update:
            try:
                self.indicator.set_label(label, "")
                self._last_label = label
                # Log when label is updated for debugging
                if percent is not None:
                    _log(f"Tray label atualizado: {label}")
            except Exception as e:
                # Some tray implementations don't support set_label
                _log(f"Erro ao atualizar label: {e}")
                pass

        # Tooltip with freshness + source + mute status
        if self.last_sample:
            age_s = max(0.0, time.time() - self.last_sample.ts)
            mute_status = "🔇 MUTADO" if self._is_muted else "🎤 Ativo"
            tip = f"JBL Quantum910: {self.last_sample.percent}%\nMicrofone: {mute_status}\nFonte: {self.last_sample.source}\nAtualizado há: {age_s:.0f}s\nDados: {self.last_sample.raw_hex}"
        else:
            src = "hidraw" if self.hidraw_reader else "pyusb"
            extra = ""
            if src == "pyusb" and getattr(self.pyusb_reader, "last_error", None):
                extra = f"\nErro: {self.pyusb_reader.last_error}"
            mute_status = "🔇 MUTADO" if self._is_muted else "🎤 Ativo"
            tip = f"JBL Quantum910: sem leitura ainda\nMicrofone: {mute_status}\nTentando via: {src}{extra}\nDica: use o fone (volume/botões) para gerar tráfego."
        try:
            self.indicator.set_title("JBL Quantum910 Battery")
        except Exception:
            pass
        # Some implementations show tooltip via icon description:
        try:
            self.indicator.set_icon_desc(tip)
        except Exception:
            pass

    def run(self):
        # Handle Ctrl+C nicely when launched from terminal
        import signal

        signal.signal(signal.SIGINT, lambda *_: self._quit())
        signal.signal(signal.SIGTERM, lambda *_: self._quit())
        self.Gtk.main()


def main() -> int:
    parser = argparse.ArgumentParser(description="JBL Quantum910 tray battery monitor (AppIndicator)")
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
    args = parser.parse_args()

    app = BatteryTrayApp(
        refresh_seconds=args.refresh,
        prefer_pyusb=(not args.prefer_hidraw),
        pyusb_detach=args.pyusb_detach_kernel,
    )
    app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


