"""Read-only discovery and conservative, handle-bound process termination."""
from dataclasses import asdict, dataclass
import os
import time
from pathlib import Path

import psutil

from safeops.safety import OperationPlan, PlannedAction, SafetyError, SafetyValidator
from safeops.windows import checked, inspect_process_handle, process_handle


CRITICAL_NAMES = frozenset({
    "system", "system idle process", "registry", "smss.exe", "csrss.exe", "wininit.exe",
    "winlogon.exe", "lsass.exe", "lsaiso.exe", "services.exe", "svchost.exe", "fontdrvhost.exe",
    "dwm.exe", "explorer.exe", "sihost.exe", "shellexperiencehost.exe", "searchhost.exe",
    "startmenuexperiencehost.exe", "securityhealthservice.exe", "msmpeng.exe", "audiodg.exe",
    "memory compression", "secure system", "safeops.exe",
})


@dataclass(frozen=True)
class ProcessRecord:
    name: str
    pid: int
    cpu_percent: float | None
    memory_bytes: int | None
    executable: str | None
    status: str | None
    user: str | None
    created: float | None


class ProcessService:
    def __init__(self, provider=psutil, validator=None):
        self.provider = provider
        self.validator = validator or SafetyValidator()
        self._known = set()
        self._cpu_values = {}

    def discover(self):
        rows, known = [], set()
        try:
            logical_cpus = self.provider.cpu_count(logical=True)
        except (OSError, AttributeError, psutil.Error):
            logical_cpus = None
        valid_cpu_count = type(logical_cpus) is int and logical_cpus > 0
        cpu_values = {}
        attrs = ["name", "pid", "memory_info", "exe", "status", "username", "create_time"]
        for process in self.provider.process_iter(attrs=attrs, ad_value=None):
            # Some Windows native queries retain the GIL; let Tk paint between processes.
            if os.name == 'nt': time.sleep(0.001)
            try:
                info = process.info
                key = (process.pid, info.get("create_time"))
                cpu = process.cpu_percent(interval=None)
                cpu = cpu / logical_cpus if valid_cpu_count and key in self._known else None
                cpu_values[key] = cpu
                rows.append(ProcessRecord(
                    info.get("name") or "Unavailable", process.pid,
                    cpu,
                    info["memory_info"].rss if info.get("memory_info") else None,
                    info.get("exe"), info.get("status"), info.get("username"), info.get("create_time")))
                known.add(key)
            except (psutil.Error, OSError):
                continue
        self._known = known
        self._cpu_values = cpu_values
        return rows

    def inspect(self, pid):
        try:
            process = self.provider.Process(int(pid))
            with process.oneshot():
                data = process.as_dict(attrs=["name", "pid", "exe", "status", "username", "create_time", "memory_info"], ad_value=None)
                cpu = self._cpu_values.get((int(pid), data.get("create_time")))
            return ProcessRecord(data.get("name") or "Unavailable", int(pid), cpu,
                                 data["memory_info"].rss if data.get("memory_info") else None,
                                 data.get("exe"), data.get("status"), data.get("username"), data.get("create_time"))
        except (psutil.Error, OSError, ValueError) as exc:
            raise SafetyError(f"Process cannot be safely identified: {exc}") from exc

    def _protected_pids(self):
        protected = {0, 4, os.getpid()}
        try:
            protected.update(process.pid for process in self.provider.Process(os.getpid()).parents())
            protected.update(process.pid for process in self.provider.Process(os.getpid()).children(recursive=True))
        except (psutil.Error, OSError):
            raise SafetyError("SafeOps' own process tree cannot be identified.")
        return protected

    def _validate_record(self, record):
        if record.pid in self._protected_pids() or record.name.casefold() in CRITICAL_NAMES:
            raise SafetyError("This critical, shell or SafeOps-related process is protected.")
        if not record.executable or not record.user or record.created is None or not record.status:
            raise SafetyError("Process ownership or executable identity is unavailable.")
        # Program Files, Windows and per-user AppData applications remain protected.
        self.validator.path(record.executable, must_exist=True)
        try:
            own_user = self.provider.Process(os.getpid()).username()
        except (psutil.Error, OSError) as exc:
            raise SafetyError("Current process ownership is unavailable.") from exc
        if record.user.casefold() != own_user.casefold():
            raise SafetyError("Only an ordinary process owned by the current user can be considered.")
        if record.status in {"dead", "zombie"}:
            raise SafetyError("The process has already exited.")

    def plan_termination(self, pid):
        record = self.inspect(pid)
        self._validate_record(record)
        action = PlannedAction("terminate", pid=record.pid, process_created=record.created,
                               process_name=record.name, process_executable=record.executable, process_user=record.user)
        self.validate_action(action)
        return OperationPlan("Terminate selected process", (action,), record.executable,
                             warnings=("Windows termination can discard this application's unsaved work.",
                                       "Only the selected PID is affected. No children are terminated and no force/retry escalation is used."))

    def validate_action(self, action):
        record = self.inspect(action.pid)
        self._validate_record(record)
        if (record.created != action.process_created or record.name != action.process_name or
                os.path.normcase(record.executable) != os.path.normcase(action.process_executable) or
                record.user.casefold() != action.process_user.casefold()):
            raise SafetyError("PID identity changed after inspection. Inspect the process again.")
        lib, handle = process_handle(record.pid)
        try:
            info = inspect_process_handle(lib, handle)
            self._check_native(info, action)
        except (OSError, ImportError) as exc:
            raise SafetyError(f"Process safety cannot be established: {exc}") from exc
        finally:
            lib.CloseHandle(handle)

    @staticmethod
    def _check_native(info, action):
        if info["critical"] or not info["same_user"]:
            raise SafetyError("The process is critical or belongs to another account.")
        if abs(info["created"] - action.process_created) > 0.001 or (
                os.path.normcase(info["executable"]) != os.path.normcase(action.process_executable)):
            raise SafetyError("The process handle does not match the approved identity.")

    def terminate(self, action):
        self.validate_action(action)
        lib, handle = process_handle(action.pid, terminate=True)
        try:
            self._check_native(inspect_process_handle(lib, handle), action)
            checked(lib.TerminateProcess(handle, 1), "Termination was refused")
            if lib.WaitForSingleObject(handle, 3000) != 0:
                raise SafetyError("Termination was requested but exit could not be verified. No further action was taken.")
            return {"pid": action.pid, "exited": True}
        finally:
            lib.CloseHandle(handle)
