"""Start SafeOps without requesting administrator privileges."""
from safeops.app import main

if __name__ == "__main__":
    raise SystemExit(main())
