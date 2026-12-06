"""Fail-closed planning, path validation and single-use confirmation.

Nothing in this module changes external state. Validation is repeated by the
execution engine, using native handles immediately before a write.
"""
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
import hashlib
import os
from pathlib import Path
import secrets
import stat
import threading
import ctypes
from uuid import uuid4

from safeops.common import json_text, utc_now


class SafetyError(ValueError):
    """The operation is uncertain or violates a safety boundary."""


PROTECTED_NAMES = frozenset({
    "windows", "winnt", "program files", "program files (x86)", "programdata",
    "boot", "efi", "recovery", "system volume information", "$recycle.bin",
    "msocache", "appdata", ".git", ".venv", "venv", ".aws", ".ssh", ".gnupg",
    ".agents", ".codex",
})
EXECUTABLE_EXTENSIONS = frozenset({
    ".exe", ".dll", ".sys", ".com", ".scr", ".msi", ".msp", ".bat", ".cmd",
    ".ps1", ".reg", ".lnk", ".py", ".pyw", ".vbs", ".js", ".jar",
})
RESERVED_NAMES = frozenset({"con", "prn", "aux", "nul", *[f"com{i}" for i in range(1, 10)],
                           *[f"lpt{i}" for i in range(1, 10)]})


@dataclass(frozen=True)
class FileIdentity:
    device: int
    inode: int
    size: int
    modified_ns: int
    sha256: str


