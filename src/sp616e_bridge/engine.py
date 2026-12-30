"""Real-time UDP-to-Serial bridge engine for Hyperion.NG -> SP616E (AmbiLed)."""

from __future__ import annotations

import math
import queue
import select
import socket
import threading
import time
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any, Callable

import serial

from .config import (
    LOCKED_UDP_IP,
    AppConfig,
    NetworkConfig,
    SerialConfig,
    validate_config_dict,
)
from .logging_store import RingLogStore
from .protocol import AmbiLedEncoder
from .win_utils import set_current_thread_priority, set_process_priority

MAX_DRAIN_PACKETS: int = 256
UDP_RECV_BUFFER_SIZE: int = 65536
UDP_RECV_CHUNK: int = 4096
SELECT_POLL_SECONDS: float = 0.25
SERIAL_WRITE_TIMEOUT: float = 0.25
STATIC_LED_GAMMA: float = 2.2
_GAMMA_LUT: tuple[int, ...] = tuple(
    min(255, max(0, int(round(((i / 255.0) ** STATIC_LED_GAMMA) * 255.0))))
    for i in range(256)
)


class EngineState(StrEnum):
    """Operational states reported by BridgeEngine."""

    STOPPED = "stopped"
    STREAMING = "streaming"
    IDLE = "idle"
    SERIAL_ERROR = "serial_error"
    UDP_ERROR = "udp_error"


@dataclass(frozen=True)
class EngineStats:
    """Immutable telemetry snapshot consumed safely by UI and tray threads."""

    state: str = EngineState.STOPPED
    com_port: str = "COM5"
    baud_rate: int = 115200
    udp_port: int = 5568
    udp_fps: float = 0.0
    serial_fps: float = 0.0
    bytes_per_sec: float = 0.0
    serial_load_pct: float = 0.0
    packets_received: int = 0
    frames_written: int = 0
    duplicates_filtered: int = 0
    frames_skipped_busy: int = 0
    packets_size_mismatch: int = 0
    last_mismatch_bytes: int | None = None
    expected_payload_bytes: int = 330
    serial_connected: bool = False
    leds_off: bool = False
    test_mode_active: bool = False
    static_mode_active: bool = False
    static_rgb: tuple[int, int, int] | None = None
    last_error: str | None = None


SocketFactory = Callable[[NetworkConfig], Any]
SerialFactory = Callable[[SerialConfig], Any]
WaitReadableFn = Callable[[Any, float], bool]
ClockFn = Callable[[], float]


def _default_socket_factory(net_cfg: NetworkConfig) -> socket.socket:
    """Create a non-blocking, loopback-locked UDP socket with exclusive port binding."""
    if net_cfg.udp_ip != LOCKED_UDP_IP:
        raise ValueError(f"Refusing non-loopback UDP bind address: {net_cfg.udp_ip}")

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, UDP_RECV_BUFFER_SIZE)
        sock.bind((LOCKED_UDP_IP, net_cfg.udp_port))
        sock.setblocking(False)
        return sock
    except Exception:
        sock.close()
        raise


def _default_serial_factory(ser_cfg: SerialConfig) -> serial.Serial:
    """Open CH340 serial port with DTR/RTS cleared BEFORE opening to prevent reset pulse."""
    ser = serial.Serial()
    ser.port = ser_cfg.com_port
    ser.baudrate = ser_cfg.baud_rate
    ser.bytesize = serial.EIGHTBITS
    ser.parity = serial.PARITY_NONE
    ser.stopbits = serial.STOPBITS_ONE
    ser.timeout = 0
    ser.write_timeout = SERIAL_WRITE_TIMEOUT
    ser.xonxoff = False
    ser.rtscts = False
    ser.dsrdtr = False
    ser.dtr = False
    ser.rts = False
    ser.open()
    try:
        ser.reset_input_buffer()
        ser.reset_output_buffer()
    except (serial.SerialException, OSError):
        pass
    return ser


def _default_wait_readable(sock: Any, timeout: float) -> bool:
    """Wait for UDP socket readability using OS select (bypasses 15.6ms timer)."""
    ready, _, _ = select.select([sock], [], [], max(0.0, timeout))
    return bool(ready)


