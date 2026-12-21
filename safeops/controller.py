"""GUI -> controller -> planner -> validator -> preview -> consent -> engine."""
from dataclasses import asdict
from pathlib import Path
import threading

from safeops.config import ConfigStore
from safeops.diagnostics import system_information
from safeops.history import HistoryStore
from safeops.monitoring import Monitor, AlertManager
from safeops.network import adapter_information, connectivity, resolve
from safeops.operations import ExecutionEngine, plan_undo
from safeops.organizer import plan_duplicate_moves, plan_organization
from safeops.processes import ProcessService
from safeops.reports import plan_export, render_report
from safeops.safety import ConfirmationGate, SafetyValidator
from safeops.storage import drives, detect_duplicates, scan_directory


class Controller:
    def __init__(self, data_dir):
        self.data_dir = data_dir
        self.config = ConfigStore(data_dir)
        self.settings = self.config.load()
        self.history = HistoryStore(data_dir, self.settings.history_days)
        package = Path(__file__).resolve().parent
        self.validator = SafetyValidator(protected_roots=(data_dir, package, package.parent / "assets"))
        self.processes = ProcessService(validator=self.validator)
        self.gate = ConfirmationGate(self.validator, self.processes)
        self.engine = ExecutionEngine(self.gate, self.history, process_service=self.processes)
        self.monitor = Monitor()
        self.alerts = AlertManager()
        self.latest_sample = None
        self.process_rows = []
        self.drive_rows = []
        self.inventory = None
        self.network_info = None
        self.probe = None
        self.scan = None
        self.duplicates = None
        self.analysis = None
        self.last_operation = None
        self.last_move_result = None
        self.last_move_scope = None
        self.lock = threading.Lock()

    def poll(self):
        with self.lock:
            sample = self.monitor.sample()
            process_rows = self.processes.discover()
            drive_rows = drives()
            self.latest_sample, self.process_rows, self.drive_rows = sample, process_rows, drive_rows
            return sample, process_rows, drive_rows

    def run_diagnostics(self):
        self.inventory = system_information()
        gpu = self.monitor.gpu.sample()
        if not self.inventory["gpu"] and gpu.get("gpu_name"):
            self.inventory["gpu"] = [{"Name": gpu["gpu_name"], "VRAMBytes": gpu.get("gpu_memory_total"), "Source": "Installed NVML provider"}]
        errors = self.inventory["errors"] + self.inventory["events"]["errors"] + self.inventory["startup"]["errors"]
        self.history.record("Windows diagnostics", result=f"Read-only inventory; {len(errors)} provider warnings", details={"warnings": errors})
        return self.inventory

    def inspect_network(self):
        self.network_info = adapter_information()
        self.history.record("Network inspection", result=f"{len(self.network_info['adapters'])} adapters; read-only")
        return self.network_info

    def run_probe(self, host, port, dns_only=False):
        if dns_only:
            resolved = resolve(host, port=port)
            self.probe = {"host": host, "resolved_addresses": list(dict.fromkeys(item[4][0] for item in resolved)), "method": "DNS resolution only"}
        else:
            self.probe = connectivity(host, port)
        self.history.record("DNS resolution" if dns_only else "Network connectivity", host,
                            result="Completed" if self.probe.get("connected", True) else "Connection failed",
                            success=self.probe.get("connected", True))
        return self.probe

    def scan_storage(self, root, cancel=None, progress=None):
        self.scan = scan_directory(root, cancel, progress)
        self.duplicates = None
        self.history.record("Storage scan", root, f"{self.scan.file_count} files; {self.scan.total_bytes} bytes; "
                            f"{self.scan.skipped} skipped" + ("; incomplete" if self.scan.cancelled or self.scan.truncated else ""),
                            details={"cancelled": self.scan.cancelled, "truncated": self.scan.truncated, "errors": self.scan.errors})
        return self.scan

    def find_duplicates(self, cancel=None, progress=None):
        if self.scan is None:
            raise ValueError("Scan a folder first.")
        self.duplicates = detect_duplicates(self.scan, cancel, progress)
        self.history.record("Duplicate scan", self.scan.root, f"{len(self.duplicates.groups)} groups" +
                            ("; incomplete" if self.duplicates.incomplete else ""), details={"errors": self.duplicates.errors})
        return self.duplicates

    def analyze_organization(self, root, mode, rules=None, cancel=None):
        self.analysis = plan_organization(root, mode=mode, rules=rules, validator=self.validator, cancel=cancel)
        self.history.record("Organizer analysis", root, f"{len(self.analysis.plan.actions)} proposed moves; no changes")
        return self.analysis

    def preview_duplicates(self, paths, review_folder):
        if self.duplicates is None or self.duplicates.incomplete:
            raise ValueError("Complete a duplicate scan first. Incomplete scans cannot generate move plans.")
        available = {path for group in self.duplicates.groups for path in group.paths}
        if not set(paths).issubset(available):
            raise ValueError("Select files from the current duplicate results.")
        return plan_duplicate_moves(paths, self.scan.root, review_folder, self.validator)

    def preview_undo(self):
        if self.last_move_result is None or self.last_move_scope is None:
            raise ValueError("No verified file moves are available to undo in this session.")
        return plan_undo(self.last_move_result, self.validator, self.last_move_scope)

    def authorize(self, plan, confirmation_callback):
        """The callback must show the complete preview and return literal True."""
        self.validator.validate(plan, self.processes)
        if confirmation_callback(plan) is not True:
            return None
        return self.gate.confirm(plan, explicitly_confirmed=True)

    def execute_approved(self, plan, token):
        result = self.engine.execute(plan, confirmation_token=token, stop_on_error=self.settings.stop_on_error)
        self.last_operation = result
        if any(action.kind == "move" for action in plan.actions):
            self.last_move_result = result
            self.last_move_scope = plan.scope
        return result

    def report_data(self, kind):
        values = {"System information": self.inventory, "Monitoring": self.monitor.report(),
                  "Processes": [asdict(process) for process in self.process_rows],
                  "Storage": self.scan, "Duplicates": self.duplicates, "Network diagnostics": self.network_info,
                  "Network probe": self.probe, "File organization": self.analysis,
                  "Operation history": self.history.list(10000), "Last operation": self.last_operation}
        if kind not in values or values[kind] is None:
            raise ValueError("Run this inspection first, then generate its report.")
        if kind == "File organization":
            return {"preview": self.analysis.plan.preview(), "skipped": self.analysis.skipped}
        return values[kind]

    def build_report(self, kind, format):
        return render_report(kind, self.report_data(kind), format)

    def preview_export(self, destination, payload):
        return plan_export(destination, payload, self.validator)

    def save_settings(self, settings):
        self.config.save(settings)
        self.settings = settings
        self.history.prune(settings.history_days)

    def close(self):
        self.monitor.close()
