"""Read-only sampling. Unsupported hardware stays None (Unavailable in the UI)."""
from collections import deque
from dataclasses import asdict, dataclass
import ctypes
import os
from pathlib import Path
import time
import math
import threading

import psutil

from safeops.common import utc_now
from safeops.diagnostics import wmi_query


def optional(function, default=None):
    try:
        return function()
    except (OSError, RuntimeError, AttributeError, psutil.Error):
        return default


class NvidiaProvider:
    """Use an already installed NVIDIA NVML provider; never install a driver."""
    def __init__(self):
        self.lock = threading.RLock()
        self.library = None
        self.handle = ctypes.c_void_p()
        if os.name != "nt":
            return
        paths = [Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32" / "nvml.dll",
                 Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "NVIDIA Corporation" / "NVSMI" / "nvml.dll"]
        for path in paths:
            if not path.is_file():
                continue
            try:
                lib = ctypes.WinDLL(str(path))
                lib.nvmlDeviceGetHandleByIndex_v2.argtypes = [ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p)]
                if lib.nvmlInit_v2() == 0 and lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(self.handle)) == 0:
                    self.library = lib
                    break
            except (OSError, AttributeError):
                continue

    def sample(self):
        with self.lock:
            return self._sample()

    def _sample(self):
        result = {"gpu_percent": None, "gpu_temperature": None, "gpu_memory_used": None,
                  "gpu_memory_total": None, "gpu_name": None}
        lib = self.library
        if lib is None:
            return result

        class Utilization(ctypes.Structure):
            _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]

        class Memory(ctypes.Structure):
            _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]

        utilization, memory, temperature = Utilization(), Memory(), ctypes.c_uint()
        name = ctypes.create_string_buffer(256)
        try:
            if lib.nvmlDeviceGetUtilizationRates(self.handle, ctypes.byref(utilization)) == 0:
                result["gpu_percent"] = float(utilization.gpu)
            if lib.nvmlDeviceGetTemperature(self.handle, 0, ctypes.byref(temperature)) == 0:
                result["gpu_temperature"] = float(temperature.value)
            if lib.nvmlDeviceGetMemoryInfo(self.handle, ctypes.byref(memory)) == 0:
                result.update(gpu_memory_used=memory.used, gpu_memory_total=memory.total)
            if lib.nvmlDeviceGetName(self.handle, name, len(name)) == 0:
                result["gpu_name"] = name.value.decode("utf-8", errors="replace")
        except (OSError, AttributeError):
            pass
        return result

    def close(self):
        with self.lock:
            if self.library:
                optional(self.library.nvmlShutdown)
                self.library = None


class WindowsHardwareProvider:
    """Read sensors exposed by an already running Libre/OpenHardwareMonitor.

    SafeOps never installs, starts or configures either provider or its driver.
    Namespace availability is checked once in the background sampler.
    """
    def __init__(self):
        self.namespace = None
        self.checked = False

    def sample(self):
        result = {"cpu_temperature": None, "gpu_percent": None, "gpu_temperature": None,
                  "gpu_memory_used": None, "gpu_memory_total": None, "gpu_name": None}
        if os.name != "nt": return result
        candidates = [self.namespace] if self.checked else ["root/LibreHardwareMonitor", "root/OpenHardwareMonitor"]
        rows = None
        for namespace in candidates:
            if namespace is None: continue
            try:
                rows = wmi_query("SELECT Name,Value,SensorType,Identifier FROM Sensor",
                                 ("Name", "Value", "SensorType", "Identifier"), namespace)
                self.namespace = namespace
                break
            except Exception:
                continue
        self.checked = True
        if rows is None: return result
        cpu_temperatures, gpu_roots = [], set()
        valid = []
        for sensor in rows:
            try: value = float(sensor["Value"])
            except (TypeError, ValueError): continue
            if not math.isfinite(value): continue
            identifier = (sensor.get("Identifier") or "").lower()
            if sensor.get("SensorType") == "Temperature" and 0 < value < 150 and any(token in identifier for token in ("/intelcpu/", "/amdcpu/", "/cpu/")):
                cpu_temperatures.append(value)
            if "/gpu-" in identifier:
                root = "/".join(identifier.split("/")[:3])
                gpu_roots.add(root)
                valid.append((root, sensor, value))
        if cpu_temperatures: result["cpu_temperature"] = max(cpu_temperatures)
        if gpu_roots:
            primary = sorted(gpu_roots)[0]
            for root, sensor, value in valid:
                if root != primary: continue
                if sensor.get("SensorType") == "Temperature" and "core" in (sensor.get("Name") or "").lower() and 0 < value < 150:
                    result["gpu_temperature"] = value
                if sensor.get("SensorType") == "Load" and "core" in (sensor.get("Name") or "").lower() and 0 <= value <= 100:
                    result["gpu_percent"] = value
            try:
                hardware = wmi_query("SELECT Name,Identifier FROM Hardware", ("Name", "Identifier"), self.namespace)
                result["gpu_name"] = next((item["Name"] for item in hardware if (item.get("Identifier") or "").lower() == primary), None)
            except Exception:
                pass
        return result


