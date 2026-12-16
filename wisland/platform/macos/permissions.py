# -*- coding: utf-8 -*-
"""macOS 隐私权限检查与申请。"""
from __future__ import annotations


def screen_capture_trusted() -> bool:
    try:
        import Quartz
        return bool(Quartz.CGPreflightScreenCaptureAccess())
    except Exception:  # noqa: BLE001
        return False


def request_screen_capture() -> bool:
    try:
        import Quartz
        return bool(Quartz.CGRequestScreenCaptureAccess())
    except Exception:  # noqa: BLE001
        return False


def accessibility_trusted(prompt: bool = False) -> bool:
    try:
        from ApplicationServices import AXIsProcessTrustedWithOptions
        opt = {"AXTrustedCheckOptionPrompt": bool(prompt)}
        return bool(AXIsProcessTrustedWithOptions(opt))
    except Exception:  # noqa: BLE001
        return False


def microphone_trusted() -> bool:
    try:
        from AVFoundation import AVCaptureDevice, AVMediaTypeAudio
        status = AVCaptureDevice.authorizationStatusForMediaType_(AVMediaTypeAudio)
        return int(status) == 3       # AVAuthorizationStatusAuthorized
    except Exception:  # noqa: BLE001
        return False


def request_microphone():
    try:
        from AVFoundation import AVCaptureDevice, AVMediaTypeAudio
        AVCaptureDevice.requestAccessForMediaType_completionHandler_(AVMediaTypeAudio, lambda _ok: None)
    except Exception:  # noqa: BLE001
        pass


def status() -> dict:
    return {
        "screen_recording": screen_capture_trusted(),
        "accessibility": accessibility_trusted(False),
        "microphone": microphone_trusted(),
    }