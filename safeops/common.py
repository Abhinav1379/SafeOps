"""Small shared formatting and serialization helpers."""
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
from pathlib import Path
import json


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def json_default(value):
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, (Path, datetime)):
        return str(value)
    raise TypeError(f"Unsupported value: {type(value).__name__}")


def json_text(value, *, indent=2) -> str:
    return json.dumps(value, default=json_default, ensure_ascii=False, indent=indent, allow_nan=False)


def format_bytes(value, *, rate=False) -> str:
    if value is None:
        return "Unavailable"
    unit = "B"
    amount = float(value)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(amount) < 1024 or unit == "TB":
            break
        amount /= 1024
    return f"{amount:.1f} {unit}" + ("/s" if rate else "")


def format_uptime(seconds) -> str:
    if seconds is None:
        return "Unavailable"
    minutes = int(seconds) // 60
    days, remainder = divmod(minutes, 1440)
    hours, minutes = divmod(remainder, 60)
    return f"{days}d {hours}h {minutes}m" if days else f"{hours}h {minutes}m"
