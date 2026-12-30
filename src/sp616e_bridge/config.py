"""Strict schema validation, atomic persistence, and recovery for SP616E Bridge config."""

from __future__ import annotations

import copy
import json
import math
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import APP_SLUG, SCHEMA_VERSION

MAX_CONFIG_BYTES: int = 16_384
LOCKED_UDP_IP: str = "127.0.0.1"
COM_PORT_PATTERN: re.Pattern[str] = re.compile(r"^COM([1-9][0-9]{0,2})$")
HEADER_HEX_PATTERN: re.Pattern[str] = re.compile(r"^([0-9A-Fa-f]{2}){0,16}$")
HEX_COLOR_PATTERN: re.Pattern[str] = re.compile(r"^#[0-9A-Fa-f]{6}$")

ALLOWED_BAUD_RATES: frozenset[int] = frozenset(
    {9600, 19200, 38400, 57600, 115200, 230400, 460800, 500000, 921600}
)
ALLOWED_COLOR_ORDERS: tuple[str, ...] = (
    "PASSTHROUGH",
    "RGB",
    "GRB",
    "BGR",
    "BRG",
    "RBG",
    "GBR",
)
ALLOWED_LANGUAGES: tuple[str, ...] = ("tr", "en")

_ROOT_KEYS: frozenset[str] = frozenset(
    {"schema_version", "network", "serial", "protocol", "timing", "behavior"}
)
_OPTIONAL_ROOT_KEYS: frozenset[str] = frozenset({"ambient"})
_AMBIENT_KEYS: frozenset[str] = frozenset({"hex_color", "brightness"})
_NETWORK_KEYS: frozenset[str] = frozenset({"udp_ip", "udp_port"})
_SERIAL_KEYS: frozenset[str] = frozenset({"com_port", "baud_rate"})
_PROTOCOL_KEYS: frozenset[str] = frozenset(
    {
        "led_count",
        "color_order",
        "brightness_limit",
        "terminator_byte",
        "clamp_target",
        "header_bytes",
    }
)
_TIMING_KEYS: frozenset[str] = frozenset(
    {"idle_timeout", "keepalive_interval", "reconnect_interval"}
)
_BEHAVIOR_KEYS: frozenset[str] = frozenset(
    {
        "auto_connect",
        "minimize_to_tray",
        "start_with_windows",
        "blackout_on_exit",
        "high_priority",
        "language",
    }
)


class ConfigValidationError(ValueError):
    """Raised when configuration JSON or schema validation fails."""

    def __init__(self, field: str, reason: str) -> None:
        self.field = field
        self.reason = reason
        super().__init__(f"{field}: {reason}")


@dataclass(frozen=True)
class NetworkConfig:
    """Network listening settings (strictly locked to loopback)."""

    udp_ip: str = LOCKED_UDP_IP
    udp_port: int = 5568


@dataclass(frozen=True)
class SerialConfig:
    """USB serial port settings."""

    com_port: str = "COM5"
    baud_rate: int = 115200


@dataclass(frozen=True)
class ProtocolConfig:
    """AmbiLed protocol framing and color transformation settings."""

    led_count: int = 110
    color_order: str = "PASSTHROUGH"
    brightness_limit: int = 100
    terminator_byte: int = 255
    clamp_target: int = 254
    header_bytes: str = ""


@dataclass(frozen=True)
class TimingConfig:
    """Engine timing and watchdog thresholds in seconds."""

    idle_timeout: float = 3.0
    keepalive_interval: float = 1.0
    reconnect_interval: float = 2.0


@dataclass(frozen=True)
class BehaviorConfig:
    """Application UX and process behavior flags."""

    auto_connect: bool = True
    minimize_to_tray: bool = True
    start_with_windows: bool = False
    blackout_on_exit: bool = True
    high_priority: bool = True
    language: str = "tr"


@dataclass(frozen=True)
class AmbientConfig:
    """Saved static ambient lighting color and brightness preference."""

    hex_color: str = "#FFB46B"
    brightness: int = 75


