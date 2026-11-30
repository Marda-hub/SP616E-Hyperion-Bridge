"""Unit tests for AmbiLedEncoder, brightness scaling, clamping, and channel reordering."""

from __future__ import annotations

import pytest

from sp616e_bridge.config import ProtocolConfig
from sp616e_bridge.protocol import AmbiLedEncoder, build_transform_table


def test_default_clamp_table_matches_ambiled_spec() -> None:
    table = build_transform_table(brightness_limit=100, terminator_byte=255, clamp_target=254)
    assert len(table) == 256
    assert table[0] == 0
    assert table[254] == 254
    assert table[255] == 254


def test_brightness_scaling_and_terminator_clamping() -> None:
    # At 50% brightness, 255 -> 128, 254 -> 127; set terminator=128 -> 127
    table = build_transform_table(brightness_limit=50, terminator_byte=128, clamp_target=127)
    assert table[255] == 127
    assert table[254] == 127
    assert table[100] == 50


def test_default_sp616e_110_led_frame_encoding() -> None:
    encoder = AmbiLedEncoder.from_config(ProtocolConfig())
    assert encoder.expected_payload_bytes == 330
    assert encoder.frame_bytes == 331

    raw = bytes([255, 0, 128] * 110)
    frame = encoder.encode_payload(raw)
    assert len(frame) == 331
    assert frame[-1] == 255
    # Payload must never contain terminator 255
    assert 255 not in frame[:-1]
    assert frame[:3] == bytes([254, 0, 128])


@pytest.mark.parametrize(
    ("order", "expected_triplet"),
    [
        ("PASSTHROUGH", bytes([10, 20, 30])),
        ("RGB", bytes([10, 20, 30])),
        ("GRB", bytes([20, 10, 30])),
        ("BGR", bytes([30, 20, 10])),
        ("BRG", bytes([30, 10, 20])),
        ("RBG", bytes([10, 30, 20])),
        ("GBR", bytes([20, 30, 10])),
    ],
)
def test_all_color_orders(order: str, expected_triplet: bytes) -> None:
    encoder = AmbiLedEncoder(led_count=2, color_order=order)
    raw = bytes([10, 20, 30, 10, 20, 30])
    frame = encoder.encode_payload(raw)
    assert frame[:3] == expected_triplet
    assert frame[3:6] == expected_triplet
    assert frame[-1] == 255


def test_header_bytes_and_black_frame_with_zero_terminator() -> None:
    encoder = AmbiLedEncoder(
        led_count=3,
        terminator_byte=0,
        clamp_target=1,
        header_bytes="416461",
    )
    assert encoder.frame_bytes == 3 + 9 + 1
    black = encoder.build_black_frame()
    assert black[:3] == b"Ada"
    assert black[-1] == 0
    # Payload bytes must be clamped from 0 to 1 because terminator is 0
    assert black[3:-1] == b"\x01" * 9


def test_solid_test_frames_respect_brightness_and_passthrough_grb() -> None:
    # In PASSTHROUGH, SP616E native order is GRB
    encoder_pt = AmbiLedEncoder(led_count=2, color_order="PASSTHROUGH", brightness_limit=50)
    red_pt = encoder_pt.build_solid_frame(255, 0, 0)
    # 50% of 255 = 128, GRB -> [0, 128, 0]
    assert red_pt[:-1] == bytes([0, 128, 0, 0, 128, 0])
    assert red_pt[-1] == 255

    # In explicit BGR order, input RGB (255, 100, 0) -> wire BGR [0, 100, 254]
    encoder_bgr = AmbiLedEncoder(led_count=1, color_order="BGR", brightness_limit=100)
    frame_bgr = encoder_bgr.build_solid_frame(255, 100, 0)
    assert frame_bgr == bytes([0, 100, 254, 255])


def test_encode_payload_rejects_wrong_length() -> None:
    encoder = AmbiLedEncoder(led_count=110)
    with pytest.raises(ValueError):
        encoder.encode_payload(b"\x00" * 360)
