"""Tests for Phase 5 AmbientConfig, persistent static color engine mode, presets, and UI."""

from __future__ import annotations

import json
import re
import time
from collections import deque
from pathlib import Path
from typing import Any

import pytest
import serial

from sp616e_bridge.config import (
    HEX_COLOR_PATTERN,
    AmbientConfig,
    AppConfig,
    BehaviorConfig,
    ConfigManager,
    ConfigValidationError,
    NetworkConfig,
    ProtocolConfig,
    SerialConfig,
    TimingConfig,
    get_default_config_dict,
    validate_config_dict,
)
from sp616e_bridge.engine import BridgeEngine, EngineState
from sp616e_bridge.i18n import TRANSLATIONS, Translator
from sp616e_bridge.logging_store import RingLogStore
from sp616e_bridge.ui.app import SP616EApp
from sp616e_bridge.ui.tab_ambient import CLASSIC_PRESETS, KELVIN_PRESETS, hex_to_rgb


class _FakeSerial:
    def __init__(self, *, fail_on_write: Exception | None = None) -> None:
        self.is_open = True
        self.closed = False
        self.out_waiting = 0
        self.written: list[bytes] = []
        self.fail_on_write = fail_on_write

    def reset_input_buffer(self) -> None:
        pass

    def reset_output_buffer(self) -> None:
        pass

    def write(self, data: bytes) -> int:
        if self.fail_on_write is not None:
            raise self.fail_on_write
        self.written.append(bytes(data))
        return len(data)

    def close(self) -> None:
        self.is_open = False
        self.closed = True


class _FakeUdp:
    def __init__(self) -> None:
        self.queue: deque[bytes] = deque()

    def push(self, data: bytes) -> None:
        self.queue.append(data)

    def recvfrom(self, _buf: int) -> tuple[bytes, tuple[str, int]]:
        if not self.queue:
            raise BlockingIOError("empty")
        return self.queue.popleft(), ("127.0.0.1", 5568)

    def close(self) -> None:
        pass


def _wait_until(pred: Any, timeout: float = 2.5) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if pred():
            return True
        time.sleep(0.01)
    return False


def test_ambient_config_validation_and_backward_compatibility() -> None:
    # Backward compatibility: legacy v1 dict without "ambient" still validates cleanly
    legacy = get_default_config_dict()
    legacy.pop("ambient")
    cfg = validate_config_dict(legacy)
    assert cfg.ambient == AmbientConfig(hex_color="#FFB46B", brightness=75)

    # Lowercase hex normalizes to uppercase
    data = get_default_config_dict()
    data["ambient"] = {"hex_color": " #ff7e18 ", "brightness": 60}
    cfg2 = validate_config_dict(data)
    assert cfg2.ambient == AmbientConfig(hex_color="#FF7E18", brightness=60)

    # Rejects bad hex, out-of-range brightness, unknown ambient key
    for bad_hex in ("FFB46B", "#FFF", "#GGGGGG", ""):
        bad = get_default_config_dict()
        bad["ambient"] = {"hex_color": bad_hex, "brightness": 50}
        with pytest.raises(ConfigValidationError):
            validate_config_dict(bad)

    for bad_bright in (0, 4, 101, True):
        bad = get_default_config_dict()
        bad["ambient"] = {"hex_color": "#FFB46B", "brightness": bad_bright}
        with pytest.raises(ConfigValidationError):
            validate_config_dict(bad)

    bad_extra = get_default_config_dict()
    bad_extra["ambient"]["extra"] = 1
    with pytest.raises(ConfigValidationError):
        validate_config_dict(bad_extra)


def test_kelvin_and_classic_presets_formatting() -> None:
    kelvin_re = re.compile(r"\(\d{4}K\)$")
    for key, hex_code in KELVIN_PRESETS:
        assert HEX_COLOR_PATTERN.fullmatch(hex_code)
        for lang in ("tr", "en"):
            label = TRANSLATIONS[lang][key]
            assert kelvin_re.search(label), f"Missing (XXXXK) in {lang}.{key}: {label}"

    for key, hex_code in CLASSIC_PRESETS:
        assert HEX_COLOR_PATTERN.fullmatch(hex_code)
        for lang in ("tr", "en"):
            assert TRANSLATIONS[lang][key].strip()


