"""Integration and fault-injection tests for BridgeEngine."""

from __future__ import annotations

import socket
import threading
import time
from collections import deque
from dataclasses import replace
from typing import Any

import pytest
import serial

from sp616e_bridge.config import (
    AppConfig,
    BehaviorConfig,
    NetworkConfig,
    ProtocolConfig,
    SerialConfig,
    TimingConfig,
)
from sp616e_bridge.engine import (
    MAX_DRAIN_PACKETS,
    BridgeEngine,
    EngineState,
    _default_serial_factory,
)
from sp616e_bridge.logging_store import RingLogStore
from sp616e_bridge.protocol import AmbiLedEncoder


class FakeSerial:
    """Thread-safe fake serial port capturing writes and simulating errors."""

    def __init__(self, *, out_waiting: int = 0) -> None:
        self.is_open: bool = True
        self.out_waiting: int = out_waiting
        self.written: list[bytes] = []
        self.reset_output_calls: int = 0
        self.reset_input_calls: int = 0
        self.closed: bool = False
        self.fail_on_write: Exception | None = None
        self.fail_on_write_count: int = 0

    def reset_input_buffer(self) -> None:
        self.reset_input_calls += 1

    def reset_output_buffer(self) -> None:
        self.reset_output_calls += 1

    def write(self, data: bytes) -> int:
        if self.fail_on_write is not None:
            if self.fail_on_write_count <= 0:
                raise self.fail_on_write
            self.fail_on_write_count -= 1
        self.written.append(bytes(data))
        return len(data)

    def close(self) -> None:
        self.is_open = False
        self.closed = True


class FakeUdpSocket:
    """In-memory non-blocking UDP socket queue for deterministic engine tests."""

    def __init__(self) -> None:
        self.queue: deque[bytes] = deque()
        self.closed: bool = False

    def push(self, payload: bytes) -> None:
        self.queue.append(payload)

    def recvfrom(self, _bufsize: int) -> tuple[bytes, tuple[str, int]]:
        if not self.queue:
            raise BlockingIOError("no datagram available")
        return self.queue.popleft(), ("127.0.0.1", 5568)

    def close(self) -> None:
        self.closed = True


def _make_test_config(
    *,
    led_count: int = 4,
    udp_port: int = 5568,
    idle_timeout: float = 0.5,
    keepalive_interval: float = 0.2,
    reconnect_interval: float = 0.5,
    blackout_on_exit: bool = True,
) -> AppConfig:
    return AppConfig(
        network=NetworkConfig(udp_ip="127.0.0.1", udp_port=udp_port),
        serial=SerialConfig(com_port="COM5", baud_rate=115200),
        protocol=ProtocolConfig(led_count=led_count, color_order="PASSTHROUGH"),
        timing=TimingConfig(
            idle_timeout=idle_timeout,
            keepalive_interval=keepalive_interval,
            reconnect_interval=reconnect_interval,
        ),
        behavior=BehaviorConfig(
            auto_connect=True,
            minimize_to_tray=True,
            start_with_windows=False,
            blackout_on_exit=blackout_on_exit,
            high_priority=False,
            language="en",
        ),
    )


