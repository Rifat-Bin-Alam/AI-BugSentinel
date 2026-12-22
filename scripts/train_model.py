"""Train BugSentinel AI anomaly detection models on the prepared training split."""

from __future__ import annotations

import sys

from bugsentinel.cli import main as cli_main


def main() -> int:
    return cli_main(["train", *sys.argv[1:]])


if __name__ == "__main__":
    raise SystemExit(main())
