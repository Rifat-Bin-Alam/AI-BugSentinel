"""Evaluate trained BugSentinel AI models on the held-out chronological test split."""

from __future__ import annotations

import sys

from bugsentinel.cli import main as cli_main


def main() -> int:
    return cli_main(["evaluate", *sys.argv[1:]])


if __name__ == "__main__":
    raise SystemExit(main())
