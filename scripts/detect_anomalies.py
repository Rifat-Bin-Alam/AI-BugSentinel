"""Run anomaly detection on a raw log file and export CSV/JSON predictions."""

from __future__ import annotations

import sys

from bugsentinel.cli import main as cli_main


def main() -> int:
    return cli_main(["detect", *sys.argv[1:]])


if __name__ == "__main__":
    raise SystemExit(main())
