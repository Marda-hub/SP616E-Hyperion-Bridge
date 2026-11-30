"""Ambient & Colors tab: Kelvin ambient presets, classic solid colors, and custom picker."""

from __future__ import annotations

from tkinter import colorchooser
from typing import Callable

import customtkinter as ctk

from ..config import HEX_COLOR_PATTERN, AmbientConfig
from ..engine import EngineState, EngineStats
from ..i18n import Translator
from . import theme

KELVIN_PRESETS: tuple[tuple[str, str], ...] = (
    ("amb_k_1800", "#FF7E18"),
    ("amb_k_2200", "#FF9A3A"),
    ("amb_k_2700", "#FFB46B"),
    ("amb_k_3200", "#FFC690"),
    ("amb_k_4000", "#FFDBA6"),
    ("amb_k_5500", "#FFF2E6"),
    ("amb_k_6500", "#F2F8FF"),
)

CLASSIC_PRESETS: tuple[tuple[str, str], ...] = (
    ("amb_c_red", "#FF0000"),
    ("amb_c_green", "#00FF00"),
    ("amb_c_blue", "#0000FF"),
    ("amb_c_turquoise", "#00DCC8"),
    ("amb_c_pink", "#FF2D91"),
    ("amb_c_orange", "#FF5F00"),
    ("amb_c_purple", "#A020FF"),
)


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    """Convert validated #RRGGBB hex string to (R, G, B) tuple."""
    clean = hex_color.strip().upper()
    if not HEX_COLOR_PATTERN.fullmatch(clean):
        raise ValueError(f"Invalid hex color: {hex_color}")
    return int(clean[1:3], 16), int(clean[3:5], 16), int(clean[5:7], 16)


def rgb_to_hex(r: int, g: int, b: int) -> str:
    """Convert 0..255 RGB integers to uppercase #RRGGBB string."""
    return f"#{r:02X}{g:02X}{b:02X}"


