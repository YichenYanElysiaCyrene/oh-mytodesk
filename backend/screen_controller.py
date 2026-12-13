from __future__ import annotations

import asyncio
import ctypes
from ctypes import wintypes
import hashlib
import io
import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

import httpx
import mss
from PIL import Image, ImageDraw

from .ssh_manager import SSHSessionManager

COMPANION_INFO_FILENAME = ".oh_mytodesk_companion.json"
LEGACY_COMPANION_INFO_FILENAME = ".orcadesk_companion.json"

# Standard Windows Virtual-Key mapping for remote desktop input forwarding
VK_MAP: dict[str, int] = {
    "backspace": 0x08,
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "shift": 0x10,
    "ctrl": 0x11,
    "control": 0x11,
    "alt": 0x12,
    "pause": 0x13,
    "capslock": 0x14,
    "escape": 0x1B,
    "esc": 0x1B,
    "space": 0x20,
    " ": 0x20,
    "pageup": 0x21,
    "pagedown": 0x22,
    "end": 0x23,
    "home": 0x24,
    "arrowleft": 0x25,
    "left": 0x25,
    "arrowup": 0x26,
    "up": 0x26,
    "arrowright": 0x27,
    "right": 0x27,
    "arrowdown": 0x28,
    "down": 0x28,
    "printscreen": 0x2C,
    "insert": 0x2D,
    "delete": 0x2E,
    "win": 0x5B,
    "meta": 0x5B,
    "lwin": 0x5B,
    "rwin": 0x5C,
    "contextmenu": 0x5D,
    "f1": 0x70,
    "f2": 0x71,
    "f3": 0x72,
    "f4": 0x73,
    "f5": 0x74,
    "f6": 0x75,
    "f7": 0x76,
    "f8": 0x77,
    "f9": 0x78,
    "f10": 0x79,
    "f11": 0x7A,
    "f12": 0x7B,
    "numlock": 0x90,
    "scrolllock": 0x91,
    ";": 0xBA,
    "=": 0xBB,
    ",": 0xBC,
    "-": 0xBD,
    ".": 0xBE,
    "/": 0xBF,
    "`": 0xC0,
    "[": 0xDB,
    "\\": 0xDC,
    "]": 0xDD,
    "'": 0xDE,
}

BLOCKED_SHORTCUTS = {
    frozenset({"win", "l"}): "锁定系统屏幕 (Win+L)",
    frozenset({"alt", "f4"}): "关闭当前焦点应用 (Alt+F4)",
}

# Win32 SendInput structures for zero-clipboard Unicode text injection
if os.name == "nt":
    ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", wintypes.DWORD),
            ("wParamL", wintypes.WORD),
            ("wParamH", wintypes.WORD),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [
            ("mi", MOUSEINPUT),
            ("ki", KEYBDINPUT),
            ("hi", HARDWAREINPUT),
        ]

    class INPUT(ctypes.Structure):
        _fields_ = [
            ("type", wintypes.DWORD),
            ("union", _INPUT_UNION),
        ]


def _open_mss() -> Any:
    mss_factory = getattr(mss, "MSS", mss.mss)
    return mss_factory()