def test_engine_persistent_static_color_keepalive_blackout_and_resume() -> None:
    fake_sock = _FakeUdp()
    fake_serial = _FakeSerial()
    cfg = AppConfig(
        network=NetworkConfig(udp_ip="127.0.0.1", udp_port=5568),
        serial=SerialConfig(com_port="COM5", baud_rate=115200),
        protocol=ProtocolConfig(led_count=2, color_order="PASSTHROUGH"),
        timing=TimingConfig(idle_timeout=2.0, keepalive_interval=0.2, reconnect_interval=0.5),
        behavior=BehaviorConfig(blackout_on_exit=False, high_priority=False, language="tr"),
    )
    logs = RingLogStore()
    engine = BridgeEngine(
        cfg,
        logs,
        socket_factory=lambda _n: fake_sock,
        serial_factory=lambda _s: fake_serial,
        wait_readable_fn=lambda s, _t: bool(s.queue) or (time.sleep(0.01) is not None),
    )

    try:
        engine.start()
        assert _wait_until(lambda: engine.get_stats().serial_connected is True)

        # Lock to red at 50% brightness -> GRB [0, 128, 0]
        engine.set_static_color(255, 0, 0, brightness_pct=50)
        assert _wait_until(
            lambda: engine.get_stats().static_mode_active is True and len(fake_serial.written) >= 1
        )
        expected_red = bytes([0, 128, 0, 0, 128, 0, 255])
        assert fake_serial.written[0] == expected_red

        # Push live UDP frames -> must NOT overwrite static color; keep-alive refreshes static color
        fake_sock.push(bytes([1, 2, 3] * 2))
        assert _wait_until(lambda: len(fake_serial.written) >= 2)
        assert fake_serial.written[-1] == expected_red

        # Persistent static blackout
        engine.set_static_blackout()
        assert _wait_until(lambda: engine.get_stats().static_rgb == (0, 0, 0))
        assert fake_serial.written[-1] == (b"\x00" * 6) + b"\xff"

        # Resume live Hyperion UDP streaming
        engine.clear_test_mode()
        assert _wait_until(lambda: engine.get_stats().static_mode_active is False)
        fake_sock.push(bytes([10, 20, 30] * 2))
        assert _wait_until(
            lambda: fake_serial.written[-1] == bytes([10, 20, 30, 10, 20, 30, 255])
        )
    finally:
        engine.stop()


