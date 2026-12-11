"""Fixed, read-only Windows inventory queries, registry inspection and log counts."""
from collections import Counter
from contextlib import contextmanager
import os
from pathlib import Path
import platform
import sys

import psutil

from safeops.common import utc_now
from safeops.storage import drives


@contextmanager
def wmi_connection(namespace="root/cimv2"):
    if os.name != "nt":
        raise OSError("Windows WMI is unavailable on this platform.")
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    try:
        locator = win32com.client.Dispatch("WbemScripting.SWbemLocator")
        connection = locator.ConnectServer(".", namespace)
        connection.Security_.ImpersonationLevel = 3
        yield connection
    finally:
        pythoncom.CoUninitialize()


def wmi_query(query, fields, namespace="root/cimv2"):
    # Call sites use constant SELECT statements; there is no user-supplied WQL.
    with wmi_connection(namespace) as connection:
        rows = connection.ExecQuery(query, "WQL", 0x30)
        result = []
        for row in rows:
            item = {}
            for name in fields:
                value = getattr(row, name, None)
                if value is not None and not isinstance(value, (str, int, float, bool)):
                    try:
                        value = list(value)
                    except TypeError:
                        value = str(value)
                item[name] = value
            result.append(item)
        return result


def windows_version():
    if os.name != "nt":
        return {"name": platform.system(), "build": platform.release(), "edition": None}
    import winreg
    version = sys.getwindowsversion()
    name = "Windows 11" if version.build >= 22000 else "Windows 10" if version.major >= 10 else "Windows"
    edition, revision, display_version = None, None, None
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as key:
            for value, variable in (("EditionID", "edition"), ("UBR", "revision"), ("DisplayVersion", "display_version")):
                try:
                    reading = winreg.QueryValueEx(key, value)[0]
                    if variable == "edition": edition = reading
                    elif variable == "revision": revision = reading
                    else: display_version = reading
                except OSError:
                    pass
    except OSError:
        pass
    return {"name": name, "build": str(version.build) + (f".{revision}" if revision is not None else ""),
            "edition": edition, "release": display_version}