def _wait_until(predicate: Any, timeout: float = 2.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def test_default_serial_factory_clears_dtr_rts_before_open(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[tuple[str, Any]] = []

    class SpySerial:
        def __init__(self) -> None:
            self._dtr = True
            self._rts = True
            self.port = ""
            self.baudrate = 0
            self.bytesize = 8
            self.parity = "N"
            self.stopbits = 1
            self.timeout = 0
            self.write_timeout = 0
            self.xonxoff = False
            self.rtscts = False
            self.dsrdtr = False

        @property
        def dtr(self) -> bool:
            return self._dtr

        @dtr.setter
        def dtr(self, value: bool) -> None:
            self._dtr = value
            events.append(("dtr", value))

        @property
        def rts(self) -> bool:
            return self._rts

        @rts.setter
        def rts(self, value: bool) -> None:
            self._rts = value
            events.append(("rts", value))

        def open(self) -> None:
            events.append(("open", self.port))

        def reset_input_buffer(self) -> None:
            events.append(("reset_in", None))

        def reset_output_buffer(self) -> None:
            events.append(("reset_out", None))

    monkeypatch.setattr("sp616e_bridge.engine.serial.Serial", SpySerial)
    _default_serial_factory(SerialConfig(com_port="COM5", baud_rate=115200))

    assert ("dtr", False) in events
    assert ("rts", False) in events
    assert ("open", "COM5") in events
    assert events.index(("dtr", False)) < events.index(("open", "COM5"))
    assert events.index(("rts", False)) < events.index(("open", "COM5"))


def test_real_loopback_udp_streaming_and_clean_exit_blackout() -> None:
    fake_serial = FakeSerial()
    # Reserve an ephemeral port on 127.0.0.1 cleanly before starting engine.
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    probe.bind(("127.0.0.1", 0))
    free_port = probe.getsockname()[1]
    probe.close()

    cfg = _make_test_config(led_count=3, udp_port=free_port, blackout_on_exit=True)
    logs = RingLogStore(maxlen=50)
    engine = BridgeEngine(cfg, logs, serial_factory=lambda _c: fake_serial)

    sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        assert engine.start() is True
        assert _wait_until(lambda: engine.get_stats().serial_connected is True)

        payload = bytes([255, 10, 20] * 3)  # 9 bytes
        sender.sendto(payload, ("127.0.0.1", free_port))

        assert _wait_until(lambda: len(fake_serial.written) >= 1)
        assert fake_serial.written[0] == bytes([254, 10, 20] * 3) + b"\xff"
        assert engine.get_stats().state == EngineState.STREAMING

        engine.stop()
        assert fake_serial.closed is True
        # Clean exit blackout frame appended on stop
        assert fake_serial.written[-1] == (b"\x00" * 9) + b"\xff"
        assert engine.get_stats().state == EngineState.STOPPED
    finally:
        engine.stop()
        sender.close()


def test_buffer_draining_takes_newest_and_respects_max_drain_cap() -> None:
    fake_sock = FakeUdpSocket()
    fake_serial = FakeSerial()
    cfg = _make_test_config(led_count=1, blackout_on_exit=False)
    logs = RingLogStore()
    gate = threading.Event()

    def gated_wait_readable(sock: FakeUdpSocket, _timeout: float) -> bool:
        if not gate.is_set():
            gate.wait(0.05)
            return False
        if sock.queue:
            return True
        time.sleep(0.01)
        return False

    engine = BridgeEngine(
        cfg,
        logs,
        socket_factory=lambda _n: fake_sock,
        serial_factory=lambda _s: fake_serial,
        wait_readable_fn=gated_wait_readable,
    )

    try:
        engine.start()
        assert _wait_until(lambda: engine.get_stats().serial_connected is True)

        # Push 300 packets (more than MAX_DRAIN_PACKETS=256) before releasing gate
        for idx in range(300):
            val = idx % 250
            fake_sock.push(bytes([val, val, val]))
        gate.set()

        assert _wait_until(lambda: len(fake_serial.written) >= 2)
        # First drain batch took packet 255 (index 255 % 250 = 5)
        assert fake_serial.written[0] == bytes([5, 5, 5, 255])
        # Remaining packets (44) drained on second batch, ending at index 299 % 250 = 49
        assert fake_serial.written[-1] == bytes([49, 49, 49, 255])
        assert engine.get_stats().packets_received == 300
        assert MAX_DRAIN_PACKETS == 256
    finally:
        gate.set()
        engine.stop()
        assert fake_sock.closed is True


def test_skips_frame_when_serial_out_waiting_nonzero_never_resets_buffer() -> None:
    fake_sock = FakeUdpSocket()
    fake_serial = FakeSerial(out_waiting=120)
    cfg = _make_test_config(led_count=2, blackout_on_exit=False)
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

        fake_sock.push(bytes([10, 20, 30] * 2))
        assert _wait_until(lambda: engine.get_stats().frames_skipped_busy >= 1)
        assert fake_serial.written == []
        assert fake_serial.reset_output_calls == 0

        # Once hardware drains out_waiting -> 0, next frame writes cleanly
        fake_serial.out_waiting = 0
        fake_sock.push(bytes([40, 50, 60] * 2))
        assert _wait_until(lambda: len(fake_serial.written) == 1)
        assert fake_serial.written[0] == bytes([40, 50, 60] * 2) + b"\xff"
    finally:
        engine.stop()


def test_duplicate_filtering_and_keepalive_refresh() -> None:
    fake_sock = FakeUdpSocket()
    fake_serial = FakeSerial()
    cfg = _make_test_config(
        led_count=1,
        idle_timeout=2.0,
        keepalive_interval=0.2,
        blackout_on_exit=False,
    )
    logs = RingLogStore()

    engine = BridgeEngine(
        cfg,
        logs,
        socket_factory=lambda _n: fake_sock,
        serial_factory=lambda _s: fake_serial,
        wait_readable_fn=lambda s, _t: bool(s.queue) or (time.sleep(0.01) is not None),
    )

    same_frame = bytes([12, 34, 56])
    try:
        engine.start()
        assert _wait_until(lambda: engine.get_stats().serial_connected is True)

        fake_sock.push(same_frame)
        assert _wait_until(lambda: len(fake_serial.written) == 1)

        # Push identical frame immediately -> filtered as duplicate
        fake_sock.push(same_frame)
        assert _wait_until(lambda: engine.get_stats().duplicates_filtered >= 1)
        assert len(fake_serial.written) == 1

        # Wait past keepalive_interval (0.2s) and push identical frame -> keep-alive writes it
        time.sleep(0.25)
        fake_sock.push(same_frame)
        assert _wait_until(lambda: len(fake_serial.written) == 2)
    finally:
        engine.stop()


def test_unconditional_watchdog_fires_even_under_wrong_sized_packets() -> None:
    fake_sock = FakeUdpSocket()
    fake_serial = FakeSerial()
    cfg = _make_test_config(
        led_count=2,  # expects 6 bytes
        idle_timeout=0.5,
        blackout_on_exit=False,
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

        # Send one valid frame so LEDs are lit
        fake_sock.push(bytes([10, 20, 30] * 2))
        assert _wait_until(lambda: len(fake_serial.written) == 1)

        # Continuously feed wrong-sized 12-byte packets (waking select every tick)
        start_t = time.monotonic()
        while time.monotonic() - start_t < 0.7:
            fake_sock.push(b"\x01" * 12)
            time.sleep(0.05)

        assert _wait_until(lambda: engine.get_stats().leds_off is True)
        assert fake_serial.written[-1] == (b"\x00" * 6) + b"\xff"
        stats = engine.get_stats()
        assert stats.packets_size_mismatch > 0
        assert stats.last_mismatch_bytes == 12

        # Sending a valid 6-byte packet clears last_mismatch_bytes
        fake_sock.push(bytes([5, 6, 7] * 2))
        assert _wait_until(lambda: engine.get_stats().last_mismatch_bytes is None)
    finally:
        engine.stop()


def test_serial_disconnect_during_stream_and_watchdog_recovers_cleanly() -> None:
    fake_sock = FakeUdpSocket()
    port_attempts = 0
    ports: list[FakeSerial] = []

    def serial_factory(_cfg: SerialConfig) -> FakeSerial:
        nonlocal port_attempts
        port_attempts += 1
        if port_attempts == 1:
            fs = FakeSerial()
            fs.fail_on_write = serial.SerialException("USB unplugged")
            fs.fail_on_write_count = 1  # allow first stream write, fail on watchdog blackout
            ports.append(fs)
            return fs
        if port_attempts == 2:
            raise serial.SerialException("Port busy")
        fs = FakeSerial()
        ports.append(fs)
        return fs

    cfg = _make_test_config(
        led_count=1,
        idle_timeout=0.5,
        reconnect_interval=0.5,
        blackout_on_exit=False,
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
        assert _wait_until(lambda: len(ports) == 1)

        # First write succeeds
        fake_sock.push(bytes([1, 2, 3]))
        assert _wait_until(lambda: len(ports[0].written) == 1)

        # Wait for watchdog -> write fails -> port closes -> SERIAL_ERROR -> reconnects on attempt 3
        assert _wait_until(lambda: ports[0].closed is True, timeout=2.0)
        # Push stale UDP packet while disconnected; must be drained and discarded before reconnect
        fake_sock.push(bytes([99, 99, 99]))
        assert _wait_until(lambda: len(ports) == 2 and engine.get_stats().state == EngineState.IDLE, timeout=3.0)
        assert ports[1].written == []  # stale packet was drained while disconnected

        # Live streaming works on recovered port
        fake_sock.push(bytes([7, 8, 9]))
        assert _wait_until(lambda: len(ports[1].written) == 1)
        assert ports[1].written[0] == bytes([7, 8, 9, 255])
    finally:
        engine.stop()


def test_udp_bind_failure_sets_udp_error_state() -> None:
    cfg = _make_test_config()
    logs = RingLogStore()

    def failing_sock_factory(_net: NetworkConfig) -> Any:
        raise OSError("Address already in use")

    engine = BridgeEngine(cfg, logs, socket_factory=failing_sock_factory)
    engine.start()
    assert _wait_until(lambda: not engine.is_running)
    stats = engine.get_stats()
    assert stats.state == EngineState.UDP_ERROR
    assert stats.last_error is not None
    assert "Address already in use" in stats.last_error


def test_hardware_test_color_blackout_and_hot_reload_config() -> None:
    fake_sock = FakeUdpSocket()
    fake_serial = FakeSerial()
    cfg = _make_test_config(led_count=2, blackout_on_exit=False)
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

        engine.send_test_color(255, 0, 0, hold_seconds=2.0)
        assert _wait_until(lambda: len(fake_serial.written) == 1)
        # PASSTHROUGH native SP616E GRB red -> [0, 254, 0]
        assert fake_serial.written[0] == bytes([0, 254, 0, 0, 254, 0, 255])
        assert engine.get_stats().test_mode_active is True

        # While in test mode, incoming UDP frame does not overwrite LEDs
        fake_sock.push(bytes([1, 2, 3] * 2))
        time.sleep(0.05)
        assert len(fake_serial.written) == 1

        # Clear test mode and send manual blackout
        engine.clear_test_mode()
        assert _wait_until(lambda: engine.get_stats().test_mode_active is False)
        engine.send_blackout()
        assert _wait_until(lambda: len(fake_serial.written) == 2)
        assert fake_serial.written[1] == (b"\x00" * 6) + b"\xff"

        # Hot-reload protocol (change led_count 2 -> 3 without restarting socket/serial)
        new_cfg = replace(
            cfg,
            protocol=ProtocolConfig(led_count=3, color_order="RGB", brightness_limit=50),
        )
        engine.update_config(new_cfg)
        assert _wait_until(lambda: engine.get_stats().expected_payload_bytes == 9)
        fake_sock.push(bytes([100, 200, 255] * 3))
        assert _wait_until(lambda: len(fake_serial.written) == 3)
        assert fake_serial.written[2] == bytes([50, 100, 128] * 3) + b"\xff"
    finally:
        engine.stop()


def test_serial_timeout_skips_frame_without_closing_port() -> None:
    fake_sock = FakeUdpSocket()
    fake_serial = FakeSerial()
    fake_serial.fail_on_write = serial.SerialTimeoutException("Write timeout")
    fake_serial.fail_on_write_count = 0

    cfg = _make_test_config(led_count=2, blackout_on_exit=False)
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

        fake_sock.push(bytes([10, 20, 30] * 2))
        assert _wait_until(lambda: engine.get_stats().frames_skipped_busy >= 1)
        assert fake_serial.closed is False
        assert engine.get_stats().serial_connected is True

        # Clear transient timeout error; next frame must write on same port handle
        fake_serial.fail_on_write = None
        fake_sock.push(bytes([40, 50, 60] * 2))
        assert _wait_until(lambda: len(fake_serial.written) == 1)
        assert fake_serial.written[0] == bytes([40, 50, 60] * 2) + b"\xff"
    finally:
        engine.stop()


def test_hardware_frame_pacing_delivers_latest_burst_without_back_to_back_collision() -> None:
    encoder_110 = AmbiLedEncoder(led_count=110)
    interval = BridgeEngine._compute_min_frame_interval(encoder_110, 115200)
    assert 0.032 <= interval <= 0.038

    # Also verify pacing holds a rapid second frame briefly, then flushes it cleanly
    fake_sock = FakeUdpSocket()
    fake_serial = FakeSerial()
    cfg = _make_test_config(led_count=110, idle_timeout=2.0, blackout_on_exit=False)
    logs = RingLogStore()

    engine = BridgeEngine(
        cfg,
        logs,
        socket_factory=lambda _n: fake_sock,
        serial_factory=lambda _s: fake_serial,
        wait_readable_fn=lambda s, _t: bool(s.queue) or (time.sleep(0.005) is not None),
    )

    try:
        engine.start()
        assert _wait_until(lambda: engine.get_stats().serial_connected is True)

        f1 = bytes([1, 2, 3] * 110)
        f2 = bytes([4, 5, 6] * 110)
        fake_sock.push(f1)
        assert _wait_until(lambda: len(fake_serial.written) == 1)

        # Immediately push f2 while min_frame_interval (~34ms) has not elapsed yet
        fake_sock.push(f2)
        assert _wait_until(lambda: len(fake_serial.written) == 2, timeout=1.0)
        assert fake_serial.written[1] == f2 + b"\xff"
    finally:
        engine.stop()


def test_send_test_color_and_blackout_validate_arguments() -> None:
    cfg = _make_test_config()
    logs = RingLogStore()
    engine = BridgeEngine(
        cfg,
        logs,
        socket_factory=lambda _n: FakeUdpSocket(),
        serial_factory=lambda _s: FakeSerial(),
    )

    for bad_rgb in ((-1, 0, 0), (0, 256, 0), (True, 0, 0)):
        with pytest.raises(ValueError):
            engine.send_test_color(*bad_rgb)

    for bad_hold in (float("nan"), float("inf"), float("-inf"), True):
        with pytest.raises(ValueError):
            engine.send_test_color(10, 20, 30, hold_seconds=bad_hold)
        with pytest.raises(ValueError):
            engine.send_blackout(hold_seconds=bad_hold)


def test_set_static_color_validates_arguments() -> None:
    cfg = _make_test_config()
    logs = RingLogStore()
    engine = BridgeEngine(
        cfg,
        logs,
        socket_factory=lambda _n: FakeUdpSocket(),
        serial_factory=lambda _s: FakeSerial(),
    )

    for bad_rgb in ((-1, 0, 0), (0, 256, 0), (True, 0, 0), ("10", 0, 0)):
        with pytest.raises(ValueError):
            engine.set_static_color(*bad_rgb)  # type: ignore[arg-type]

    for bad_pct in (4, 101, True, 50.5):
        with pytest.raises(ValueError):
            engine.set_static_color(100, 150, 200, brightness_pct=bad_pct)  # type: ignore[arg-type]


def test_test_color_and_blackout_timeout_skips_without_closing_port() -> None:
    fake_sock = FakeUdpSocket()
    fake_serial = FakeSerial()
    fake_serial.fail_on_write = serial.SerialTimeoutException("Write timeout")
    fake_serial.fail_on_write_count = 0

    cfg = _make_test_config(led_count=2, idle_timeout=5.0, blackout_on_exit=False)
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

        engine.send_test_color(255, 0, 0, hold_seconds=2.0)
        assert _wait_until(lambda: engine.get_stats().frames_skipped_busy >= 1)
        assert fake_serial.closed is False
        assert engine.get_stats().serial_connected is True

        engine.send_blackout()
        assert _wait_until(lambda: engine.get_stats().frames_skipped_busy >= 2)
        assert fake_serial.closed is False
        assert engine.get_stats().serial_connected is True
    finally:
        engine.stop()


def test_udp_invalid_packet_flood_bounds_logs_and_rate_limits() -> None:
    fake_sock = FakeUdpSocket()
    fake_serial = FakeSerial()
    cfg = _make_test_config(led_count=2, idle_timeout=5.0, blackout_on_exit=False)
    logs = RingLogStore(maxlen=200)

    engine = BridgeEngine(
        cfg,
        logs,
        socket_factory=lambda _n: fake_sock,
        serial_factory=lambda _s: fake_serial,
        wait_readable_fn=lambda s, _t: bool(s.queue) or (time.sleep(0.005) is not None),
    )

    try:
        engine.start()
        assert _wait_until(lambda: engine.get_stats().serial_connected is True)

        for idx in range(1050):
            fake_sock.push(b"" if idx % 2 == 0 else (b"\xAA" * 4096))

        assert _wait_until(lambda: engine.get_stats().packets_size_mismatch >= 1050, timeout=3.0)
        assert len(logs.get_entries()) <= 200
        assert len(logs._rate_limits) <= 5
        assert fake_serial.written == []
    finally:
        engine.stop()
