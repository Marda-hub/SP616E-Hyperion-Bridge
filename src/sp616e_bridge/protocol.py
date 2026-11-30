"""AmbiLed protocol encoder with single-pass brightness scaling and byte clamping."""

from __future__ import annotations

from .config import ALLOWED_COLOR_ORDERS, ProtocolConfig

# Indices inside each incoming RGB triplet (0=R, 1=G, 2=B) mapped to wire positions.
_ORDER_CHANNEL_INDICES: dict[str, tuple[int, int, int]] = {
    "RGB": (0, 1, 2),
    "GRB": (1, 0, 2),
    "BGR": (2, 1, 0),
    "BRG": (2, 0, 1),
    "RBG": (0, 2, 1),
    "GBR": (1, 2, 0),
}


def build_transform_table(
    brightness_limit: int = 100,
    terminator_byte: int = 255,
    clamp_target: int = 254,
) -> bytes:
    """Build a 256-byte lookup table combining brightness scaling and terminator clamping."""
    if not (10 <= brightness_limit <= 100):
        raise ValueError("brightness_limit must be between 10 and 100")
    if not (0 <= terminator_byte <= 255):
        raise ValueError("terminator_byte must be between 0 and 255")
    if not (0 <= clamp_target <= 255):
        raise ValueError("clamp_target must be between 0 and 255")
    if clamp_target == terminator_byte:
        raise ValueError("clamp_target must differ from terminator_byte")

    table = bytearray(256)
    scale = brightness_limit / 100.0
    for idx in range(256):
        scaled = int(round(idx * scale))
        if scaled < 0:
            scaled = 0
        elif scaled > 255:
            scaled = 255
        if scaled == terminator_byte:
            scaled = clamp_target
        table[idx] = scaled
    return bytes(table)


class AmbiLedEncoder:
    """Encodes raw LED payloads into SP616E AmbiLed serial frames."""

    def __init__(
        self,
        led_count: int = 110,
        color_order: str = "PASSTHROUGH",
        brightness_limit: int = 100,
        terminator_byte: int = 255,
        clamp_target: int = 254,
        header_bytes: str = "",
    ) -> None:
        if not (1 <= led_count <= 512):
            raise ValueError("led_count must be between 1 and 512")
        normalized_order = color_order.strip().upper()
        if normalized_order not in ALLOWED_COLOR_ORDERS:
            raise ValueError(f"Unsupported color_order: {color_order}")

        self._led_count = led_count
        self._color_order = normalized_order
        self._brightness_limit = brightness_limit
        self._terminator_byte = terminator_byte
        self._clamp_target = clamp_target
        self._header = bytes.fromhex(header_bytes) if header_bytes else b""
        self._terminator = bytes((terminator_byte,))
        self._transform_table = build_transform_table(
            brightness_limit=brightness_limit,
            terminator_byte=terminator_byte,
            clamp_target=clamp_target,
        )
        self._expected_payload_bytes = led_count * 3
        self._reorder_indices = _ORDER_CHANNEL_INDICES.get(normalized_order)
        self._black_frame = self._create_black_frame()

    @classmethod
    def from_config(cls, cfg: ProtocolConfig) -> AmbiLedEncoder:
        """Instantiate an encoder directly from a validated ProtocolConfig."""
        return cls(
            led_count=cfg.led_count,
            color_order=cfg.color_order,
            brightness_limit=cfg.brightness_limit,
            terminator_byte=cfg.terminator_byte,
            clamp_target=cfg.clamp_target,
            header_bytes=cfg.header_bytes,
        )

    @property
    def led_count(self) -> int:
        return self._led_count

    @property
    def color_order(self) -> str:
        return self._color_order

    @property
    def brightness_limit(self) -> int:
        return self._brightness_limit

    @property
    def terminator_byte(self) -> int:
        return self._terminator_byte

    @property
    def clamp_target(self) -> int:
        return self._clamp_target

    @property
    def header(self) -> bytes:
        return self._header

    @property
    def terminator(self) -> bytes:
        return self._terminator

    @property
    def transform_table(self) -> bytes:
        return self._transform_table

    @property
    def expected_payload_bytes(self) -> int:
        return self._expected_payload_bytes

    @property
    def frame_bytes(self) -> int:
        """Total serialized serial frame length in bytes."""
        return len(self._header) + self._expected_payload_bytes + 1

    def _create_black_frame(self) -> bytes:
        zero_payload = (b"\x00" * self._expected_payload_bytes).translate(
            self._transform_table
        )
        return self._header + zero_payload + self._terminator

    def encode_payload(self, raw_data: bytes | bytearray) -> bytes:
        """Encode a raw UDP payload (led_count * 3 bytes) into an AmbiLed frame."""
        if len(raw_data) != self._expected_payload_bytes:
            raise ValueError(
                f"Payload length mismatch: got {len(raw_data)} bytes, "
                f"expected {self._expected_payload_bytes} bytes"
            )

        if self._reorder_indices is None or self._color_order == "RGB":
            encoded = bytes(raw_data).translate(self._transform_table)
        else:
            i0, i1, i2 = self._reorder_indices
            reordered = bytearray(self._expected_payload_bytes)
            reordered[0::3] = raw_data[i0::3]
            reordered[1::3] = raw_data[i1::3]
            reordered[2::3] = raw_data[i2::3]
            encoded = bytes(reordered).translate(self._transform_table)

        return self._header + encoded + self._terminator

    def build_black_frame(self) -> bytes:
        """Return the precomputed blackout frame (all LEDs off)."""
        return self._black_frame

    def build_solid_frame(self, r: int, g: int, b: int) -> bytes:
        """Build a solid-color hardware test frame respecting brightness & clamping."""
        for name, val in (("r", r), ("g", g), ("b", b)):
            if isinstance(val, bool) or not isinstance(val, int) or not (0 <= val <= 255):
                raise ValueError(f"{name} must be an integer between 0 and 255")

        if self._color_order == "PASSTHROUGH":
            # SP616E native hardware channel order is GRB.
            wire_payload = bytes((g, r, b)) * self._led_count
            encoded = wire_payload.translate(self._transform_table)
            return self._header + encoded + self._terminator

        rgb_payload = bytes((r, g, b)) * self._led_count
        return self.encode_payload(rgb_payload)
