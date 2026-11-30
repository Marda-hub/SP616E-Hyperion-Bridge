"""Application entry point for SP616E Bridge."""

from __future__ import annotations

import argparse
import io
import sys
import tkinter as tk
from tkinter import messagebox

from . import APP_NAME, APP_VERSION
from .config import ConfigManager
from .engine import BridgeEngine
from .i18n import Translator
from .logging_store import RingLogStore
from .ui.app import SP616EApp
from .win_utils import SingleInstanceLock


def parse_cli_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse supported command-line arguments."""
    parser = argparse.ArgumentParser(
        prog="sp616e-bridge",
        description=f"{APP_NAME} v{APP_VERSION} — Offline Hyperion.NG to SP616E bridge",
    )
    parser.add_argument(
        "--minimized",
        action="store_true",
        help="Start hidden in the Windows System Tray.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{APP_NAME} {APP_VERSION}",
    )
    return parser.parse_args(argv)


def show_single_instance_warning(title: str, message: str) -> None:
    """Display a clean modal alert when another instance is already running."""
    root = tk.Tk()
    root.withdraw()
    try:
        messagebox.showwarning(title, message, parent=root)
    finally:
        root.destroy()


def main(argv: list[str] | None = None) -> int:
    """Launch SP616E Bridge with single-instance lock and safe cleanup."""
    if sys.stdout is None:
        sys.stdout = io.StringIO()
    if sys.stderr is None:
        sys.stderr = io.StringIO()

    args = parse_cli_args(argv)
    lock = SingleInstanceLock()
    if not lock.acquire():
        cfg, _warn = ConfigManager().load()
        translator = Translator(cfg.behavior.language)
        show_single_instance_warning(
            translator.t("single_instance_title"),
            translator.t("single_instance_msg"),
        )
        return 1

    engine: BridgeEngine | None = None
    try:
        cfg_manager = ConfigManager()
        config, recovery_warn = cfg_manager.load()
        log_store = RingLogStore(maxlen=200)
        if recovery_warn:
            log_store.warning(recovery_warn)

        translator = Translator(config.behavior.language)
        engine = BridgeEngine(config, log_store)
        if config.behavior.auto_connect:
            engine.start()

        app = SP616EApp(
            config_manager=cfg_manager,
            initial_config=config,
            engine=engine,
            log_store=log_store,
            translator=translator,
            start_minimized=args.minimized,
            enable_tray=True,
        )
        app.mainloop()
        return 0
    finally:
        if engine is not None:
            engine.stop()
        lock.release()


if __name__ == "__main__":
    sys.exit(main())