@dataclass(frozen=True)
class AppConfig:
    """Root validated application configuration."""

    schema_version: int = SCHEMA_VERSION
    network: NetworkConfig = NetworkConfig()
    serial: SerialConfig = SerialConfig()
    protocol: ProtocolConfig = ProtocolConfig()
    timing: TimingConfig = TimingConfig()
    behavior: BehaviorConfig = BehaviorConfig()
    ambient: AmbientConfig = AmbientConfig()

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "schema_version": self.schema_version,
            "network": {
                "udp_ip": self.network.udp_ip,
                "udp_port": self.network.udp_port,
            },
            "serial": {
                "com_port": self.serial.com_port,
                "baud_rate": self.serial.baud_rate,
            },
            "protocol": {
                "led_count": self.protocol.led_count,
                "color_order": self.protocol.color_order,
                "brightness_limit": self.protocol.brightness_limit,
                "terminator_byte": self.protocol.terminator_byte,
                "clamp_target": self.protocol.clamp_target,
                "header_bytes": self.protocol.header_bytes,
            },
            "timing": {
                "idle_timeout": self.timing.idle_timeout,
                "keepalive_interval": self.timing.keepalive_interval,
                "reconnect_interval": self.timing.reconnect_interval,
            },
            "behavior": {
                "auto_connect": self.behavior.auto_connect,
                "minimize_to_tray": self.behavior.minimize_to_tray,
                "start_with_windows": self.behavior.start_with_windows,
                "blackout_on_exit": self.behavior.blackout_on_exit,
                "high_priority": self.behavior.high_priority,
                "language": self.behavior.language,
            },
            "ambient": {
                "hex_color": self.ambient.hex_color,
                "brightness": self.ambient.brightness,
            },
        }

    def to_json(self, indent: int = 2) -> str:
        """Serialize configuration to formatted UTF-8 JSON."""
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False) + "\n"


def get_default_config() -> AppConfig:
    """Return the factory-default SP616E configuration."""
    return AppConfig()


def get_default_config_dict() -> dict[str, Any]:
    """Return a fresh copy of the factory-default configuration dictionary."""
    return copy.deepcopy(get_default_config().to_dict())


def get_default_config_path() -> Path:
    """Return %APPDATA%\\SP616EBridge\\config.json without requiring admin rights."""
    appdata = os.environ.get("APPDATA")
    if appdata:
        base_dir = Path(appdata)
    else:
        base_dir = Path.home() / "AppData" / "Roaming"
    return base_dir / APP_SLUG / "config.json"


