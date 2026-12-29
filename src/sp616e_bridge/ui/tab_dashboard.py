"""Dashboard tab: bridge control, 2x2 live telemetry cards, mismatch warnings, LED tests."""

from __future__ import annotations

from typing import Callable

import customtkinter as ctk

from ..config import AppConfig
from ..engine import EngineState, EngineStats
from ..i18n import Translator
from . import theme


class DashboardTab(ctk.CTkFrame):
    """Primary bridge status, live metrics, and hardware test panel."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        translator: Translator,
        *,
        on_toggle_bridge: Callable[[], None],
        on_test_color: Callable[[int, int, int], None],
        on_blackout: Callable[[], None],
        on_resume_stream: Callable[[], None],
    ) -> None:
        super().__init__(master, fg_color=theme.BG_ROOT, corner_radius=0)
        self._t = translator
        self._on_toggle_bridge = on_toggle_bridge
        self._on_test_color = on_test_color
        self._on_blackout = on_blackout
        self._on_resume_stream = on_resume_stream
        self._last_stats = EngineStats()
        self._last_config = AppConfig()

        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)

        # 1. Status & Start/Stop card
        self._status_card = ctk.CTkFrame(
            self,
            fg_color=theme.BG_CARD,
            border_width=1,
            border_color=theme.BORDER,
            corner_radius=6,
        )
        self._status_card.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        self._status_card.grid_columnconfigure(0, weight=1)

        self._status_label = ctk.CTkLabel(
            self._status_card,
            text="",
            font=(theme.FONT_UI, 13),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
            justify="left",
            wraplength=360,
        )
        self._status_label.grid(row=0, column=0, sticky="w", padx=12, pady=12)

        self._toggle_btn = ctk.CTkButton(
            self._status_card,
            text="",
            width=140,
            height=34,
            font=(theme.FONT_UI, 13, "bold"),
            corner_radius=5,
            command=self._on_toggle_bridge,
        )
        self._toggle_btn.grid(row=0, column=1, sticky="e", padx=12, pady=12)

        # 2. 2x2 Telemetry metric cards
        self._udp_title, self._udp_val, self._udp_sub = self._create_metric_card(1, 0, (0, 6))
        self._ser_title, self._ser_val, self._ser_sub = self._create_metric_card(1, 1, (6, 0))
        self._skip_title, self._skip_val, self._skip_sub = self._create_metric_card(2, 0, (0, 6))
        self._load_title, self._load_val, self._load_sub = self._create_metric_card(2, 1, (6, 0))

        # 3. Conditional Warning Banner (packed only when mismatch or UDP error exists)
        self._warn_banner = ctk.CTkFrame(
            self,
            fg_color=theme.WARN_BANNER_BG,
            border_width=1,
            border_color=theme.STATUS_WARN,
            corner_radius=6,
        )
        self._warn_label = ctk.CTkLabel(
            self._warn_banner,
            text="",
            font=(theme.FONT_UI, 12),
            text_color=theme.STATUS_WARN,
            anchor="w",
            justify="left",
            wraplength=500,
        )
        self._warn_label.pack(fill="x", padx=12, pady=8)
        self._warn_visible = False

        # 4. Hardware LED Test Card
        self._test_card = ctk.CTkFrame(
            self,
            fg_color=theme.BG_CARD,
            border_width=1,
            border_color=theme.BORDER,
            corner_radius=6,
        )
        self._test_card.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(10, 10))
        for idx in range(5):
            self._test_card.grid_columnconfigure(idx, weight=1)

        self._test_title_label = ctk.CTkLabel(
            self._test_card,
            text="",
            font=(theme.FONT_UI, 12, "bold"),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
        )
        self._test_title_label.grid(
            row=0, column=0, columnspan=5, sticky="w", padx=12, pady=(10, 6)
        )

        self._btn_red = self._make_test_button(0, lambda: self._on_test_color(255, 0, 0))
        self._btn_green = self._make_test_button(1, lambda: self._on_test_color(0, 255, 0))
        self._btn_blue = self._make_test_button(2, lambda: self._on_test_color(0, 0, 255))
        self._btn_white = self._make_test_button(3, lambda: self._on_test_color(255, 255, 255))
        self._btn_off = self._make_test_button(4, self._on_blackout)

        self._test_active_bar = ctk.CTkFrame(self._test_card, fg_color="transparent")
        self._test_active_label = ctk.CTkLabel(
            self._test_active_bar,
            text="",
            font=(theme.FONT_UI, 11),
            text_color=theme.STATUS_IDLE,
        )
        self._test_active_label.pack(side="left")
        self._btn_resume = ctk.CTkButton(
            self._test_active_bar,
            text="",
            height=24,
            width=120,
            font=(theme.FONT_UI, 11),
            fg_color=theme.BG_INPUT,
            hover_color=theme.BG_HOVER,
            border_width=1,
            border_color=theme.BORDER,
            command=self._on_resume_stream,
        )
        self._btn_resume.pack(side="right")

        # 5. Footer Info
        self._footer_label = ctk.CTkLabel(
            self,
            text="",
            font=(theme.FONT_UI, 11),
            text_color=theme.TEXT_SECONDARY,
            anchor="center",
        )
        self._footer_label.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(6, 0))

        self.retranslate()

    def _create_metric_card(
        self, row: int, col: int, padx: tuple[int, int]
    ) -> tuple[ctk.CTkLabel, ctk.CTkLabel, ctk.CTkLabel]:
        card = ctk.CTkFrame(
            self,
            fg_color=theme.BG_CARD,
            border_width=1,
            border_color=theme.BORDER,
            corner_radius=6,
        )
        card.grid(row=row, column=col, sticky="ew", padx=padx, pady=(0, 8))

        title_lbl = ctk.CTkLabel(
            card,
            text="",
            font=(theme.FONT_UI, 11, "bold"),
            text_color=theme.TEXT_SECONDARY,
            anchor="w",
        )
        title_lbl.pack(fill="x", padx=12, pady=(10, 2))

        val_lbl = ctk.CTkLabel(
            card,
            text="0.0",
            font=(theme.FONT_UI, 20, "bold"),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
        )
        val_lbl.pack(fill="x", padx=12)

        sub_lbl = ctk.CTkLabel(
            card,
            text="",
            font=(theme.FONT_UI, 11),
            text_color=theme.TEXT_SECONDARY,
            anchor="w",
        )
        sub_lbl.pack(fill="x", padx=12, pady=(2, 10))
        return title_lbl, val_lbl, sub_lbl

    def _make_test_button(
        self, col: int, command: Callable[[], None]
    ) -> ctk.CTkButton:
        btn = ctk.CTkButton(
            self._test_card,
            text="",
            height=30,
            font=(theme.FONT_UI, 12),
            fg_color=theme.BG_INPUT,
            hover_color=theme.BG_HOVER,
            border_width=1,
            border_color=theme.BORDER,
            text_color=theme.TEXT_PRIMARY,
            corner_radius=5,
            command=command,
        )
        padx = (12, 4) if col == 0 else ((4, 12) if col == 4 else (4, 4))
        btn.grid(row=1, column=col, sticky="ew", padx=padx, pady=(0, 12))
        return btn

    def retranslate(self) -> None:
        """Refresh all localized text labels."""
        self._udp_title.configure(text=self._t.t("metric_udp_title"))
        self._ser_title.configure(text=self._t.t("metric_serial_title"))
        self._skip_title.configure(text=self._t.t("metric_skip_title"))
        self._load_title.configure(text=self._t.t("metric_load_title"))
        self._test_title_label.configure(text=self._t.t("test_card_title"))
        self._btn_red.configure(text=self._t.t("btn_test_red"))
        self._btn_green.configure(text=self._t.t("btn_test_green"))
        self._btn_blue.configure(text=self._t.t("btn_test_blue"))
        self._btn_white.configure(text=self._t.t("btn_test_white"))
        self._btn_off.configure(text=self._t.t("btn_test_off"))
        self._test_active_label.configure(text=self._t.t("test_active_note"))
        self._btn_resume.configure(text=self._t.t("btn_test_resume"))
        self.update_stats(self._last_stats, self._last_config)

    def update_stats(self, stats: EngineStats, config: AppConfig) -> None:
        """Update dashboard cards and controls from the latest EngineStats snapshot."""
        self._last_stats = stats
        self._last_config = config

        is_stopped = stats.state == EngineState.STOPPED
        if is_stopped:
            status_text = self._t.t("dash_status_stopped")
            self._toggle_btn.configure(
                text=self._t.t("btn_start_bridge"),
                fg_color=theme.ACCENT,
                hover_color=theme.ACCENT_HOVER,
            )
        else:
            self._toggle_btn.configure(
                text=self._t.t("btn_stop_bridge"),
                fg_color=theme.STATUS_ERROR,
                hover_color=theme.STATUS_ERROR_HOVER,
            )
            if stats.state == EngineState.STREAMING:
                status_text = self._t.t(
                    "dash_status_streaming",
                    udp_port=stats.udp_port,
                    port=stats.com_port,
                )
            elif stats.state == EngineState.SERIAL_ERROR:
                status_text = self._t.t("dash_status_serial_error", port=stats.com_port)
            elif stats.state == EngineState.UDP_ERROR:
                status_text = self._t.t("dash_status_udp_error", udp_port=stats.udp_port)
            elif stats.serial_connected:
                status_text = self._t.t("dash_status_idle", port=stats.com_port)
            else:
                status_text = self._t.t("dash_status_connecting", port=stats.com_port)

        self._status_label.configure(text=status_text)

        self._udp_val.configure(text=f"{stats.udp_fps:.1f} FPS")
        self._udp_sub.configure(text=self._t.t("metric_udp_sub", count=stats.packets_received))

        self._ser_val.configure(text=f"{stats.serial_fps:.1f} FPS")
        self._ser_sub.configure(
            text=self._t.t("metric_serial_sub", filtered=stats.duplicates_filtered)
        )

        self._skip_val.configure(
            text=f"{stats.frames_skipped_busy} / {stats.packets_size_mismatch}"
        )
        self._skip_sub.configure(
            text=self._t.t(
                "metric_skip_sub",
                skipped=stats.frames_skipped_busy,
                mismatch=stats.packets_size_mismatch,
            )
        )

        self._load_val.configure(text=f"%{stats.serial_load_pct:.1f}")
        self._load_sub.configure(
            text=self._t.t(
                "metric_load_sub",
                kbps=stats.bytes_per_sec / 1024.0,
                baud=stats.baud_rate,
            )
        )

        # Conditional warning banner
        warn_text = ""
        if stats.state == EngineState.UDP_ERROR and stats.last_error:
            warn_text = self._t.t("warn_udp_error", err=stats.last_error)
            self._warn_banner.configure(border_color=theme.STATUS_ERROR)
            self._warn_label.configure(text_color=theme.STATUS_ERROR)
        elif stats.last_mismatch_bytes is not None:
            warn_text = self._t.t(
                "warn_mismatch",
                got=stats.last_mismatch_bytes,
                expected=stats.expected_payload_bytes,
                leds=config.protocol.led_count,
            )
            self._warn_banner.configure(border_color=theme.STATUS_WARN)
            self._warn_label.configure(text_color=theme.STATUS_WARN)

        if warn_text:
            self._warn_label.configure(text=warn_text)
            if not self._warn_visible:
                self._warn_banner.grid(
                    row=3, column=0, columnspan=2, sticky="ew", pady=(0, 0)
                )
                self._warn_visible = True
        elif self._warn_visible:
            self._warn_banner.grid_forget()
            self._warn_visible = False

        # Enable hardware tests only when bridge is running & serial connected
        test_btn_state = "normal" if (not is_stopped and stats.serial_connected) else "disabled"
        for btn in (
            self._btn_red,
            self._btn_green,
            self._btn_blue,
            self._btn_white,
            self._btn_off,
        ):
            btn.configure(state=test_btn_state)

        if stats.test_mode_active or stats.static_mode_active:
            self._test_active_bar.grid(
                row=2, column=0, columnspan=5, sticky="ew", padx=12, pady=(0, 10)
            )
        else:
            self._test_active_bar.grid_forget()

        header_len = len(config.protocol.header_bytes) // 2
        frame_bytes = header_len + (config.protocol.led_count * 3) + 1
        self._footer_label.configure(
            text=self._t.t(
                "footer_info",
                udp_port=config.network.udp_port,
                frame_bytes=frame_bytes,
            )
        )
