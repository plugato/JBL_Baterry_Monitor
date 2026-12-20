"""Settings window: every setting and read-only info the Q910 exposes, in one place."""

from __future__ import annotations

import threading
from typing import Any, Optional

from ..protocol.hidv1 import LED_COLORS, LED_SPEEDS, LightingEffect

ANC_CHOICES = [("Desligado", 0), ("Cancelamento de ruído (ANC)", 1), ("Talk-through (ouvir o ambiente)", 2)]
SIDETONE_CHOICES = [("Desligado", 0), ("Baixo", 1), ("Médio", 2), ("Alto", 3)]
APO_CHOICES = [("Nunca", 0), ("30 minutos", 6), ("1 hora", 12), ("2 horas", 24)]
EFFECT_CHOICES = [
    ("Respirando", LightingEffect.BREATHING), ("Sólido", LightingEffect.SOLID), ("Onda", LightingEffect.WAVE),
    ("Glitch", LightingEffect.GLITCH), ("Giro horário", LightingEffect.SPIN_CLOCKWISE),
    ("Giro anti-horário", LightingEffect.SPIN_COUNTER_CLOCKWISE), ("Subida", LightingEffect.RISE),
]
SPEED_CHOICES = [(f"Nível {i + 1} (valor {s}){' — padrão' if s == 100 else ''}", s) for i, s in enumerate(LED_SPEEDS)]
BT_STATES = {0: "ocioso", 1: "conectado", 2: "pareando"}
REFRESH_MS = 4000


def _raw(v: Any) -> Any:
    if isinstance(v, dict):
        return v.get("raw")
    return int(v) if hasattr(v, "__int__") and not isinstance(v, (str, tuple)) else v


