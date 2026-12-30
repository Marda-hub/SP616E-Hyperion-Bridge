"""Tests for Phase 3 i18n, matte dark theme, icon asset, tray mapping, main, and UI."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from sp616e_bridge.config import ConfigManager, get_default_config
from sp616e_bridge.engine import BridgeEngine, EngineState, EngineStats
from sp616e_bridge.i18n import TRANSLATIONS, Translator
from sp616e_bridge.logging_store import RingLogStore
from sp616e_bridge.main import main as app_main
from sp616e_bridge.main import parse_cli_args
from sp616e_bridge.ui import theme
from sp616e_bridge.ui.app import SP616EApp
from sp616e_bridge.ui.tray import map_stats_to_tray_status


def test_i18n_key_parity_formatting_and_observer() -> None:
    tr_keys = set(TRANSLATIONS["tr"].keys())
    en_keys = set(TRANSLATIONS["en"].keys())
    assert tr_keys == en_keys
    assert len(tr_keys) >= 40

    for lang, mapping in TRANSLATIONS.items():
        for key, value in mapping.items():
            assert isinstance(value, str) and value.strip(), f"Empty {lang}.{key}"

    translator = Translator("tr")
    seen: list[str] = []
    unsub = translator.subscribe(seen.append)
    assert translator.t("badge_streaming", port="COM5", baud=115200) == "AKTİF: COM5 @ 115200"

    translator.set_language("en")
    assert seen == ["en"]
    assert translator.t("badge_streaming", port="COM5", baud=115200) == "ACTIVE: COM5 @ 115200"
    assert translator.t("metric_load_sub", kbps=10.5, baud=230400) == "10.5 KB/s (of 230400 cap)"
    unsub()


def test_theme_palette_and_app_ico_asset() -> None:
    assert theme.BG_ROOT == "#1E1E1E"
    assert theme.BG_CARD == "#252526"

    img = theme.create_status_icon_image(theme.STATUS_ACTIVE, size=64)
    assert img.mode == "RGBA"
    assert img.size == (64, 64)

    ico_path = Path(__file__).resolve().parent.parent / "assets" / "app.ico"
    assert ico_path.is_file()
    header = ico_path.read_bytes()[:4]
    assert header == b"\x00\x00\x01\x00"


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (EngineState.STOPPED, "stopped"),
        (EngineState.STREAMING, "streaming"),
        (EngineState.IDLE, "idle"),
        (EngineState.SERIAL_ERROR, "error"),
        (EngineState.UDP_ERROR, "error"),
    ],
)
def test_tray_status_mapping(state: EngineState, expected: str) -> None:
    stats = EngineStats(state=state)
    assert map_stats_to_tray_status(stats) == expected


def test_parse_cli_args_and_single_instance_rejection(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    default_args = parse_cli_args([])
    assert default_args.minimized is False

    min_args = parse_cli_args(["--minimized"])
    assert min_args.minimized is True

    class AlwaysHeldLock:
        def acquire(self) -> bool:
            return False

        def release(self) -> None:
            pass

    alerts: list[tuple[str, str]] = []
    monkeypatch.setattr("sp616e_bridge.main.SingleInstanceLock", AlwaysHeldLock)
    monkeypatch.setattr(
        "sp616e_bridge.main.ConfigManager",
        lambda: ConfigManager(tmp_path / "config.json"),
    )
    monkeypatch.setattr(
        "sp616e_bridge.main.show_single_instance_warning",
        lambda title, msg: alerts.append((title, msg)),
    )

    exit_code = app_main([])
    assert exit_code == 1
    assert len(alerts) == 1


def test_single_instance_rejection_does_not_overwrite_corrupt_config(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text("{corrupt-by-race", encoding="utf-8")

    class AlwaysHeldLock:
        def acquire(self) -> bool:
            return False

        def release(self) -> None:
            pass

    monkeypatch.setattr("sp616e_bridge.main.SingleInstanceLock", AlwaysHeldLock)
    monkeypatch.setattr("sp616e_bridge.main.ConfigManager", lambda: ConfigManager(cfg_path))
    monkeypatch.setattr("sp616e_bridge.main.show_single_instance_warning", lambda _t, _m: None)

    assert app_main([]) == 1
    assert cfg_path.read_text(encoding="utf-8") == "{corrupt-by-race"
    assert not cfg_path.with_name("config.json.corrupt.bak").exists()


def test_sp616e_app_smoke_language_and_json_validation(tmp_path: Path) -> None:
    if os.environ.get("SP616E_UI_SUBPROCESS") != "1":
        env = os.environ.copy()
        env["SP616E_UI_SUBPROCESS"] = "1"
        project_root = Path(__file__).resolve().parent.parent
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "tests/test_ui_and_i18n.py::test_sp616e_app_smoke_language_and_json_validation",
            ],
            cwd=project_root,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert proc.returncode == 0, f"Isolated UI smoke test failed:\n{proc.stdout}\n{proc.stderr}"
        return

    cfg_mgr = ConfigManager(tmp_path / "config.json")
    cfg, warn = cfg_mgr.load()
    assert warn is None

    logs = RingLogStore(maxlen=50)
    translator = Translator(cfg.behavior.language)
    engine = BridgeEngine(
        cfg,
        logs,
        socket_factory=lambda _n: None,
        serial_factory=lambda _s: None,
    )

    app = SP616EApp(
        config_manager=cfg_mgr,
        initial_config=cfg,
        engine=engine,
        log_store=logs,
        translator=translator,
        start_minimized=False,
        enable_tray=False,
    )
    try:
        app.withdraw()
        app.update_idletasks()

        # Instant TR -> EN switch
        app._on_language_selected("EN")
        assert translator.language == "en"
        assert app.tab_dashboard._toggle_btn.cget("text") == "Start Bridge"

        # UI tick runs cleanly
        app._on_ui_tick()

        # Invalid JSON (non-loopback UDP IP) must be rejected without overwriting file
        bad_dict = cfg.to_dict()
        bad_dict["network"]["udp_ip"] = "0.0" + ".0.0"
        app.tab_config.set_json_text(json.dumps(bad_dict, indent=2))
        assert app.tab_config.validate_and_save() is False
        reloaded_after_bad, _ = cfg_mgr.load()
        assert reloaded_after_bad.network.udp_ip == "127.0.0.1"

        # Valid JSON edit updates persisted config and engine metadata
        good_dict = get_default_config().to_dict()
        good_dict["protocol"]["led_count"] = 90
        good_dict["behavior"]["language"] = "en"
        app.tab_config.set_json_text(json.dumps(good_dict, indent=2))
        assert app.tab_config.validate_and_save() is True
        reloaded_after_good, _ = cfg_mgr.load()
        assert reloaded_after_good.protocol.led_count == 90
        assert engine.get_stats().expected_payload_bytes == 270

        # OSError during save must be handled cleanly without crashing UI
        orig_save = cfg_mgr.save_from_json

        def fail_save(_raw: str) -> Any:
            raise OSError("disk full")

        cfg_mgr.save_from_json = fail_save  # type: ignore[method-assign]
        try:
            app.tab_config.set_json_text(json.dumps(good_dict, indent=2))
            assert app.tab_config.validate_and_save() is False
            assert app.tab_config._last_status_kind == "error"
            assert app.tab_config._last_status_error == ("file", "disk full")
        finally:
            cfg_mgr.save_from_json = orig_save  # type: ignore[method-assign]

        # OSError during reset_defaults_confirmed must also fail gracefully
        orig_reset = cfg_mgr.reset_to_defaults

        def fail_reset(**_kwargs: Any) -> Any:
            raise OSError("readonly")

        cfg_mgr.reset_to_defaults = fail_reset  # type: ignore[method-assign]
        try:
            assert app.tab_config.reset_defaults_confirmed() is None
            assert app.tab_config._last_status_kind == "error"
            assert app.tab_config._last_status_error == ("file", "readonly")
        finally:
            cfg_mgr.reset_to_defaults = orig_reset  # type: ignore[method-assign]
    finally:
        app.request_quit()
