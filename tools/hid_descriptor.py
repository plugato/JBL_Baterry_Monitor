#!/usr/bin/env python3
"""Print the HID report descriptor of interface 3 (read-only GET_DESCRIPTOR)."""
import usb.core  # type: ignore

dev = usb.core.find(idVendor=0x0ECB, idProduct=0x2088)
try:
    if dev.is_kernel_driver_active(3):
        dev.detach_kernel_driver(3)
except Exception as e:  # noqa: BLE001
    print("(detach:", e, ")")
d = bytes(dev.ctrl_transfer(0x81, 0x06, 0x2200, 3, 1024, 1000))
print(len(d), "bytes"); print(d.hex())
names = {0x04: "UsagePage", 0x08: "Usage", 0x14: "LogMin", 0x24: "LogMax", 0x74: "ReportSize", 0x94: "ReportCount",
         0x84: "ReportID", 0x80: "Input", 0x90: "Output", 0xB0: "Feature", 0xA0: "Collection", 0xC0: "EndCollection",
         0x18: "UsageMin", 0x28: "UsageMax", 0x34: "PhysMin", 0x44: "PhysMax"}
i = depth = 0
while i < len(d):
    t = d[i]; sz = [0, 1, 2, 4][t & 3]; v = int.from_bytes(d[i + 1:i + 1 + sz], "little"); n = names.get(t & 0xFC, f"item{t & 0xFC:#x}")
    if n == "EndCollection": depth -= 1
    print("  " * max(depth, 0) + f"{n} {v:#x}")
    if n == "Collection": depth += 1
    i += 1 + sz
