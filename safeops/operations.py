"""Only this execution engine dispatches consequential operations."""
from dataclasses import asdict, dataclass, field
from pathlib import Path
import errno
import os

from safeops.common import utc_now
from safeops.safety import ConfirmationGate, FileIdentity, OperationPlan, PlannedAction, SafetyError, plan_move_action
from safeops.windows import WindowsFileEngine


@dataclass
class OperationResult:
    plan_id: str
    title: str
    timestamp: str = field(default_factory=utc_now)
    items: list[dict] = field(default_factory=list)
    dry_run: bool = False
    journal_error: str = ""

    @property
    def successes(self):
        return sum(item["success"] for item in self.items)

    @property
    def failures(self):
        return sum(not item["success"] for item in self.items)


class ExecutionEngine:
    def __init__(self, gate: ConfirmationGate, history, *, file_engine=None, process_service=None):
        self.gate = gate
        self.history = history
        self.files = file_engine or WindowsFileEngine(gate.validator)
        self.processes = process_service

    def execute(self, plan, *, confirmation_token=None, dry_run=False, stop_on_error=True):
        result = OperationResult(plan.plan_id, plan.title, dry_run=dry_run)
        if dry_run:
            self.gate.validator.validate(plan, self.processes)
            for action in plan.actions:
                result.items.append(dict(action.preview(), success=True, result="Preview only; no changes", verified=False))
            return result
        self.gate.consume(plan, confirmation_token)
        # Fail before any change if the durable audit record cannot be written.
        self.history.record("Approved operation", plan.scope, plan.title, details=plan.preview())
        stopped = False
        for action in plan.actions:
            entry = dict(action.preview(), success=False, result="Skipped after an earlier failure", verified=False)
            if not stopped:
                try:
                    if action.kind == "move":
                        verified = self.files.move(action)
                        entry["verified_identity"] = asdict(verified)
                    elif action.kind == "export":
                        verified = self.files.export(action)
                        entry["verified_identity"] = asdict(verified)
                    elif action.kind == "terminate" and self.processes:
                        self.processes.terminate(action)
                    else:
                        raise SafetyError("An execution provider is unavailable.")
                    entry.update(success=True, result="Completed and verified", verified=True)
                except Exception as exc:
                    entry.update(result=str(exc), error=type(exc).__name__)
                    if action.kind == "move":
                        entry["existing_directories_after_attempt"] = [folder for folder in action.create_directories if Path(folder).is_dir()]
                        entry["source_exists_after_attempt"] = os.path.lexists(action.source)
                        entry["destination_exists_after_attempt"] = os.path.lexists(action.destination)
                    elif action.kind == "export":
                        entry["destination_exists_after_attempt"] = os.path.lexists(action.destination)
                    # Safety/verification errors always stop, regardless of user preference.
                    serious_io = (getattr(exc, "errno", None) in {errno.EIO, errno.ENOSPC, errno.EROFS} or
                                  getattr(exc, "winerror", None) in {5, 17, 21, 39, 112, 1006, 1117, 1392, 1393})
                    stopped = stop_on_error or isinstance(exc, (SafetyError, PermissionError)) or serious_io
            result.items.append(entry)
            try:
                self.history.record(action.kind, action.source or action.destination or f"PID {action.pid}",
                                    entry["result"], entry["success"], details=entry)
            except Exception as exc:
                result.journal_error = f"Audit write failed: {exc}. Further changes were stopped."
                stopped = True
        try:
            self.history.record("Operation report", plan.scope,
                                f"{result.successes} completed, {result.failures} failed/skipped", result.failures == 0,
                                details=asdict(result))
        except Exception as exc:
            result.journal_error = f"Final audit write failed: {exc}. Keep or export the visible report."
        return result


def plan_undo(result: OperationResult, validator, scope):
    """Actual inverse moves, only if every selected identity is still intact."""
    if result.dry_run:
        raise SafetyError("A preview has nothing to undo.")
    actions = []
    for entry in result.items:
        if entry.get("kind") != "move" or not entry.get("success") or not entry.get("verified_identity"):
            continue
        current_path, current = validator.file(entry["destination"])
        recorded = FileIdentity(**entry["verified_identity"])
        if current != recorded:
            raise SafetyError(f"Moved file changed; undo is refused: {current_path}")
        old_path = validator.destination(entry["source"])
        actions.append(plan_move_action(current_path, old_path, current))
    if not actions:
        raise SafetyError("There are no verified file moves to undo.")
    plan = OperationPlan("Undo verified file moves", tuple(actions), str(scope),
                         warnings=("This returns unchanged files to their original paths. Created empty folders remain.",))
    validator.validate(plan)
    return plan
