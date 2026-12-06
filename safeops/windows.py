"""Bounded, typed Windows APIs. No shells, elevation or arbitrary commands.

Writes use verified file and parent-directory handles. If the necessary handles
cannot be acquired, the operation stops. File moves are same-volume atomic
renames with ReplaceIfExists=False, never copy/delete or forced access.
"""
from contextlib import ExitStack, contextmanager
import ctypes
from ctypes import wintypes
import hashlib
import os
from pathlib import Path

from safeops.safety import SafetyError, FileIdentity, identity


def kernel32():
    if os.name != "nt":
        raise SafetyError("External changes are supported only on Windows.")
    lib = ctypes.WinDLL("kernel32", use_last_error=True)
    lib.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                               wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    lib.CreateFileW.restype = wintypes.HANDLE
    lib.CloseHandle.argtypes = [wintypes.HANDLE]
    lib.GetFinalPathNameByHandleW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
    lib.GetFinalPathNameByHandleW.restype = wintypes.DWORD
    lib.ReadFile.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
    lib.WriteFile.argtypes = lib.ReadFile.argtypes
    lib.SetFilePointerEx.argtypes = [wintypes.HANDLE, ctypes.c_longlong, wintypes.LPVOID, wintypes.DWORD]
    lib.GetFileInformationByHandleEx.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
    lib.FlushFileBuffers.argtypes = [wintypes.HANDLE]
    return lib


class IOStatusBlock(ctypes.Structure):
    _fields_ = [("Status", ctypes.c_long), ("Information", ctypes.c_size_t)]


class UnicodeString(ctypes.Structure):
    _fields_ = [("Length", ctypes.c_ushort), ("MaximumLength", ctypes.c_ushort), ("Buffer", wintypes.LPWSTR)]


class ObjectAttributes(ctypes.Structure):
    _fields_ = [("Length", wintypes.ULONG), ("RootDirectory", wintypes.HANDLE),
                ("ObjectName", ctypes.POINTER(UnicodeString)), ("Attributes", wintypes.ULONG),
                ("SecurityDescriptor", wintypes.LPVOID), ("SecurityQualityOfService", wintypes.LPVOID)]


def native_api():
    if os.name != "nt":
        raise SafetyError("External changes are supported only on Windows.")
    lib = ctypes.WinDLL("ntdll", use_last_error=True)
    lib.NtSetInformationFile.argtypes = [wintypes.HANDLE, ctypes.POINTER(IOStatusBlock),
                                       wintypes.LPVOID, wintypes.ULONG, ctypes.c_int]
    lib.NtSetInformationFile.restype = ctypes.c_long
    lib.NtCreateFile.argtypes = [ctypes.POINTER(wintypes.HANDLE), wintypes.ULONG, ctypes.POINTER(ObjectAttributes),
                                ctypes.POINTER(IOStatusBlock), wintypes.LPVOID, wintypes.ULONG, wintypes.ULONG,
                                wintypes.ULONG, wintypes.ULONG, wintypes.LPVOID, wintypes.ULONG]
    lib.NtCreateFile.restype = ctypes.c_long
    lib.RtlNtStatusToDosError.argtypes = [ctypes.c_long]
    lib.RtlNtStatusToDosError.restype = wintypes.ULONG
    return lib


def checked_native(lib, status, message):
    if status < 0:
        code = lib.RtlNtStatusToDosError(status)
        raise OSError(code, f"{message}: {ctypes.FormatError(code).strip()}")


def checked(result, message):
    if not result:
        code = ctypes.get_last_error()
        raise OSError(code, f"{message}: {ctypes.FormatError(code).strip()}")
    return result


def canonical_handle_path(lib, handle):
    buffer = ctypes.create_unicode_buffer(32768)
    size = lib.GetFinalPathNameByHandleW(handle, buffer, len(buffer), 0)
    checked(size and size < len(buffer), "Cannot verify canonical handle path")
    name = buffer.value
    if name.startswith("\\\\?\\UNC\\"):
        raise SafetyError("Network paths are not allowed.")
    return Path(name.removeprefix("\\\\?\\"))


@contextmanager
def open_handle(path: Path, *, access=None, directory=False, create=False):
    lib = kernel32()
    if access is None:
        access = 0xA1 if directory else 0x80  # LIST_DIRECTORY | TRAVERSE | READ_ATTRIBUTES
    # Directories allow child-entry writes but prohibit directory relocation.
    # All writes below use RootDirectory handles, so reparse changes cannot
    # redirect a path-based create/rename. Source files deny writers and deletion.
    handle = lib.CreateFileW(str(path), access, 3 if directory else 1, None, 1 if create else 3,
                            0x00200000 | (0x02000000 if directory else 0), None)
    if handle == ctypes.c_void_p(-1).value:
        checked(False, f"Cannot safely lock {path}")
    try:
        if os.path.normcase(str(canonical_handle_path(lib, handle))) != os.path.normcase(str(path)):
            raise SafetyError(f"Handle resolved to a different location: {path}")
        yield lib, handle
    finally:
        lib.CloseHandle(handle)


