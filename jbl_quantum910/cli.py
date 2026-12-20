"""Command line: python3 -m jbl_quantum910.cli {status,get,set,list} [--stop-tray]"""

from __future__ import annotations

import argparse
import contextlib
import json
import sys

from .device import Quantum910
from .protocol.hidv1 import LED_SPEEDS, PROPS, LightingEffect, parse_color
from .transport.usbhid import DeviceBusy, HidV1Link, tray_stopped


def _show(v) -> str:
    return json.dumps(v, default=lambda o: getattr(o, "name", str(o)), ensure_ascii=False)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="jbl-q910")
    ap.add_argument("--stop-tray", action="store_true", help="para o serviço do tray durante o comando e o reinicia depois")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="lista propriedades conhecidas (não acessa o headset)")
    sub.add_parser("status", help="lê todas as propriedades")
    g = sub.add_parser("get")
    g.add_argument("name", choices=sorted(PROPS))
    s = sub.add_parser("set")
    s.add_argument("name", choices=sorted(n for n, p in PROPS.items() if p.set_id))
    s.add_argument("value")
    ld = sub.add_parser("led", help="cor/efeito do LED: led <#rrggbb|nome> [efeito] [--speed N]")
    ld.add_argument("color", help="#rrggbb ou nome (roxo, vermelho, verde, azul, branco, laranja, ciano, rosa)")
    ld.add_argument("effect", nargs="?", default="solid", help="breathing|solid|wave|glitch|spin_*|rise")
    ld.add_argument("--speed", type=int, choices=LED_SPEEDS, default=100, help="100 (padrão), 75, 50 ou 25")
    a = ap.parse_args(argv)

    if a.cmd == "list":
        for n, p in sorted(PROPS.items()):
            rw = "rw" if p.set_id else "ro"
            print(f"{n:22s} {rw} get={p.get_id:#04x} size={p.size:2d} evid={p.evidence:8s} {p.doc}")
        return 0

    ctx = tray_stopped() if a.stop_tray else contextlib.nullcontext()
    try:
        with ctx, HidV1Link() as link:
            dev = Quantum910(link)
            if a.cmd == "led":
                eff = LightingEffect[a.effect.upper()]
                print(_show(dev.set_led(parse_color(a.color), eff, a.speed)))
                return 0
            if a.cmd == "status":
                for k, v in dev.snapshot().items():
                    print(f"{k:22s} {_show(v)}")
            elif a.cmd == "get":
                print(_show(dev.get(a.name)))
            else:
                val = int(a.value, 0) if a.value.lstrip("-").isdigit() or a.value.startswith("0x") else a.value
                print(_show(dev.set(a.name, val)))
    except (ValueError, PermissionError, KeyError) as e:
        print(f"erro: valor inválido ou escrita não permitida: {e}", file=sys.stderr)
        return 2
    except DeviceBusy as e:
        print(f"erro: {e}", file=sys.stderr)
        return 3
    except FileNotFoundError as e:
        print(f"erro: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
