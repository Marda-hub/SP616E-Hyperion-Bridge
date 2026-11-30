"""Unit tests for strict configuration schema, recovery, logging, serial discovery, and win_utils."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from sp616e_bridge.config import (
    MAX_CONFIG_BYTES,
    ConfigManager,
    ConfigValidationError,
    get_default_config,
    get_default_config_dict,
    parse_and_validate_json,
    validate_config_dict,
)
from sp616e_bridge.logging_store import RingLogStore
from sp616e_bridge.serial_ports import find_preferred_port, list_available_ports
from sp616e_bridge.win_utils import (
    SingleInstanceLock,
    build_startup_command,
)


def test_default_config_validates_cleanly() -> None:
    cfg = get_default_config()
    revalidated = validate_config_dict(cfg.to_dict())
    assert revalidated == cfg
    assert cfg.network.udp_ip == "127.0.0.1"
    assert cfg.network.udp_port == 5568
    assert cfg.serial.com_port == "COM5"
    assert cfg.serial.baud_rate == 115200
    assert cfg.protocol.led_count == 110
    assert cfg.protocol.color_order == "PASSTHROUGH"


@pytest.mark.parametrize("bad_ip", ["0.0.0.0", "", "192.168.1.10", "::1", "localhost"])
def test_rejects_non_loopback_ip(bad_ip: str) -> None:
    data = get_default_config_dict()
    data["network"]["udp_ip"] = bad_ip
    with pytest.raises(ConfigValidationError) as exc_info:
        validate_config_dict(data)
    assert exc_info.value.field == "network.udp_ip"


@pytest.mark.parametrize(
    "bad_port",
    [
        "COM0",
        "COM1000",
        r"\\.\PhysicalDrive0",
        r"..\..\COM5",
        "COM5;calc.exe",
        "/dev/ttyUSB0",
        "",
    ],
)
def test_rejects_unsafe_or_invalid_com_ports(bad_port: str) -> None:
    data = get_default_config_dict()
    data["serial"]["com_port"] = bad_port
    with pytest.raises(ConfigValidationError) as exc_info:
        validate_config_dict(data)
    assert exc_info.value.field == "serial.com_port"


def test_normalizes_lowercase_com_port_and_hex_header() -> None:
    data = get_default_config_dict()
    data["serial"]["com_port"] = " com12 "
    data["protocol"]["header_bytes"] = " 416461 "
    cfg = validate_config_dict(data)
    assert cfg.serial.com_port == "COM12"
    assert cfg.protocol.header_bytes == "416461"


def test_rejects_bool_as_int_or_float() -> None:
    data = get_default_config_dict()
    data["protocol"]["led_count"] = True
    with pytest.raises(ConfigValidationError):
        validate_config_dict(data)

    data = get_default_config_dict()
    data["timing"]["idle_timeout"] = False
    with pytest.raises(ConfigValidationError):
        validate_config_dict(data)


def test_rejects_unknown_keys_at_root_and_section() -> None:
    data = get_default_config_dict()
    data["extra"] = 1
    with pytest.raises(ConfigValidationError) as exc_info:
        validate_config_dict(data)
    assert exc_info.value.field == "root"

    data = get_default_config_dict()
    data["protocol"]["shell_cmd"] = "whoami"
    with pytest.raises(ConfigValidationError) as exc_info:
        validate_config_dict(data)
    assert exc_info.value.field == "protocol"


def test_rejects_clamp_equal_to_terminator() -> None:
    data = get_default_config_dict()
    data["protocol"]["terminator_byte"] = 250
    data["protocol"]["clamp_target"] = 250
    with pytest.raises(ConfigValidationError) as exc_info:
        validate_config_dict(data)
    assert exc_info.value.field == "protocol.clamp_target"


def test_rejects_nan_infinity_and_oversized_json() -> None:
    bad_nan = get_default_config().to_json().replace("3.0", "NaN")
    with pytest.raises(ConfigValidationError):
        parse_and_validate_json(bad_nan)

    oversized = "{}" + (" " * MAX_CONFIG_BYTES)
    with pytest.raises(ConfigValidationError):
        parse_and_validate_json(oversized)


def test_rejects_invalid_baud_and_header_hex() -> None:
    data = get_default_config_dict()
    data["serial"]["baud_rate"] = 12345
    with pytest.raises(ConfigValidationError):
        validate_config_dict(data)

    data = get_default_config_dict()
    data["protocol"]["header_bytes"] = "ABC"  # odd length
    with pytest.raises(ConfigValidationError):
        validate_config_dict(data)


def test_config_manager_creates_saves_and_recovers_corrupt(tmp_path: Path) -> None:
    cfg_path = tmp_path / "SP616EBridge" / "config.json"
    mgr = ConfigManager(cfg_path)

    cfg, warn = mgr.load()
    assert warn is None
    assert cfg_path.exists()
    assert cfg == get_default_config()

    modified = cfg.to_dict()
    modified["serial"]["com_port"] = "COM7"
    modified["protocol"]["brightness_limit"] = 80
    saved = mgr.save_from_json(json.dumps(modified))
    assert saved.serial.com_port == "COM7"
    assert saved.protocol.brightness_limit == 80

    # Simulate file corruption on disk
    cfg_path.write_text("{broken json", encoding="utf-8")
    recovered, warn = mgr.load()
    assert warn is not None
    assert recovered == get_default_config()
    assert cfg_path.with_name("config.json.corrupt.bak").exists()


def test_config_manager_reset_preserves_language(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    mgr = ConfigManager(cfg_path)
    reset_cfg = mgr.reset_to_defaults(preserve_language=True, current_language="en")
    assert reset_cfg.behavior.language == "en"
    assert reset_cfg.serial.com_port == "COM5"


def test_ring_log_store_maxlen_and_rate_limit() -> None:
    store = RingLogStore(maxlen=3)
    assert store.info("one") is True
    assert store.warning("dup", rate_limit_key="k1", min_interval_sec=60.0) is True
    assert store.warning("dup", rate_limit_key="k1", min_interval_sec=60.0) is False
    assert store.error("two") is True
    assert store.info("three") is True

    entries = store.get_entries()
    assert len(entries) == 3
    assert [e.message for e in entries] == ["dup", "two", "three"]
    assert "ERROR" in store.format_all()

    store.clear()
    assert store.get_entries() == []


def test_serial_ports_filters_and_prioritizes_ch340(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_ports = [
        SimpleNamespace(device="COM1", description="Communications Port", vid=None, pid=None),
        SimpleNamespace(device=r"\\.\bad", description="Ignored", vid=None, pid=None),
        SimpleNamespace(
            device="COM5",
            description="USB-SERIAL CH340",
            vid=0x1A86,
            pid=0x7523,
        ),
    ]
    monkeypatch.setattr(
        "sp616e_bridge.serial_ports.list_ports.comports", lambda: fake_ports
    )

    listed = list_available_ports()
    assert [p.device for p in listed] == ["COM5", "COM1"]
    assert listed[0].is_ch340 is True
    assert "CH340" in listed[0].display_label
    assert find_preferred_port("COM3") == "COM5"


def test_win_utils_startup_command_and_mutex() -> None:
    # Not frozen in dev mode -> refuses to create startup registry command
    assert build_startup_command(r"C:\Program Files\SP616E\SP616EBridge.exe", is_frozen=False) is None

    # Frozen .exe -> strictly quoted command
    cmd = build_startup_command(r"C:\Program Files\SP616E\SP616EBridge.exe", is_frozen=True)
    assert cmd == '"C:\\Program Files\\SP616E\\SP616EBridge.exe" --minimized'

    # Rejects quotes/newlines/non-exe
    assert build_startup_command(r'C:\bad"path\app.exe', is_frozen=True) is None
    assert build_startup_command(r"C:\app\script.py", is_frozen=True) is None

    if sys.platform == "win32":
        lock1 = SingleInstanceLock("Local\\SP616EBridge_Test_Unique_Mutex_01")
        lock2 = SingleInstanceLock("Local\\SP616EBridge_Test_Unique_Mutex_01")
        try:
            assert lock1.acquire() is True
            assert lock2.acquire() is False
        finally:
            lock2.release()
            lock1.release()
