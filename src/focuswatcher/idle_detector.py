"""Win32 user-idle detection and WASAPI media-audio check for FocusWatcher."""

from __future__ import annotations

import ctypes
import time
from ctypes import POINTER, Structure, byref, c_float, c_int, c_uint32, c_void_p
from typing import Callable, Iterable

import comtypes
import psutil
from comtypes import CLSCTX_ALL, COMMETHOD, GUID, IUnknown

DEFAULT_IGNORED_AUDIO_APPS: tuple[str, ...] = (
    "Spotify.exe",
    "FocusWatcher.exe",
    "Discord.exe",
)

_IID_IMMDeviceEnumerator = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
_CLSID_MMDeviceEnumerator = GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
_IID_IAudioSessionManager2 = GUID("{77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F}")
_IID_IAudioSessionControl2 = GUID("{BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D}")
_IID_IAudioMeterInformation = GUID("{C02216F6-8C67-4B5B-9D00-D008E73E0064}")

_AUDIO_SESSION_STATE_ACTIVE = 1
_COINIT_MULTITHREADED = 0x0
_S_OK = 0
_S_FALSE = 1
_RPC_E_CHANGED_MODE = 0x80010106


class _LASTINPUTINFO(Structure):
    _fields_ = [("cbSize", c_uint32), ("dwTime", c_uint32)]


class _IAudioMeterInformation(IUnknown):
    _iid_ = _IID_IAudioMeterInformation
    _methods_ = [
        COMMETHOD([], ctypes.HRESULT, "GetPeakValue", (["out"], POINTER(c_float), "pfPeak")),
    ]


class _IAudioSessionControl(IUnknown):
    _iid_ = GUID("{F4B1A599-7266-4319-A8CA-E70ACB11E8CD}")
    _methods_ = [
        COMMETHOD([], ctypes.HRESULT, "GetState", (["out"], POINTER(c_int), "pRetVal")),
        COMMETHOD([], ctypes.HRESULT, "GetDisplayName", (["out"], POINTER(ctypes.c_wchar_p), "pRetVal")),
        COMMETHOD(
            [],
            ctypes.HRESULT,
            "SetDisplayName",
            (["in"], ctypes.c_wchar_p, "Value"),
            (["in"], POINTER(GUID), "EventContext"),
        ),
        COMMETHOD([], ctypes.HRESULT, "GetIconPath", (["out"], POINTER(ctypes.c_wchar_p), "pRetVal")),
        COMMETHOD(
            [],
            ctypes.HRESULT,
            "SetIconPath",
            (["in"], ctypes.c_wchar_p, "Value"),
            (["in"], POINTER(GUID), "EventContext"),
        ),
        COMMETHOD([], ctypes.HRESULT, "GetGroupingParam", (["out"], POINTER(GUID), "pRetVal")),
        COMMETHOD(
            [],
            ctypes.HRESULT,
            "SetGroupingParam",
            (["in"], POINTER(GUID), "Override"),
            (["in"], POINTER(GUID), "EventContext"),
        ),
        COMMETHOD([], ctypes.HRESULT, "RegisterAudioSessionNotification", (["in"], c_void_p, "NewNotifications")),
        COMMETHOD([], ctypes.HRESULT, "UnregisterAudioSessionNotification", (["in"], c_void_p, "NewNotifications")),
    ]


class _IAudioSessionControl2(_IAudioSessionControl):
    _iid_ = _IID_IAudioSessionControl2
    _methods_ = [
        COMMETHOD([], ctypes.HRESULT, "GetSessionIdentifier", (["out"], POINTER(ctypes.c_wchar_p), "pRetVal")),
        COMMETHOD(
            [], ctypes.HRESULT, "GetSessionInstanceIdentifier", (["out"], POINTER(ctypes.c_wchar_p), "pRetVal")
        ),
        COMMETHOD([], ctypes.HRESULT, "GetProcessId", (["out"], POINTER(c_uint32), "pRetVal")),
        COMMETHOD([], ctypes.HRESULT, "IsSystemSoundsSession"),
        COMMETHOD([], ctypes.HRESULT, "SetDuckingPreference", (["in"], c_int, "optOut")),
    ]


class _IAudioSessionEnumerator(IUnknown):
    _iid_ = GUID("{E2F5BB11-0570-40CA-ACDD-3AA01277DEE8}")
    _methods_ = [
        COMMETHOD([], ctypes.HRESULT, "GetCount", (["out"], POINTER(c_int), "SessionCount")),
        COMMETHOD(
            [],
            ctypes.HRESULT,
            "GetSession",
            (["in"], c_int, "SessionCount"),
            (["out"], POINTER(POINTER(_IAudioSessionControl)), "Session"),
        ),
    ]


class _IAudioSessionManager(IUnknown):
    _iid_ = GUID("{BFA971F1-4D5E-40BB-935E-967039BFBEE4}")
    _methods_ = [
        COMMETHOD(
            [],
            ctypes.HRESULT,
            "GetAudioSessionControl",
            (["in"], POINTER(GUID), "AudioSessionGuid"),
            (["in"], c_uint32, "StreamFlags"),
            (["out"], POINTER(POINTER(_IAudioSessionControl)), "SessionControl"),
        ),
        COMMETHOD(
            [],
            ctypes.HRESULT,
            "GetSimpleAudioVolume",
            (["in"], POINTER(GUID), "AudioSessionGuid"),
            (["in"], c_uint32, "StreamFlags"),
            (["out"], POINTER(c_void_p), "AudioVolume"),
        ),
    ]


class _IAudioSessionManager2(_IAudioSessionManager):
    _iid_ = _IID_IAudioSessionManager2
    _methods_ = [
        COMMETHOD(
            [],
            ctypes.HRESULT,
            "GetSessionEnumerator",
            (["out"], POINTER(POINTER(_IAudioSessionEnumerator)), "SessionEnum"),
        ),
    ]