class BridgeEngine:
    """Background real-time bridge translating Hyperion udpraw frames to SP616E AmbiLed."""

    def __init__(
        self,
        config: AppConfig,
        log_store: RingLogStore,
        *,
        socket_factory: SocketFactory | None = None,
        serial_factory: SerialFactory | None = None,
        wait_readable_fn: WaitReadableFn | None = None,
        clock: ClockFn = time.monotonic,
    ) -> None:
        self._config: AppConfig = validate_config_dict(config.to_dict())
        self._log_store = log_store
        self._socket_factory: SocketFactory = socket_factory or _default_socket_factory
        self._serial_factory: SerialFactory = serial_factory or _default_serial_factory
        self._wait_readable: WaitReadableFn = wait_readable_fn or _default_wait_readable
        self._clock: ClockFn = clock

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._cmd_queue: queue.SimpleQueue[tuple[str, Any]] = queue.SimpleQueue()
        self._thread: threading.Thread | None = None

        self._stats = EngineStats(
            state=EngineState.STOPPED,
            com_port=self._config.serial.com_port,
            baud_rate=self._config.serial.baud_rate,
            udp_port=self._config.network.udp_port,
            expected_payload_bytes=self._config.protocol.led_count * 3,
        )

    @property
    def is_running(self) -> bool:
        """Return True while the worker thread is alive."""
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    @property
    def config(self) -> AppConfig:
        """Return the active validated configuration."""
        with self._lock:
            return self._config

    def get_stats(self) -> EngineStats:
        """Return an immutable snapshot of current telemetry and bridge state."""
        with self._lock:
            return self._stats

    def _publish_stats(self, new_stats: EngineStats) -> None:
        with self._lock:
            self._stats = new_stats

    def start(self) -> bool:
        """Start the background bridge worker thread if not already running."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return False
            cfg = self._config
            self._stop_event.clear()
            self._wake_event.clear()
            while not self._cmd_queue.empty():
                try:
                    self._cmd_queue.get_nowait()
                except queue.Empty:
                    break
            set_process_priority(cfg.behavior.high_priority)
            self._stats = EngineStats(
                state=EngineState.IDLE,
                com_port=cfg.serial.com_port,
                baud_rate=cfg.serial.baud_rate,
                udp_port=cfg.network.udp_port,
                expected_payload_bytes=cfg.protocol.led_count * 3,
            )
            thread = threading.Thread(
                target=self._run,
                name="SP616E-BridgeEngine",
                daemon=True,
            )
            self._thread = thread
            thread.start()
            return True

    def stop(self, timeout: float = 2.5) -> None:
        """Signal the worker thread to stop cleanly and wait for shutdown."""
        with self._lock:
            thread = self._thread
        if thread is None:
            return
        self._stop_event.set()
        self._wake_event.set()
        if thread is not threading.current_thread():
            thread.join(timeout=timeout)
        with self._lock:
            if self._thread is thread and not thread.is_alive():
                self._thread = None

    def send_test_color(
        self, r: int, g: int, b: int, hold_seconds: float = 5.0
    ) -> None:
        """Inject a solid-color hardware test frame, pausing UDP stream for hold_seconds."""
        for name, val in (("r", r), ("g", g), ("b", b)):
            if isinstance(val, bool) or not isinstance(val, int) or not (0 <= val <= 255):
                raise ValueError(f"{name} must be an integer between 0 and 255")
        if (
            isinstance(hold_seconds, bool)
            or not isinstance(hold_seconds, (int, float))
            or not math.isfinite(float(hold_seconds))
        ):
            raise ValueError("hold_seconds must be a finite number")
        hold = max(0.5, min(300.0, float(hold_seconds)))
        self._cmd_queue.put(("test_color", (r, g, b, hold)))
        self._wake_event.set()

    def send_blackout(self, hold_seconds: float = 0.0) -> None:
        """Send an immediate blackout frame to turn off all LEDs."""
        if (
            isinstance(hold_seconds, bool)
            or not isinstance(hold_seconds, (int, float))
            or not math.isfinite(float(hold_seconds))
        ):
            raise ValueError("hold_seconds must be a finite number")
        hold = max(0.0, min(300.0, float(hold_seconds)))
        self._cmd_queue.put(("blackout", hold))
        self._wake_event.set()

    def clear_test_mode(self) -> None:
        """Cancel active hardware test or static ambient lock so live UDP resumes."""
        self._cmd_queue.put(("clear_test", None))
        self._wake_event.set()

    def set_static_color(
        self, r: int, g: int, b: int, brightness_pct: int = 100
    ) -> None:
        """Lock all LEDs to a solid color indefinitely with periodic keep-alive."""
        for name, val in (("r", r), ("g", g), ("b", b)):
            if isinstance(val, bool) or not isinstance(val, int) or not (0 <= val <= 255):
                raise ValueError(f"{name} must be an integer between 0 and 255")
        if (
            isinstance(brightness_pct, bool)
            or not isinstance(brightness_pct, int)
            or not (5 <= brightness_pct <= 100)
        ):
            raise ValueError("brightness_pct must be an integer between 5 and 100")

        scale = brightness_pct / 100.0
        sr = min(255, max(0, int(round(_GAMMA_LUT[r] * scale))))
        sg = min(255, max(0, int(round(_GAMMA_LUT[g] * scale))))
        sb = min(255, max(0, int(round(_GAMMA_LUT[b] * scale))))
        self._cmd_queue.put(("static_color", (sr, sg, sb)))
        self._wake_event.set()

    def set_static_blackout(self) -> None:
        """Lock all LEDs off indefinitely until resumed or another color is chosen."""
        self._cmd_queue.put(("static_blackout", None))
        self._wake_event.set()

    def update_config(self, new_config: AppConfig) -> None:
        """Apply validated configuration changes (hot-reload or clean restart)."""
        validated = validate_config_dict(new_config.to_dict())
        with self._lock:
            old_cfg = self._config
            running = self._thread is not None and self._thread.is_alive()
            needs_restart = running and (
                validated.network != old_cfg.network
                or validated.serial != old_cfg.serial
            )
            if not running:
                self._config = validated
                self._stats = replace(
                    self._stats,
                    com_port=validated.serial.com_port,
                    baud_rate=validated.serial.baud_rate,
                    udp_port=validated.network.udp_port,
                    expected_payload_bytes=validated.protocol.led_count * 3,
                )
                return

        if needs_restart:
            self.stop()
            with self._lock:
                self._config = validated
            self.start()
        else:
            with self._lock:
                self._config = validated
            set_process_priority(validated.behavior.high_priority)
            self._cmd_queue.put(("reload_config", validated))
            self._wake_event.set()

    @staticmethod
    def _drain_udp_socket(
        sock: Any, expected_bytes: int
    ) -> tuple[bytes | None, int, int, int | None]:
        """Drain queued datagrams up to MAX_DRAIN_PACKETS, returning the newest valid frame."""
        latest_valid: bytes | None = None
        valid_count = 0
        mismatch_count = 0
        last_mismatch_len: int | None = None

        for _ in range(MAX_DRAIN_PACKETS):
            try:
                data, _addr = sock.recvfrom(UDP_RECV_CHUNK)
            except BlockingIOError:
                break
            except OSError:
                break

            if len(data) == expected_bytes:
                latest_valid = data
                valid_count += 1
                last_mismatch_len = None
            else:
                mismatch_count += 1
                last_mismatch_len = len(data)

        return latest_valid, valid_count, mismatch_count, last_mismatch_len

    @staticmethod
    def _close_serial_safely(ser: Any) -> None:
        if ser is None:
            return
        try:
            ser.close()
        except (serial.SerialException, OSError):
            pass

    @staticmethod
    def _compute_min_frame_interval(encoder: AmbiLedEncoder, baud_rate: int) -> float:
        """Minimum spacing (wire TX + WS2812B latch guard) to prevent CH340/MCU saturation."""
        wire_sec = (encoder.frame_bytes * 10.0) / max(9600, baud_rate)
        ws2812_latch_guard = (encoder.led_count * 0.000030) + 0.002
        return wire_sec + ws2812_latch_guard

    @staticmethod
    def _write_serial_frame(ser: Any, frame: bytes) -> None:
        written = ser.write(frame)
        if written is not None and written != len(frame):
            raise serial.SerialException(
                f"Incomplete serial write: {written}/{len(frame)} bytes"
            )

    def _run(self) -> None:
        cfg = self.config
        encoder = AmbiLedEncoder.from_config(cfg.protocol)
        set_current_thread_priority(cfg.behavior.high_priority)

        sock: Any = None
        ser: Any = None
        stats = EngineStats(
            state=EngineState.IDLE,
            com_port=cfg.serial.com_port,
            baud_rate=cfg.serial.baud_rate,
            udp_port=cfg.network.udp_port,
            expected_payload_bytes=encoder.expected_payload_bytes,
        )
        self._publish_stats(stats)

        try:
            sock = self._socket_factory(cfg.network)
            self._log_store.info(
                f"Bridge listening on {cfg.network.udp_ip}:{cfg.network.udp_port} "
                f"-> {cfg.serial.com_port} @ {cfg.serial.baud_rate}"
            )
        except OSError as exc:
            err_msg = f"UDP bind failed on {cfg.network.udp_ip}:{cfg.network.udp_port}: {exc}"
            self._log_store.error(err_msg)
            self._publish_stats(
                replace(
                    stats,
                    state=EngineState.UDP_ERROR,
                    last_error=err_msg,
                )
            )
            set_current_thread_priority(False)
            return

        last_raw_data: bytes | None = None
        pending_data: bytes | None = None
        min_frame_interval: float = self._compute_min_frame_interval(
            encoder, cfg.serial.baud_rate
        )
        last_write_time: float = 0.0
        last_valid_packet_time: float = self._clock()
        leds_off: bool = False
        next_reconnect_at: float = 0.0
        test_mode_active: bool = False
        test_hold_until: float = 0.0
        static_mode_active: bool = False
        static_rgb: tuple[int, int, int] | None = None

        window_start: float = self._clock()
        window_udp_valid: int = 0
        window_serial_writes: int = 0
        window_bytes_written: int = 0

        def flush_rolling_metrics(current_now: float, force_zero: bool = False) -> None:
            nonlocal stats, window_start, window_udp_valid, window_serial_writes, window_bytes_written
            if force_zero:
                window_start = current_now
                window_udp_valid = 0
                window_serial_writes = 0
                window_bytes_written = 0
                stats = replace(
                    stats,
                    udp_fps=0.0,
                    serial_fps=0.0,
                    bytes_per_sec=0.0,
                    serial_load_pct=0.0,
                )
                return

            elapsed = current_now - window_start
            if elapsed >= 1.0:
                udp_fps = round(window_udp_valid / elapsed, 1)
                serial_fps = round(window_serial_writes / elapsed, 1)
                bps = round(window_bytes_written / elapsed, 1)
                max_bps = cfg.serial.baud_rate / 10.0
                load_pct = round(min(100.0, (bps / max_bps) * 100.0), 1) if max_bps > 0 else 0.0
                stats = replace(
                    stats,
                    udp_fps=udp_fps,
                    serial_fps=serial_fps,
                    bytes_per_sec=bps,
                    serial_load_pct=load_pct,
                )
                window_start = current_now
                window_udp_valid = 0
                window_serial_writes = 0
                window_bytes_written = 0

        def handle_serial_disconnect(err: Exception, rate_key: str) -> None:
            nonlocal ser, stats, last_raw_data, pending_data, next_reconnect_at, test_mode_active
            self._close_serial_safely(ser)
            ser = None
            last_raw_data = None
            pending_data = None
            test_mode_active = False
            now_err = self._clock()
            next_reconnect_at = now_err + cfg.timing.reconnect_interval
            err_text = f"{cfg.serial.com_port}: {err}"
            self._log_store.warning(
                f"Serial disconnected ({err_text}). Retrying in {cfg.timing.reconnect_interval:.1f}s.",
                rate_limit_key=rate_key,
                min_interval_sec=5.0,
            )
            flush_rolling_metrics(now_err, force_zero=True)
            stats = replace(
                stats,
                state=EngineState.SERIAL_ERROR,
                serial_connected=False,
                test_mode_active=False,
                last_error=err_text,
            )
            self._publish_stats(stats)

        def process_commands(now_cmd: float) -> None:
            nonlocal cfg, encoder, min_frame_interval, ser, stats
            nonlocal last_raw_data, pending_data, last_write_time, last_valid_packet_time
            nonlocal leds_off, test_mode_active, test_hold_until
            nonlocal static_mode_active, static_rgb
            self._wake_event.clear()

            while not self._cmd_queue.empty():
                try:
                    cmd, payload = self._cmd_queue.get_nowait()
                except queue.Empty:
                    break

                if cmd == "reload_config":
                    cfg = payload
                    encoder = AmbiLedEncoder.from_config(cfg.protocol)
                    min_frame_interval = self._compute_min_frame_interval(
                        encoder, cfg.serial.baud_rate
                    )
                    set_current_thread_priority(cfg.behavior.high_priority)
                    last_raw_data = None
                    pending_data = None
                    stats = replace(
                        stats,
                        expected_payload_bytes=encoder.expected_payload_bytes,
                        last_mismatch_bytes=None,
                    )
                    self._log_store.info("Configuration reloaded.")
                    self._publish_stats(stats)

                elif cmd == "clear_test":
                    test_mode_active = False
                    static_mode_active = False
                    static_rgb = None
                    last_raw_data = None
                    pending_data = None
                    last_valid_packet_time = now_cmd
                    stats = replace(
                        stats,
                        test_mode_active=False,
                        static_mode_active=False,
                        static_rgb=None,
                    )
                    self._publish_stats(stats)

                elif cmd == "static_color":
                    sr, sg, sb = payload
                    static_mode_active = True
                    static_rgb = (sr, sg, sb)
                    test_mode_active = False
                    last_raw_data = None
                    pending_data = None
                    is_black = sr == 0 and sg == 0 and sb == 0
                    leds_off = is_black
                    if ser is not None and getattr(ser, "is_open", False):
                        try:
                            frame = (
                                encoder.build_black_frame()
                                if is_black
                                else encoder.build_solid_frame(sr, sg, sb)
                            )
                            self._write_serial_frame(ser, frame)
                            last_write_time = now_cmd
                            flush_rolling_metrics(now_cmd, force_zero=True)
                            stats = replace(
                                stats,
                                frames_written=stats.frames_written + 1,
                                leds_off=is_black,
                                test_mode_active=False,
                                static_mode_active=True,
                                static_rgb=static_rgb,
                                state=EngineState.IDLE,
                            )
                            self._publish_stats(stats)
                        except serial.SerialTimeoutException:
                            stats = replace(
                                stats,
                                frames_skipped_busy=stats.frames_skipped_busy + 1,
                                leds_off=is_black,
                                test_mode_active=False,
                                static_mode_active=True,
                                static_rgb=static_rgb,
                                state=EngineState.IDLE,
                            )
                            self._publish_stats(stats)
                        except (serial.SerialException, OSError) as exc:
                            handle_serial_disconnect(exc, "serial_write_static")
                    else:
                        stats = replace(
                            stats,
                            leds_off=is_black,
                            test_mode_active=False,
                            static_mode_active=True,
                            static_rgb=static_rgb,
                        )
                        self._publish_stats(stats)

                elif cmd == "static_blackout":
                    static_mode_active = True
                    static_rgb = (0, 0, 0)
                    test_mode_active = False
                    last_raw_data = None
                    pending_data = None
                    leds_off = True
                    if ser is not None and getattr(ser, "is_open", False):
                        try:
                            self._write_serial_frame(ser, encoder.build_black_frame())
                            last_write_time = now_cmd
                            flush_rolling_metrics(now_cmd, force_zero=True)
                            stats = replace(
                                stats,
                                frames_written=stats.frames_written + 1,
                                leds_off=True,
                                test_mode_active=False,
                                static_mode_active=True,
                                static_rgb=(0, 0, 0),
                                state=EngineState.IDLE,
                            )
                            self._log_store.info("Static blackout lock enabled.")
                            self._publish_stats(stats)
                        except serial.SerialTimeoutException:
                            stats = replace(
                                stats,
                                frames_skipped_busy=stats.frames_skipped_busy + 1,
                                leds_off=True,
                                test_mode_active=False,
                                static_mode_active=True,
                                static_rgb=(0, 0, 0),
                                state=EngineState.IDLE,
                            )
                            self._publish_stats(stats)
                        except (serial.SerialException, OSError) as exc:
                            handle_serial_disconnect(exc, "serial_write_static_off")
                    else:
                        stats = replace(
                            stats,
                            leds_off=True,
                            test_mode_active=False,
                            static_mode_active=True,
                            static_rgb=(0, 0, 0),
                        )
                        self._publish_stats(stats)

                elif cmd == "test_color":
                    r, g, b, hold_sec = payload
                    static_mode_active = False
                    static_rgb = None
                    if ser is None or not getattr(ser, "is_open", False):
                        self._log_store.warning(
                            f"Cannot run LED test: {cfg.serial.com_port} is not connected.",
                            rate_limit_key="test_no_serial",
                            min_interval_sec=2.0,
                        )
                        continue
                    try:
                        frame = encoder.build_solid_frame(r, g, b)
                        self._write_serial_frame(ser, frame)
                        test_mode_active = True
                        test_hold_until = now_cmd + hold_sec
                        leds_off = False
                        last_raw_data = None
                        pending_data = None
                        last_write_time = now_cmd
                        stats = replace(
                            stats,
                            frames_written=stats.frames_written + 1,
                            leds_off=False,
                            test_mode_active=True,
                            static_mode_active=False,
                            static_rgb=None,
                        )
                        self._log_store.info(f"Hardware LED test active: RGB({r},{g},{b}).")
                        self._publish_stats(stats)
                    except serial.SerialTimeoutException:
                        stats = replace(
                            stats,
                            frames_skipped_busy=stats.frames_skipped_busy + 1,
                        )
                        self._publish_stats(stats)
                    except (serial.SerialException, OSError) as exc:
                        handle_serial_disconnect(exc, "serial_write_test")

                elif cmd == "blackout":
                    hold_sec = payload
                    static_mode_active = False
                    static_rgb = None
                    if ser is None or not getattr(ser, "is_open", False):
                        self._log_store.warning(
                            f"Cannot send blackout: {cfg.serial.com_port} is not connected.",
                            rate_limit_key="blackout_no_serial",
                            min_interval_sec=2.0,
                        )
                        continue
                    try:
                        frame = encoder.build_black_frame()
                        self._write_serial_frame(ser, frame)
                        leds_off = True
                        last_raw_data = None
                        pending_data = None
                        last_write_time = now_cmd
                        if hold_sec > 0.0:
                            test_mode_active = True
                            test_hold_until = now_cmd + hold_sec
                        else:
                            test_mode_active = False
                        stats = replace(
                            stats,
                            frames_written=stats.frames_written + 1,
                            leds_off=True,
                            test_mode_active=test_mode_active,
                            static_mode_active=False,
                            static_rgb=None,
                            state=EngineState.IDLE,
                        )
                        self._log_store.info("Manual blackout frame sent.")
                        self._publish_stats(stats)
                    except serial.SerialTimeoutException:
                        stats = replace(
                            stats,
                            frames_skipped_busy=stats.frames_skipped_busy + 1,
                        )
                        self._publish_stats(stats)
                    except (serial.SerialException, OSError) as exc:
                        handle_serial_disconnect(exc, "serial_write_blackout")

        try:
            while not self._stop_event.is_set():
                now = self._clock()
                process_commands(now)
                if self._stop_event.is_set():
                    break

                # 1. Serial connection & non-blocking auto-reconnect (Fix #1 & Fix #4)
                if ser is None or not getattr(ser, "is_open", False):
                    # Keep UDP socket drained while disconnected so stale frames never pile up.
                    self._drain_udp_socket(sock, encoder.expected_payload_bytes)

                    if now >= next_reconnect_at:
                        try:
                            ser = self._serial_factory(cfg.serial)
                            # Discard any frames queued right before port opened.
                            self._drain_udp_socket(sock, encoder.expected_payload_bytes)
                            last_raw_data = None
                            pending_data = None
                            last_valid_packet_time = self._clock()
                            leds_off = False
                            if static_mode_active and static_rgb is not None:
                                sr, sg, sb = static_rgb
                                is_black = sr == 0 and sg == 0 and sb == 0
                                frame = (
                                    encoder.build_black_frame()
                                    if is_black
                                    else encoder.build_solid_frame(sr, sg, sb)
                                )
                                try:
                                    self._write_serial_frame(ser, frame)
                                    last_write_time = self._clock()
                                    leds_off = is_black
                                except serial.SerialTimeoutException:
                                    stats = replace(
                                        stats,
                                        frames_skipped_busy=stats.frames_skipped_busy + 1,
                                    )
                                    last_write_time = 0.0
                            stats = replace(
                                stats,
                                state=EngineState.IDLE,
                                serial_connected=True,
                                last_error=None,
                                leds_off=leds_off,
                                static_mode_active=static_mode_active,
                                static_rgb=static_rgb,
                            )
                            self._log_store.info(
                                f"Connected to {cfg.serial.com_port} @ {cfg.serial.baud_rate} baud."
                            )
                            self._publish_stats(stats)
                        except (serial.SerialException, OSError) as exc:
                            self._close_serial_safely(ser)
                            ser = None
                            next_reconnect_at = now + cfg.timing.reconnect_interval
                            err_text = f"{cfg.serial.com_port}: {exc}"
                            self._log_store.warning(
                                f"Waiting for {cfg.serial.com_port}: {exc}",
                                rate_limit_key="serial_open_err",
                                min_interval_sec=5.0,
                            )
                            stats = replace(
                                stats,
                                state=EngineState.SERIAL_ERROR,
                                serial_connected=False,
                                last_error=err_text,
                            )
                            self._publish_stats(stats)

                    if ser is None or not getattr(ser, "is_open", False):
                        remaining = max(0.05, next_reconnect_at - self._clock())
                        self._wake_event.wait(min(SELECT_POLL_SECONDS, remaining))
                        continue

                # 2. Wait for incoming UDP packet via OS select
                wait_timeout = 0.0 if self._wake_event.is_set() else SELECT_POLL_SECONDS
                if pending_data is not None and not test_mode_active:
                    rem_pace = max(
                        0.0, (last_write_time + min_frame_interval) - self._clock()
                    )
                    wait_timeout = min(wait_timeout, rem_pace)
                ready = self._wait_readable(sock, wait_timeout)
                now = self._clock()
                process_commands(now)
                if self._stop_event.is_set():
                    break
                if ser is None:
                    continue

                if test_mode_active and now >= test_hold_until:
                    test_mode_active = False
                    last_raw_data = None
                    stats = replace(stats, test_mode_active=False)
                    self._publish_stats(stats)

                # 3. Drain UDP socket up to MAX_DRAIN_PACKETS
                latest_data: bytes | None = None
                if ready:
                    latest_data, valid_cnt, mismatch_cnt, last_mismatch_len = (
                        self._drain_udp_socket(sock, encoder.expected_payload_bytes)
                    )
                    if valid_cnt > 0 and latest_data is not None:
                        pending_data = latest_data
                        last_valid_packet_time = now
                        window_udp_valid += valid_cnt
                        stats = replace(
                            stats,
                            packets_received=stats.packets_received + valid_cnt,
                            last_mismatch_bytes=None,
                        )
                    if mismatch_cnt > 0:
                        self._log_store.warning(
                            f"UDP payload size mismatch: got {last_mismatch_len} bytes, "
                            f"expected {encoder.expected_payload_bytes} bytes "
                            f"({cfg.protocol.led_count} LEDs).",
                            rate_limit_key="udp_size_mismatch",
                            min_interval_sec=5.0,
                        )
                        stats = replace(
                            stats,
                            packets_size_mismatch=stats.packets_size_mismatch + mismatch_cnt,
                            last_mismatch_bytes=(
                                last_mismatch_len if valid_cnt == 0 else None
                            ),
                        )

                # 4. Keep active test color or indefinite static ambient mode
                if test_mode_active:
                    pending_data = None
                    flush_rolling_metrics(now)
                    self._publish_stats(stats)
                    continue

                if static_mode_active and static_rgb is not None:
                    pending_data = None
                    refresh_interval = max(cfg.timing.keepalive_interval, min_frame_interval)
                    if (now - last_write_time) >= refresh_interval:
                        sr, sg, sb = static_rgb
                        is_black = sr == 0 and sg == 0 and sb == 0
                        try:
                            frame = (
                                encoder.build_black_frame()
                                if is_black
                                else encoder.build_solid_frame(sr, sg, sb)
                            )
                            self._write_serial_frame(ser, frame)
                            last_write_time = now
                            stats = replace(
                                stats,
                                frames_written=stats.frames_written + 1,
                                leds_off=is_black,
                                static_mode_active=True,
                                static_rgb=static_rgb,
                            )
                        except serial.SerialTimeoutException:
                            stats = replace(
                                stats,
                                frames_skipped_busy=stats.frames_skipped_busy + 1,
                            )
                        except (serial.SerialException, OSError) as exc:
                            handle_serial_disconnect(exc, "serial_write_static_keepalive")
                            continue
                    flush_rolling_metrics(now, force_zero=True)
                    self._publish_stats(stats)
                    continue

                # 5. Unconditional Idle Watchdog (Fix #3 & Fix #5)
                if pending_data is None:
                    if (
                        not leds_off
                        and (now - last_valid_packet_time) >= cfg.timing.idle_timeout
                    ):
                        try:
                            self._write_serial_frame(ser, encoder.build_black_frame())
                            leds_off = True
                            last_raw_data = None
                            last_write_time = now
                            flush_rolling_metrics(now, force_zero=True)
                            stats = replace(
                                stats,
                                state=EngineState.IDLE,
                                leds_off=True,
                                frames_written=stats.frames_written + 1,
                            )
                            self._log_store.info(
                                f"Watchdog: {cfg.timing.idle_timeout:.1f}s idle, sent blackout frame."
                            )
                            self._publish_stats(stats)
                        except (serial.SerialException, OSError) as exc:
                            handle_serial_disconnect(exc, "serial_write_watchdog")
                    else:
                        flush_rolling_metrics(now)
                        self._publish_stats(stats)
                    continue

                # 5b. Hardware UART + WS2812B latch pacing guard
                if (now - last_write_time) < min_frame_interval:
                    flush_rolling_metrics(now)
                    self._publish_stats(stats)
                    continue

                candidate = pending_data
                pending_data = None

                # 6. Duplicate Frame Filtering + Keep-Alive
                if (
                    candidate == last_raw_data
                    and not leds_off
                    and (now - last_write_time) < cfg.timing.keepalive_interval
                ):
                    stats = replace(
                        stats,
                        duplicates_filtered=stats.duplicates_filtered + 1,
                        state=EngineState.STREAMING,
                    )
                    flush_rolling_metrics(now)
                    self._publish_stats(stats)
                    continue

                # 7. Prevent mid-frame corruption by skipping if hardware buffer is still busy (Fix #2)
                try:
                    out_waiting = int(getattr(ser, "out_waiting", 0) or 0)
                except (serial.SerialException, OSError) as exc:
                    handle_serial_disconnect(exc, "serial_out_waiting")
                    continue

                if out_waiting > 0:
                    stats = replace(
                        stats,
                        frames_skipped_busy=stats.frames_skipped_busy + 1,
                    )
                    flush_rolling_metrics(now)
                    self._publish_stats(stats)
                    continue

                # 8. Encode AmbiLed frame and write to serial port
                try:
                    frame = encoder.encode_payload(candidate)
                    self._write_serial_frame(ser, frame)
                    last_raw_data = candidate
                    last_write_time = now
                    leds_off = False
                    window_serial_writes += 1
                    window_bytes_written += len(frame)
                    stats = replace(
                        stats,
                        state=EngineState.STREAMING,
                        frames_written=stats.frames_written + 1,
                        leds_off=False,
                        last_error=None,
                    )
                    flush_rolling_metrics(now)
                    self._publish_stats(stats)
                except serial.SerialTimeoutException:
                    self._log_store.warning(
                        f"Serial write timeout on {cfg.serial.com_port}; skipping frame.",
                        rate_limit_key="serial_write_timeout",
                        min_interval_sec=5.0,
                    )
                    stats = replace(
                        stats,
                        frames_skipped_busy=stats.frames_skipped_busy + 1,
                    )
                    flush_rolling_metrics(now)
                    self._publish_stats(stats)
                except (serial.SerialException, OSError) as exc:
                    handle_serial_disconnect(exc, "serial_write_stream")

        finally:
            # Clean exit blackout + deterministic handle cleanup (Fix #6)
            if ser is not None:
                if cfg.behavior.blackout_on_exit and getattr(ser, "is_open", False):
                    try:
                        self._write_serial_frame(ser, encoder.build_black_frame())
                    except (serial.SerialException, OSError):
                        pass
                self._close_serial_safely(ser)

            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass

            set_current_thread_priority(False)
            self._publish_stats(
                replace(
                    stats,
                    state=EngineState.STOPPED,
                    serial_connected=False,
                    udp_fps=0.0,
                    serial_fps=0.0,
                    bytes_per_sec=0.0,
                    serial_load_pct=0.0,
                    test_mode_active=False,
                    static_mode_active=False,
                    static_rgb=None,
                )
            )
            self._log_store.info("Bridge engine stopped.")
