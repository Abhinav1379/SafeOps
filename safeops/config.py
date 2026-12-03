"""Only SafeOps' own preferences are written here."""
from dataclasses import asdict, dataclass, fields
import json
import os
from pathlib import Path
import tempfile


def default_data_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share")) / "SafeOps"


@dataclass(frozen=True)
class Settings:
    theme: str = "dark"
    refresh_seconds: int = 2
    cpu_threshold: int = 90
    ram_threshold: int = 90
    disk_threshold: int = 90
    temperature_threshold: int = 85
    history_days: int = 30
    report_format: str = "JSON"
    alert_notifications: bool = True
    stop_on_error: bool = True

    def validate(self):
        if self.theme not in {"dark", "light"}:
            raise ValueError("Choose the dark or light theme.")
        if type(self.refresh_seconds) is not int or not 1 <= self.refresh_seconds <= 30:
            raise ValueError("Refresh rate must be between 1 and 30 seconds.")
        for name in ("cpu_threshold", "ram_threshold", "disk_threshold"):
            value = getattr(self, name)
            if type(value) is not int or not 1 <= value <= 100:
                raise ValueError("Resource thresholds must be between 1 and 100 percent.")
        if type(self.temperature_threshold) is not int or not 30 <= self.temperature_threshold <= 120:
            raise ValueError("Temperature threshold must be between 30 and 120 °C.")
        if type(self.history_days) is not int or not 1 <= self.history_days <= 365:
            raise ValueError("History retention must be between 1 and 365 days.")
        if self.report_format not in {"TXT", "CSV", "JSON"}:
            raise ValueError("Report format must be TXT, CSV or JSON.")
        if type(self.stop_on_error) is not bool or type(self.alert_notifications) is not bool:
            raise ValueError("Safety preferences must be boolean values.")
        return self


class ConfigStore:
    def __init__(self, data_dir: Path):
        self.directory = Path(data_dir)
        self.path = self.directory / "settings.json"
        self.warning = ""

    def load(self) -> Settings:
        if not self.path.exists():
            return Settings()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            allowed = {field.name for field in fields(Settings)}
            return Settings(**{key: value for key, value in data.items() if key in allowed}).validate()
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            self.warning = f"Settings could not be read; safe defaults are in use: {exc}"
            return Settings()

    def save(self, settings: Settings):
        settings.validate()
        self.directory.mkdir(parents=True, exist_ok=True)
        # Atomic replacement is limited to SafeOps' own runtime settings file.
        descriptor, temporary = tempfile.mkstemp(prefix="settings-", suffix=".tmp", dir=self.directory)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                json.dump(asdict(settings), stream, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
