"""Windows-native process, mutex, priority, and HKCU startup helpers (no UAC, no subprocess)."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import sys
from pathlib import Path
from typing import Any

from . import APP_SLUG

if os.name == "nt":
    import winreg
else:  # pragma: no cover - fallback only for non-Windows static analysis/tests
    winreg = None  # type: ignore[assignment]

ERROR_ALREADY_EXISTS: int = 183
ABOVE_NORMAL_PRIORITY_CLASS: int = 0x00008000
NORMAL_PRIORITY_CLASS: int = 0x00000020
THREAD_PRIORITY_HIGHEST: int = 2
THREAD_PRIORITY_NORMAL: int = 0

STARTUP_RUN_KEY_PATH: str = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_VALUE_NAME: str = APP_SLUG

_kernel32_cached: Any | None = None


def _get_kernel32() -> Any | None:
    global _kernel32_cached
    if os.name != "nt":
        return None
    if _kernel32_cached is None:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
        k32.CreateMutexW.restype = wintypes.HANDLE
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.CloseHandle.restype = wintypes.BOOL
        k32.GetCurrentProcess.argtypes = []
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k32.SetPriorityClass.restype = wintypes.BOOL
        k32.GetCurrentThread.argtypes = []
        k32.GetCurrentThread.restype = wintypes.HANDLE
        k32.SetThreadPriority.argtypes = [wintypes.HANDLE, ctypes.c_int]
        k32.SetThreadPriority.restype = wintypes.BOOL
        _kernel32_cached = k32
    return _kernel32_cached


class SingleInstanceLock:
    """Windows Local Named Mutex preventing multiple concurrent app instances."""

    def __init__(
        self, mutex_name: str = "Local\\SP616EBridge_SingleInstance_Mutex_v1"
    ) -> None:
        self._mutex_name = mutex_name
        self._handle: int | None = None

    @property
    def mutex_name(self) -> str:
        return self._mutex_name

    def acquire(self) -> bool:
        """Acquire the named mutex. Returns False if another instance holds it."""
        if os.name != "nt":
            return True
        if self._handle is not None:
            return True

        kernel32 = _get_kernel32()
        if kernel32 is None:
            return True

        ctypes.set_last_error(0)
        handle = kernel32.CreateMutexW(None, False, self._mutex_name)
        last_err = ctypes.get_last_error()
        if not handle:
            return False
        if last_err == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(wintypes.HANDLE(handle))
            return False

        self._handle = int(handle)
        return True

    def release(self) -> None:
        """Release the named mutex handle if held."""
        if os.name != "nt" or self._handle is None:
            self._handle = None
            return
        kernel32 = _get_kernel32()
        if kernel32 is not None:
            kernel32.CloseHandle(wintypes.HANDLE(self._handle))
        self._handle = None

    def __enter__(self) -> SingleInstanceLock:
        self.acquire()
        return self

    def __exit__(self, *_args: object) -> None:
        self.release()


def set_process_priority(high: bool = True) -> bool:
    """Set process priority to ABOVE_NORMAL (or NORMAL) without starving the OS."""
    if os.name != "nt":
        return False
    try:
        kernel32 = _get_kernel32()
        if kernel32 is None:
            return False
        priority_class = ABOVE_NORMAL_PRIORITY_CLASS if high else NORMAL_PRIORITY_CLASS
        handle = kernel32.GetCurrentProcess()
        return bool(kernel32.SetPriorityClass(handle, priority_class))
    except Exception:
        return False


def set_current_thread_priority(highest: bool = True) -> bool:
    """Set calling thread priority to THREAD_PRIORITY_HIGHEST (or NORMAL)."""
    if os.name != "nt":
        return False
    try:
        kernel32 = _get_kernel32()
        if kernel32 is None:
            return False
        priority = THREAD_PRIORITY_HIGHEST if highest else THREAD_PRIORITY_NORMAL
        handle = kernel32.GetCurrentThread()
        return bool(kernel32.SetThreadPriority(handle, priority))
    except Exception:
        return False


def build_startup_command(
    executable_path: str | None = None,
    is_frozen: bool | None = None,
) -> str | None:
    """Build a strictly quoted HKCU Run command for packaged .exe builds only."""
    frozen = getattr(sys, "frozen", False) if is_frozen is None else is_frozen
    if not frozen:
        return None

    exe = executable_path if executable_path is not None else sys.executable
    if not isinstance(exe, str):
        return None
    clean_exe = exe.strip()
    if not clean_exe:
        return None
    if any(ch in clean_exe for ch in ('"', "%")) or any(ord(ch) < 32 for ch in clean_exe):
        return None
    if clean_exe.startswith("\\\\") or clean_exe.startswith("//"):
        return None
    exe_path = Path(clean_exe)
    if not exe_path.is_absolute() or not exe_path.drive:
        return None
    if exe_path.suffix.lower() != ".exe":
        return None

    return f'"{clean_exe}" --minimized'


def is_startup_enabled() -> bool:
    """Check whether SP616EBridge is registered under HKCU Run."""
    if os.name != "nt" or winreg is None:
        return False
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, STARTUP_RUN_KEY_PATH, 0, winreg.KEY_READ
        ) as key:
            value, _reg_type = winreg.QueryValueEx(key, STARTUP_VALUE_NAME)
            return isinstance(value, str) and bool(value.strip())
    except FileNotFoundError:
        return False
    except OSError:
        return False


def set_startup_enabled(
    enabled: bool,
    executable_path: str | None = None,
    is_frozen: bool | None = None,
) -> tuple[bool, str | None]:
    """Enable or disable HKCU Run startup registration without UAC."""
    if os.name != "nt" or winreg is None:
        return False, "Windows Registry is only available on Windows."

    if not enabled:
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                STARTUP_RUN_KEY_PATH,
                0,
                winreg.KEY_SET_VALUE,
            ) as key:
                try:
                    winreg.DeleteValue(key, STARTUP_VALUE_NAME)
                except FileNotFoundError:
                    pass
            return True, None
        except OSError as exc:
            return False, f"Could not remove startup entry: {exc}"

    command = build_startup_command(
        executable_path=executable_path, is_frozen=is_frozen
    )
    if command is None:
        return (
            False,
            "Startup registration is only active in packaged (.exe) builds.",
        )

    try:
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER,
            STARTUP_RUN_KEY_PATH,
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            winreg.SetValueEx(
                key, STARTUP_VALUE_NAME, 0, winreg.REG_SZ, command
            )
        return True, None
    except OSError as exc:
        return False, f"Could not write startup entry: {exc}"