@dataclass(frozen=True)
class Sample:
    timestamp: str
    cpu_percent: float | None = None
    cpu_mhz: float | None = None
    cpu_temperature: float | None = None
    ram_percent: float | None = None
    ram_used: int | None = None
    ram_available: int | None = None
    ram_total: int | None = None
    disk_percent: float | None = None
    disk_used: int | None = None
    disk_total: int | None = None
    disk_read_rate: float | None = None
    disk_write_rate: float | None = None
    network_download_rate: float | None = None
    network_upload_rate: float | None = None
    gpu_percent: float | None = None
    gpu_temperature: float | None = None
    gpu_memory_used: int | None = None
    gpu_memory_total: int | None = None
    gpu_name: str | None = None
    battery_percent: float | None = None
    battery_plugged: bool | None = None
    uptime_seconds: float | None = None


class Monitor:
    def __init__(self, *, provider=psutil, gpu=None, clock=time.monotonic, history_size=3600):
        self.provider = provider
        self.gpu = gpu or NvidiaProvider()
        self.hardware = WindowsHardwareProvider() if provider is psutil else None
        self.clock = clock
        self.history = deque(maxlen=history_size)
        self.previous = None
        self.cpu_ready = False
        optional(lambda: provider.cpu_percent(interval=None))

    def sample(self) -> Sample:
        provider = self.provider
        now = self.clock()
        cpu = optional(lambda: provider.cpu_percent(interval=None))
        memory = optional(provider.virtual_memory)
        frequency = optional(provider.cpu_freq)
        disk = optional(lambda: provider.disk_usage(str(Path(os.environ.get("SystemDrive", Path.home().anchor)) / os.sep)))
        activity = optional(provider.disk_io_counters)
        network = optional(provider.net_io_counters)
        battery = optional(provider.sensors_battery)
        temperature = None
        sensors = optional(lambda: provider.sensors_temperatures(), {})
        for name, entries in sensors.items():
            if any(token in name.lower() for token in ("cpu", "coretemp", "k10temp", "zen")):
                valid = [entry.current for entry in entries if entry.current is not None]
                if valid:
                    temperature = max(valid)
                    break
        rates = dict(disk_read_rate=None, disk_write_rate=None, network_download_rate=None, network_upload_rate=None)
        if self.previous:
            previous_time, previous_disk, previous_network = self.previous
            elapsed = now - previous_time
            if elapsed > 0:
                if activity and previous_disk:
                    rates.update(disk_read_rate=max(0, activity.read_bytes - previous_disk.read_bytes) / elapsed,
                                 disk_write_rate=max(0, activity.write_bytes - previous_disk.write_bytes) / elapsed)
                if network and previous_network:
                    rates.update(network_download_rate=max(0, network.bytes_recv - previous_network.bytes_recv) / elapsed,
                                 network_upload_rate=max(0, network.bytes_sent - previous_network.bytes_sent) / elapsed)
        self.previous = now, activity, network
        hardware = self.hardware.sample() if self.hardware else {}
        gpu = self.gpu.sample()
        if not any(value is not None for value in gpu.values()):
            gpu = {key: hardware.get(key) for key in gpu}
        if temperature is None:
            temperature = hardware.get("cpu_temperature")
        sample = Sample(
            timestamp=utc_now(), cpu_percent=cpu if self.cpu_ready else None,
            cpu_mhz=frequency.current if frequency else None, cpu_temperature=temperature,
            ram_percent=memory.percent if memory else None, ram_used=memory.used if memory else None,
            ram_available=memory.available if memory else None, ram_total=memory.total if memory else None,
            disk_percent=disk.percent if disk else None, disk_used=disk.used if disk else None,
            disk_total=disk.total if disk else None, battery_percent=battery.percent if battery else None,
            battery_plugged=battery.power_plugged if battery else None,
            uptime_seconds=optional(lambda: max(0, time.time() - provider.boot_time())),
            **rates, **gpu,
        )
        self.cpu_ready = True
        self.history.append(sample)
        return sample

    def report(self):
        return [asdict(sample) for sample in list(self.history)]

    def close(self):
        self.gpu.close()


class AlertManager:
    """Crossing notifications only. No action callbacks exist."""
    def __init__(self):
        self.active = set()

    def evaluate(self, sample, settings):
        checks = [("CPU", sample.cpu_percent, settings.cpu_threshold, "%"),
                  ("RAM", sample.ram_percent, settings.ram_threshold, "%"),
                  ("Disk space", sample.disk_percent, settings.disk_threshold, "%"),
                  ("CPU temperature", sample.cpu_temperature, settings.temperature_threshold, "°C"),
                  ("GPU temperature", sample.gpu_temperature, settings.temperature_threshold, "°C")]
        alerts = [f"{name}: {value:.0f}{unit} (threshold {threshold}{unit})"
                  for name, value, threshold, unit in checks if value is not None and value >= threshold]
        current = {name for name, value, threshold, _ in checks if value is not None and value >= threshold}
        newly_active = [alert for alert in alerts if alert.split(":", 1)[0] not in self.active]
        self.active = current
        return alerts, newly_active