class _IMMDevice(IUnknown):
    _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
    _methods_ = [
        COMMETHOD(
            [],
            ctypes.HRESULT,
            "Activate",
            (["in"], POINTER(GUID), "iid"),
            (["in"], c_uint32, "dwClsCtx"),
            (["in"], c_void_p, "pActivationParams"),
            (["out"], POINTER(c_void_p), "ppInterface"),
        ),
    ]


class _IMMDeviceEnumerator(IUnknown):
    _iid_ = _IID_IMMDeviceEnumerator
    _methods_ = [
        COMMETHOD(
            [],
            ctypes.HRESULT,
            "EnumAudioEndpoints",
            (["in"], c_int, "dataFlow"),
            (["in"], c_uint32, "dwStateMask"),
            (["out"], POINTER(c_void_p), "ppDevices"),
        ),
        COMMETHOD(
            [],
            ctypes.HRESULT,
            "GetDefaultAudioEndpoint",
            (["in"], c_int, "dataFlow"),
            (["in"], c_int, "role"),
            (["out"], POINTER(POINTER(_IMMDevice)), "ppEndpoint"),
        ),
    ]


def get_idle_seconds() -> float:
    """Return seconds elapsed since the last Windows mouse or keyboard input."""
    try:
        lii = _LASTINPUTINFO(ctypes.sizeof(_LASTINPUTINFO), 0)
        if not ctypes.windll.user32.GetLastInputInfo(byref(lii)):
            return 0.0
        tick = ctypes.windll.kernel32.GetTickCount()
        elapsed_ms = (int(tick) - int(lii.dwTime)) & 0xFFFFFFFF
        return max(0.0, elapsed_ms / 1000.0)
    except Exception:
        return 0.0


def has_active_media_audio(
    ignored_apps: Iterable[str] = DEFAULT_IGNORED_AUDIO_APPS,
    peak_threshold: float = 0.002,
) -> bool:
    """Return True if any non-ignored process is currently outputting audio via WASAPI."""
    ignored_lower = {app.strip().lower() for app in ignored_apps if app and app.strip()}
    ole32 = ctypes.windll.ole32
    try:
        hr = ole32.CoInitializeEx(c_void_p(0), c_uint32(_COINIT_MULTITHREADED))
    except Exception:
        return False

    hr_u32 = int(hr) & 0xFFFFFFFF
    if hr_u32 in (_S_OK, _S_FALSE):
        should_uninit = True
    elif hr_u32 == _RPC_E_CHANGED_MODE:
        # Thread already initialized COM in another apartment mode; do not uninitialize it.
        should_uninit = False
    else:
        return False

    try:
        enum = comtypes.CoCreateInstance(
            _CLSID_MMDeviceEnumerator, _IMMDeviceEnumerator, CLSCTX_ALL
        )
        # eRender=0, eMultimedia=1
        device = enum.GetDefaultAudioEndpoint(0, 1)
        iface_ptr = device.Activate(byref(_IID_IAudioSessionManager2), CLSCTX_ALL, None)
        mgr = ctypes.cast(iface_ptr, POINTER(_IAudioSessionManager2))
        sess_enum = mgr.GetSessionEnumerator()
        count = sess_enum.GetCount()
        for idx in range(count):
            try:
                ctl = sess_enum.GetSession(idx)
                if not ctl or ctl.GetState() != _AUDIO_SESSION_STATE_ACTIVE:
                    continue
                ctl2 = ctl.QueryInterface(_IAudioSessionControl2)
                pid = int(ctl2.GetProcessId())
                if pid == 0:
                    continue
                if ignored_lower:
                    try:
                        proc_name = psutil.Process(pid).name().lower()
                    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                        proc_name = ""
                    if proc_name in ignored_lower:
                        continue
                peak = float(ctl.QueryInterface(_IAudioMeterInformation).GetPeakValue())
                if peak > peak_threshold:
                    return True
            except Exception:
                continue
        return False
    except Exception:
        return False
    finally:
        if should_uninit:
            try:
                ole32.CoUninitialize()
            except Exception:
                pass


class IdlePhoneWatcher:
    """Evaluates idle time and recent media audio to drive the no-phone overlay."""

    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        media_grace_seconds: float = 8.0,
    ) -> None:
        self._clock = clock
        self._media_grace_seconds = float(media_grace_seconds)
        self._active = False
        self._last_media_audio_ts = -1e9
        self._anchor_ts = self._clock()

    @property
    def is_active(self) -> bool:
        return self._active

    def reset(self) -> None:
        """Reset idle tracking anchor and clear any active reminder state."""
        self._active = False
        self._last_media_audio_ts = -1e9
        self._anchor_ts = self._clock()

    def evaluate(
        self,
        idle_seconds: float,
        media_audio_active: bool,
        threshold_seconds: int,
        enabled: bool,
    ) -> str:
        """Return state transition action: show, hide, keep_shown, or keep_hidden."""
        if not enabled:
            if self._active:
                self._active = False
                return "hide"
            return "keep_hidden"

        now = self._clock()
        if media_audio_active:
            self._last_media_audio_ts = now
        media_recent = (now - self._last_media_audio_ts) < self._media_grace_seconds

        if self._active:
            if idle_seconds < 1.5 or media_recent:
                self._active = False
                self._anchor_ts = now
                return "hide"
            return "keep_shown"

        if media_recent:
            self._anchor_ts = now
            return "keep_hidden"

        effective_idle = min(max(0.0, float(idle_seconds)), max(0.0, now - self._anchor_ts))
        if effective_idle >= max(10, int(threshold_seconds)):
            self._active = True
            return "show"
        return "keep_hidden"
