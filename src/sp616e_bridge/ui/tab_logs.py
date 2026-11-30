"""Diagnostics Log tab: read-only in-memory monospace viewer with Copy and Clear."""

from __future__ import annotations

import customtkinter as ctk

from ..i18n import Translator
from ..logging_store import RingLogStore
from . import theme


class LogsTab(ctk.CTkFrame):
    """Displays the 200-line in-memory RingLogStore without touching disk."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        translator: Translator,
        log_store: RingLogStore,
    ) -> None:
        super().__init__(master, fg_color=theme.BG_ROOT, corner_radius=0)
        self._t = translator
        self._log_store = log_store
        self._rendered_version: int = -1

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self._header_label = ctk.CTkLabel(
            self,
            text="",
            font=(theme.FONT_UI, 12, "bold"),
            text_color=theme.TEXT_SECONDARY,
            anchor="w",
        )
        self._header_label.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))

        self._textbox = ctk.CTkTextbox(
            self,
            font=(theme.FONT_MONO, 12),
            fg_color=theme.BG_CARD,
            border_width=1,
            border_color=theme.BORDER,
            text_color=theme.TEXT_PRIMARY,
            wrap="none",
            state="disabled",
        )
        self._textbox.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(0, 10))

        btn_bar = ctk.CTkFrame(self, fg_color="transparent")
        btn_bar.grid(row=2, column=0, columnspan=2, sticky="ew")

        self._btn_clear = ctk.CTkButton(
            btn_bar,
            text="",
            width=110,
            height=30,
            fg_color=theme.BG_INPUT,
            hover_color=theme.BG_HOVER,
            border_width=1,
            border_color=theme.BORDER,
            text_color=theme.TEXT_PRIMARY,
            command=self._on_clear,
        )
        self._btn_clear.pack(side="right", padx=(8, 0))

        self._btn_copy = ctk.CTkButton(
            btn_bar,
            text="",
            width=140,
            height=30,
            fg_color=theme.BG_INPUT,
            hover_color=theme.BG_HOVER,
            border_width=1,
            border_color=theme.BORDER,
            text_color=theme.TEXT_PRIMARY,
            command=self._on_copy,
        )
        self._btn_copy.pack(side="right")

        self.retranslate()
        self.refresh_if_needed()

    def refresh_if_needed(self) -> None:
        """Update log view only when RingLogStore version advances."""
        current_ver = self._log_store.version
        if current_ver == self._rendered_version:
            return
        self._rendered_version = current_ver
        text = self._log_store.format_all()
        self._textbox.configure(state="normal")
        self._textbox.delete("1.0", "end")
        if text:
            self._textbox.insert("1.0", text)
            self._textbox.see("end")
        self._textbox.configure(state="disabled")

    def _on_copy(self) -> None:
        content = self._log_store.format_all()
        top = self.winfo_toplevel()
        top.clipboard_clear()
        top.clipboard_append(content)
        self._btn_copy.configure(text=self._t.t("logs_copied"))
        self.after(1200, lambda: self._btn_copy.configure(text=self._t.t("logs_btn_copy")))

    def _on_clear(self) -> None:
        self._log_store.clear()
        self.refresh_if_needed()

    def retranslate(self) -> None:
        """Refresh localized header and button labels."""
        self._header_label.configure(text=self._t.t("logs_header"))
        self._btn_copy.configure(text=self._t.t("logs_btn_copy"))
        self._btn_clear.configure(text=self._t.t("logs_btn_clear"))
