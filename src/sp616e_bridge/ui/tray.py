"""System tray integration (pystray + Pillow) with dynamic status icons."""

from __future__ import annotations

from typing import Callable

import pystray
from PIL import Image

from .. import APP_NAME
from ..engine import EngineState, EngineStats
from ..i18n import Translator
from . import theme

UiDispatcher = Callable[[Callable[[], None]], None]


def map_stats_to_tray_status(stats: EngineStats) -> str:
    """Map EngineStats into one of: 'stopped', 'error', 'streaming', or 'idle'."""
    if stats.state == EngineState.STOPPED:
        return "stopped"
    if stats.state in (EngineState.UDP_ERROR, EngineState.SERIAL_ERROR):
        return "error"
    if stats.state == EngineState.STREAMING:
        return "streaming"
    return "idle"


class TrayController:
    """Manages the Windows System Tray icon and dispatches menu clicks onto UI thread."""

    def __init__(
        self,
        translator: Translator,
        *,
        post_ui_action: UiDispatcher,
        on_toggle_window: Callable[[], None],
        on_toggle_bridge: Callable[[], None],
        on_blackout: Callable[[], None],
        on_quit: Callable[[], None],
        on_static_last: Callable[[], None] | None = None,
        on_resume_live: Callable[[], None] | None = None,
    ) -> None:
        self._t = translator
        self._post_ui_action = post_ui_action
        self._on_toggle_window = on_toggle_window
        self._on_toggle_bridge = on_toggle_bridge
        self._on_blackout = on_blackout
        self._on_quit = on_quit
        self._on_static_last = on_static_last
        self._on_resume_live = on_resume_live

        self._icons: dict[str, Image.Image] = {
            "streaming": theme.create_status_icon_image(theme.STATUS_ACTIVE, size=64),
            "idle": theme.create_status_icon_image(theme.STATUS_IDLE, size=64),
            "error": theme.create_status_icon_image(theme.STATUS_ERROR, size=64),
            "stopped": theme.create_status_icon_image(theme.STATUS_STOPPED, size=64),
        }
        self._current_status = "stopped"
        self._bridge_running = False
        self._static_active = False
        self._icon: pystray.Icon | None = None

    @property
    def is_running(self) -> bool:
        return self._icon is not None

    def _build_menu(self) -> pystray.Menu:
        return pystray.Menu(
            pystray.MenuItem(
                lambda _item: self._t.t("tray_show_hide"),
                lambda _icon, _item: self._post_ui_action(self._on_toggle_window),
                default=True,
            ),
            pystray.MenuItem(
                lambda _item: (
                    self._t.t("tray_stop")
                    if self._bridge_running
                    else self._t.t("tray_start")
                ),
                lambda _icon, _item: self._post_ui_action(self._on_toggle_bridge),
            ),
            pystray.MenuItem(
                lambda _item: self._t.t("tray_static_last"),
                lambda _icon, _item: (
                    self._post_ui_action(self._on_static_last)
                    if self._on_static_last is not None
                    else None
                ),
                enabled=lambda _item: self._on_static_last is not None,
            ),
            pystray.MenuItem(
                lambda _item: self._t.t("tray_resume_live"),
                lambda _icon, _item: (
                    self._post_ui_action(self._on_resume_live)
                    if self._on_resume_live is not None
                    else None
                ),
                enabled=lambda _item: (
                    self._bridge_running
                    and self._static_active
                    and self._on_resume_live is not None
                ),
            ),
            pystray.MenuItem(
                lambda _item: self._t.t("tray_blackout"),
                lambda _icon, _item: self._post_ui_action(self._on_blackout),
                enabled=lambda _item: self._bridge_running,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                lambda _item: self._t.t("tray_quit"),
                lambda _icon, _item: self._post_ui_action(self._on_quit),
            ),
        )

    def start(self) -> None:
        """Start the detached system tray icon thread."""
        if self._icon is not None:
            return
        icon = pystray.Icon(
            name="sp616e_bridge",
            icon=self._icons[self._current_status],
            title=APP_NAME,
            menu=self._build_menu(),
        )
        self._icon = icon
        icon.run_detached()

    def update_from_stats(self, stats: EngineStats, status_suffix: str) -> None:
        """Update tray icon color, running state, and tooltip."""
        new_status = map_stats_to_tray_status(stats)
        self._bridge_running = stats.state != EngineState.STOPPED
        self._static_active = stats.static_mode_active
        icon = self._icon
        if icon is None:
            self._current_status = new_status
            return

        if new_status != self._current_status:
            self._current_status = new_status
            icon.icon = self._icons[new_status]
        icon.title = f"{APP_NAME} — {status_suffix}"[:120]

    def refresh_menu(self) -> None:
        """Force pystray to re-evaluate dynamic menu strings after language switch."""
        if self._icon is not None:
            try:
                self._icon.update_menu()
            except Exception:
                pass

    def stop(self) -> None:
        """Stop and remove the tray icon cleanly."""
        icon = self._icon
        self._icon = None
        if icon is not None:
            try:
                icon.stop()
            except Exception:
                pass
