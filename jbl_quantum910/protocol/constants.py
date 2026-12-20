"""Identifiers and report IDs for the JBL Quantum910 (Airoha-based) headset.

Evidence levels are documented in docs/PROTOCOLO.md.
"""

# USB identity. Also listed as "Quantum 910 Game/Chat" in the official
# JBL Quantum ENGINE 2.9.4 driver INF (observed).
VENDOR_ID_HEX = "0ecb"
PRODUCT_ID_HEX = "2088"
VENDOR_ID = int(VENDOR_ID_HEX, 16)
PRODUCT_ID = int(PRODUCT_ID_HEX, 16)

# HID interface used by the unsolicited input reports (observed on hardware).
HID_INTERFACE = 3

# Unsolicited input reports: [report_id, value, ...]
REPORT_BATTERY = 0x08   # byte 1 = battery percent 0..100
REPORT_MUTE = 0x06      # byte 1 = 0x01 muted, 0x00 unmuted (absolute state)
REPORT_MUTE_BUTTON = 0x2F  # button press/release only, NOT the state