class LocalDesktopEngine:
    """Captures local interactive screen via MSS and dispatches explicit user UI input events."""

    def __init__(self) -> None:
        self.allow_remote_control: bool = True
        self._monitors_cache: list[dict[str, Any]] | None = None
        self._monitors_cache_ts: float = 0.0
        self._user32 = ctypes.windll.user32 if os.name == "nt" else None
        self._kernel32 = ctypes.windll.kernel32 if os.name == "nt" else None
        if self._user32 is not None and self._kernel32 is not None:
            self._configure_win32_signatures()
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
            except Exception:
                try:
                    self._user32.SetProcessDPIAware()
                except Exception:
                    pass

    def _configure_win32_signatures(self) -> None:
        assert self._user32 is not None and self._kernel32 is not None
        # 64-bit pointer-safe Win32 clipboard & memory signatures
        self._user32.OpenClipboard.argtypes = [wintypes.HWND]
        self._user32.OpenClipboard.restype = wintypes.BOOL
        self._user32.CloseClipboard.argtypes = []
        self._user32.CloseClipboard.restype = wintypes.BOOL
        self._user32.EmptyClipboard.argtypes = []
        self._user32.EmptyClipboard.restype = wintypes.BOOL
        self._user32.GetClipboardData.argtypes = [wintypes.UINT]
        self._user32.GetClipboardData.restype = ctypes.c_void_p
        self._user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
        self._user32.SetClipboardData.restype = ctypes.c_void_p

        self._kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
        self._kernel32.GlobalAlloc.restype = ctypes.c_void_p
        self._kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        self._kernel32.GlobalLock.restype = ctypes.c_void_p
        self._kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        self._kernel32.GlobalUnlock.restype = wintypes.BOOL
        self._kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
        self._kernel32.GlobalFree.restype = ctypes.c_void_p

    def get_monitors(self, force_refresh: bool = False) -> list[dict[str, Any]]:
        now = time.monotonic()
        if (
            not force_refresh
            and self._monitors_cache is not None
            and (now - self._monitors_cache_ts) < 2.0
        ):
            return self._monitors_cache

        with _open_mss() as sct:
            # sct.monitors[0] is combined virtual screen; [1..] are physical monitors
            monitors = []
            for idx, m in enumerate(sct.monitors[1:], start=1):
                monitors.append(
                    {
                        "index": idx,
                        "left": m["left"],
                        "top": m["top"],
                        "width": m["width"],
                        "height": m["height"],
                    }
                )
            if not monitors and sct.monitors:
                m0 = sct.monitors[0]
                monitors.append(
                    {
                        "index": 1,
                        "left": m0["left"],
                        "top": m0["top"],
                        "width": m0["width"],
                        "height": m0["height"],
                    }
                )
            self._monitors_cache = monitors
            self._monitors_cache_ts = now
            return monitors

    def capture_jpeg(
        self, monitor_index: int = 1, quality: int = 65, max_width: int = 1600
    ) -> tuple[bytes, int, int, int]:
        """Capture monitor frame as JPEG bytes, returning (jpeg_bytes, orig_w, orig_h, monitor_count)."""
        phys_count = 1
        orig_w, orig_h = 1920, 1080
        try:
            with _open_mss() as sct:
                phys_count = max(1, len(sct.monitors) - 1)
                # Refresh cached monitor list opportunistically during capture
                self._monitors_cache = [
                    {
                        "index": idx,
                        "left": m["left"],
                        "top": m["top"],
                        "width": m["width"],
                        "height": m["height"],
                    }
                    for idx, m in enumerate(sct.monitors[1:], start=1)
                ] or self._monitors_cache
                self._monitors_cache_ts = time.monotonic()

                idx = max(1, min(monitor_index, phys_count))
                mon = sct.monitors[idx]
                orig_w, orig_h = int(mon["width"]), int(mon["height"])
                shot = sct.grab(mon)
                img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")

                # Draw cursor indicator on frame for visual remote control feedback
                if self._user32 is not None:
                    pt = wintypes.POINT()
                    if self._user32.GetCursorPos(ctypes.byref(pt)):
                        rel_x = pt.x - mon["left"]
                        rel_y = pt.y - mon["top"]
                        if 0 <= rel_x < orig_w and 0 <= rel_y < orig_h:
                            draw = ImageDraw.Draw(img)
                            r = max(5, int(orig_w / 240))
                            draw.ellipse(
                                (rel_x - r, rel_y - r, rel_x + r, rel_y + r),
                                outline=(0, 230, 255),
                                width=2,
                            )
                            draw.ellipse(
                                (rel_x - 2, rel_y - 2, rel_x + 2, rel_y + 2),
                                fill=(255, 255, 255),
                            )
        except Exception as exc:
            # Windows secure desktop / lock screen (Winlogon) blocks user-mode GDI BitBlt;
            # render a clean status frame and automatically resume live capture once unlocked.
            img = self._render_status_frame(str(exc))

        if max_width > 0 and img.width > max_width:
            ratio = max_width / float(img.width)
            new_size = (max_width, max(1, int(img.height * ratio)))
            img = img.resize(new_size, Image.Resampling.BILINEAR)

        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=max(20, min(92, quality)), optimize=False)
        return (buf.getvalue(), orig_w, orig_h, phys_count)

    @staticmethod
    def _render_status_frame(reason: str) -> Image.Image:
        img = Image.new("RGB", (1280, 720), (12, 18, 30))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle((260, 230, 1020, 490), radius=20, fill=(20, 29, 46), outline=(56, 189, 248), width=3)
        ts = time.strftime("%H:%M:%S")
        draw.text((310, 290), "oh-mytodesk Remote Screen — Waiting for Active Desktop", fill=(226, 232, 240))
        draw.text((310, 340), "Target desktop is currently on Windows Lock Screen / UAC.", fill=(226, 232, 240))
        draw.text((310, 380), "Live video stream will resume automatically once unlocked.", fill=(148, 163, 184))
        draw.text((310, 425), f"Heartbeat: {ts} | Detail: {reason[:64]}", fill=(100, 116, 139))
        return img

    def dispatch_input(self, event: dict[str, Any]) -> dict[str, Any]:
        if not self.allow_remote_control:
            return {"ok": False, "error": "被控端已关闭键鼠控制权限（仅允许观看画面）"}
        if self._user32 is None:
            return {"ok": False, "error": "当前仅在 Windows 交互会话启用原生键鼠事件"}

        kind = event.get("kind")
        if kind == "mouse":
            return self._handle_mouse(event)
        if kind == "key":
            return self._handle_key(event)
        return {"ok": False, "error": f"未知输入类型: {kind}"}

    def _handle_mouse(self, event: dict[str, Any]) -> dict[str, Any]:
        assert self._user32 is not None
        monitors = self.get_monitors()
        mon_idx = max(1, min(int(event.get("monitor", 1)), len(monitors)))
        mon = monitors[mon_idx - 1]

        nx = max(0.0, min(1.0, float(event.get("x", 0.5))))
        ny = max(0.0, min(1.0, float(event.get("y", 0.5))))
        abs_x = int(mon["left"] + nx * max(1, mon["width"] - 1))
        abs_y = int(mon["top"] + ny * max(1, mon["height"] - 1))

        action = event.get("action", "move")
        button = event.get("button", "left")
        self._user32.SetCursorPos(abs_x, abs_y)

        # Win32 mouse_event flags
        down_flag = {"left": 0x0002, "right": 0x0008, "middle": 0x0020}.get(button, 0x0002)
        up_flag = {"left": 0x0004, "right": 0x0010, "middle": 0x0040}.get(button, 0x0004)

        if action == "move":
            pass
        elif action == "down":
            self._user32.mouse_event(down_flag, 0, 0, 0, 0)
        elif action == "up":
            self._user32.mouse_event(up_flag, 0, 0, 0, 0)
        elif action == "click":
            self._user32.mouse_event(down_flag, 0, 0, 0, 0)
            self._user32.mouse_event(up_flag, 0, 0, 0, 0)
        elif action == "dblclick":
            for _ in range(2):
                self._user32.mouse_event(down_flag, 0, 0, 0, 0)
                self._user32.mouse_event(up_flag, 0, 0, 0, 0)
        elif action == "wheel":
            delta = int(event.get("delta", -120))
            self._user32.mouse_event(0x0800, 0, 0, delta, 0)

        return {"ok": True}

    def _handle_key(self, event: dict[str, Any]) -> dict[str, Any]:
        assert self._user32 is not None
        action = event.get("action", "press")
        allow_unsafe = bool(event.get("allow_unsafe", False))

        if action == "text":
            text = str(event.get("text", ""))
            if text:
                if not self._send_unicode_text(text):
                    self._set_clipboard_text(text)
                    self._tap_combo(["ctrl", "v"])
            return {"ok": True}

        if action == "hotkey":
            combo_str = str(event.get("combo", ""))
            parts = [p.strip().lower() for p in combo_str.split("+") if p.strip()]
            normalized = frozenset("win" if p in ("meta", "lwin", "rwin") else p for p in parts)
            if not allow_unsafe and normalized in BLOCKED_SHORTCUTS:
                return {
                    "ok": False,
                    "blocked": True,
                    "error": f"安全锁已拦截高危系统热键：{BLOCKED_SHORTCUTS[normalized]}（可在顶部控制条解锁）",
                }
            self._tap_combo(parts)
            return {"ok": True}

        raw_key = str(event.get("key", ""))
        key_name = raw_key.lower()
        vk_info = self._resolve_vk_with_shift(raw_key)
        if vk_info is None:
            # Fallback to direct Unicode injection for single printable symbols/non-ASCII chars
            if len(raw_key) == 1 and action == "press" and self._send_unicode_text(raw_key):
                return {"ok": True}
            return {"ok": False, "error": f"未映射按键: {key_name}"}

        vk, needs_shift = vk_info
        if action == "down":
            if needs_shift:
                self._user32.keybd_event(0x10, 0, 0, 0)
            self._user32.keybd_event(vk, 0, 0, 0)
        elif action == "up":
            self._user32.keybd_event(vk, 0, 0x0002, 0)
            if needs_shift:
                self._user32.keybd_event(0x10, 0, 0x0002, 0)
        else:
            if needs_shift:
                self._user32.keybd_event(0x10, 0, 0, 0)
            self._user32.keybd_event(vk, 0, 0, 0)
            self._user32.keybd_event(vk, 0, 0x0002, 0)
            if needs_shift:
                self._user32.keybd_event(0x10, 0, 0x0002, 0)
        return {"ok": True}

    def _send_unicode_text(self, text: str) -> bool:
        """Type Unicode string directly via Win32 SendInput(KEYEVENTF_UNICODE) without clobbering clipboard."""
        if os.name != "nt" or self._user32 is None or not text:
            return False
        try:
            utf16_bytes = text.encode("utf-16-le")
            code_units = [
                int.from_bytes(utf16_bytes[i : i + 2], "little")
                for i in range(0, len(utf16_bytes), 2)
            ]
            inputs = (INPUT * (len(code_units) * 2))()
            KEYEVENTF_UNICODE = 0x0004
            KEYEVENTF_KEYUP = 0x0002
            INPUT_KEYBOARD = 1
            for idx, unit in enumerate(code_units):
                down_in = inputs[idx * 2]
                down_in.type = INPUT_KEYBOARD
                down_in.union.ki = KEYBDINPUT(0, unit, KEYEVENTF_UNICODE, 0, 0)

                up_in = inputs[idx * 2 + 1]
                up_in.type = INPUT_KEYBOARD
                up_in.union.ki = KEYBDINPUT(0, unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, 0)

            sent = self._user32.SendInput(len(inputs), ctypes.byref(inputs), ctypes.sizeof(INPUT))
            return int(sent) == len(inputs)
        except Exception:
            return False

    def _tap_combo(self, parts: list[str]) -> None:
        assert self._user32 is not None
        vks = [v for v in (self._resolve_vk(p) for p in parts) if v is not None]
        for vk in vks:
            self._user32.keybd_event(vk, 0, 0, 0)
        time.sleep(0.02)
        for vk in reversed(vks):
            self._user32.keybd_event(vk, 0, 0x0002, 0)

    def _resolve_vk(self, key_name: str) -> int | None:
        low = key_name.lower()
        if low in VK_MAP:
            return VK_MAP[low]
        if len(key_name) == 1:
            ch = key_name.upper()
            if "A" <= ch <= "Z" or "0" <= ch <= "9":
                return ord(ch)
            if self._user32 is not None:
                res = self._user32.VkKeyScanW(ord(key_name))
                if res != -1:
                    return res & 0xFF
        return None

    def _resolve_vk_with_shift(self, raw_key: str) -> tuple[int, bool] | None:
        low = raw_key.lower()
        if low in VK_MAP and len(raw_key) > 1:
            return (VK_MAP[low], False)
        if raw_key == " ":
            return (0x20, False)
        if len(raw_key) == 1:
            if "a" <= raw_key <= "z":
                return (ord(raw_key.upper()), False)
            if "A" <= raw_key <= "Z":
                return (ord(raw_key), True)
            if "0" <= raw_key <= "9":
                return (ord(raw_key), False)
            if self._user32 is not None:
                res = self._user32.VkKeyScanW(ord(raw_key))
                if res != -1:
                    vk = res & 0xFF
                    shift_state = (res >> 8) & 0xFF
                    return (vk, bool(shift_state & 1))
            if low in VK_MAP:
                return (VK_MAP[low], False)
        return None

    def get_clipboard_text(self) -> str:
        if os.name != "nt":
            return ""
        # Fast native Win32 CF_UNICODETEXT read (< 0.2ms)
        if self._user32 is not None and self._kernel32 is not None:
            CF_UNICODETEXT = 13
            for _ in range(3):
                if self._user32.OpenClipboard(None):
                    try:
                        handle = self._user32.GetClipboardData(CF_UNICODETEXT)
                        if not handle:
                            return ""
                        ptr = self._kernel32.GlobalLock(handle)
                        if not ptr:
                            return ""
                        try:
                            return ctypes.wstring_at(ptr)
                        finally:
                            self._kernel32.GlobalUnlock(handle)
                    finally:
                        self._user32.CloseClipboard()
                time.sleep(0.01)

        # Fallback to PowerShell if clipboard remained locked
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Sta", "-Command", "Get-Clipboard -Raw"],
            capture_output=True,
            text=True,
            timeout=3,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return proc.stdout if proc.returncode == 0 else ""

    def _set_clipboard_text(self, text: str) -> None:
        if os.name != "nt":
            return
        # Fast native Win32 CF_UNICODETEXT write (< 0.2ms)
        if self._user32 is not None and self._kernel32 is not None:
            CF_UNICODETEXT = 13
            GMEM_MOVEABLE = 0x0002
            encoded = text.encode("utf-16-le") + b"\x00\x00"
            for _ in range(3):
                if self._user32.OpenClipboard(None):
                    h_mem = None
                    try:
                        self._user32.EmptyClipboard()
                        h_mem = self._kernel32.GlobalAlloc(GMEM_MOVEABLE, len(encoded))
                        if h_mem:
                            ptr = self._kernel32.GlobalLock(h_mem)
                            if ptr:
                                ctypes.memmove(ptr, encoded, len(encoded))
                                self._kernel32.GlobalUnlock(h_mem)
                                if self._user32.SetClipboardData(CF_UNICODETEXT, h_mem):
                                    h_mem = None  # System owns handle after SetClipboardData succeeds
                                    return
                    finally:
                        if h_mem:
                            self._kernel32.GlobalFree(h_mem)
                        self._user32.CloseClipboard()
                time.sleep(0.01)

        subprocess.run(
            ["powershell.exe", "-NoProfile", "-Sta", "-Command", "$input | Set-Clipboard"],
            input=text,
            text=True,
            timeout=3,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )


class ScreenStreamCoordinator:
    """Bridges local or SSH-tunneled OrcaDesk Companion screen streams and external tools (ToDesk / RDP)."""

    def __init__(self, ssh_manager: SSHSessionManager, local_engine: LocalDesktopEngine) -> None:
        self.ssh_manager = ssh_manager
        self.local_engine = local_engine
        self.server_port: int = 0
        self.companion_token: str = ""
        self._forwarded_ports: dict[str, tuple[int, str]] = {}
        self._x11_modes: dict[str, str] = {}
        self._http_client: httpx.AsyncClient | None = None
        self.ssh_manager.register_close_callback(self.on_session_closed)

    def on_session_closed(self, slot_id: str) -> None:
        self._forwarded_ports.pop(slot_id, None)
        self._x11_modes.pop(slot_id, None)

    def _get_http_client(self) -> httpx.AsyncClient:
        if self._http_client is None or self._http_client.is_closed:
            self._http_client = httpx.AsyncClient(
                timeout=httpx.Timeout(4.0, connect=2.0),
                limits=httpx.Limits(max_keepalive_connections=8, max_connections=16),
            )
        return self._http_client

    async def aclose(self) -> None:
        if self._http_client is not None and not self._http_client.is_closed:
            await self._http_client.aclose()
            self._http_client = None

    def register_local_companion(self, port: int, token: str) -> None:
        """Write local companion port & session token to user's home dir so SSH loopback/peers can tunnel to it."""
        self.server_port = port
        self.companion_token = token
        info_path = Path.home() / COMPANION_INFO_FILENAME
        payload = {
            "port": port,
            "token": token,
            "pid": os.getpid(),
            "updated_at": time.time(),
        }
        info_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def cleanup_companion_file(self) -> None:
        info_path = Path.home() / COMPANION_INFO_FILENAME
        try:
            if info_path.exists():
                data = json.loads(info_path.read_text(encoding="utf-8"))
                if data.get("pid") == os.getpid():
                    info_path.unlink(missing_ok=True)
        except Exception:
            pass

    async def prepare_screen_target(self, slot_id: str) -> dict[str, Any]:
        """Determine the best visual remote control transport for the given connected slot."""
        sess = self.ssh_manager.get_session(slot_id)
        if not sess:
            raise RuntimeError(f"会话 {slot_id} 未连接")

        if sess.config.mode == "local":
            monitors = await asyncio.to_thread(self.local_engine.get_monitors)
            return {
                "transport": "local_direct",
                "remote_os": sess.remote_os,
                "hostname": sess.remote_hostname,
                "monitors": monitors,
            }

        # Check if remote host has an active OrcaDesk Companion endpoint we can tunnel via SSH
        tunnel_info = await self._ensure_ssh_companion_tunnel(slot_id)
        if tunnel_info is not None:
            local_fwd_port, remote_token = tunnel_info
            try:
                client = self._get_http_client()
                resp = await client.get(
                    f"http://127.0.0.1:{local_fwd_port}/api/companion/info",
                    headers={"X-OhMyToDesk-Token": remote_token},
                )
                if resp.status_code == 200:
                    info = resp.json()
                    return {
                        "transport": "ssh_companion_tunnel",
                        "tunnel_port": local_fwd_port,
                        "remote_os": sess.remote_os,
                        "hostname": sess.remote_hostname,
                        "monitors": info.get("monitors", []),
                    }
            except Exception:
                self._forwarded_ports.pop(slot_id, None)

        # Check if Linux X11 live screenshot capture is available
        if sess.remote_os == "linux" and sess.has_display:
            x11_tool = await self._probe_linux_x11_tool(slot_id)
            if x11_tool:
                self._x11_modes[slot_id] = x11_tool
                return {
                    "transport": "linux_x11",
                    "remote_os": "linux",
                    "hostname": sess.remote_hostname,
                    "monitors": [{"index": 1, "width": 1920, "height": 1080}],
                }

        # Headless Linux (e.g. server-3090) or remote Windows without companion started yet
        return {
            "transport": "telemetry_hud",
            "remote_os": sess.remote_os,
            "hostname": sess.remote_hostname,
            "has_display": sess.has_display,
            "monitors": [],
            "hint": (
                "检测到无图形桌面（或未安装 X11 抓屏组件）的 Linux 主机，已自动切换至实时算力与 GPU 可视化监控面板。"
                if sess.remote_os == "linux"
                else "远端主机尚未开启 oh-mytodesk 桌面伴侣（在远端电脑打开 oh-mytodesk 即可通过当前 SSH 隧道免公网实时控屏），您也可一键唤起 ToDesk 或 RDP 隧道进行远控。"
            ),
        }

    async def _probe_linux_x11_tool(self, slot_id: str) -> str | None:
        probe_cmd = (
            "sh -c '"
            "export DISPLAY=${DISPLAY:-:0}; "
            "if command -v scrot >/dev/null 2>&1; then echo scrot; "
            "elif command -v import >/dev/null 2>&1; then echo imagemagick; "
            "elif command -v ffmpeg >/dev/null 2>&1; then echo ffmpeg; "
            "else echo none; fi'"
        )
        try:
            code, out, _ = await self.ssh_manager.exec_command(slot_id, probe_cmd, timeout=3.5)
            tool = out.strip().splitlines()[-1].strip() if code == 0 and out.strip() else "none"
            return None if tool == "none" else tool
        except Exception:
            return None

    async def _ensure_ssh_companion_tunnel(self, slot_id: str) -> tuple[int, str] | None:
        sess = self.ssh_manager.get_session(slot_id)
        if not sess or not sess.ssh_conn:
            return None

        # Read ~/.oh_mytodesk_companion.json (or legacy ~/.orcadesk_companion.json) on remote host via SFTP
        try:
            async with sess.ssh_conn.start_sftp_client() as sftp:
                home_dir = await sftp.getcwd() or "."
                base = home_dir.rstrip("/")
                comp_path = f"{base}/{COMPANION_INFO_FILENAME}"
                if not await sftp.exists(comp_path):
                    legacy_path = f"{base}/{LEGACY_COMPANION_INFO_FILENAME}"
                    if not await sftp.exists(legacy_path):
                        return None
                    comp_path = legacy_path
                async with sftp.open(comp_path, "r", encoding="utf-8") as f:
                    raw = await f.read()
                data = json.loads(raw)
                remote_port = int(data["port"])
                remote_token = str(data["token"])
                if remote_port <= 0 or not remote_token:
                    return None
        except Exception:
            return None

        client = self._get_http_client()

        # Reuse existing tunnel if still responsive
        if slot_id in self._forwarded_ports:
            cached_port, cached_tok = self._forwarded_ports[slot_id]
            if cached_tok == remote_token:
                try:
                    r = await client.get(
                        f"http://127.0.0.1:{cached_port}/api/companion/ping",
                        headers={"X-OhMyToDesk-Token": cached_tok},
                        timeout=1.5,
                    )
                    if r.status_code == 200:
                        return (cached_port, cached_tok)
                except Exception:
                    pass
            self._forwarded_ports.pop(slot_id, None)

        # Open new SSH local port forward and verify companion liveness (guarding against stale crash files)
        try:
            listener = await sess.ssh_conn.forward_local_port(
                "127.0.0.1", 0, "127.0.0.1", remote_port
            )
        except Exception:
            return None

        local_fwd_port = listener.get_port()
        try:
            r = await client.get(
                f"http://127.0.0.1:{local_fwd_port}/api/companion/ping",
                headers={"X-OhMyToDesk-Token": remote_token},
                timeout=1.8,
            )
            if r.status_code == 200:
                sess.listeners.append(listener)
                self._forwarded_ports[slot_id] = (local_fwd_port, remote_token)
                return (local_fwd_port, remote_token)
        except Exception:
            pass

        # Remote companion port was dead/stale — close temporary listener immediately to avoid port leak
        try:
            listener.close()
        except Exception:
            pass
        return None

    async def grab_frame(
        self, slot_id: str, monitor: int = 1, quality: int = 65, max_width: int = 1600
    ) -> tuple[bytes, int, int, int] | None:
        sess = self.ssh_manager.get_session(slot_id)
        if not sess:
            return None

        if sess.config.mode == "local":
            return await asyncio.to_thread(
                self.local_engine.capture_jpeg, monitor, quality, max_width
            )

        if slot_id in self._forwarded_ports:
            fwd_port, tok = self._forwarded_ports[slot_id]
            client = self._get_http_client()
            r = await client.get(
                f"http://127.0.0.1:{fwd_port}/api/companion/frame",
                params={"monitor": monitor, "quality": quality, "max_width": max_width},
                headers={"X-OhMyToDesk-Token": tok},
            )
            if r.status_code == 200:
                w = int(r.headers.get("X-Orig-Width", "1920"))
                h = int(r.headers.get("X-Orig-Height", "1080"))
                mc = int(r.headers.get("X-Monitor-Count", "1"))
                return (r.content, w, h, mc)

        if slot_id in self._x11_modes and sess.ssh_conn is not None:
            return await self._grab_linux_x11_frame(sess, self._x11_modes[slot_id], quality, max_width)

        return None

    async def _grab_linux_x11_frame(
        self, sess: Any, tool: str, quality: int, max_width: int
    ) -> tuple[bytes, int, int, int] | None:
        q = max(20, min(92, int(quality)))
        if tool == "scrot":
            cmd = f"DISPLAY=${{DISPLAY:-:0}} scrot -q {q} -o /tmp/.orcadesk_x11.jpg && cat /tmp/.orcadesk_x11.jpg"
        elif tool == "imagemagick":
            cmd = f"DISPLAY=${{DISPLAY:-:0}} import -window root -quality {q} jpeg:-"
        else:
            cmd = "DISPLAY=${DISPLAY:-:0} ffmpeg -loglevel quiet -f x11grab -frames:v 1 -i ${DISPLAY:-:0} -f image2pipe -vcodec mjpeg -"

        res = await asyncio.wait_for(sess.ssh_conn.run(cmd, encoding=None, check=False), timeout=4.0)
        raw = res.stdout if isinstance(res.stdout, bytes) else b""
        if not raw or res.exit_status != 0:
            return None

        def _decode_and_resize(data: bytes) -> tuple[bytes, int, int, int]:
            with Image.open(io.BytesIO(data)) as im:
                orig_w, orig_h = im.size
                rgb = im.convert("RGB")
                if max_width > 0 and rgb.width > max_width:
                    ratio = max_width / float(rgb.width)
                    rgb = rgb.resize((max_width, max(1, int(rgb.height * ratio))), Image.Resampling.BILINEAR)
                    out = io.BytesIO()
                    rgb.save(out, format="JPEG", quality=q, optimize=False)
                    return (out.getvalue(), orig_w, orig_h, 1)
                return (data, orig_w, orig_h, 1)

        return await asyncio.to_thread(_decode_and_resize, raw)

    async def send_remote_input(self, slot_id: str, event: dict[str, Any]) -> dict[str, Any]:
        sess = self.ssh_manager.get_session(slot_id)
        if not sess:
            return {"ok": False, "error": "会话未连接"}

        if sess.config.mode == "local":
            return await asyncio.to_thread(self.local_engine.dispatch_input, event)

        if slot_id in self._forwarded_ports:
            fwd_port, tok = self._forwarded_ports[slot_id]
            client = self._get_http_client()
            r = await client.post(
                f"http://127.0.0.1:{fwd_port}/api/companion/input",
                json=event,
                headers={"X-OhMyToDesk-Token": tok},
                timeout=3.0,
            )
            if r.status_code == 200:
                return r.json()
        return {"ok": False, "error": "当前通道未连接屏幕控制服务"}

    async def sync_clipboard(self, slot_id: str, text: str | None = None) -> dict[str, Any]:
        sess = self.ssh_manager.get_session(slot_id)
        if not sess:
            return {"ok": False, "error": "会话未连接"}

        if sess.config.mode == "local":
            if text is None:
                val = await asyncio.to_thread(self.local_engine.get_clipboard_text)
                return {"ok": True, "text": val}
            await asyncio.to_thread(self.local_engine._set_clipboard_text, text)
            return {"ok": True}

        if slot_id in self._forwarded_ports:
            fwd_port, tok = self._forwarded_ports[slot_id]
            client = self._get_http_client()
            if text is None:
                r = await client.get(
                    f"http://127.0.0.1:{fwd_port}/api/companion/clipboard",
                    headers={"X-OhMyToDesk-Token": tok},
                    timeout=3.0,
                )
            else:
                r = await client.post(
                    f"http://127.0.0.1:{fwd_port}/api/companion/clipboard",
                    json={"text": text},
                    headers={"X-OhMyToDesk-Token": tok},
                    timeout=3.0,
                )
            if r.status_code == 200:
                return r.json()
        return {"ok": False, "error": "当前通道不支持剪贴板同步"}

    @staticmethod
    def launch_external_todesk() -> dict[str, Any]:
        candidates = [
            r"C:\Program Files\ToDesk\ToDesk.exe",
            r"C:\Program Files (x86)\ToDesk\ToDesk.exe",
            shutil.which("ToDesk") or "",
        ]
        for todesk_exe in candidates:
            if todesk_exe and os.path.exists(todesk_exe):
                subprocess.Popen([todesk_exe], close_fds=True)
                return {"ok": True, "path": todesk_exe}
        return {"ok": False, "error": "未在系统中找到已安装的 ToDesk.exe"}

    async def launch_ssh_rdp_tunnel(self, slot_id: str, remote_rdp_port: int = 3389) -> dict[str, Any]:
        local_port = await self.ssh_manager.create_local_port_forward(
            slot_id, "127.0.0.1", remote_rdp_port
        )
        if os.name == "nt":
            subprocess.Popen(["mstsc.exe", f"/v:127.0.0.1:{local_port}"], close_fds=True)
        return {"ok": True, "local_port": local_port}

    @staticmethod
    def compute_frame_digest(jpeg_bytes: bytes) -> str:
        return hashlib.blake2b(jpeg_bytes, digest_size=8).hexdigest()
