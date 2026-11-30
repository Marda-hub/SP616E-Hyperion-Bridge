"""Main CustomTkinter application window coordinating tabs, stats polling, and tray."""

from __future__ import annotations

import queue
import sys
from dataclasses import replace
from pathlib import Path
from typing import Callable

import customtkinter as ctk

from .. import APP_NAME, APP_VERSION
from ..config import AmbientConfig, AppConfig, ConfigManager
from ..engine import BridgeEngine, EngineState, EngineStats
from ..i18n import Translator
from ..logging_store import RingLogStore
from . import theme
from .tab_ambient import AmbientTab, hex_to_rgb
from .tab_config import ConfigTab
from .tab_dashboard import DashboardTab
from .tab_logs import LogsTab
from .tray import TrayController


def resolve_icon_path() -> Path | None:
    """Locate assets/app.ico across development and PyInstaller --onefile layouts."""
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if isinstance(meipass, str) and meipass:
        candidates.append(Path(meipass) / "assets" / "app.ico")
    candidates.append(Path(__file__).resolve().parents[3] / "assets" / "app.ico")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


class SP616EApp(ctk.CTk):
    """Windows 11 matte dark desktop window for SP616E Bridge."""

    def __init__(
        self,
        *,
        config_manager: ConfigManager,
        initial_config: AppConfig,
        engine: BridgeEngine,
        log_store: RingLogStore,
        translator: Translator,
        start_minimized: bool = False,
        enable_tray: bool = True,
    ) -> None:
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")
        super().__init__(fg_color=theme.BG_ROOT)

        self._config_manager = config_manager
        self._config = initial_config
        self._engine = engine
        self._log_store = log_store
        self._t = translator

        self._ui_queue: queue.SimpleQueue[Callable[[], None]] = queue.SimpleQueue()
        self._after_id: str | None = None
        self._quitting = False
        self._active_tab = "dashboard"

        self.title(f"{APP_NAME} v{APP_VERSION}")
        self.geometry(f"{theme.WINDOW_WIDTH}x{theme.WINDOW_HEIGHT}")
        self.minsize(theme.MIN_WIDTH, theme.MIN_HEIGHT)

        ico_path = resolve_icon_path()
        if ico_path is not None:
            try:
                self.iconbitmap(str(ico_path))
            except Exception:
                pass

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # 1. Top Header Bar
        header = ctk.CTkFrame(
            self,
            fg_color=theme.BG_CARD,
            border_width=1,
            border_color=theme.BORDER,
            corner_radius=0,
            height=48,
        )
        header.grid(row=0, column=0, sticky="ew")
        header.grid_columnconfigure(1, weight=1)

        self._title_label = ctk.CTkLabel(
            header,
            text=f"{APP_NAME}  v{APP_VERSION}",
            font=(theme.FONT_UI, 14, "bold"),
            text_color=theme.TEXT_PRIMARY,
        )
        self._title_label.grid(row=0, column=0, sticky="w", padx=(14, 10), pady=10)

        self._badge_label = ctk.CTkLabel(
            header,
            text="",
            font=(theme.FONT_UI, 11, "bold"),
            fg_color=theme.BG_INPUT,
            text_color=theme.TEXT_SECONDARY,
            corner_radius=4,
            padx=8,
            pady=3,
        )
        self._badge_label.grid(row=0, column=1, sticky="w", pady=10)

        self._lang_switch = ctk.CTkSegmentedButton(
            header,
            values=["TR", "EN"],
            width=84,
            height=28,
            font=(theme.FONT_UI, 11, "bold"),
            fg_color=theme.BG_INPUT,
            selected_color=theme.ACCENT,
            selected_hover_color=theme.ACCENT_HOVER,
            unselected_color=theme.BG_INPUT,
            unselected_hover_color=theme.BG_HOVER,
            text_color=theme.TEXT_PRIMARY,
            command=self._on_language_selected,
        )
        self._lang_switch.set(self._t.language.upper())
        self._lang_switch.grid(row=0, column=2, sticky="e", padx=14, pady=10)

        # 2. Matte Tab Switcher Bar
        tab_bar = ctk.CTkFrame(self, fg_color=theme.BG_ROOT, corner_radius=0)
        tab_bar.grid(row=1, column=0, sticky="ew", padx=14, pady=(10, 6))
        for col in range(4):
            tab_bar.grid_columnconfigure(col, weight=1)

        self._tab_buttons: dict[str, ctk.CTkButton] = {}
        tab_names = ("dashboard", "ambient", "config", "logs")
        for idx, name in enumerate(tab_names):
            btn = ctk.CTkButton(
                tab_bar,
                text="",
                height=32,
                font=(theme.FONT_UI, 12, "bold"),
                corner_radius=5,
                border_width=1,
                border_color=theme.BORDER,
                command=lambda n=name: self.select_tab(n),
            )
            padx = (0, 4) if idx == 0 else ((4, 0) if idx == len(tab_names) - 1 else (4, 4))
            btn.grid(row=0, column=idx, sticky="ew", padx=padx)
            self._tab_buttons[name] = btn

        # 3. Tab Content Container
        self._content = ctk.CTkFrame(self, fg_color=theme.BG_ROOT, corner_radius=0)
        self._content.grid(row=2, column=0, sticky="nsew", padx=14, pady=(2, 14))
        self._content.grid_columnconfigure(0, weight=1)
        self._content.grid_rowconfigure(0, weight=1)

        self.tab_dashboard = DashboardTab(
            self._content,
            self._t,
            on_toggle_bridge=self.toggle_bridge,
            on_test_color=lambda r, g, b: self._engine.send_test_color(r, g, b),
            on_blackout=lambda: self._engine.send_blackout(hold_seconds=0.0),
            on_resume_stream=self._engine.clear_test_mode,
        )
        self.tab_ambient = AmbientTab(
            self._content,
            self._t,
            self._config.ambient,
            on_apply_static_color=self.apply_static_ambient_color,
            on_static_blackout=self.apply_static_blackout,
            on_resume_live=self.resume_live_stream,
        )
        self.tab_config = ConfigTab(
            self._content,
            self._t,
            self._config_manager,
            self._log_store,
            self._config,
            on_config_applied=self.apply_saved_config,
        )
        self.tab_logs = LogsTab(self._content, self._t, self._log_store)

        self._tabs = {
            "dashboard": self.tab_dashboard,
            "ambient": self.tab_ambient,
            "config": self.tab_config,
            "logs": self.tab_logs,
        }

        # 4. Tray Controller
        self._tray: TrayController | None = None
        if enable_tray:
            self._tray = TrayController(
                self._t,
                post_ui_action=self.post_ui_action,
                on_toggle_window=self.toggle_window_visibility,
                on_toggle_bridge=self.toggle_bridge,
                on_blackout=self.apply_static_blackout,
                on_quit=self.request_quit,
                on_static_last=lambda: self.apply_static_ambient_color(
                    self._config.ambient.hex_color,
                    self._config.ambient.brightness,
                    False,
                ),
                on_resume_live=self.resume_live_stream,
            )
            self._tray.start()

        self.protocol("WM_DELETE_WINDOW", self._on_window_close_requested)
        self.select_tab("dashboard")
        self._retranslate_all()

        if start_minimized and enable_tray:
            self.withdraw()

        self._on_ui_tick()

    def post_ui_action(self, fn: Callable[[], None]) -> None:
        """Thread-safe queue dispatcher used by pystray callbacks."""
        self._ui_queue.put(fn)

    def select_tab(self, tab_name: str) -> None:
        """Show the requested tab and highlight its selector button."""
        self._active_tab = tab_name
        for name, frame in self._tabs.items():
            if name == tab_name:
                frame.grid(row=0, column=0, sticky="nsew")
            else:
                frame.grid_forget()

        for name, btn in self._tab_buttons.items():
            if name == tab_name:
                btn.configure(
                    fg_color=theme.ACCENT,
                    hover_color=theme.ACCENT_HOVER,
                    text_color=theme.TEXT_PRIMARY,
                )
            else:
                btn.configure(
                    fg_color=theme.BG_CARD,
                    hover_color=theme.BG_HOVER,
                    text_color=theme.TEXT_SECONDARY,
                )

    def _on_language_selected(self, value: str) -> None:
        lang = value.strip().lower()
        if lang == self._t.language:
            return
        self._t.set_language(lang)
        try:
            updated_cfg = replace(
                self._config,
                behavior=replace(self._config.behavior, language=lang),
            )
            self._config_manager.save(updated_cfg)
            self._config = updated_cfg
            self._engine.update_config(updated_cfg)
            self.tab_config.load_config_into_ui(updated_cfg)
        except Exception:
            pass
        self._retranslate_all()

    def _retranslate_all(self) -> None:
        self._tab_buttons["dashboard"].configure(text=self._t.t("tab_dashboard"))
        self._tab_buttons["ambient"].configure(text=self._t.t("tab_ambient"))
        self._tab_buttons["config"].configure(text=self._t.t("tab_config"))
        self._tab_buttons["logs"].configure(text=self._t.t("tab_logs"))
        self.tab_dashboard.retranslate()
        self.tab_ambient.retranslate()
        self.tab_config.retranslate()
        self.tab_logs.retranslate()
        self._update_badge(self._engine.get_stats())
        if self._tray is not None:
            self._tray.refresh_menu()

    def _format_badge(self, stats: EngineStats) -> tuple[str, str]:
        if stats.state == EngineState.STOPPED:
            return self._t.t("badge_stopped"), theme.STATUS_STOPPED
        if stats.state == EngineState.UDP_ERROR:
            return self._t.t("badge_udp_error", udp_port=stats.udp_port), theme.STATUS_ERROR
        if stats.state == EngineState.SERIAL_ERROR:
            return self._t.t("badge_serial_error", port=stats.com_port), theme.STATUS_ERROR
        if stats.static_mode_active:
            return self._t.t("badge_static", port=stats.com_port), theme.STATUS_IDLE
        if stats.state == EngineState.STREAMING:
            return (
                self._t.t("badge_streaming", port=stats.com_port, baud=stats.baud_rate),
                theme.STATUS_ACTIVE,
            )
        if stats.serial_connected:
            return self._t.t("badge_idle", port=stats.com_port), theme.STATUS_IDLE
        return self._t.t("badge_connecting", port=stats.com_port), theme.STATUS_IDLE

    def _update_badge(self, stats: EngineStats) -> str:
        badge_text, color = self._format_badge(stats)
        self._badge_label.configure(text=badge_text, text_color=color)
        return badge_text

    def _on_ui_tick(self) -> None:
        if self._quitting:
            return

        while not self._ui_queue.empty():
            try:
                action = self._ui_queue.get_nowait()
                action()
            except queue.Empty:
                break
            if self._quitting:
                return

        stats = self._engine.get_stats()
        badge_text = self._update_badge(stats)
        self.tab_dashboard.update_stats(stats, self._config)
        self.tab_ambient.update_stats(stats)
        self.tab_logs.refresh_if_needed()
        if self._tray is not None:
            self._tray.update_from_stats(stats, badge_text)

        self._after_id = self.after(250, self._on_ui_tick)

    def toggle_bridge(self) -> None:
        """Start or stop the background BridgeEngine."""
        if self._engine.is_running:
            self._engine.stop()
        else:
            self._engine.start()
        stats = self._engine.get_stats()
        badge_text = self._update_badge(stats)
        self.tab_dashboard.update_stats(stats, self._config)
        self.tab_ambient.update_stats(stats)
        if self._tray is not None:
            self._tray.update_from_stats(stats, badge_text)

    def apply_static_ambient_color(
        self, hex_color: str, brightness: int, persist: bool = True
    ) -> None:
        """Apply an indefinite solid ambient color and optionally save preference."""
        if not self._engine.is_running:
            self._engine.start()
        r, g, b = hex_to_rgb(hex_color)
        self._engine.set_static_color(r, g, b, brightness)
        if persist:
            updated = replace(
                self._config,
                ambient=AmbientConfig(hex_color=hex_color.upper(), brightness=brightness),
            )
            try:
                self._config_manager.save(updated)
                self._config = updated
                self.tab_config.load_config_into_ui(updated)
            except Exception:
                pass

    def apply_static_blackout(self) -> None:
        """Turn off LEDs indefinitely until user resumes live stream or picks a color."""
        if not self._engine.is_running:
            self._engine.start()
        self._engine.set_static_blackout()

    def resume_live_stream(self) -> None:
        """Return from static/test color lock back to live Hyperion.NG streaming."""
        self._engine.clear_test_mode()

    def apply_saved_config(self, new_config: AppConfig) -> None:
        """Apply newly saved configuration to the active engine and UI."""
        self._config = new_config
        self.tab_ambient.load_ambient_config(new_config.ambient)
        if new_config.behavior.language != self._t.language:
            self._t.set_language(new_config.behavior.language)
            self._lang_switch.set(new_config.behavior.language.upper())
            self._retranslate_all()
        self._engine.update_config(new_config)
        stats = self._engine.get_stats()
        self.tab_dashboard.update_stats(stats, self._config)
        self.tab_ambient.update_stats(stats)

    def toggle_window_visibility(self) -> None:
        """Restore window from tray or hide it to tray."""
        if self.state() == "withdrawn" or not self.winfo_viewable():
            self.deiconify()
            self.lift()
            self.focus_force()
        else:
            self.withdraw()

    def _on_window_close_requested(self) -> None:
        if (
            self._config.behavior.minimize_to_tray
            and self._tray is not None
            and self._tray.is_running
        ):
            self.withdraw()
        else:
            self.request_quit()

    def request_quit(self) -> None:
        """Idempotently stop UI polling, tray icon, and bridge engine before exit."""
        if self._quitting:
            return
        self._quitting = True
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None
        if self._tray is not None:
            self._tray.stop()
        self._engine.stop()
        try:
            self.destroy()
        except Exception:
            pass