def _require_dict_keys(
    obj: Any,
    expected_keys: frozenset[str],
    section_name: str,
    optional_keys: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    if not isinstance(obj, dict):
        raise ConfigValidationError(section_name, "must be a JSON object")
    actual_keys = set(obj.keys())
    unknown = sorted(actual_keys - (expected_keys | optional_keys))
    if unknown:
        raise ConfigValidationError(
            section_name, f"unknown key(s) not allowed: {', '.join(unknown)}"
        )
    missing = sorted(expected_keys - actual_keys)
    if missing:
        raise ConfigValidationError(
            section_name, f"missing required key(s): {', '.join(missing)}"
        )
    return obj


def _require_strict_int(value: Any, field: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigValidationError(field, "must be an integer")
    if value < minimum or value > maximum:
        raise ConfigValidationError(field, f"must be between {minimum} and {maximum}")
    return value


def _require_strict_float(
    value: Any, field: str, minimum: float, maximum: float
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigValidationError(field, "must be a finite number")
    num = float(value)
    if not math.isfinite(num):
        raise ConfigValidationError(field, "must be a finite number")
    if num < minimum or num > maximum:
        raise ConfigValidationError(field, f"must be between {minimum} and {maximum}")
    return round(num, 3)


def _require_strict_bool(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigValidationError(field, "must be a boolean (true/false)")
    return value


def _require_str(value: Any, field: str) -> str:
    if not isinstance(value, str):
        raise ConfigValidationError(field, "must be a string")
    return value


def _reject_json_constant(value: str) -> Any:
    raise ConfigValidationError("json", f"non-finite constant '{value}' is not allowed")


def validate_config_dict(raw: Any) -> AppConfig:
    """Strictly validate a parsed dictionary against the SP616E Bridge schema."""
    root = _require_dict_keys(raw, _ROOT_KEYS, "root", _OPTIONAL_ROOT_KEYS)

    schema_ver = root["schema_version"]
    if isinstance(schema_ver, bool) or not isinstance(schema_ver, int):
        raise ConfigValidationError("schema_version", "must be an integer")
    if schema_ver != SCHEMA_VERSION:
        raise ConfigValidationError(
            "schema_version", f"must equal {SCHEMA_VERSION}"
        )

    net_raw = _require_dict_keys(root["network"], _NETWORK_KEYS, "network")
    udp_ip = _require_str(net_raw["udp_ip"], "network.udp_ip").strip()
    if udp_ip != LOCKED_UDP_IP:
        raise ConfigValidationError(
            "network.udp_ip",
            f"must remain '{LOCKED_UDP_IP}' for strict loopback isolation",
        )
    udp_port = _require_strict_int(net_raw["udp_port"], "network.udp_port", 1024, 65535)

    ser_raw = _require_dict_keys(root["serial"], _SERIAL_KEYS, "serial")
    com_port = _require_str(ser_raw["com_port"], "serial.com_port").strip().upper()
    if not COM_PORT_PATTERN.fullmatch(com_port):
        raise ConfigValidationError(
            "serial.com_port", "must match COM1..COM999 (e.g. COM5)"
        )
    baud_rate = ser_raw["baud_rate"]
    if isinstance(baud_rate, bool) or not isinstance(baud_rate, int):
        raise ConfigValidationError("serial.baud_rate", "must be an integer")
    if baud_rate not in ALLOWED_BAUD_RATES:
        allowed_list = ", ".join(str(b) for b in sorted(ALLOWED_BAUD_RATES))
        raise ConfigValidationError(
            "serial.baud_rate", f"must be one of: {allowed_list}"
        )

    proto_raw = _require_dict_keys(root["protocol"], _PROTOCOL_KEYS, "protocol")
    led_count = _require_strict_int(
        proto_raw["led_count"], "protocol.led_count", 1, 512
    )
    color_order = (
        _require_str(proto_raw["color_order"], "protocol.color_order").strip().upper()
    )
    if color_order not in ALLOWED_COLOR_ORDERS:
        raise ConfigValidationError(
            "protocol.color_order",
            f"must be one of: {', '.join(ALLOWED_COLOR_ORDERS)}",
        )
    brightness_limit = _require_strict_int(
        proto_raw["brightness_limit"], "protocol.brightness_limit", 10, 100
    )
    terminator_byte = _require_strict_int(
        proto_raw["terminator_byte"], "protocol.terminator_byte", 0, 255
    )
    clamp_target = _require_strict_int(
        proto_raw["clamp_target"], "protocol.clamp_target", 0, 255
    )
    if clamp_target == terminator_byte:
        raise ConfigValidationError(
            "protocol.clamp_target",
            "must differ from protocol.terminator_byte to prevent frame corruption",
        )
    header_bytes = (
        _require_str(proto_raw["header_bytes"], "protocol.header_bytes")
        .strip()
        .upper()
    )
    if not HEADER_HEX_PATTERN.fullmatch(header_bytes):
        raise ConfigValidationError(
            "protocol.header_bytes",
            "must be empty or valid even-length hex up to 16 bytes (32 hex chars)",
        )

    timing_raw = _require_dict_keys(root["timing"], _TIMING_KEYS, "timing")
    idle_timeout = _require_strict_float(
        timing_raw["idle_timeout"], "timing.idle_timeout", 0.5, 60.0
    )
    keepalive_interval = _require_strict_float(
        timing_raw["keepalive_interval"], "timing.keepalive_interval", 0.2, 10.0
    )
    reconnect_interval = _require_strict_float(
        timing_raw["reconnect_interval"], "timing.reconnect_interval", 0.5, 30.0
    )

    beh_raw = _require_dict_keys(root["behavior"], _BEHAVIOR_KEYS, "behavior")
    auto_connect = _require_strict_bool(
        beh_raw["auto_connect"], "behavior.auto_connect"
    )
    minimize_to_tray = _require_strict_bool(
        beh_raw["minimize_to_tray"], "behavior.minimize_to_tray"
    )
    start_with_windows = _require_strict_bool(
        beh_raw["start_with_windows"], "behavior.start_with_windows"
    )
    blackout_on_exit = _require_strict_bool(
        beh_raw["blackout_on_exit"], "behavior.blackout_on_exit"
    )
    high_priority = _require_strict_bool(
        beh_raw["high_priority"], "behavior.high_priority"
    )
    language = _require_str(beh_raw["language"], "behavior.language").strip().lower()
    if language not in ALLOWED_LANGUAGES:
        raise ConfigValidationError(
            "behavior.language",
            f"must be one of: {', '.join(ALLOWED_LANGUAGES)}",
        )

    ambient_cfg = AmbientConfig()
    if "ambient" in root:
        amb_raw = _require_dict_keys(root["ambient"], _AMBIENT_KEYS, "ambient")
        hex_color = _require_str(amb_raw["hex_color"], "ambient.hex_color").strip().upper()
        if not HEX_COLOR_PATTERN.fullmatch(hex_color):
            raise ConfigValidationError(
                "ambient.hex_color", "must match #RRGGBB hex format (e.g. #FFB46B)"
            )
        amb_brightness = _require_strict_int(
            amb_raw["brightness"], "ambient.brightness", 5, 100
        )
        ambient_cfg = AmbientConfig(hex_color=hex_color, brightness=amb_brightness)

    return AppConfig(
        schema_version=schema_ver,
        network=NetworkConfig(udp_ip=udp_ip, udp_port=udp_port),
        serial=SerialConfig(com_port=com_port, baud_rate=baud_rate),
        protocol=ProtocolConfig(
            led_count=led_count,
            color_order=color_order,
            brightness_limit=brightness_limit,
            terminator_byte=terminator_byte,
            clamp_target=clamp_target,
            header_bytes=header_bytes,
        ),
        timing=TimingConfig(
            idle_timeout=idle_timeout,
            keepalive_interval=keepalive_interval,
            reconnect_interval=reconnect_interval,
        ),
        behavior=BehaviorConfig(
            auto_connect=auto_connect,
            minimize_to_tray=minimize_to_tray,
            start_with_windows=start_with_windows,
            blackout_on_exit=blackout_on_exit,
            high_priority=high_priority,
            language=language,
        ),
        ambient=ambient_cfg,
    )


def parse_and_validate_json(raw_text: str) -> AppConfig:
    """Parse JSON text safely within size limits and validate against the schema."""
    if not isinstance(raw_text, str):
        raise ConfigValidationError("json", "configuration text must be a string")
    encoded_size = len(raw_text.encode("utf-8"))
    if encoded_size > MAX_CONFIG_BYTES:
        raise ConfigValidationError(
            "json",
            f"configuration exceeds maximum size of {MAX_CONFIG_BYTES} bytes",
        )
    try:
        parsed = json.loads(raw_text, parse_constant=_reject_json_constant)
    except ConfigValidationError:
        raise
    except RecursionError as exc:
        raise ConfigValidationError(
            "json", "nesting depth exceeds safe limit"
        ) from exc
    except json.JSONDecodeError as exc:
        raise ConfigValidationError(
            "json", f"syntax error at line {exc.lineno}, column {exc.colno}: {exc.msg}"
        ) from exc
    return validate_config_dict(parsed)


class ConfigManager:
    """Manages loading, atomic saving, backup recovery, and resetting of config.json."""

    def __init__(self, config_path: Path | None = None) -> None:
        self._path: Path = config_path if config_path is not None else get_default_config_path()

    @property
    def path(self) -> Path:
        """Return the active configuration file path."""
        return self._path

    def _atomic_write_text(self, content: str) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if self._path.is_symlink():
            raise ConfigValidationError(
                "path", "refusing to overwrite symlink configuration path"
            )
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                newline="\n",
                dir=self._path.parent,
                prefix=f".{self._path.name}.",
                suffix=".tmp",
                delete=False,
            ) as fh:
                tmp_path = Path(fh.name)
                fh.write(content)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_path, self._path)
            tmp_path = None
        finally:
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass

    def _backup_corrupt_file(self) -> Path:
        backup_path = self._path.with_name(f"{self._path.name}.corrupt.bak")
        os.replace(self._path, backup_path)
        return backup_path

    def load_language_readonly(self, default: str = "tr") -> str:
        """Read only behavior.language without ever modifying or backing up files."""
        fallback = default if default in ALLOWED_LANGUAGES else "tr"
        try:
            if self._path.is_symlink() or not self._path.is_file():
                return fallback
            with open(self._path, "rb") as fh:
                raw_bytes = fh.read(MAX_CONFIG_BYTES + 1)
            if len(raw_bytes) > MAX_CONFIG_BYTES:
                return fallback
            config = parse_and_validate_json(raw_bytes.decode("utf-8"))
            return config.behavior.language
        except (OSError, UnicodeDecodeError, ConfigValidationError):
            return fallback

    def load(self) -> tuple[AppConfig, str | None]:
        """Load config.json, creating defaults or backing up corrupt files if needed."""
        if not self._path.exists() and not self._path.is_symlink():
            default_cfg = get_default_config()
            try:
                self.save(default_cfg)
            except (OSError, ConfigValidationError) as exc:
                return (
                    default_cfg,
                    f"Could not write initial configuration; using defaults in memory: {exc}",
                )
            return default_cfg, None

        try:
            if self._path.is_symlink():
                raise ConfigValidationError(
                    "path", "symlink configuration file is not allowed"
                )
            with open(self._path, "rb") as fh:
                raw_bytes = fh.read(MAX_CONFIG_BYTES + 1)
            if len(raw_bytes) > MAX_CONFIG_BYTES:
                raise ConfigValidationError(
                    "json",
                    f"configuration exceeds maximum size of {MAX_CONFIG_BYTES} bytes",
                )
            raw_text = raw_bytes.decode("utf-8")
            config = parse_and_validate_json(raw_text)
            return config, None
        except (OSError, UnicodeDecodeError, ConfigValidationError) as exc:
            backup_note = ""
            try:
                if self._path.is_symlink():
                    self._path.unlink()
                    backup_note = " (removed unsafe symlink)"
                else:
                    backup_path = self._backup_corrupt_file()
                    backup_note = f" (backed up to {backup_path.name})"
            except OSError:
                pass
            default_cfg = get_default_config()
            try:
                self.save(default_cfg)
            except (OSError, ConfigValidationError):
                pass
            return (
                default_cfg,
                f"Invalid configuration recovered with defaults{backup_note}: {exc}",
            )

    def save(self, config: AppConfig) -> None:
        """Validate and atomically write configuration to disk."""
        validated = validate_config_dict(config.to_dict())
        self._atomic_write_text(validated.to_json(indent=2))

    def save_from_json(self, raw_text: str) -> AppConfig:
        """Parse, strictly validate, and atomically save raw JSON configuration text."""
        config = parse_and_validate_json(raw_text)
        self._atomic_write_text(config.to_json(indent=2))
        return config

    def reset_to_defaults(
        self, preserve_language: bool = True, current_language: str = "tr"
    ) -> AppConfig:
        """Reset configuration file on disk to factory defaults."""
        default_dict = get_default_config_dict()
        if preserve_language and current_language in ALLOWED_LANGUAGES:
            default_dict["behavior"]["language"] = current_language
        config = validate_config_dict(default_dict)
        self.save(config)
        return config
