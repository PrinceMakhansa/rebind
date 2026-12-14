from __future__ import annotations

import sys


def main() -> None:
    if len(sys.argv) <= 1:
        from ream.ui.app import launch_ui

        launch_ui()
        return

    from ream.cli import main as cli_main

    raise SystemExit(cli_main(sys.argv[1:]))


if __name__ == "__main__":
    main()
