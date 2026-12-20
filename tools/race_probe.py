#!/usr/bin/env python3
"""OBSOLETO para o Q910: o RACE não é respondido (use jbl_quantum910.cli).
Send ONE RACE command to the Quantum910 and print every report that comes back.

Safety:
  - Only commands listed in SAFE_READ are sent unless --allow-write is given.
  - Needs interface 3 free: stop the tray first (the wrapper script does it).
  - Never sends factory-reset / firmware-update commands (not in the registry).

Usage:
  python3 tools/race_probe.py battery
  python3 tools/race_probe.py raw 0x0cd6            # command id, no payload
  python3 tools/race_probe.py raw 0x0cd6 --payload 00
Run with the SYSTEM python (python3-usb): /usr/bin/python3 tools/race_probe.py ...
"""

from __future__ import annotations

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jbl_quantum910.protocol.constants import HID_INTERFACE, PRODUCT_ID, VENDOR_ID  # noqa: E402
from jbl_quantum910.protocol.race import (  # noqa: E402
    RACE_CMD_GET_BATTERY_INFO,
    build_race_command,
)

SAFE_READ = {RACE_CMD_GET_BATTERY_INFO}


def hexs(b) -> str:
    return " ".join(f"{x:02x}" for x in bytes(b))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["battery", "raw", "frame"])
    ap.add_argument("cmd", nargs="?", help="command id for 'raw' (e.g. 0x0cd6), or full hex frame (report id first) for 'frame'")
    ap.add_argument("--payload", default="", help="hex bytes, e.g. 0001")
    ap.add_argument("--listen", type=float, default=2.0, help="seconds to read replies")
    ap.add_argument("--out-id", type=lambda s: int(s, 0), default=0x06, help="HID Output report ID (descriptor: 0x06, 61 bytes)")
    ap.add_argument("--get-ids", dest="get_ids", type=lambda s: [int(x, 0) for x in s.split(",") if x], default=[0x05, 0x29], help="Input report IDs to poll with GET_REPORT after sending")
    ap.add_argument("--allow-write", action="store_true", help="permit commands outside SAFE_READ")
    a = ap.parse_args()

    if a.what == "frame":
        # Exact bytes, report ID first. Only the GetBatteryInfo request (cmd 0x0cd6) is allowed this way.
        raw = bytes.fromhex(a.cmd)
        size = {0x06: 62, 0x29: 64}.get(raw[0], len(raw))
        frame = raw + bytes(max(0, size - len(raw)))
        if b"\xd6\x0c" not in frame[:8] and not a.allow_write:
            print("frame sem cmd 0x0cd6 nos primeiros bytes; use --allow-write.", file=sys.stderr)
            return 2
        cmd = RACE_CMD_GET_BATTERY_INFO
        a.out_id = raw[0]
    else:
        cmd = RACE_CMD_GET_BATTERY_INFO if a.what == "battery" else int(a.cmd, 0)
    if a.what != "frame" and cmd not in SAFE_READ and not a.allow_write:
        print(f"Comando {cmd:#06x} fora de SAFE_READ; use --allow-write conscientemente.", file=sys.stderr)
        return 2
    # Descriptor (interface 3): Output report 0x06 carries 61 data bytes. The RACE
    # frame (05 5a len cmd ...) is the data; the report ID is the first byte on the wire.
    if a.what != "frame":
        race = build_race_command(cmd, bytes.fromhex(a.payload), pad_to=61)
        frame = bytes([a.out_id]) + race

    import usb.core  # type: ignore
    import usb.util  # type: ignore

    dev = usb.core.find(idVendor=VENDOR_ID, idProduct=PRODUCT_ID)
    if dev is None:
        print("Headset/dongle nao encontrado.", file=sys.stderr)
        return 1
    reattach = False
    try:
        if dev.is_kernel_driver_active(HID_INTERFACE):
            dev.detach_kernel_driver(HID_INTERFACE)
            reattach = True
    except Exception as e:  # noqa: BLE001
        print(f"(detach: {e})")
    usb.util.claim_interface(dev, HID_INTERFACE)
    try:
        cfg = dev.get_active_configuration()
        intf = cfg[(HID_INTERFACE, 0)]
        eps = [(hex(e.bEndpointAddress), e.wMaxPacketSize) for e in intf]
        print("endpoints:", eps)
        ep_in = usb.util.find_descriptor(
            intf, custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_IN
        )

        # Drain stale reports so replies are attributable to our request.
        while True:
            try:
                ep_in.read(ep_in.wMaxPacketSize, 50)
            except Exception:  # noqa: BLE001
                break

        print("TX", hexs(frame[:12]), "... (%d bytes)" % len(frame))
        # HID SET_REPORT (Output, report id 5) == what HidD_SetOutputReport does.
        n = dev.ctrl_transfer(0x21, 0x09, (0x02 << 8) | a.out_id, HID_INTERFACE, frame, 1000)
        print("SET_REPORT wrote", n, "bytes")

        t0 = time.time()
        got = 0
        while time.time() - t0 < a.listen:
            try:
                data = ep_in.read(ep_in.wMaxPacketSize, 200)
            except Exception:  # noqa: BLE001
                continue
            got += 1
            print(f"RX[{time.time() - t0:5.2f}s]", hexs(data[:24]), "..." if len(data) > 24 else "")
        print("reports recebidos (interrupt IN):", got)

        # The official lib also uses HidD_GetInputReport (HID GET_REPORT, Input).
        # Poll Input report IDs seen in the descriptor and print what changes.
        for rid in a.get_ids:
            last = None
            for _ in range(10):
                try:
                    r = bytes(dev.ctrl_transfer(0xA1, 0x01, (0x01 << 8) | rid, HID_INTERFACE, 64, 300))
                except Exception as e:  # noqa: BLE001
                    r = None
                    err = str(e)
                if r is not None and r != last:
                    print(f"GET_REPORT id={rid:#04x} ({len(r)}B):", hexs(r[:24]))
                    last = r
                elif r is None and last is None:
                    print(f"GET_REPORT id={rid:#04x}: {err}")
                    break
                time.sleep(0.1)
    finally:
        usb.util.release_interface(dev, HID_INTERFACE)
        usb.util.dispose_resources(dev)
        if reattach:
            try:
                dev.attach_kernel_driver(HID_INTERFACE)
            except Exception:  # noqa: BLE001
                pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