def test_app_ambient_tab_preset_and_custom_hex(tmp_path: Path) -> None:
    cfg_mgr = ConfigManager(tmp_path / "config.json")
    cfg, _ = cfg_mgr.load()
    logs = RingLogStore()
    translator = Translator("tr")
    fake_serial = _FakeSerial()
    fake_sock = _FakeUdp()

    engine = BridgeEngine(
        cfg,
        logs,
        socket_factory=lambda _n: fake_sock,
        serial_factory=lambda _s: fake_serial,
        wait_readable_fn=lambda s, _t: bool(s.queue) or (time.sleep(0.01) is not None),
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
        app.select_tab("ambient")
        app.tab_ambient.select_preset("#FF7E18")  # Kehribar (1800K)
        assert _wait_until(lambda: engine.get_stats().static_mode_active is True)

        reloaded, _ = cfg_mgr.load()
        assert reloaded.ambient.hex_color == "#FF7E18"

        # Invalid hex must fail cleanly without changing saved hex
        app.tab_ambient._hex_var.set("ZZZZZZ")
        assert app.tab_ambient.apply_hex_input() is False
        reloaded2, _ = cfg_mgr.load()
        assert reloaded2.ambient.hex_color == "#FF7E18"

        # Valid custom hex updates config and engine static_rgb
        app.tab_ambient._hex_var.set("#00dcc8")
        assert app.tab_ambient.apply_hex_input() is True
        expected_rgb = hex_to_rgb("#00DCC8")
        assert _wait_until(
            lambda: engine.get_stats().static_rgb is not None
            and engine.get_stats().static_rgb[2] > 0
        )
        assert expected_rgb == (0, 220, 200)

        app.resume_live_stream()
        assert _wait_until(lambda: engine.get_stats().static_mode_active is False)
    finally:
        app.request_quit()


def test_static_color_applies_ws2812b_gamma_correction() -> None:
    fake_sock = _FakeUdp()
    fake_serial = _FakeSerial()
    cfg = AppConfig(
        network=NetworkConfig(udp_ip="127.0.0.1", udp_port=5568),
        serial=SerialConfig(com_port="COM5", baud_rate=115200),
        protocol=ProtocolConfig(led_count=1, color_order="PASSTHROUGH"),
        timing=TimingConfig(idle_timeout=2.0, keepalive_interval=0.2, reconnect_interval=0.5),
        behavior=BehaviorConfig(blackout_on_exit=False, high_priority=False, language="tr"),
    )
    logs = RingLogStore()
    engine = BridgeEngine(
        cfg,
        logs,
        socket_factory=lambda _n: fake_sock,
        serial_factory=lambda _s: fake_serial,
        wait_readable_fn=lambda s, _t: bool(s.queue) or (time.sleep(0.01) is not None),
    )

    try:
        engine.start()
        assert _wait_until(lambda: engine.get_stats().serial_connected is True)

        # Sıcak Beyaz (2700K) #FFB46B = (255, 180, 107) -> Gamma 2.2 -> (255, 119, 38)
        engine.set_static_color(255, 180, 107, brightness_pct=100)
        assert _wait_until(lambda: engine.get_stats().static_rgb == (255, 119, 38))

        # Kehribar (1800K) #FF7E18 = (255, 126, 24) -> Gamma 2.2 -> (255, 54, 1)
        engine.set_static_color(255, 126, 24, brightness_pct=100)
        assert _wait_until(lambda: engine.get_stats().static_rgb == (255, 54, 1))
    finally:
        engine.stop()


def test_static_mode_reconnect_closes_port_on_initial_write_error_and_recovers() -> None:
    fake_sock = _FakeUdp()
    ports: list[_FakeSerial] = []
    attempt = 0

    def serial_factory(_cfg: SerialConfig) -> _FakeSerial:
        nonlocal attempt
        attempt += 1
        if attempt == 1:
            fs = _FakeSerial()
        elif attempt == 2:
            fs = _FakeSerial(
                fail_on_write=serial.SerialException("write failed immediately on open")
            )
        else:
            fs = _FakeSerial()
        ports.append(fs)
        return fs

    cfg = AppConfig(
        network=NetworkConfig(udp_ip="127.0.0.1", udp_port=5568),
        serial=SerialConfig(com_port="COM5", baud_rate=115200),
        protocol=ProtocolConfig(led_count=1, color_order="PASSTHROUGH"),
        timing=TimingConfig(idle_timeout=2.0, keepalive_interval=0.2, reconnect_interval=0.5),
        behavior=BehaviorConfig(blackout_on_exit=False, high_priority=False, language="tr"),
    )
    logs = RingLogStore()
    engine = BridgeEngine(
        cfg,
        logs,
        socket_factory=lambda _n: fake_sock,
        serial_factory=serial_factory,
        wait_readable_fn=lambda s, _t: bool(s.queue) or (time.sleep(0.01) is not None),
    )

    try:
        engine.start()
        assert _wait_until(lambda: len(ports) == 1 and engine.get_stats().serial_connected is True)

        engine.set_static_color(255, 0, 0, brightness_pct=100)
        assert _wait_until(lambda: len(ports[0].written) >= 1)

        # Trigger disconnect during static keep-alive write on port 1
        ports[0].fail_on_write = serial.SerialException("unplugged")
        assert _wait_until(lambda: ports[0].closed is True, timeout=2.0)

        # Attempt 2 opens port 2, fails immediately on initial static write -> must close port 2
        assert _wait_until(lambda: len(ports) >= 2 and ports[1].closed is True, timeout=2.5)
        stats_after_fail = engine.get_stats()
        assert stats_after_fail.state == EngineState.SERIAL_ERROR or (
            len(ports) >= 3 and stats_after_fail.serial_connected is True
        )

        # Attempt 3 succeeds and restores static red frame cleanly
        assert _wait_until(
            lambda: len(ports) >= 3 and len(ports[2].written) >= 1,
            timeout=3.0,
        )
        assert ports[2].written[0] == bytes([0, 254, 0, 255])
        assert engine.get_stats().serial_connected is True
    finally:
        engine.stop()
