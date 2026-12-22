"""Prepare structured session datasets with leak-free chronological train/test splits."""

from __future__ import annotations

import sys

from bugsentinel.cli import main as cli_main


def main() -> int:
    return cli_main(["prepare", *sys.argv[1:]])


if __name__ == "__main__":
    raise SystemExit(main())