class SettingsWindow:
    def __init__(self, gtk, gdk, glib, controls, get_status):
        self.Gtk, self.Gdk, self.GLib = gtk, gdk, glib
        self.controls = controls
        self.get_status = get_status  # () -> (percent|None, muted)
        self._updating = False
        self._loading = threading.Lock()
        self._timer: Optional[int] = None
        self.win = None

    # -- building ----------------------------------------------------------
    def _combo(self, choices, on_change):
        c = self.Gtk.ComboBoxText()
        for label, _ in choices:
            c.append_text(label)

        def changed(w):
            if w.get_active() >= 0 and not self._updating:
                on_change(choices[w.get_active()][1])

        c.connect("changed", changed)
        return c

    def _row(self, grid, row, text, widget):
        lbl = self.Gtk.Label(label=text, xalign=0)
        grid.attach(lbl, 0, row, 1, 1)
        widget.set_hexpand(True)
        grid.attach(widget, 1, row, 1, 1)

    def _section(self, box, title):
        head = self.Gtk.Label(xalign=0)
        head.set_markup(f"<b>{title}</b>")
        head.set_margin_top(14)
        box.pack_start(head, False, False, 0)
        grid = self.Gtk.Grid(column_spacing=16, row_spacing=8)
        grid.set_margin_start(12)
        box.pack_start(grid, False, False, 0)
        return grid

    def _build(self):
        Gtk = self.Gtk
        self.win = Gtk.Window(title="JBL Quantum910 — Configurações")
        self.win.set_default_size(480, 780)
        self.win.set_border_width(16)
        self.win.connect("delete-event", self._on_close)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_min_content_height(640)
        self.win.add(scroll)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        scroll.add(box)

        title = Gtk.Label(xalign=0)
        title.set_markup("<big><b>🎧 JBL Quantum910 Wireless</b></big>")
        box.pack_start(title, False, False, 0)
        self.lbl_state = Gtk.Label(xalign=0)
        box.pack_start(self.lbl_state, False, False, 0)
        self.bar = Gtk.LevelBar()
        self.bar.set_min_value(0)
        self.bar.set_max_value(100)
        self.bar.set_margin_top(6)
        box.pack_start(self.bar, False, False, 0)

        g = self._section(box, "Áudio")
        self.cb_anc = self._combo(ANC_CHOICES, lambda v: self.controls.apply("anc", v))
        self._row(g, 0, "Ruído", self.cb_anc)
        self.cb_side = self._combo(SIDETONE_CHOICES, lambda v: self.controls.apply("sidetone", v))
        self._row(g, 1, "Sidetone (ouvir a própria voz)", self.cb_side)

        g = self._section(box, "Energia")
        apo_names = {0: "off", 6: "30min", 12: "1h", 24: "2h"}
        self.cb_apo = self._combo(APO_CHOICES, lambda v: self.controls.apply("auto_power_off", apo_names[v]))
        self._row(g, 0, "Desligar automaticamente", self.cb_apo)

        g = self._section(box, "Iluminação (LED)")
        self.sw_led = Gtk.Switch()
        self.sw_led.set_halign(Gtk.Align.START)
        self.sw_led.connect("state-set", self._on_led_switch)
        self._row(g, 0, "Iluminação ligada", self.sw_led)
        self.cb_preset = self._combo([(n.capitalize(), rgb) for n, rgb in LED_COLORS.items()], self._apply_color)
        self._row(g, 1, "Cor predefinida", self.cb_preset)
        self.btn_color = Gtk.ColorButton()
        self.btn_color.connect("color-set", self._on_custom_color)
        self._row(g, 2, "Cor personalizada", self.btn_color)
        self.cb_effect = self._combo(EFFECT_CHOICES, lambda v: self.controls.apply("led_effect", v))
        self._row(g, 3, "Efeito", self.cb_effect)
        self.cb_speed = self._combo(SPEED_CHOICES, lambda v: self.controls.apply("led_speed", v))
        self._row(g, 4, "Velocidade da animação", self.cb_speed)

        g = self._section(box, "Informações do fone")
        self.info = {}
        for i, (key, label) in enumerate([("conn", "Conexão sem fio"), ("bt", "Bluetooth"), ("mic", "Microfone"),
                                          ("fw", "Firmware"), ("hw", "Hardware"), ("bal", "Balanço game/chat"),
                                          ("nr", "Redução de ruído do mic"), ("agc", "AGC do mic")]):
            lab = Gtk.Label(label="—", xalign=0)
            lab.set_selectable(True)
            self.info[key] = lab
            self._row(g, i, label, lab)
        note = Gtk.Label(xalign=0)
        note.set_markup("<small>Itens de informação são somente leitura no Q910 (o próprio fone controla).</small>")
        note.set_margin_top(10)
        box.pack_start(note, False, False, 0)
        self.win.show_all()

    # -- actions -----------------------------------------------------------
    def _apply_color(self, rgb):
        self.controls.apply("led_color", tuple(rgb))

    def _on_led_switch(self, _widget, state):
        if not self._updating:
            self.controls.apply("lighting_state", 1 if state else 0)
        return False

    def _on_custom_color(self, btn):
        if self._updating:
            return
        c = btn.get_rgba()
        self._apply_color((round(c.red * 255), round(c.green * 255), round(c.blue * 255)))

    # -- window lifecycle ----------------------------------------------------
    def show(self):
        if self.win is None:
            self._build()
        self.win.present()
        self.refresh()
        if self._timer is None:
            self._timer = self.GLib.timeout_add(REFRESH_MS, self._tick)

    def _on_close(self, *_):
        self.win.hide()
        if self._timer is not None:
            self.GLib.source_remove(self._timer)
            self._timer = None
        return True  # keep the window object for reuse

    def _tick(self):
        if self.win is not None and self.win.get_visible():
            self.refresh()
            return True
        self._timer = None
        return False

    def refresh(self):
        if not self._loading.acquire(blocking=False):
            return

        def work():
            try:
                snap = self.controls.read_snapshot()
            finally:
                self._loading.release()
            self.GLib.idle_add(self._show, snap)

        threading.Thread(target=work, daemon=True).start()

    # -- showing values --------------------------------------------------------
    @staticmethod
    def _select(combo, choices, value):
        for i, (_, v) in enumerate(choices):
            if v == value:
                combo.set_active(i)
                return
        combo.set_active(-1)

    def _show(self, snap: dict) -> bool:
        if self.win is None or not snap:
            return False
        self._updating = True
        try:
            pct = snap.get("battery")
            mic_raw = _raw(snap.get("mic_state"))
            muted = mic_raw == 0  # Feature 0x67: 1 = mic active, 0 = muted
            if pct is not None:
                self.bar.set_value(float(pct))
            mic = "🔇 mic mutado" if muted else "🎤 mic ativo"
            self.lbl_state.set_text(f"🔋 {pct if pct is not None else '--'}%   ·   {mic}")
            self._select(self.cb_anc, ANC_CHOICES, _raw(snap.get("anc")))
            self._select(self.cb_side, SIDETONE_CHOICES, _raw(snap.get("sidetone")))
            self._select(self.cb_apo, APO_CHOICES, _raw(snap.get("auto_power_off")))
            self.sw_led.set_active(bool(_raw(snap.get("lighting_state"))))
            led = snap.get("led")
            if led:
                rgb = tuple(led["rgb"])
                self._select(self.cb_preset, [(n, v) for n, v in LED_COLORS.items()], rgb)
                self._select(self.cb_effect, EFFECT_CHOICES, led["effect"])
                self._select(self.cb_speed, SPEED_CHOICES, led.get("speed"))
                rgba = self.Gdk.RGBA()
                rgba.red, rgba.green, rgba.blue, rgba.alpha = rgb[0] / 255, rgb[1] / 255, rgb[2] / 255, 1.0
                self.btn_color.set_rgba(rgba)
            conn = _raw(snap.get("wireless_connection"))
            self.info["conn"].set_text("conectado ao dongle" if conn == 1 else "desconectado" if conn == 0 else "—")
            bt = _raw(snap.get("bluetooth_state"))
            self.info["bt"].set_text(BT_STATES.get(bt, str(bt)) if bt is not None else "—")
            self.info["mic"].set_text("mutado" if muted else "ativo")
            self.info["fw"].set_text(str(snap.get("firmware_version", "—")))
            self.info["hw"].set_text(str(snap.get("hardware_version", "—")))
            self.info["bal"].set_text(str(_raw(snap.get("game_chat_balance"))))
            self.info["nr"].set_text(str(_raw(snap.get("mic_noise_reduction"))))
            self.info["agc"].set_text(str(_raw(snap.get("mic_agc"))))
        finally:
            self._updating = False
        return False
