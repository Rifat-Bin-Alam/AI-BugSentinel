"""Allow running the package via ``python -m bugsentinel``."""

from bugsentinel.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