def startup_entries():
    entries, errors = [], []
    if os.name != "nt":
        return {"entries": entries, "errors": ["Windows startup inspection is Unavailable."]}
    import winreg
    locations = [
        (winreg.HKEY_CURRENT_USER, "HKCU", r"Software\Microsoft\Windows\CurrentVersion\Run", "Run"),
        (winreg.HKEY_CURRENT_USER, "HKCU", r"Software\Microsoft\Windows\CurrentVersion\RunOnce", "RunOnce"),
        (winreg.HKEY_LOCAL_MACHINE, "HKLM", r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run", "Run"),
        (winreg.HKEY_LOCAL_MACHINE, "HKLM", r"SOFTWARE\Microsoft\Windows\CurrentVersion\RunOnce", "RunOnce"),
    ]
    for hive, hive_name, location, source in locations:
        for view, view_name in ((winreg.KEY_WOW64_64KEY, "64-bit"), (winreg.KEY_WOW64_32KEY, "32-bit")):
            try:
                with winreg.OpenKey(hive, location, 0, winreg.KEY_READ | view) as key:
                    index = 0
                    while True:
                        try:
                            name, value, _ = winreg.EnumValue(key, index)
                            index += 1
                        except OSError as exc:
                            if getattr(exc, "winerror", None) == 259:
                                break
                            raise
                        state = "Unavailable"
                        if source == "Run":
                            approval = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run" + ("32" if view_name == "32-bit" else "")
                            try:
                                with winreg.OpenKey(hive, approval, 0, winreg.KEY_READ) as approved:
                                    data = winreg.QueryValueEx(approved, name)[0]
                                    if isinstance(data, bytes) and data:
                                        state = "Enabled" if data[0] in {2, 6} else "Disabled" if data[0] in {3, 7} else "Unavailable"
                            except OSError:
                                pass
                        entries.append({"application": name, "location": str(value), "source": f"{hive_name} {source} ({view_name})", "state": state})
            except FileNotFoundError:
                pass
            except OSError as exc:
                errors.append(f"{hive_name} {source}: {exc}")
    folders = [Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup",
               Path(os.environ.get("ProgramData", "C:/ProgramData")) / "Microsoft/Windows/Start Menu/Programs/Startup"]
    for folder in folders:
        try:
            for file in folder.iterdir():
                if file.is_file():
                    state = "Unavailable"
                    try:
                        hive = winreg.HKEY_CURRENT_USER if str(folder).startswith(os.environ.get("APPDATA", "\0")) else winreg.HKEY_LOCAL_MACHINE
                        with winreg.OpenKey(hive, r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder") as key:
                            data = winreg.QueryValueEx(key, file.name)[0]
                            if isinstance(data, bytes) and data:
                                state = "Enabled" if data[0] in {2, 6} else "Disabled" if data[0] in {3, 7} else "Unavailable"
                    except OSError:
                        pass
                    entries.append({"application": file.name, "location": str(file), "source": "Startup folder", "state": state})
        except FileNotFoundError:
            pass
        except OSError as exc:
            errors.append(f"{folder}: {exc}")
    unique = {(entry["application"], entry["location"], entry["source"]): entry for entry in entries}
    return {"entries": list(unique.values()), "errors": errors}


def event_summaries(limit=200):
    """Bounded recent System/Application events; omit messages and user identifiers."""
    if os.name != "nt":
        return {"logs": [], "errors": ["Windows event logs are Unavailable."]}
    logs, errors = [], []
    try:
        import win32evtlog
    except ImportError:
        return {"logs": [], "errors": ["pywin32 is unavailable."]}
    for name in ("System", "Application"):
        handle = None
        try:
            handle = win32evtlog.OpenEventLog(None, name)
            flags = win32evtlog.EVENTLOG_BACKWARDS_READ | win32evtlog.EVENTLOG_SEQUENTIAL_READ
            counts, sources, read = Counter(), Counter(), 0
            while read < limit:
                events = win32evtlog.ReadEventLog(handle, flags, 0)
                if not events:
                    break
                for event in events[:limit - read]:
                    category = {1: "Error", 2: "Warning", 4: "Information"}.get(event.EventType, "Other")
                    counts[category] += 1
                    if category in {"Error", "Warning"}:
                        sources[event.SourceName] += 1
                    read += 1
            logs.append({"log": name, "sampled_events": read, "counts": dict(counts), "warning_error_sources": dict(sources.most_common(10))})
        except Exception as exc:
            errors.append(f"{name}: {exc}")
        finally:
            if handle is not None:
                win32evtlog.CloseEventLog(handle)
    return {"logs": logs, "errors": errors}


def system_information(*, include_logs=True):
    memory = psutil.virtual_memory()
    result = {"timestamp": utc_now(), "os": windows_version(), "cpu": platform.processor() or None,
              "physical_cores": psutil.cpu_count(logical=False), "logical_cores": psutil.cpu_count(),
              "ram_total": memory.total, "architecture": platform.machine(), "gpu": [], "motherboard": [],
              "system": [], "drives": drives(), "errors": []}
    queries = [
        ("cpu_inventory", "SELECT Name,MaxClockSpeed,NumberOfCores,NumberOfLogicalProcessors FROM Win32_Processor",
         ("Name", "MaxClockSpeed", "NumberOfCores", "NumberOfLogicalProcessors")),
        ("gpu", "SELECT Name,AdapterRAM,DriverVersion FROM Win32_VideoController", ("Name", "AdapterRAM", "DriverVersion")),
        ("motherboard", "SELECT Manufacturer,Product FROM Win32_BaseBoard", ("Manufacturer", "Product")),
        ("system", "SELECT Manufacturer,Model FROM Win32_ComputerSystem", ("Manufacturer", "Model")),
    ]
    if os.name == "nt":
        for name, query, fields in queries:
            try:
                result[name] = wmi_query(query, fields)
                if name == "cpu_inventory" and result[name]:
                    result["cpu"] = result[name][0].get("Name") or result["cpu"]
            except Exception as exc:
                result["errors"].append(f"{name}: {exc}")
        # Registry firmware inventory is read-only and often available even
        # when WMI is blocked. No keys are created, changed or repaired.
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
                result["cpu"] = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
        except OSError:
            pass
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\BIOS") as key:
                if not result["motherboard"]:
                    result["motherboard"] = [{"Manufacturer": winreg.QueryValueEx(key, "BaseBoardManufacturer")[0],
                                               "Product": winreg.QueryValueEx(key, "BaseBoardProduct")[0], "Source": "Firmware registry inventory"}]
                if not result["system"]:
                    result["system"] = [{"Manufacturer": winreg.QueryValueEx(key, "SystemManufacturer")[0],
                                          "Model": winreg.QueryValueEx(key, "SystemProductName")[0], "Source": "Firmware registry inventory"}]
        except OSError:
            pass
    result["startup"] = startup_entries()
    result["events"] = event_summaries() if include_logs else {"logs": [], "errors": []}
    result["limitations"] = ["Inventory and sampled event counts do not certify Windows integrity, drive health, antivirus or update status.",
                             "WMI AdapterRAM can be limited to 32-bit values; live VRAM is displayed only when NVML provides it."]
    return result
