"""Safe closing/minimizing logic for distracting windows and single browser tabs."""

from __future__ import annotations

import ctypes
import os
import time
from ctypes import wintypes
from dataclasses import dataclass
from typing import Callable, Optional

from focuswatcher.window_inspector import WindowSnapshot, get_active_window

SW_MINIMIZE = 6
WM_CLOSE = 0x0010
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_LWIN = 0x5B
VK_RWIN = 0x5C
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1
VK_LMENU = 0xA4
VK_RMENU = 0xA5
VK_W = 0x57

_GUARDED_MODIFIERS: tuple[int, ...] = (
    VK_SHIFT,
    VK_LSHIFT,
    VK_RSHIFT,
    VK_MENU,
    VK_LMENU,
    VK_RMENU,
    VK_LWIN,
    VK_RWIN,
)


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", _MOUSEINPUT),
        ("ki", _KEYBDINPUT),
        ("hi", _HARDWAREINPUT),
    ]


class _INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("union", _INPUT_UNION),
    ]


@dataclass(frozen=True)
class CloseResult:
    """Outcome of attempting to close or minimize a distracting target."""

    action: str
    detail: str


def _ensure_safe_modifier_state(user32) -> bool:
    """Release held Shift/Alt/Win modifiers and abort if any remain physically pressed."""
    held = [vk for vk in _GUARDED_MODIFIERS if int(user32.GetAsyncKeyState(vk)) & 0x8000]
    if not held:
        return True

    rel_inputs = (_INPUT * len(held))()
    for idx, vk in enumerate(held):
        rel_inputs[idx].type = INPUT_KEYBOARD
        rel_inputs[idx].union.ki = _KEYBDINPUT(
            wVk=vk, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=0
        )
    user32.SendInput(len(held), ctypes.byref(rel_inputs), ctypes.sizeof(_INPUT))
    time.sleep(0.01)

    still_held = any(int(user32.GetAsyncKeyState(vk)) & 0x8000 for vk in _GUARDED_MODIFIERS)
    return not still_held


def send_ctrl_w() -> bool:
    """Send Ctrl+W via Win32 SendInput to close only the active browser tab."""
    user32 = ctypes.windll.user32
    if not _ensure_safe_modifier_state(user32):
        return False

    down_inputs = (_INPUT * 2)()
    for idx, vk in enumerate((VK_CONTROL, VK_W)):
        down_inputs[idx].type = INPUT_KEYBOARD
        down_inputs[idx].union.ki = _KEYBDINPUT(wVk=vk, wScan=0, dwFlags=0, time=0, dwExtraInfo=0)
    sent_down = user32.SendInput(2, ctypes.byref(down_inputs), ctypes.sizeof(_INPUT))
    time.sleep(0.02)

    up_inputs = (_INPUT * 2)()
    for idx, vk in enumerate((VK_W, VK_CONTROL)):
        up_inputs[idx].type = INPUT_KEYBOARD
        up_inputs[idx].union.ki = _KEYBDINPUT(
            wVk=vk, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=0
        )
    sent_up = user32.SendInput(2, ctypes.byref(up_inputs), ctypes.sizeof(_INPUT))
    return sent_down == 2 and sent_up == 2


def close_target(
    target: WindowSnapshot,
    protected_editors: list[str],
    inspector: Callable[[], Optional[WindowSnapshot]] = get_active_window,
    ctrl_w_sender: Callable[[], bool] = send_ctrl_w,
    window_minimizer: Optional[Callable[[int], None]] = None,
    window_closer: Optional[Callable[[int], None]] = None,
) -> CloseResult:
    """Re-verify the active window/tab and safely close a tab, minimize, or close the window."""
    user32 = ctypes.windll.user32
    current = inspector()
    if current is not None and current.pid == os.getpid():
        user32.SetForegroundWindow(target.hwnd)
        time.sleep(0.05)
        current = inspector()

    if current is None or current.hwnd != target.hwnd or current.fingerprint != target.fingerprint:
        return CloseResult("already_switched", "Fenster oder Tab wurde bereits gewechselt.")

    minimize_fn = window_minimizer or (lambda hwnd: user32.ShowWindow(hwnd, SW_MINIMIZE))
    close_fn = window_closer or (lambda hwnd: user32.PostMessageW(hwnd, WM_CLOSE, 0, 0))

    if target.is_browser:
        if current.tab_count == 1:
            minimize_fn(target.hwnd)
            return CloseResult(
                "minimized_last_tab",
                f"Letzter Tab in {target.process_name} erkannt – Browser minimiert statt geschlossen.",
            )
        if ctrl_w_sender is send_ctrl_w:
            if int(user32.GetForegroundWindow()) != target.hwnd:
                user32.SetForegroundWindow(target.hwnd)
                time.sleep(0.05)
            if int(user32.GetForegroundWindow()) != target.hwnd:
                minimize_fn(target.hwnd)
                return CloseResult(
                    "minimized_window",
                    f"{target.process_name} minimiert (Vordergrundfokus konnte nicht aktiviert werden).",
                )
        if not ctrl_w_sender():
            if ctrl_w_sender is send_ctrl_w:
                minimize_fn(target.hwnd)
                return CloseResult(
                    "minimized_window",
                    f"{target.process_name} minimiert (Ctrl+W nicht sicher ausführbar).",
                )
            return CloseResult("failed", f"Tab in {target.process_name} konnte nicht per Ctrl+W geschlossen werden.")
        return CloseResult("closed_tab", f"Aktiver Tab in {target.process_name} geschlossen.")

    protected_set = {p.lower().strip() for p in protected_editors}
    if target.process_name.lower() in protected_set:
        minimize_fn(target.hwnd)
        return CloseResult(
            "minimized_protected",
            f"{target.process_name} minimiert (geschütztes Arbeitsprogramm).",
        )

    close_fn(target.hwnd)
    return CloseResult("closed_window", f"Fenster {target.process_name} geschlossen.")
