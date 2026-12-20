#!/usr/bin/env python3
"""Read-only: GET_REPORT(Feature) for every Feature report ID in the HID descriptor of interface 3.

Needs the tray stopped (tools/with_tray_stopped.sh). Nothing is written to the device.
"""
import json
import sys
import time

import usb.core  # type: ignore
import usb.util  # type: ignore

IFACE = 3


def feature_sizes(desc: bytes) -> dict[int, int]:
    out: dict[int, int] = {}
    rid = size = cnt = None
    i = 0
    while i < len(desc):
        b = desc[i]
        sz = [0, 1, 2, 4][b & 3]
        v = int.from_bytes(desc[i + 1:i + 1 + sz], "little")
        k = b & 0xFC
        if k == 0x84:
            rid = v
        elif k == 0x74:
            size = v
        elif k == 0x94:
            cnt = v
        elif k == 0xB0 and rid is not None:
            out[rid] = out.get(rid, 0) + (size or 0) * (cnt or 0) // 8
        i += 1 + sz
    return out


def main() -> int:
    dev = usb.core.find(idVendor=0x0ECB, idProduct=0x2088)
    if dev is None:
        print("nao encontrado", file=sys.stderr)
        return 1
    try:
        if dev.is_kernel_driver_active(IFACE):
            dev.detach_kernel_driver(IFACE)
    except Exception:  # noqa: BLE001
        pass
    usb.util.claim_interface(dev, IFACE)
    res = {}
    try:
        desc = bytes(dev.ctrl_transfer(0x81, 0x06, 0x2200, IFACE, 1024, 1000))
        for rid, n in sorted(feature_sizes(desc).items()):
            if n == 0:
                continue
            try:
                r = bytes(dev.ctrl_transfer(0xA1, 0x01, (0x03 << 8) | rid, IFACE, n + 1, 500))
                res[rid] = r.hex()
                print(f"feat {rid:#04x} size={n:2d}: {r.hex()}")
            except Exception as e:  # noqa: BLE001
                res[rid] = f"ERR {e}"
                print(f"feat {rid:#04x} size={n:2d}: ERR {e}")
            time.sleep(0.03)
    finally:
        usb.util.release_interface(dev, IFACE)
    if len(sys.argv) > 1:
        json.dump(res, open(sys.argv[1], "w"), indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
