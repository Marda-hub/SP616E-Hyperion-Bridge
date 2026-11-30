"""Active COM port enumeration and CH340 USB-serial adapter detection."""

from __future__ import annotations

from dataclasses import dataclass

from serial.tools import list_ports

from .config import COM_PORT_PATTERN

CH340_VID: int = 0x1A86
CH340_PIDS: frozenset[int] = frozenset({0x7523, 0x5523})


@dataclass(frozen=True)
class SerialPortInfo:
    """Validated metadata for an available Windows COM port."""

    device: str
    description: str
    vid: int | None
    pid: int | None
    is_ch340: bool

    @property
    def display_label(self) -> str:
        """Human-readable label for UI dropdown selection."""
        desc = self.description.strip()
        if self.is_ch340 and "CH340" not in desc.upper():
            return f"{self.device} ({desc} - CH340)" if desc else f"{self.device} (CH340)"
        if desc:
            return f"{self.device} ({desc})"
        return self.device


def _com_sort_key(info: SerialPortInfo) -> tuple[int, int, str]:
    match = COM_PORT_PATTERN.fullmatch(info.device)
    port_num = int(match.group(1)) if match else 9999
    return (0 if info.is_ch340 else 1, port_num, info.device)


def list_available_ports() -> list[SerialPortInfo]:
    """Return active COM ports strictly matching COM1..COM999, CH340 prioritized."""
    results: list[SerialPortInfo] = []
    for port in list_ports.comports():
        device = str(getattr(port, "device", "") or "").strip().upper()
        if not COM_PORT_PATTERN.fullmatch(device):
            continue

        description = str(getattr(port, "description", "") or "").strip()
        vid = getattr(port, "vid", None)
        pid = getattr(port, "pid", None)
        is_ch340 = (
            (vid == CH340_VID and pid in CH340_PIDS)
            or ("CH340" in description.upper())
        )
        results.append(
            SerialPortInfo(
                device=device,
                description=description,
                vid=vid,
                pid=pid,
                is_ch340=is_ch340,
            )
        )

    results.sort(key=_com_sort_key)
    return results


def find_preferred_port(preferred: str = "COM5") -> str:
    """Pick CH340 port if present, otherwise keep preferred if valid, else first available."""
    normalized_preferred = preferred.strip().upper()
    ports = list_available_ports()
    if not ports:
        return normalized_preferred if COM_PORT_PATTERN.fullmatch(normalized_preferred) else "COM5"

    for port in ports:
        if port.device == normalized_preferred and port.is_ch340:
            return port.device

    for port in ports:
        if port.is_ch340:
            return port.device

    for port in ports:
        if port.device == normalized_preferred:
            return port.device

    return ports[0].device