class AmbientTab(ctk.CTkScrollableFrame):
    """Side-by-side Kelvin ambient lights, classic solid colors, and custom color picker."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        translator: Translator,
        initial_ambient: AmbientConfig,
        *,
        on_apply_static_color: Callable[[str, int, bool], None],
        on_static_blackout: Callable[[], None],
        on_resume_live: Callable[[], None],
    ) -> None:
        super().__init__(
            master,
            fg_color=theme.BG_ROOT,
            corner_radius=0,
            scrollbar_button_color=theme.BORDER,
            scrollbar_button_hover_color=theme.BG_HOVER,
        )
        self._t = translator
        self._on_apply_static_color = on_apply_static_color
        self._on_static_blackout = on_static_blackout
        self._on_resume_live = on_resume_live

        self._selected_hex = initial_ambient.hex_color
        self._brightness = initial_ambient.brightness
        self._syncing_controls = False
        self._last_stats = EngineStats()

        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)

        # 1. Top Mode & Quick Control Card
        self._mode_card = ctk.CTkFrame(
            self,
            fg_color=theme.BG_CARD,
            border_width=1,
            border_color=theme.BORDER,
            corner_radius=6,
        )
        self._mode_card.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        self._mode_card.grid_columnconfigure(1, weight=1)

        self._mode_swatch = ctk.CTkFrame(
            self._mode_card,
            width=24,
            height=24,
            fg_color=self._selected_hex,
            border_width=1,
            border_color=theme.BORDER,
            corner_radius=4,
        )
        self._mode_swatch.grid(row=0, column=0, padx=(12, 10), pady=12)

        self._mode_label = ctk.CTkLabel(
            self._mode_card,
            text="",
            font=(theme.FONT_UI, 12, "bold"),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
            justify="left",
        )
        self._mode_label.grid(row=0, column=1, sticky="ew", pady=12)

        btn_wrap = ctk.CTkFrame(self._mode_card, fg_color="transparent")
        btn_wrap.grid(row=0, column=2, sticky="e", padx=12, pady=10)

        self._btn_resume = ctk.CTkButton(
            btn_wrap,
            text="",
            height=30,
            width=126,
            font=(theme.FONT_UI, 12, "bold"),
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            command=self._on_resume_live,
        )
        self._btn_resume.pack(side="left", padx=(0, 6))

        self._btn_off = ctk.CTkButton(
            btn_wrap,
            text="",
            height=30,
            width=108,
            font=(theme.FONT_UI, 12),
            fg_color=theme.BG_INPUT,
            hover_color=theme.BG_HOVER,
            border_width=1,
            border_color=theme.BORDER,
            text_color=theme.TEXT_PRIMARY,
            command=self._on_static_blackout,
        )
        self._btn_off.pack(side="left")

        # 2. Side-by-Side Preset Cards (Left: Kelvin Ambient Lights, Right: Classic Solid Colors)
        self._kelvin_card = ctk.CTkFrame(
            self,
            fg_color=theme.BG_CARD,
            border_width=1,
            border_color=theme.BORDER,
            corner_radius=6,
        )
        self._kelvin_card.grid(row=1, column=0, sticky="nsew", padx=(0, 5), pady=(0, 10))
        self._kelvin_card.grid_columnconfigure(0, weight=1)

        self._kelvin_title = ctk.CTkLabel(
            self._kelvin_card,
            text="",
            font=(theme.FONT_UI, 12, "bold"),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
        )
        self._kelvin_title.grid(row=0, column=0, sticky="w", padx=12, pady=(10, 6))

        self._kelvin_buttons: dict[str, ctk.CTkButton] = {}
        for idx, (key, hex_code) in enumerate(KELVIN_PRESETS, start=1):
            btn = self._create_preset_row(self._kelvin_card, idx, hex_code)
            self._kelvin_buttons[key] = btn

        self._classic_card = ctk.CTkFrame(
            self,
            fg_color=theme.BG_CARD,
            border_width=1,
            border_color=theme.BORDER,
            corner_radius=6,
        )
        self._classic_card.grid(row=1, column=1, sticky="nsew", padx=(5, 0), pady=(0, 10))
        self._classic_card.grid_columnconfigure(0, weight=1)

        self._classic_title = ctk.CTkLabel(
            self._classic_card,
            text="",
            font=(theme.FONT_UI, 12, "bold"),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
        )
        self._classic_title.grid(row=0, column=0, sticky="w", padx=12, pady=(10, 6))

        self._classic_buttons: dict[str, ctk.CTkButton] = {}
        for idx, (key, hex_code) in enumerate(CLASSIC_PRESETS, start=1):
            btn = self._create_preset_row(self._classic_card, idx, hex_code)
            self._classic_buttons[key] = btn

        # 3. Custom Color Picker & Brightness Card
        self._custom_card = ctk.CTkFrame(
            self,
            fg_color=theme.BG_CARD,
            border_width=1,
            border_color=theme.BORDER,
            corner_radius=6,
        )
        self._custom_card.grid(row=2, column=0, columnspan=2, sticky="ew")
        self._custom_card.grid_columnconfigure(1, weight=1)

        self._custom_title = ctk.CTkLabel(
            self._custom_card,
            text="",
            font=(theme.FONT_UI, 12, "bold"),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
        )
        self._custom_title.grid(row=0, column=0, columnspan=3, sticky="w", padx=12, pady=(10, 8))

        hex_row = ctk.CTkFrame(self._custom_card, fg_color="transparent")
        hex_row.grid(row=1, column=0, columnspan=3, sticky="ew", padx=12, pady=(0, 8))

        self._preview_swatch = ctk.CTkFrame(
            hex_row,
            width=36,
            height=30,
            fg_color=self._selected_hex,
            border_width=1,
            border_color=theme.BORDER,
            corner_radius=4,
        )
        self._preview_swatch.pack(side="left", padx=(0, 10))

        self._hex_label = ctk.CTkLabel(
            hex_row,
            text="",
            font=(theme.FONT_UI, 12),
            text_color=theme.TEXT_SECONDARY,
        )
        self._hex_label.pack(side="left", padx=(0, 6))

        self._hex_var = ctk.StringVar(value=self._selected_hex)
        self._hex_entry = ctk.CTkEntry(
            hex_row,
            textvariable=self._hex_var,
            width=90,
            font=(theme.FONT_MONO, 12),
            fg_color=theme.BG_INPUT,
            border_color=theme.BORDER,
            text_color=theme.TEXT_PRIMARY,
        )
        self._hex_entry.pack(side="left", padx=(0, 8))
        self._hex_entry.bind("<Return>", lambda _e: self.apply_hex_input())

        self._btn_apply = ctk.CTkButton(
            hex_row,
            text="",
            width=100,
            height=28,
            font=(theme.FONT_UI, 12, "bold"),
            fg_color=theme.ACCENT,
            hover_color=theme.ACCENT_HOVER,
            command=self.apply_hex_input,
        )
        self._btn_apply.pack(side="left", padx=(0, 8))

        self._btn_picker = ctk.CTkButton(
            hex_row,
            text="",
            height=28,
            font=(theme.FONT_UI, 12),
            fg_color=theme.BG_INPUT,
            hover_color=theme.BG_HOVER,
            border_width=1,
            border_color=theme.BORDER,
            text_color=theme.TEXT_PRIMARY,
            command=self._open_color_picker,
        )
        self._btn_picker.pack(side="right")

        self._hex_error_label = ctk.CTkLabel(
            self._custom_card,
            text="",
            font=(theme.FONT_UI, 11),
            text_color=theme.STATUS_ERROR,
            anchor="w",
        )

        # RGB Sliders + Brightness Slider
        self._r_slider, self._r_val = self._make_channel_slider(2, "R:", "#D13438")
        self._g_slider, self._g_val = self._make_channel_slider(3, "G:", "#2EA043")
        self._b_slider, self._b_val = self._make_channel_slider(4, "B:", "#3B82F6")

        self._bright_label = ctk.CTkLabel(
            self._custom_card,
            text="",
            font=(theme.FONT_UI, 12),
            text_color=theme.TEXT_SECONDARY,
            anchor="w",
        )
        self._bright_label.grid(row=5, column=0, sticky="w", padx=(12, 8), pady=(6, 12))

        self._bright_slider = ctk.CTkSlider(
            self._custom_card,
            from_=5,
            to=100,
            number_of_steps=95,
            button_color=theme.ACCENT,
            button_hover_color=theme.ACCENT_HOVER,
            progress_color=theme.ACCENT,
            fg_color=theme.BG_INPUT,
            command=self._on_brightness_drag,
        )
        self._bright_slider.grid(row=5, column=1, sticky="ew", padx=(0, 8), pady=(6, 12))
        self._bright_slider.bind("<ButtonRelease-1>", lambda _e: self._commit_slider_state())

        self._bright_val_label = ctk.CTkLabel(
            self._custom_card,
            text=f"%{self._brightness}",
            width=44,
            font=(theme.FONT_UI, 12, "bold"),
            text_color=theme.TEXT_PRIMARY,
        )
        self._bright_val_label.grid(row=5, column=2, sticky="e", padx=(0, 12), pady=(6, 12))

        self.load_ambient_config(initial_ambient)
        self.retranslate()

    def _create_preset_row(
        self, parent: ctk.CTkFrame, row: int, hex_code: str
    ) -> ctk.CTkButton:
        row_frame = ctk.CTkFrame(parent, fg_color="transparent")
        row_frame.grid(row=row, column=0, sticky="ew", padx=10, pady=(0, 6 if row < 7 else 10))
        row_frame.grid_columnconfigure(1, weight=1)

        swatch = ctk.CTkFrame(
            row_frame,
            width=18,
            height=18,
            fg_color=hex_code,
            border_width=1,
            border_color=theme.BORDER,
            corner_radius=4,
        )
        swatch.grid(row=0, column=0, padx=(2, 8))

        btn = ctk.CTkButton(
            row_frame,
            text="",
            height=28,
            anchor="w",
            font=(theme.FONT_UI, 12),
            fg_color=theme.BG_INPUT,
            hover_color=theme.BG_HOVER,
            border_width=1,
            border_color=theme.BORDER,
            text_color=theme.TEXT_PRIMARY,
            corner_radius=5,
            command=lambda h=hex_code: self.select_preset(h),
        )
        btn.grid(row=0, column=1, sticky="ew")
        return btn

    def _make_channel_slider(
        self, row: int, label_text: str, accent_hex: str
    ) -> tuple[ctk.CTkSlider, ctk.CTkLabel]:
        lbl = ctk.CTkLabel(
            self._custom_card,
            text=label_text,
            font=(theme.FONT_UI, 12, "bold"),
            text_color=theme.TEXT_SECONDARY,
            width=26,
            anchor="w",
        )
        lbl.grid(row=row, column=0, sticky="w", padx=(12, 8), pady=3)

        slider = ctk.CTkSlider(
            self._custom_card,
            from_=0,
            to=255,
            number_of_steps=255,
            button_color=accent_hex,
            button_hover_color=accent_hex,
            progress_color=accent_hex,
            fg_color=theme.BG_INPUT,
            command=lambda _v: self._on_rgb_drag(),
        )
        slider.grid(row=row, column=1, sticky="ew", padx=(0, 8), pady=3)
        slider.bind("<ButtonRelease-1>", lambda _e: self._commit_slider_state())

        val_lbl = ctk.CTkLabel(
            self._custom_card,
            text="0",
            width=44,
            font=(theme.FONT_MONO, 12),
            text_color=theme.TEXT_PRIMARY,
        )
        val_lbl.grid(row=row, column=2, sticky="e", padx=(0, 12), pady=3)
        return slider, val_lbl

    def load_ambient_config(self, ambient: AmbientConfig) -> None:
        """Sync UI controls with a saved AmbientConfig without triggering writes."""
        self._syncing_controls = True
        try:
            self._selected_hex = ambient.hex_color
            self._brightness = ambient.brightness
            r, g, b = hex_to_rgb(ambient.hex_color)
            self._hex_var.set(ambient.hex_color)
            self._preview_swatch.configure(fg_color=ambient.hex_color)
            self._r_slider.set(r)
            self._g_slider.set(g)
            self._b_slider.set(b)
            self._r_val.configure(text=str(r))
            self._g_val.configure(text=str(g))
            self._b_val.configure(text=str(b))
            self._bright_slider.set(ambient.brightness)
            self._bright_val_label.configure(text=f"%{ambient.brightness}")
            self._hex_error_label.grid_forget()
        finally:
            self._syncing_controls = False

    def select_preset(self, hex_color: str) -> None:
        """Apply a Kelvin or classic preset color immediately and persist."""
        self.load_ambient_config(
            AmbientConfig(hex_color=hex_color.upper(), brightness=self._brightness)
        )
        self._on_apply_static_color(self._selected_hex, self._brightness, True)

    def apply_hex_input(self) -> bool:
        """Validate #RRGGBB text entry, sync sliders, apply color, and persist."""
        raw = self._hex_var.get().strip().upper()
        if raw and not raw.startswith("#"):
            raw = f"#{raw}"
        if not HEX_COLOR_PATTERN.fullmatch(raw):
            self._hex_error_label.configure(text=self._t.t("amb_invalid_hex"))
            self._hex_error_label.grid(
                row=6, column=0, columnspan=3, sticky="w", padx=12, pady=(0, 10)
            )
            return False

        self.load_ambient_config(AmbientConfig(hex_color=raw, brightness=self._brightness))
        self._on_apply_static_color(self._selected_hex, self._brightness, True)
        return True

    def _open_color_picker(self) -> None:
        picked = colorchooser.askcolor(color=self._selected_hex, parent=self.winfo_toplevel())
        if picked and picked[1]:
            self.select_preset(picked[1].upper())

    def _on_rgb_drag(self) -> None:
        if self._syncing_controls:
            return
        r = int(round(self._r_slider.get()))
        g = int(round(self._g_slider.get()))
        b = int(round(self._b_slider.get()))
        self._r_val.configure(text=str(r))
        self._g_val.configure(text=str(g))
        self._b_val.configure(text=str(b))
        hex_code = rgb_to_hex(r, g, b)
        self._selected_hex = hex_code
        self._hex_var.set(hex_code)
        self._preview_swatch.configure(fg_color=hex_code)
        self._hex_error_label.grid_forget()
        self._on_apply_static_color(self._selected_hex, self._brightness, False)

    def _on_brightness_drag(self, value: float) -> None:
        if self._syncing_controls:
            return
        self._brightness = int(round(value))
        self._bright_val_label.configure(text=f"%{self._brightness}")
        self._on_apply_static_color(self._selected_hex, self._brightness, False)

    def _commit_slider_state(self) -> None:
        if self._syncing_controls:
            return
        self._on_apply_static_color(self._selected_hex, self._brightness, True)

    def update_stats(self, stats: EngineStats) -> None:
        """Update top mode banner from live EngineStats snapshot."""
        self._last_stats = stats
        if stats.state == EngineState.STOPPED:
            self._mode_label.configure(text=self._t.t("amb_mode_stopped"))
            self._mode_swatch.configure(fg_color=theme.STATUS_STOPPED)
            self._btn_resume.configure(state="disabled")
            self._btn_off.configure(state="disabled")
            return

        self._btn_off.configure(state="normal")
        if stats.static_mode_active:
            self._btn_resume.configure(state="normal")
            if stats.static_rgb == (0, 0, 0):
                self._mode_label.configure(text=self._t.t("amb_mode_blackout"))
                self._mode_swatch.configure(fg_color="#111111")
            else:
                self._mode_label.configure(
                    text=self._t.t(
                        "amb_mode_static",
                        hex=self._selected_hex,
                        pct=self._brightness,
                    )
                )
                self._mode_swatch.configure(fg_color=self._selected_hex)
        else:
            self._btn_resume.configure(state="disabled")
            self._mode_label.configure(text=self._t.t("amb_mode_live"))
            self._mode_swatch.configure(fg_color=theme.STATUS_ACTIVE)

    def retranslate(self) -> None:
        """Refresh all localized labels and preset button titles."""
        self._btn_resume.configure(text=self._t.t("amb_btn_resume"))
        self._btn_off.configure(text=self._t.t("amb_btn_off"))
        self._kelvin_title.configure(text=self._t.t("amb_kelvin_title"))
        self._classic_title.configure(text=self._t.t("amb_classic_title"))
        self._custom_title.configure(text=self._t.t("amb_custom_title"))
        self._hex_label.configure(text=self._t.t("amb_hex_label"))
        self._btn_picker.configure(text=self._t.t("amb_btn_picker"))
        self._btn_apply.configure(text=self._t.t("amb_btn_apply"))
        self._bright_label.configure(text=self._t.t("amb_brightness"))
        for key, _hex in KELVIN_PRESETS:
            self._kelvin_buttons[key].configure(text=self._t.t(key))
        for key, _hex in CLASSIC_PRESETS:
            self._classic_buttons[key].configure(text=self._t.t(key))
        self.update_stats(self._last_stats)
