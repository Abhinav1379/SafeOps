"""Double-click entry point. Startup errors use a native dialog, never a console."""
from contextlib import redirect_stderr
import ctypes
import io
import os
from pathlib import Path
import sys


def launch():
    # All bundled assets/providers use the application's own working directory.
    os.chdir(Path(__file__).resolve().parent)
    errors = io.StringIO()
    try:
        from safeops.app import main
        with redirect_stderr(errors):
            code = main()
        if code:
            raise RuntimeError(errors.getvalue() or "SafeOps could not start.")
        return 0
    except Exception as exc:
        text = ("SafeOps could not start.\n\n" + str(exc) +
                "\n\nPlease follow README.md installation instructions. "
                "No consequential system operation was executed during startup.")
        if os.name == "nt":
            ctypes.windll.user32.MessageBoxW(None, text, "SafeOps — Startup", 0x10)
        return 1


if __name__ == "__main__":
    raise SystemExit(launch())
