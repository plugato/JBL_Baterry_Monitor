"""Persist the last real battery reading across restarts."""

from __future__ import annotations

import json
import os
from typing import Optional

from ..log import log
from ..protocol.packets import BatterySample

CACHE_SOURCE = "cache"


def cache_path() -> str:
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, "jbl-quantum910-tray", "last_battery.json")


def save_cached_battery(sample: BatterySample, path: Optional[str] = None) -> None:
    """
    Persist the last real reading. The headset only sends battery reports
    occasionally and does not answer GET_REPORT with real data, so without this
    a restart shows no value until the next spontaneous report.
    """
    path = path or cache_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = f"{path}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"percent": sample.percent, "ts": sample.ts, "raw_hex": sample.raw_hex}, f)
        os.replace(tmp, path)
    except OSError as e:
        log(f"Erro ao salvar cache da bateria: {e}")


def load_cached_battery(path: Optional[str] = None) -> Optional[BatterySample]:
    try:
        with open(path or cache_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        percent = int(data["percent"])
        if not 0 <= percent <= 100:
            return None
        return BatterySample(percent=percent, source=CACHE_SOURCE, raw_hex=str(data.get("raw_hex", "")), ts=float(data["ts"]))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def format_age(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.0f}s"
    if seconds < 3600:
        return f"{seconds / 60:.0f}min"
    return f"{seconds / 3600:.1f}h"
