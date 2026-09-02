from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes


def disable_background_throttling() -> bool:
    """Pede ao Windows que não reduza a velocidade do processo sem foco."""
    if sys.platform != "win32":
        return False
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        class PowerThrottlingState(ctypes.Structure):
            _fields_ = [
                ("Version", wintypes.DWORD),
                ("ControlMask", wintypes.DWORD),
                ("StateMask", wintypes.DWORD),
            ]

        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.SetProcessInformation.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            wintypes.LPVOID,
            wintypes.DWORD,
        ]
        kernel32.SetProcessInformation.restype = wintypes.BOOL

        # ProcessPowerThrottling = 4; controlar EXECUTION_SPEED com StateMask
        # zerado exclui este processo da redução dinâmica de frequência.
        execution_speed = 0x1
        state = PowerThrottlingState(1, execution_speed, 0)
        return bool(
            kernel32.SetProcessInformation(
                kernel32.GetCurrentProcess(),
                4,
                ctypes.byref(state),
                ctypes.sizeof(state),
            )
        )
    except (AttributeError, OSError, TypeError, ValueError):
        return False


def prioritize_current_thread() -> bool:
    """Eleva somente a thread de tracking, mantendo o restante em prioridade normal."""
    if sys.platform != "win32":
        return False
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentThread.restype = wintypes.HANDLE
        kernel32.SetThreadPriority.argtypes = [wintypes.HANDLE, ctypes.c_int]
        kernel32.SetThreadPriority.restype = wintypes.BOOL
        thread_priority_above_normal = 1
        return bool(
            kernel32.SetThreadPriority(
                kernel32.GetCurrentThread(),
                thread_priority_above_normal,
            )
        )
    except (AttributeError, OSError, TypeError, ValueError):
        return False


def is_foreground_window(window_id: int) -> bool:
    """Retorna se o HWND (ou sua janela raiz) é a janela ativa do Windows."""
    if sys.platform != "win32":
        return True
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetAncestor.restype = wintypes.HWND
        hwnd = wintypes.HWND(int(window_id))
        root = user32.GetAncestor(hwnd, 2)  # GA_ROOT
        foreground = user32.GetForegroundWindow()
        return bool(foreground and foreground in {hwnd.value, root})
    except (AttributeError, OSError, TypeError, ValueError):
        # Falhar aberto preserva o preview em versões antigas do Windows.
        return True
