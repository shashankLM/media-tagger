"""Command line and application start-up."""

from __future__ import annotations

import argparse
import logging
import signal
import sys
from pathlib import Path

from media_tagger import APP_ID, APP_NAME, __version__, desktop, update
from media_tagger.ui.text import plural

#: New commits listed by --update before "and N more".
LISTED_COMMITS = 20


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=APP_ID, description="Tag images and videos at the file level, or just view them."
    )
    parser.add_argument(
        "paths", nargs="*", type=Path, metavar="PATH", help="files or folders to open"
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="log debugging detail")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_mutually_exclusive_group()
    commands.add_argument(
        "--install-desktop",
        action="store_true",
        help="add Media Tagger to your app menu, starting this installation",
    )
    commands.add_argument(
        "--uninstall-desktop", action="store_true", help="remove Media Tagger from your app menu"
    )
    commands.add_argument(
        "--update",
        action="store_true",
        help="update this installation from the main branch of its git remote",
    )
    return parser


def _menu_entry(*, install: bool) -> int:
    try:
        changed = desktop.install() if install else desktop.uninstall()
    except OSError as error:
        print(f"{APP_ID}: {error}", file=sys.stderr)
        return 1
    if install:
        print(f"Added {APP_NAME} to the app menu:")
    elif changed:
        print(f"Removed {APP_NAME} from the app menu:")
    else:
        print(f"{APP_NAME} wasn't in the app menu.")
    for path in changed:
        print(f"  {path}")
    return 0


def _update() -> int:
    installation = update.detect()
    steps = update.manual_steps(installation)
    if steps:
        print(steps)
        return 1
    print("Checking for updates…", flush=True)
    try:
        status = update.check(installation)
    except update.UpdateError as error:
        print(f"{APP_ID}: {error}", file=sys.stderr)
        return 1
    if status.up_to_date:
        print(f"{APP_NAME} is up to date ({status.current[:7]}).")
        return 0
    print(f"{plural(len(status.commits), 'new commit')} on {update.BRANCH} at {status.remote}:")
    for commit in status.commits[:LISTED_COMMITS]:
        print(f"  {commit.short}  {commit.subject}")
    if len(status.commits) > LISTED_COMMITS:
        print(f"  … and {len(status.commits) - LISTED_COMMITS} more")
    if status.blocker:
        print(status.blocker, file=sys.stderr)
        return 1
    try:
        latest = update.apply(status, quiet=False)
    except update.UpdateError as error:
        print(f"{APP_ID}: {error}", file=sys.stderr)
        return 1
    print(f"Updated to {latest[:7]}. Restart {APP_NAME} to use it.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.paths and (args.install_desktop or args.uninstall_desktop or args.update):
        parser.error("--install-desktop, --uninstall-desktop and --update take no paths")
    if args.install_desktop or args.uninstall_desktop:
        return _menu_entry(install=args.install_desktop)
    if args.update:
        return _update()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    # Qt is imported here rather than at module scope so --help and --version need no display.
    from PySide6.QtGui import QIcon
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
    app.setWindowIcon(QIcon(str(desktop.ICON)))
    settings = Settings()
    theme = ThemeManager(app, settings.appearance())
    window = MainWindow(theme, settings)
    window.show()
    if args.paths:
        window.open_paths(args.paths)
    elif settings.behavior().reopen_last_folder:
        window.reopen_last()
    return app.exec()