def is_reparse(info) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def identity(path: Path) -> FileIdentity:
    """Hash only a stable, ordinary, singly-linked local file."""
    info = path.lstat()
    if is_reparse(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise SafetyError(f"Not an ordinary, singly-linked file: {path}")
    if getattr(info, "st_file_attributes", 0) & (0x4 | 0x1000 | 0x40000 | 0x400000):
        raise SafetyError(f"System, offline or cloud-placeholder file is protected: {path}")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    with os.fdopen(descriptor, "rb") as stream:
        start = os.fstat(stream.fileno())
        if (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns) != (
                start.st_dev, start.st_ino, start.st_size, start.st_mtime_ns):
            raise SafetyError(f"File changed while opening: {path}")
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        end = os.fstat(stream.fileno())
        if (start.st_dev, start.st_ino, start.st_size, start.st_mtime_ns) != (
                end.st_dev, end.st_ino, end.st_size, end.st_mtime_ns):
            raise SafetyError(f"File changed while hashing: {path}")
    return FileIdentity(start.st_dev, start.st_ino, start.st_size, start.st_mtime_ns, digest)


@dataclass(frozen=True)
class PlannedAction:
    kind: str
    source: str = ""
    destination: str = ""
    file_identity: FileIdentity | None = None
    pid: int | None = None
    process_created: float | None = None
    process_name: str = ""
    process_executable: str = ""
    process_user: str = ""
    payload: bytes = field(default=b"", repr=False)
    create_directories: tuple[str, ...] = ()

    def preview(self):
        data = asdict(self)
        data.pop("payload")
        if self.kind == "export":
            data["bytes"] = len(self.payload)
            data["sha256"] = hashlib.sha256(self.payload).hexdigest()
        return data


@dataclass(frozen=True)
class OperationPlan:
    title: str
    actions: tuple[PlannedAction, ...]
    scope: str
    created_at: str = field(default_factory=utc_now)
    plan_id: str = field(default_factory=lambda: str(uuid4()))
    warnings: tuple[str, ...] = ()

    def preview(self):
        return {"plan_id": self.plan_id, "title": self.title, "scope": self.scope,
                "created_at": self.created_at, "warnings": list(self.warnings),
                "actions": [action.preview() for action in self.actions]}

    def digest(self):
        return hashlib.sha256(json_text(self.preview(), indent=None).encode("utf-8")).hexdigest()

    def selected(self, indices):
        chosen = tuple(self.actions[index] for index in sorted(set(indices)))
        return OperationPlan(self.title, chosen, self.scope, created_at=self.created_at, warnings=self.warnings)


def missing_directories(destination):
    missing = []
    parent = Path(destination).parent
    while not parent.exists():
        missing.append(str(parent))
        parent = parent.parent
    return tuple(reversed(missing))


def plan_move_action(source, destination, file_identity):
    return PlannedAction("move", str(source), str(destination), file_identity,
                         create_directories=missing_directories(destination))


class SafetyValidator:
    def __init__(self, protected_roots=()):
        roots = list(protected_roots)
        for name in ("SystemRoot", "WINDIR", "ProgramFiles", "ProgramFiles(x86)", "ProgramData"):
            if os.environ.get(name):
                roots.append(os.environ[name])
        self.protected_roots = tuple(Path(root).absolute() for root in roots)

    def path(self, value, *, must_exist=False, directory=False, allow_root=False) -> Path:
        raw = os.fspath(value)
        path = Path(raw)
        if not raw or not path.is_absolute() or raw.startswith(("\\\\", "//")):
            raise SafetyError("Only absolute paths on local drives are allowed.")
        if os.name == "nt":
            drive_type = ctypes.windll.kernel32.GetDriveTypeW(str(Path(path.anchor)))
            if drive_type not in {2, 3}:  # removable or fixed, never mapped network/unknown
                raise SafetyError("The drive cannot be established as a local fixed/removable volume.")
        components = path.parts[1:]
        if not allow_root and not components:
            raise SafetyError("Drive roots are protected. Choose a specific personal folder.")
        for part in components:
            if (part in {".", ".."} or part != part.rstrip(" .") or
                    any(ord(char) < 32 or char in '<>:"|?*' for char in part) or
                    part.split(".")[0].casefold() in RESERVED_NAMES):
                raise SafetyError(f"Ambiguous or invalid path component: {part!r}")
            if part.casefold() in PROTECTED_NAMES:
                raise SafetyError(f"Protected system/application location: {path}")
        # Path() collapses '.', so reject traversal before normalization as well.
        if any(part in {".", ".."} for part in raw.replace("\\", "/").split("/")[1:]):
            raise SafetyError("Path traversal is not allowed.")
        if any(path == root or path.is_relative_to(root) for root in self.protected_roots):
            raise SafetyError(f"Protected location: {path}")
        for ancestor in reversed((path, *path.parents)):
            try:
                info = ancestor.lstat()
            except FileNotFoundError:
                continue
            except OSError as exc:
                raise SafetyError(f"Cannot validate {ancestor}: {exc}") from exc
            if is_reparse(info):
                raise SafetyError(f"Symbolic links, junctions and reparse points are protected: {ancestor}")
            if getattr(info, "st_file_attributes", 0) & 0x4 and ancestor != Path(path.anchor):
                raise SafetyError(f"System-marked location is protected: {ancestor}")
        if path.exists() and os.path.normcase(str(path.resolve())) != os.path.normcase(str(path)):
            raise SafetyError("The canonical path differs from the selected path.")
        if must_exist and not path.exists():
            raise SafetyError(f"Path no longer exists: {path}")
        if directory and path.exists() and not path.is_dir():
            raise SafetyError(f"Expected a directory: {path}")
        if path == Path.home() and not allow_root:
            raise SafetyError("The entire user profile is protected. Select a subfolder.")
        return path

    def file(self, value) -> tuple[Path, FileIdentity]:
        path = self.path(value, must_exist=True)
        self.personal_directory(path.parent)
        if path.suffix.casefold() in EXECUTABLE_EXTENSIONS:
            raise SafetyError(f"Application and executable files are protected: {path.name}")
        return path, identity(path)

    def destination(self, value) -> Path:
        path = self.path(value)
        if path.exists():
            raise SafetyError(f"Destination already exists; nothing will be overwritten: {path}")
        current = path.parent
        while not current.exists():
            current = current.parent
        self.path(current, must_exist=True, directory=True, allow_root=True)
        self.personal_directory(current)
        if not os.access(current, os.W_OK):
            raise SafetyError(f"Write permission cannot be established: {current}")
        return path

    def personal_directory(self, directory):
        """Refuse recognizable application/configuration and project folders.

        This is additional to protected Windows locations. A portable program
        outside Program Files must not have its data organized into new folders.
        Mixed folders with ambiguous application files are refused too.
        """
        try:
            names = {entry.name.casefold() for entry in Path(directory).iterdir()}
        except OSError as exc:
            raise SafetyError(f"The destination/source folder cannot be inspected: {exc}") from exc
        project_markers = {"pyproject.toml", "package.json", ".git", "cargo.toml", "go.mod"}
        extensions = {Path(name).suffix for name in names}
        application = ".exe" in extensions and bool(extensions & {".dll", ".ini", ".config", ".json", ".dat", ".manifest"})
        if names & project_markers or application:
            raise SafetyError("A recognizable application or project folder is protected. Choose a dedicated personal-file folder.")

    def validate(self, plan: OperationPlan, process_service=None):
        if not plan.actions:
            raise SafetyError("There are no selected changes.")
        if len(plan.actions) > 5000:
            raise SafetyError("Select at most 5,000 files per batch.")
        created = datetime.fromisoformat(plan.created_at)
        age = datetime.now(timezone.utc) - created
        if age > timedelta(minutes=5) or age < timedelta(seconds=-5):
            raise SafetyError("Preview expired. Analyze again before confirming.")
        seen_sources, seen_destinations = set(), set()
        expected_directories, actual_directories = set(), set()
        for action in plan.actions:
            if action.kind == "move":
                source, current = self.file(action.source)
                scope = self.path(plan.scope, must_exist=True, directory=True)
                if not source.is_relative_to(scope):
                    raise SafetyError("A source is outside the approved folder.")
                if current != action.file_identity:
                    raise SafetyError(f"File changed since preview: {source}")
                destination = self.destination(action.destination)
                expected_directories.update(action.create_directories)
                actual_directories.update(missing_directories(destination))
                if not destination.is_relative_to(scope):
                    raise SafetyError("A destination is outside the approved folder.")
                existing_parent = destination.parent
                while not existing_parent.exists():
                    existing_parent = existing_parent.parent
                if source.stat().st_dev != existing_parent.stat().st_dev:
                    raise SafetyError("Cross-volume moves are refused; no copy/delete fallback is used.")
                key = os.path.normcase(str(source))
                if key in seen_sources:
                    raise SafetyError("A source was selected more than once.")
                seen_sources.add(key)
            elif action.kind == "export":
                destination = self.destination(action.destination)
                if not destination.parent.is_dir():
                    raise SafetyError("Select an existing report destination folder.")
                if not action.payload or destination.suffix.casefold() not in {".txt", ".csv", ".json"}:
                    raise SafetyError("Only nonempty TXT, CSV and JSON reports can be exported.")
                if destination.suffix.casefold() in EXECUTABLE_EXTENSIONS:
                    raise SafetyError("An executable export is not allowed.")
            elif action.kind == "terminate":
                if process_service is None:
                    raise SafetyError("Process safety provider is unavailable.")
                process_service.validate_action(action)
                continue
            else:
                raise SafetyError(f"Unsupported operation: {action.kind}")
            key = os.path.normcase(str(destination))
            if key in seen_destinations:
                raise SafetyError("Two files have the same destination.")
            seen_destinations.add(key)
        if seen_sources & seen_destinations:
            raise SafetyError("A destination overlaps another source.")
        if expected_directories != actual_directories:
            raise SafetyError("Destination folders changed after the preview. Analyze and confirm again.")
        return plan


class ConfirmationGate:
    """Tokens bind one affirmative response to one immutable, short-lived preview."""
    def __init__(self, validator: SafetyValidator, process_service=None):
        self.validator = validator
        self.process_service = process_service
        self._pending = {}
        self._lock = threading.Lock()

    def confirm(self, plan, *, explicitly_confirmed=False):
        if explicitly_confirmed is not True:
            raise SafetyError("Explicit confirmation is required immediately before execution.")
        self.validator.validate(plan, self.process_service)
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._pending[token] = (plan.digest(), datetime.now(timezone.utc))
        return token

    def consume(self, plan, token):
        with self._lock:
            consent = self._pending.pop(token, None)
        if consent is None:
            raise SafetyError("Confirmation is missing, expired or already used.")
        digest, timestamp = consent
        if digest != plan.digest() or datetime.now(timezone.utc) - timestamp > timedelta(seconds=30):
            raise SafetyError("The approved operation changed or confirmation expired. Confirm again.")
        self.validator.validate(plan, self.process_service)
