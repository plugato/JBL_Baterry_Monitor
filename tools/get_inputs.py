#!/usr/bin/env python3
"""Read-only: GET_REPORT (Input) for the given report IDs. Sends nothing to the device."""
import sys
import usb.core  # type: ignore

ids = [int(x, 0) for x in (sys.argv[1] if len(sys.argv) > 1 else "0x05,0x29,0x08,0x02,0x72").split(",")]
dev = usb.core.find(idVendor=0x0ECB, idProduct=0x2088)
try:
    if dev.is_kernel_driver_active(3):
        dev.detach_kernel_driver(3)
except Exception as e:  # noqa: BLE001
    print("(detach:", e, ")")
import usb.util  # type: ignore
usb.util.claim_interface(dev, 3)
try:
    for rid in ids:
        try:
            r = bytes(dev.ctrl_transfer(0xA1, 0x01, (0x01 << 8) | rid, 3, 64, 300))
            print(f"id={rid:#04x} ({len(r)}B):", " ".join(f"{x:02x}" for x in r[:16]))
        except Exception as e:  # noqa: BLE001
            print(f"id={rid:#04x}: {e}")
finally:
    usb.util.release_interface(dev, 3)
