"""Command line and application start-up."""

from __future__ import annotations

import argparse
import logging
import signal
import sys
from pathlib import Path

from media_tagger import APP_ID, APP_NAME, __version__


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=APP_ID, description="Tag images and videos at the file level, or just view them."
    )
    parser.add_argument(
        "paths", nargs="*", type=Path, metavar="PATH", help="files or folders to open"
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="log debugging detail")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    # Qt is imported here rather than at module scope so --help and --version need no display.
    from PySide6.QtWidgets import QApplication

    from media_tagger.theme.manager import ThemeManager
    from media_tagger.ui.main_window import MainWindow
    from media_tagger.ui.settings import Settings

    # Ctrl+C in a terminal quits at once instead of waiting for the event loop to notice.
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    app = QApplication([sys.argv[0]])
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName(APP_ID)
    settings = Settings()
    theme = ThemeManager(app, settings.appearance())
    window = MainWindow(theme, settings)
    window.show()
    if args.paths:
        window.open_paths(args.paths)
    elif settings.behavior().reopen_last_folder:
        window.reopen_last()
    return app.exec()
