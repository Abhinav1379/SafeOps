"""SafeOps entry point. Normal-user execution; no elevation or hidden service."""
import argparse
import os
from pathlib import Path
import sys

from safeops import __version__
from safeops.config import default_data_dir


def create_root():
    if os.name == "nt":
        # This affects SafeOps only. Windows settings and font preferences are
        # never changed. Opt in before creating any native application window.
        import ctypes
        from ctypes import wintypes
        try:
            user = ctypes.WinDLL("user32", use_last_error=True)
            user.SetProcessDpiAwarenessContext.argtypes = [wintypes.HANDLE]
            user.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
            user.SetProcessDpiAwarenessContext(wintypes.HANDLE(-4))
            shell = ctypes.WinDLL("shell32", use_last_error=True)
            shell.SetCurrentProcessExplicitAppUserModelID.argtypes = [wintypes.LPCWSTR]
            shell.SetCurrentProcessExplicitAppUserModelID.restype = ctypes.c_long
            shell.SetCurrentProcessExplicitAppUserModelID("SafeOps.Desktop")
        except (AttributeError, OSError):
            pass
    # A relative Tcl library path also works in restricted Windows sessions
    # where Tcl cannot canonicalize an absolute path containing a known folder.
    interpreter = Path(sys.base_prefix)
    local_library = Path(".venv/tcl")
    if local_library.joinpath("tcl8.6/init.tcl").exists() and local_library.joinpath("tk8.6/tk.tcl").exists():
        interpreter = Path(".venv")
    tcl = interpreter / "tcl" / "tcl8.6"
    tk_library = interpreter / "tcl" / "tk8.6"
    if tcl.joinpath("init.tcl").exists() and tk_library.joinpath("tk.tcl").exists():
        os.environ.setdefault("TCL_LIBRARY", os.path.relpath(tcl).replace("\\", "/"))
        os.environ.setdefault("TK_LIBRARY", os.path.relpath(tk_library).replace("\\", "/"))
    import tkinter as tk
    return tk.Tk()


def main(argv=None):
    parser = argparse.ArgumentParser(description="SafeOps: read-only by default Windows system utility")
    parser.add_argument("--version", action="version", version=f"SafeOps {__version__}")
    parser.add_argument("--data-dir", type=Path, default=default_data_dir(), help="SafeOps' own local runtime directory")
    arguments = parser.parse_args(argv)
    if os.name != "nt":
        print("SafeOps targets Windows. On this platform external changes are refused; some providers are Unavailable.", file=sys.stderr)
    try:
        root = create_root()
        root.withdraw()
        from safeops.gui.startup import StartupScreen
        StartupScreen(root, arguments.data_dir.absolute())
        root.mainloop()
        return 0
    except (OSError, ImportError, RuntimeError) as exc:
        print(f"SafeOps could not start: {exc}\nInstall requirements and ensure Python includes Tcl/Tk. No external operation was executed.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
