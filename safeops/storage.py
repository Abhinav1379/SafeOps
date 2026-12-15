"""Cancellable read-only directory and full SHA-256 duplicate scans."""
from collections import defaultdict
from dataclasses import dataclass, field
import os
from pathlib import Path
import stat
import threading

import psutil

from safeops.common import utc_now
from safeops.safety import SafetyError, identity, is_reparse


@dataclass(frozen=True)
class FileRecord:
    path: str
    size: int
    extension: str
    modified_ns: int


@dataclass
class ScanResult:
    root: str
    timestamp: str = field(default_factory=utc_now)
    total_bytes: int = 0
    file_count: int = 0
    folder_count: int = 0
    skipped: int = 0
    cancelled: bool = False
    truncated: bool = False
    errors: list[str] = field(default_factory=list)
    files: list[FileRecord] = field(default_factory=list)
    by_type: dict = field(default_factory=dict)
    folders: dict = field(default_factory=dict)

    @property
    def largest_files(self):
        return sorted(self.files, key=lambda file: file.size, reverse=True)[:500]


def drives(provider=psutil):
    rows = []
    for partition in provider.disk_partitions(all=False):
        try:
            usage = provider.disk_usage(partition.mountpoint)
            rows.append({"device": partition.device, "mountpoint": partition.mountpoint,
                         "filesystem": partition.fstype, "total": usage.total, "used": usage.used,
                         "free": usage.free, "percent": usage.percent})
        except (OSError, psutil.Error):
            rows.append({"device": partition.device, "mountpoint": partition.mountpoint,
                         "filesystem": partition.fstype, "total": None, "used": None, "free": None, "percent": None})
    return rows


def scan_directory(root, cancel: threading.Event | None = None, progress=None, max_files=200000) -> ScanResult:
    root = Path(root).absolute()
    if not root.is_dir() or any(is_reparse(path.lstat()) for path in (root, *root.parents)):
        raise SafetyError("Select an accessible local directory without links or junctions.")
    if str(root).startswith("\\\\"):
        raise SafetyError("Network directories are outside this local-first scan.")
    result = ScanResult(str(root))
    types = defaultdict(lambda: {"count": 0, "bytes": 0})
    folders = defaultdict(lambda: {"count": 0, "bytes": 0})
    stack = [root]
    while stack:
        if cancel and cancel.is_set():
            result.cancelled = True
            break
        directory = stack.pop()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    if cancel and cancel.is_set():
                        result.cancelled = True
                        break
                    try:
                        # On Windows DirEntry.stat() may report zero for st_nlink,
                        # st_dev and st_ino. lstat provides the real file identity.
                        info = Path(entry.path).lstat()
                        if is_reparse(info) or getattr(info, "st_file_attributes", 0) & (0x1000 | 0x40000 | 0x400000):
                            result.skipped += 1
                            continue
                        if stat.S_ISDIR(info.st_mode):
                            result.folder_count += 1
                            stack.append(Path(entry.path))
                        elif stat.S_ISREG(info.st_mode):
                            if info.st_nlink != 1:
                                result.skipped += 1
                                continue
                            extension = Path(entry.name).suffix.lower() or "(no extension)"
                            result.files.append(FileRecord(entry.path, info.st_size, extension, info.st_mtime_ns))
                            result.file_count += 1
                            result.total_bytes += info.st_size
                            types[extension]["count"] += 1
                            types[extension]["bytes"] += info.st_size
                            relative = Path(entry.path).relative_to(root)
                            name = relative.parts[0] if len(relative.parts) > 1 else "(root files)"
                            folders[name]["count"] += 1
                            folders[name]["bytes"] += info.st_size
                            if result.file_count >= max_files:
                                result.truncated = True
                                stack.clear()
                                break
                    except OSError as exc:
                        result.skipped += 1
                        if len(result.errors) < 100:
                            result.errors.append(f"{entry.path}: {exc}")
        except OSError as exc:
            result.skipped += 1
            if len(result.errors) < 100:
                result.errors.append(f"{directory}: {exc}")
        if progress:
            progress(result.file_count, result.total_bytes)
    result.by_type = dict(sorted(types.items(), key=lambda item: item[1]["bytes"], reverse=True))
    result.folders = dict(sorted(folders.items(), key=lambda item: item[1]["bytes"], reverse=True))
    return result


@dataclass(frozen=True)
class DuplicateGroup:
    size: int
    sha256: str
    paths: tuple[str, ...]


@dataclass
class DuplicateResult:
    root: str
    groups: list[DuplicateGroup] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    cancelled: bool = False
    incomplete: bool = False
    hashed_files: int = 0


def detect_duplicates(scan: ScanResult, cancel=None, progress=None) -> DuplicateResult:
    result = DuplicateResult(scan.root, incomplete=scan.truncated or scan.cancelled or bool(scan.errors))
    by_size = defaultdict(list)
    for file in scan.files:
        by_size[file.size].append(file)
    for size, candidates in by_size.items():
        if len(candidates) < 2:
            continue
        by_hash = defaultdict(list)
        for file in candidates:
            if cancel and cancel.is_set():
                result.cancelled = result.incomplete = True
                return result
            try:
                info = identity(Path(file.path))
                if info.size != size or info.modified_ns != file.modified_ns:
                    raise SafetyError("File changed since the directory scan; rescan it.")
                by_hash[info.sha256].append(file.path)
                result.hashed_files += 1
                if progress:
                    progress(result.hashed_files, len(scan.files))
            except (OSError, SafetyError) as exc:
                result.incomplete = True
                if len(result.errors) < 100:
                    result.errors.append(f"{file.path}: {exc}")
        for digest, paths in by_hash.items():
            if len(paths) > 1:
                result.groups.append(DuplicateGroup(size, digest, tuple(sorted(paths))))
    result.groups.sort(key=lambda group: group.size * (len(group.paths) - 1), reverse=True)
    return result