@contextmanager
def create_relative_handle(path, parent_handle, *, directory=False):
    native, lib = native_api(), kernel32()
    filename = ctypes.create_unicode_buffer(path.name)
    encoded_length = len(path.name.encode("utf-16-le"))
    if encoded_length >= 65532:
        raise SafetyError("The destination name is too long.")
    name = UnicodeString(encoded_length, encoded_length + 2, ctypes.cast(filename, wintypes.LPWSTR))
    attributes = ObjectAttributes(ctypes.sizeof(ObjectAttributes), parent_handle, ctypes.pointer(name),
                                  0x40 | 0x1000, None, None)  # CASE_INSENSITIVE | DONT_REPARSE
    handle, status = wintypes.HANDLE(), IOStatusBlock()
    access = 0x1000A1 if directory else 0x80000000 | 0x40000000 | 0x100000
    options = 0x200000 | 0x20 | (0x1 if directory else 0x40)
    checked_native(native, native.NtCreateFile(ctypes.byref(handle), access, ctypes.byref(attributes),
                   ctypes.byref(status), None, 0x80, 3 if directory else 1, 2, options, None, 0),
                   f"Exclusive creation refused: {path}")
    try:
        if os.path.normcase(str(canonical_handle_path(lib, handle))) != os.path.normcase(str(path)):
            raise SafetyError("Created target canonical identity differs from the approved destination.")
        yield lib, handle
    finally:
        lib.CloseHandle(handle)


@contextmanager
def locked_parents(paths, validator):
    """Keep every existing ancestor anchored, including the volume root."""
    parents = set()
    for path in paths:
        parents.update(parent for parent in path.parents if parent.exists())
    ordered = sorted(parents, key=lambda parent: (len(parent.parts), str(parent)))
    with ExitStack() as stack:
        handles = {}
        for parent in ordered:
            # The volume root is an anchor, never a write target.
            if parent != Path(parent.anchor):
                validator.path(parent, must_exist=True, directory=True, allow_root=True)
            lib, handle = stack.enter_context(open_handle(parent, directory=True))
            handles[parent] = handle
        yield stack, handles


def handle_hash(lib, handle):
    checked(lib.SetFilePointerEx(handle, 0, None, 0), "Cannot seek file")
    digest = hashlib.sha256()
    buffer = ctypes.create_string_buffer(1024 * 1024)
    count = wintypes.DWORD()
    while True:
        checked(lib.ReadFile(handle, buffer, len(buffer), ctypes.byref(count), None), "Cannot read locked file")
        if not count.value:
            break
        digest.update(buffer.raw[:count.value])
    return digest.hexdigest()


def handle_identity(lib, handle, digest=None):
    class BasicInfo(ctypes.Structure):
        _fields_ = [("created", ctypes.c_longlong), ("accessed", ctypes.c_longlong),
                    ("modified", ctypes.c_longlong), ("changed", ctypes.c_longlong), ("attributes", wintypes.DWORD)]

    class StandardInfo(ctypes.Structure):
        _fields_ = [("allocation", ctypes.c_longlong), ("size", ctypes.c_longlong),
                    ("links", wintypes.DWORD), ("delete_pending", ctypes.c_ubyte), ("directory", ctypes.c_ubyte)]

    class IdInfo(ctypes.Structure):
        _fields_ = [("volume", ctypes.c_ulonglong), ("identifier", ctypes.c_ubyte * 16)]

    basic, standard, file_id = BasicInfo(), StandardInfo(), IdInfo()
    for kind, structure in ((0, basic), (1, standard), (18, file_id)):
        checked(lib.GetFileInformationByHandleEx(handle, kind, ctypes.byref(structure), ctypes.sizeof(structure)), "Cannot verify locked file identity")
    if standard.directory or standard.links != 1 or standard.delete_pending or basic.attributes & (0x4 | 0x400 | 0x1000 | 0x40000 | 0x400000):
        raise SafetyError("Locked file is linked, system-marked, offline, pending deletion or not an ordinary file.")
    return FileIdentity(file_id.volume, int.from_bytes(bytes(file_id.identifier), "little"), standard.size,
                        (basic.modified - 116444736000000000) * 100, digest or handle_hash(lib, handle))


