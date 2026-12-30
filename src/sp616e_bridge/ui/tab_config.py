"""Config & Protocol tab: quick hardware form + strict schema JSON editor."""

from __future__ import annotations

import json
from typing import Any, Callable

import customtkinter as ctk

from ..config import (
    ALLOWED_BAUD_RATES,
    ALLOWED_COLOR_ORDERS,
    AppConfig,
    ConfigManager,
    ConfigValidationError,
)
from ..i18n import Translator
from ..logging_store import RingLogStore
from ..serial_ports import list_available_ports
from ..win_utils import set_startup_enabled
from . import theme


class ConfigTab(ctk.CTkScrollableFrame):
    """Hardware settings form synchronized with a strict-schema JSON editor."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        translator: Translator,
        config_manager: ConfigManager,
        log_store: RingLogStore,
        initial_config: AppConfig,
        *,
        on_config_applied: Callable[[AppConfig], None],
    ) -> None:
        super().__init__(
            master,
            fg_color=theme.BG_ROOT,
            corner_radius=0,
            scrollbar_button_color=theme.BORDER,
            scrollbar_button_hover_color=theme.BG_HOVER,
        )
        self._t = translator
        self._config_manager = config_manager
        self._log_store = log_store
        self._current_config = initial_config
        self._on_config_applied = on_config_applied
        self._syncing_form = False
        self._last_status_kind = "valid"
        self._last_status_error: tuple[str, str] | None = None

        self.grid_columnconfigure(0, weight=1)

        # 1. Quick Hardware & Behavior Form Card
        self._form_card = ctk.CTkFrame(
            self,
            fg_color=theme.BG_CARD,
            border_width=1,
            border_color=theme.BORDER,
            corner_radius=6,
        )
        self._form_card.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        self._form_card.grid_columnconfigure(1, weight=1)

        self._quick_title = ctk.CTkLabel(
            self._form_card,
            text="",
            font=(theme.FONT_UI, 12, "bold"),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
        )
        self._quick_title.grid(
            row=0, column=0, columnspan=3, sticky="w", padx=12, pady=(10, 8)
        )

        # COM Port row
        self._lbl_com = self._make_form_label(1)
        self._com_var = ctk.StringVar(value=initial_config.serial.com_port)
        self._com_menu = ctk.CTkOptionMenu(
            self._form_card,
            variable=self._com_var,
            values=[initial_config.serial.com_port],
            fg_color=theme.BG_INPUT,
            button_color=theme.BORDER,
            button_hover_color=theme.BG_HOVER,
            dropdown_fg_color=theme.BG_CARD,
            dropdown_hover_color=theme.BG_HOVER,
            text_color=theme.TEXT_PRIMARY,
            command=lambda _v: self._on_form_changed(),
        )
        self._com_menu.grid(row=1, column=1, sticky="ew", padx=(0, 6), pady=4)

        self._btn_refresh_ports = ctk.CTkButton(
            self._form_card,
            text="",
            width=80,
            height=28,
            fg_color=theme.BG_INPUT,
            hover_color=theme.BG_HOVER,
            border_width=1,
            border_color=theme.BORDER,
            command=self.refresh_ports,
        )
        self._btn_refresh_ports.grid(row=1, column=2, sticky="e", padx=(0, 12), pady=4)

        # Baudrate row
        self._lbl_baud = self._make_form_label(2)
        self._baud_var = ctk.StringVar(value=str(initial_config.serial.baud_rate))
        self._baud_menu = ctk.CTkOptionMenu(
            self._form_card,
            variable=self._baud_var,
            values=[str(b) for b in sorted(ALLOWED_BAUD_RATES)],
            fg_color=theme.BG_INPUT,
            button_color=theme.BORDER,
            button_hover_color=theme.BG_HOVER,
            dropdown_fg_color=theme.BG_CARD,
            dropdown_hover_color=theme.BG_HOVER,
            command=lambda _v: self._on_form_changed(),
        )
        self._baud_menu.grid(row=2, column=1, columnspan=2, sticky="ew", padx=(0, 12), pady=4)

        # LED Count row
        self._lbl_leds = self._make_form_label(3)
        self._led_var = ctk.StringVar(value=str(initial_config.protocol.led_count))
        self._led_entry = ctk.CTkEntry(
            self._form_card,
            textvariable=self._led_var,
            fg_color=theme.BG_INPUT,
            border_color=theme.BORDER,
            text_color=theme.TEXT_PRIMARY,
        )
        self._led_entry.grid(row=3, column=1, columnspan=2, sticky="ew", padx=(0, 12), pady=4)
        self._led_entry.bind("<KeyRelease>", lambda _e: self._on_form_changed())

        # Color Order row
        self._lbl_order = self._make_form_label(4)
        self._order_var = ctk.StringVar(value=initial_config.protocol.color_order)
        self._order_menu = ctk.CTkOptionMenu(
            self._form_card,
            variable=self._order_var,
            values=list(ALLOWED_COLOR_ORDERS),
            fg_color=theme.BG_INPUT,
            button_color=theme.BORDER,
            button_hover_color=theme.BG_HOVER,
            dropdown_fg_color=theme.BG_CARD,
            dropdown_hover_color=theme.BG_HOVER,
            command=lambda _v: self._on_form_changed(),
        )
        self._order_menu.grid(row=4, column=1, columnspan=2, sticky="ew", padx=(0, 12), pady=4)

        # Brightness row
        self._lbl_bright = self._make_form_label(5)
        bright_wrap = ctk.CTkFrame(self._form_card, fg_color="transparent")
        bright_wrap.grid(row=5, column=1, columnspan=2, sticky="ew", padx=(0, 12), pady=4)
        bright_wrap.grid_columnconfigure(0, weight=1)

        self._bright_slider = ctk.CTkSlider(
            bright_wrap,
            from_=10,
            to=100,
            number_of_steps=90,
            button_color=theme.ACCENT,
            button_hover_color=theme.ACCENT_HOVER,
            progress_color=theme.ACCENT,
            fg_color=theme.BG_INPUT,
            command=self._on_brightness_slide,
        )
        self._bright_slider.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self._bright_val_label = ctk.CTkLabel(
            bright_wrap,
            text=f"%{initial_config.protocol.brightness_limit}",
            width=44,
            font=(theme.FONT_UI, 12, "bold"),
            text_color=theme.TEXT_PRIMARY,
        )
        self._bright_val_label.grid(row=0, column=1, sticky="e")

        # Behavior checkboxes
        self._auto_connect_var = ctk.BooleanVar(value=initial_config.behavior.auto_connect)
        self._minimize_tray_var = ctk.BooleanVar(value=initial_config.behavior.minimize_to_tray)
        self._start_win_var = ctk.BooleanVar(value=initial_config.behavior.start_with_windows)
        self._blackout_exit_var = ctk.BooleanVar(value=initial_config.behavior.blackout_on_exit)

        self._chk_auto = self._make_checkbox(6, self._auto_connect_var)
        self._chk_tray = self._make_checkbox(7, self._minimize_tray_var)
        self._chk_win = self._make_checkbox(8, self._start_win_var)
        self._chk_blackout = self._make_checkbox(9, self._blackout_exit_var, pady=(4, 12))

        # 2. Strict Schema JSON & Protocol Editor Card
        self._json_card = ctk.CTkFrame(
            self,
            fg_color=theme.BG_CARD,
            border_width=1,
            border_color=theme.BORDER,
            corner_radius=6,
        )
        self._json_card.grid(row=1, column=0, sticky="ew")
        self._json_card.grid_columnconfigure(0, weight=1)

        self._json_title = ctk.CTkLabel(
            self._json_card,
            text="",
            font=(theme.FONT_UI, 12, "bold"),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
        )
        self._json_title.grid(row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(10, 6))

        self._json_box = ctk.CTkTextbox(
            self._json_card,
            height=210,
            font=(theme.FONT_MONO, 12),
            fg_color=theme.BG_INPUT,
            border_width=1,
            border_color=theme.BORDER,
            text_color=theme.TEXT_PRIMARY,
            wrap="none",
        )
        self._json_box.grid(row=1, column=0, columnspan=2, sticky="ew", padx=12, pady=(0, 8))

        self._status_label = ctk.CTkLabel(
            self._json_card,
            text="",
            font=(theme.FONT_UI, 11),
            text_color=theme.TEXT_SECONDARY,
            anchor="w",
            justify="left",
            wraplength=490,
        )
        self._status_label.grid(row=2, column=0, columnspan=2, sticky="w", padx=12, pady=(0, 8))

        self._btn_reset = ctk.CTkButton(
            self._json_card,
            text="",
            height=32,
            fg_color=theme.BG_INPUT,
            hover_color=theme.BG_HOVER,
            border_width=1,
            border_color=theme.BORDER,
            text_color=theme.TEXT_PRIMARY,
            command=self._prompt_reset_defaults,
        )
        self._btn_reset.grid(row=3, column=0, sticky="w", padx=12, pady=(0, 12))

        self._btn_save = ctk.CTkButton(
            self._json_card,
            text="",
            height=32,
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            font=(theme.FONT_UI, 12, "bold"),
            command=self.validate_and_save,
        )
        self._btn_save.grid(row=3, column=1, sticky="e", padx=12, pady=(0, 12))

        self.refresh_ports()
        self.load_config_into_ui(initial_config)
        self.retranslate()

    def _make_form_label(self, row: int) -> ctk.CTkLabel:
        lbl = ctk.CTkLabel(
            self._form_card,
            text="",
            font=(theme.FONT_UI, 12),
            text_color=theme.TEXT_SECONDARY,
            anchor="w",
            width=120,
        )
        lbl.grid(row=row, column=0, sticky="w", padx=(12, 8), pady=4)
        return lbl

    def _make_checkbox(
        self, row: int, var: ctk.BooleanVar, pady: tuple[int, int] = (4, 4)
    ) -> ctk.CTkCheckBox:
        chk = ctk.CTkCheckBox(
            self._form_card,
            text="",
            variable=var,
            font=(theme.FONT_UI, 12),
            text_color=theme.TEXT_PRIMARY,
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            border_color=theme.BORDER,
            command=self._on_form_changed,
        )
        chk.grid(row=row, column=0, columnspan=3, sticky="w", padx=12, pady=pady)
        return chk

    @staticmethod
    def _extract_com_port(label: str) -> str:
        return label.strip().split()[0].upper()

    def refresh_ports(self) -> None:
        """Scan active COM ports and highlight CH340 devices."""
        ports = list_available_ports()
        labels = [p.display_label for p in ports]
        current_com = self._extract_com_port(self._com_var.get() or self._current_config.serial.com_port)
        matched_label = next((p.display_label for p in ports if p.device == current_com), None)
        if matched_label is None:
            labels.insert(0, current_com)
            matched_label = current_com
        self._com_menu.configure(values=labels)
        self._com_var.set(matched_label)

    def _on_brightness_slide(self, value: float) -> None:
        pct = int(round(value))
        self._bright_val_label.configure(text=f"%{pct}")
        self._on_form_changed()

    def _on_form_changed(self) -> None:
        if self._syncing_form:
            return
        self._sync_form_to_json()

    def _sync_form_to_json(self) -> None:
        raw_text = self._json_box.get("1.0", "end-1c")
        try:
            base_dict: dict[str, Any] = json.loads(raw_text)
            if not isinstance(base_dict, dict):
                base_dict = self._current_config.to_dict()
        except Exception:
            base_dict = self._current_config.to_dict()

        serial_sec = base_dict.setdefault("serial", {})
        if isinstance(serial_sec, dict):
            serial_sec["com_port"] = self._extract_com_port(self._com_var.get())
            try:
                serial_sec["baud_rate"] = int(self._baud_var.get())
            except ValueError:
                pass

        proto_sec = base_dict.setdefault("protocol", {})
        if isinstance(proto_sec, dict):
            try:
                proto_sec["led_count"] = int(self._led_var.get().strip())
            except ValueError:
                pass
            proto_sec["color_order"] = self._order_var.get()
            proto_sec["brightness_limit"] = int(round(self._bright_slider.get()))

        beh_sec = base_dict.setdefault("behavior", {})
        if isinstance(beh_sec, dict):
            beh_sec["auto_connect"] = bool(self._auto_connect_var.get())
            beh_sec["minimize_to_tray"] = bool(self._minimize_tray_var.get())
            beh_sec["start_with_windows"] = bool(self._start_win_var.get())
            beh_sec["blackout_on_exit"] = bool(self._blackout_exit_var.get())

        formatted = json.dumps(base_dict, indent=2, ensure_ascii=False)
        self._json_box.delete("1.0", "end")
        self._json_box.insert("1.0", formatted)

    def load_config_into_ui(self, config: AppConfig) -> None:
        """Populate both quick form widgets and the JSON editor from AppConfig."""
        self._current_config = config
        self._syncing_form = True
        try:
            ports = list_available_ports()
            matched_label = next(
                (p.display_label for p in ports if p.device == config.serial.com_port),
                config.serial.com_port,
            )
            current_values = list(self._com_menu.cget("values") or [])
            if matched_label not in current_values:
                current_values.insert(0, matched_label)
                self._com_menu.configure(values=current_values)
            self._com_var.set(matched_label)
            self._baud_var.set(str(config.serial.baud_rate))
            self._led_var.set(str(config.protocol.led_count))
            self._order_var.set(config.protocol.color_order)
            self._bright_slider.set(config.protocol.brightness_limit)
            self._bright_val_label.configure(text=f"%{config.protocol.brightness_limit}")

            self._auto_connect_var.set(config.behavior.auto_connect)
            self._minimize_tray_var.set(config.behavior.minimize_to_tray)
            self._start_win_var.set(config.behavior.start_with_windows)
            self._blackout_exit_var.set(config.behavior.blackout_on_exit)

            self._json_box.delete("1.0", "end")
            self._json_box.insert("1.0", config.to_json(indent=2).rstrip("\n"))
        finally:
            self._syncing_form = False

    def set_json_text(self, raw_json: str) -> None:
        """Replace JSON editor content (helper for tests and programmatic updates)."""
        self._json_box.delete("1.0", "end")
        self._json_box.insert("1.0", raw_json)

    def validate_and_save(self) -> bool:
        """Validate JSON editor strictly, save atomically, and apply to running engine."""
        raw_text = self._json_box.get("1.0", "end-1c")
        try:
            saved = self._config_manager.save_from_json(raw_text)
        except ConfigValidationError as exc:
            self._last_status_kind = "error"
            self._last_status_error = (exc.field, exc.reason)
            self._render_status()
            return False
        except OSError as exc:
            self._last_status_kind = "error"
            self._last_status_error = ("file", str(exc))
            self._render_status()
            self._log_store.error(f"Failed to save configuration: {exc}")
            return False

        self._last_status_kind = "saved"
        self._last_status_error = None
        self.load_config_into_ui(saved)
        self._render_status()

        ok, note = set_startup_enabled(saved.behavior.start_with_windows)
        if not ok and note:
            self._log_store.warning(note, rate_limit_key="startup_reg", min_interval_sec=5.0)

        self._on_config_applied(saved)
        return True

    def reset_defaults_confirmed(self) -> AppConfig | None:
        """Reset configuration on disk to SP616E defaults and update UI."""
        try:
            reset_cfg = self._config_manager.reset_to_defaults(
                preserve_language=True,
                current_language=self._t.language,
            )
        except (OSError, ConfigValidationError) as exc:
            self._last_status_kind = "error"
            self._last_status_error = ("file", str(exc))
            self._render_status()
            self._log_store.error(f"Failed to reset configuration: {exc}")
            return None
        self._last_status_kind = "reset"
        self._last_status_error = None
        self.load_config_into_ui(reset_cfg)
        self._render_status()
        set_startup_enabled(reset_cfg.behavior.start_with_windows)
        self._on_config_applied(reset_cfg)
        return reset_cfg

    def _prompt_reset_defaults(self) -> None:
        dialog = ctk.CTkToplevel(self)
        dialog.title(self._t.t("cfg_reset_dialog_title"))
        dialog.geometry("380x150")
        dialog.resizable(False, False)
        dialog.configure(fg_color=theme.BG_ROOT)
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()

        lbl = ctk.CTkLabel(
            dialog,
            text=self._t.t("cfg_reset_dialog_body"),
            font=(theme.FONT_UI, 12),
            text_color=theme.TEXT_PRIMARY,
            wraplength=340,
            justify="left",
        )
        lbl.pack(padx=16, pady=(20, 16), fill="x")

        btn_row = ctk.CTkFrame(dialog, fg_color="transparent")
        btn_row.pack(padx=16, pady=(0, 14), fill="x")

        def confirm() -> None:
            dialog.destroy()
            self.reset_defaults_confirmed()

        ctk.CTkButton(
            btn_row,
            text=self._t.t("cfg_btn_cancel"),
            width=100,
            fg_color=theme.BG_INPUT,
            hover_color=theme.BG_HOVER,
            border_width=1,
            border_color=theme.BORDER,
            command=dialog.destroy,
        ).pack(side="left")

        ctk.CTkButton(
            btn_row,
            text=self._t.t("cfg_btn_confirm"),
            width=120,
            fg_color=theme.STATUS_ERROR,
            hover_color=theme.STATUS_ERROR_HOVER,
            command=confirm,
        ).pack(side="right")

    def _render_status(self) -> None:
        if self._last_status_kind == "error" and self._last_status_error is not None:
            field, reason = self._last_status_error
            self._status_label.configure(
                text=self._t.t("cfg_status_error", field=field, reason=reason),
                text_color=theme.STATUS_ERROR,
            )
        elif self._last_status_kind == "saved":
            self._status_label.configure(
                text=self._t.t("cfg_status_saved"),
                text_color=theme.STATUS_ACTIVE,
            )
        elif self._last_status_kind == "reset":
            self._status_label.configure(
                text=self._t.t("cfg_status_reset"),
                text_color=theme.STATUS_IDLE,
            )
        else:
            self._status_label.configure(
                text=self._t.t("cfg_status_valid"),
                text_color=theme.TEXT_SECONDARY,
            )

    def retranslate(self) -> None:
        """Refresh all localized form and editor labels."""
        self._quick_title.configure(text=self._t.t("cfg_quick_title"))
        self._lbl_com.configure(text=self._t.t("cfg_com_port"))
        self._btn_refresh_ports.configure(text=self._t.t("cfg_btn_refresh"))
        self._lbl_baud.configure(text=self._t.t("cfg_baud_rate"))
        self._lbl_leds.configure(text=self._t.t("cfg_led_count"))
        self._lbl_order.configure(text=self._t.t("cfg_color_order"))
        self._lbl_bright.configure(text=self._t.t("cfg_brightness"))
        self._chk_auto.configure(text=self._t.t("cfg_auto_connect"))
        self._chk_tray.configure(text=self._t.t("cfg_minimize_tray"))
        self._chk_win.configure(text=self._t.t("cfg_start_windows"))
        self._chk_blackout.configure(text=self._t.t("cfg_blackout_exit"))
        self._json_title.configure(text=self._t.t("cfg_json_title"))
        self._btn_reset.configure(text=self._t.t("cfg_btn_reset"))
        self._btn_save.configure(text=self._t.t("cfg_btn_save"))
        self._render_status()