class WindowsFileEngine:
    def __init__(self, validator):
        self.validator = validator

    def move(self, action):
        source = self.validator.path(action.source, must_exist=True)
        destination = self.validator.destination(action.destination)
        with locked_parents((source, destination), self.validator) as (stack, handles):
            lib, source_handle = stack.enter_context(open_handle(source, access=0x80000000 | 0x10000))
            # The source cannot be changed or replaced while this handle is held.
            current = handle_identity(lib, source_handle)
            if current != action.file_identity:
                raise SafetyError("Source changed after confirmation.")
            missing = []
            parent = destination.parent
            while not parent.exists():
                missing.append(parent)
                parent = parent.parent
            if not set(str(folder) for folder in missing).issubset(set(action.create_directories)):
                raise SafetyError("Destination folder creation differs from the approved preview.")
            for folder in reversed(missing):
                self.validator.path(folder, directory=True)
                # Race with another creator is refused instead of absorbed.
                _, handle = stack.enter_context(create_relative_handle(folder, handles[folder.parent], directory=True))
                handles[folder] = handle
            self.validator.destination(destination)
            if destination.parent.stat().st_dev != action.file_identity.device:
                raise SafetyError("Destination volume differs from the preview.")

            class RenameInfo(ctypes.Structure):
                _fields_ = [("ReplaceIfExists", ctypes.c_ubyte), ("RootDirectory", wintypes.HANDLE),
                            ("FileNameLength", wintypes.DWORD), ("FileName", wintypes.WCHAR * 1)]

            filename = destination.name.encode("utf-16-le")
            offset = RenameInfo.FileName.offset
            buffer = ctypes.create_string_buffer(ctypes.sizeof(RenameInfo) + len(filename) + 2)
            info = ctypes.cast(buffer, ctypes.POINTER(RenameInfo)).contents
            info.ReplaceIfExists = 0
            info.RootDirectory = handles[destination.parent]
            info.FileNameLength = len(filename)
            ctypes.memmove(ctypes.addressof(buffer) + offset, filename, len(filename))
            # Root-relative native rename keeps the destination bound to the
            # verified directory handle on Windows versions whose Win32 wrapper
            # rejects relative FileRenameInfo. There is no path-based fallback.
            native = native_api()
            status = IOStatusBlock()
            checked_native(native, native.NtSetInformationFile(source_handle, ctypes.byref(status), buffer,
                           len(buffer), 10), "Atomic move refused")
            actual = canonical_handle_path(lib, source_handle)
            if os.path.normcase(str(actual)) != os.path.normcase(str(destination)):
                raise SafetyError("Move happened but the destination could not be verified; stop and inspect.")
            if source.exists() or handle_hash(lib, source_handle) != action.file_identity.sha256:
                raise SafetyError("Move happened but verification failed; stop and inspect both paths.")
            self.validator.path(destination, must_exist=True)
            return handle_identity(lib, source_handle, action.file_identity.sha256)

    def export(self, action):
        destination = self.validator.destination(action.destination)
        with locked_parents((destination,), self.validator) as (_, handles):
            # CREATE_NEW is an atomic no-overwrite constraint.
            with create_relative_handle(destination, handles[destination.parent]) as (lib, handle):
                written = wintypes.DWORD()
                for offset in range(0, len(action.payload), 1024 * 1024):
                    block = action.payload[offset:offset + 1024 * 1024]
                    buffer = ctypes.create_string_buffer(block)
                    checked(lib.WriteFile(handle, buffer, len(block), ctypes.byref(written), None), "Report write failed")
                    if written.value != len(block):
                        raise OSError("Report write was incomplete; partial report is retained and reported.")
                checked(lib.FlushFileBuffers(handle), "Cannot flush report")
                digest = hashlib.sha256(action.payload).hexdigest()
                if handle_hash(lib, handle) != digest:
                    raise SafetyError("Report verification failed; partial report is retained.")
                self.validator.path(destination, must_exist=True)
                return handle_identity(lib, handle, digest)


def process_handle(pid, *, terminate=False):
    lib = kernel32()
    lib.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    lib.OpenProcess.restype = wintypes.HANDLE
    lib.IsProcessCritical.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
    lib.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    lib.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    lib.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    lib.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    handle = lib.OpenProcess(0x1000 | 0x100000 | (1 if terminate else 0), False, pid)
    checked(handle, "Process cannot be inspected with ordinary permissions")
    return lib, handle


def inspect_process_handle(lib, handle):
    critical = wintypes.BOOL()
    checked(lib.IsProcessCritical(handle, ctypes.byref(critical)), "Critical-process state is unavailable")
    size = wintypes.DWORD(32768)
    executable = ctypes.create_unicode_buffer(size.value)
    checked(lib.QueryFullProcessImageNameW(handle, 0, executable, ctypes.byref(size)), "Executable identity is unavailable")
    creation, exit_time, kernel, user = (wintypes.FILETIME() for _ in range(4))
    checked(lib.GetProcessTimes(handle, ctypes.byref(creation), ctypes.byref(exit_time),
                                ctypes.byref(kernel), ctypes.byref(user)), "Process creation time is unavailable")
    created = ((creation.dwHighDateTime << 32) | creation.dwLowDateTime) / 10000000 - 11644473600
    # Token SID establishes ownership without trusting an environment username.
    import win32api
    import win32con
    import win32security
    token = win32security.OpenProcessToken(int(handle), win32con.TOKEN_QUERY)
    own = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    try:
        sid = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
        own_sid = win32security.GetTokenInformation(own, win32security.TokenUser)[0]
        same_user = win32security.EqualSid(sid, own_sid)
    finally:
        token.Close()
        own.Close()
    return {"critical": bool(critical.value), "executable": executable.value,
            "created": created, "same_user": bool(same_user)}
