from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock
from fastapi.testclient import TestClient
from PIL import Image
import pytest

import backend.main as main_mod
from backend import ssh_config_loader
from backend.screen_controller import COMPANION_INFO_FILENAME, LocalDesktopEngine, ScreenStreamCoordinator
from backend.ssh_manager import ConnectRequestData, ManagedSession, SSHSessionManager


class _MockUser32:
    """Isolated Win32 user32 mock so unit tests never move real mouse or trigger OS hotkeys."""

    def __init__(self) -> None:
        self.cursor_moves: list[tuple[int, int]] = []
        self.mouse_events: list[tuple[int, int]] = []
        self.key_events: list[tuple[int, int]] = []

    def SetCursorPos(self, x: int, y: int) -> int:
        self.cursor_moves.append((x, y))
        return 1

    def mouse_event(self, flags: int, dx: int, dy: int, data: int, extra: int) -> None:
        self.mouse_events.append((flags, data))

    def keybd_event(self, vk: int, scan: int, flags: int, extra: int) -> None:
        self.key_events.append((vk, flags))

    def VkKeyScanW(self, ch: int) -> int:
        if chr(ch) == "!":
            return (1 << 8) | ord("1")  # Shift + '1'
        return ord(chr(ch).upper())


def test_local_desktop_capture_and_safe_input_dispatch() -> None:
    engine = LocalDesktopEngine()
    jpeg_bytes, orig_w, orig_h, mon_count = engine.capture_jpeg(monitor_index=1, quality=60, max_width=800)
    assert orig_w > 0 and orig_h > 0 and mon_count >= 1
    with Image.open(io.BytesIO(jpeg_bytes)) as im:
        assert im.format == "JPEG"
        assert im.width <= 800

    # Replace user32 & monitor cache with mocks before testing input dispatch
    mock_u32 = _MockUser32()
    engine._user32 = mock_u32  # type: ignore[assignment]
    engine._monitors_cache = [{"index": 1, "left": 0, "top": 0, "width": 1920, "height": 1080}]
    engine._monitors_cache_ts = 1e12
    engine._send_unicode_text = MagicMock(return_value=True)  # type: ignore[method-assign]

    # Mouse click maps normalized coordinates accurately
    res_mouse = engine.dispatch_input({"kind": "mouse", "action": "click", "button": "left", "x": 0.5, "y": 0.5})
    assert res_mouse["ok"] is True
    assert len(mock_u32.cursor_moves) == 1
    assert len(mock_u32.mouse_events) == 2

    # Safety lock blocks Win+L and Alt+F4 by default
    blocked_win_l = engine.dispatch_input({"kind": "key", "action": "hotkey", "combo": "win+l", "allow_unsafe": False})
    assert blocked_win_l["ok"] is False
    assert blocked_win_l.get("blocked") is True
    assert mock_u32.key_events == []

    blocked_alt_f4 = engine.dispatch_input({"kind": "key", "action": "hotkey", "combo": "alt+f4", "allow_unsafe": False})
    assert blocked_alt_f4["ok"] is False
    assert blocked_alt_f4.get("blocked") is True

    # Allowing unsafe permits hotkey through to mock
    allowed = engine.dispatch_input({"kind": "key", "action": "hotkey", "combo": "alt+f4", "allow_unsafe": True})
    assert allowed["ok"] is True
    assert len(mock_u32.key_events) == 4  # Alt down, F4 down, F4 up, Alt up

    # Shifted symbol '!' synthesizes Shift + '1'
    mock_u32.key_events.clear()
    bang = engine.dispatch_input({"kind": "key", "action": "press", "key": "!"})
    assert bang["ok"] is True
    assert mock_u32.key_events[0] == (0x10, 0)  # VK_SHIFT down

    # Unicode text uses direct SendInput without touching clipboard
    txt_res = engine.dispatch_input({"kind": "key", "action": "text", "text": "你好 OrcaDesk"})
    assert txt_res["ok"] is True
    engine._send_unicode_text.assert_called_once_with("你好 OrcaDesk")

    # Disabling remote control blocks all input
    engine.allow_remote_control = False
    denied = engine.dispatch_input({"kind": "mouse", "action": "move", "x": 0.2, "y": 0.2})
    assert denied["ok"] is False


class _StaleCompanionSFTP:
    async def __aenter__(self) -> _StaleCompanionSFTP:
        return self

    async def __aexit__(self, *args: object) -> None:
        pass

    async def getcwd(self) -> str:
        return "/Users/peer"

    async def exists(self, p: str) -> bool:
        return p.endswith(COMPANION_INFO_FILENAME)

    def open(self, p: str, mode: str, encoding: str = "utf-8") -> Any:
        class _Reader:
            async def __aenter__(self) -> _Reader:
                return self

            async def __aexit__(self, *args: object) -> None:
                pass

            async def read(self) -> str:
                # Port 1 is closed, simulating a stale crash file on remote Windows peer
                return json.dumps({"port": 1, "token": "stale_tok"})

        return _Reader()


class _StaleListener:
    def __init__(self) -> None:
        self.closed = False

    def get_port(self) -> int:
        return 9  # Discard / unreachable loopback port

    def close(self) -> None:
        self.closed = True


class _StaleSSHConn:
    def __init__(self) -> None:
        self.last_listener = _StaleListener()

    def start_sftp_client(self) -> _StaleCompanionSFTP:
        return _StaleCompanionSFTP()

    async def forward_local_port(self, lhost: str, lport: int, rhost: str, rport: int) -> _StaleListener:
        return self.last_listener


async def test_stale_companion_file_graceful_fallback_and_no_port_leak() -> None:
    mgr = SSHSessionManager()
    engine = LocalDesktopEngine()
    coord = ScreenStreamCoordinator(mgr, engine)

    fake_conn = _StaleSSHConn()
    mgr.sessions["slot-win"] = ManagedSession(
        slot_id="slot-win",
        config=ConnectRequestData(slot_id="slot-win", name="RemoteWin", mode="ssh", host="10.0.0.5"),
        remote_os="windows",
        remote_hostname="PEER-PC",
        ssh_conn=fake_conn,  # type: ignore[arg-type]
    )

    try:
        prep = await coord.prepare_screen_target("slot-win")
        # Must NOT raise ConnectError; must fall back cleanly to telemetry_hud and close temporary listener!
        assert prep["transport"] == "telemetry_hud"
        assert fake_conn.last_listener.closed is True
        assert mgr.sessions["slot-win"].listeners == []
        assert "slot-win" not in coord._forwarded_ports
    finally:
        await coord.aclose()


def test_fastapi_rest_and_websocket_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Isolate saved_hosts & companion info file from real user home
    monkeypatch.setattr(ssh_config_loader, "USER_APP_DIR", tmp_path / ".orcadesk")
    monkeypatch.setattr(ssh_config_loader, "SAVED_HOSTS_FILE", tmp_path / ".orcadesk" / "saved_hosts.json")
    monkeypatch.setattr(main_mod.screen_coord, "register_local_companion", lambda p, t: None)
    monkeypatch.setattr(main_mod.screen_coord, "cleanup_companion_file", lambda: None)

    # Mock user32 on main_mod.local_desktop so WebSocket input tests never touch host desktop
    mock_u32 = _MockUser32()
    monkeypatch.setattr(main_mod.local_desktop, "_user32", mock_u32)

    with TestClient(main_mod.app) as client:
        # 1. Health & Static Index
        r_health = client.get("/api/health")
        assert r_health.status_code == 200
        assert r_health.json()["ok"] is True

        r_idx = client.get("/")
        assert r_idx.status_code == 200
        assert "oh-mytodesk" in r_idx.text

        r_guide = client.get("/guide")
        assert r_guide.status_code == 200
        assert "oh-mytodesk" in r_guide.text

        # 2. Hosts API
        r_hosts = client.get("/api/hosts")
        assert r_hosts.status_code == 200
        assert any(h["id"] == "builtin:local-shell" for h in r_hosts.json()["hosts"])

        r_save = client.post("/api/hosts", json={"name": "TestSrv", "host": "10.0.0.9", "port": 22})
        assert r_save.status_code == 200
        saved_id = r_save.json()["host"]["id"]

        r_del = client.delete(f"/api/hosts/{saved_id}")
        assert r_del.status_code == 200
        assert r_del.json()["ok"] is True

        # 3. Companion Token Security
        assert client.get("/api/companion/ping").status_code == 403
        assert client.get("/api/companion/ping", headers={"X-OhMyToDesk-Token": "wrong"}).status_code == 403
        r_comp = client.get(
            "/api/companion/frame?quality=50&max_width=640",
            headers={"X-OhMyToDesk-Token": main_mod.COMPANION_TOKEN},
        )
        assert r_comp.status_code == 200
        assert r_comp.headers["content-type"] == "image/jpeg"
        assert len(r_comp.content) > 500

        # 4. Connect Dual Local Sessions (slot-a & slot-b)
        for sid, label in [("slot-a", "Local A"), ("slot-b", "Local B")]:
            rc = client.post(
                "/api/sessions/connect",
                json={"slot_id": sid, "name": label, "mode": "local", "cols": 90, "rows": 25},
            )
            assert rc.status_code == 200
            assert rc.json()["session"]["connected"] is True

        # 5. Terminal WebSocket I/O
        with client.websocket_connect("/ws/terminal/slot-a") as ws_term:
            ws_term.send_text(json.dumps({"type": "resize", "cols": 100, "rows": 30}))
            # Wait for initial shell banner/prompt bytes before typing into ConPTY
            collected = b""
            first_pkt = ws_term.receive()
            if first_pkt.get("bytes"):
                collected += first_pkt["bytes"]
            ws_term.send_text(json.dumps({"type": "input", "data": "echo WS_TERM_PING_123\r"}))
            for _ in range(120):
                msg = ws_term.receive()
                if msg.get("bytes"):
                    collected += msg["bytes"]
                    if b"WS_TERM_PING_123" in collected:
                        break
            assert b"WS_TERM_PING_123" in collected

        # 6. SFTP HTTP Endpoints (mkdir, upload, list, rename, download, relay A->B, delete)
        work_a = tmp_path / "sftp_api_a"
        work_b = tmp_path / "sftp_api_b"
        work_a.mkdir()
        work_b.mkdir()

        assert client.post(
            "/api/sftp/slot-a/mkdir", json={"parent_dir": str(work_a), "name": "docs"}
        ).status_code == 200

        up_resp = client.post(
            "/api/sftp/slot-a/upload",
            data={"remote_dir": str(work_a)},
            files={"file": ("hello.txt", b"OrcaDesk E2E File Content", "text/plain")},
        )
        assert up_resp.status_code == 200
        uploaded_path = up_resp.json()["saved_path"]

        ren_resp = client.post(
            "/api/sftp/slot-a/rename",
            json={"path": uploaded_path, "new_name": "hello_v2.txt"},
        )
        assert ren_resp.status_code == 200
        renamed_path = ren_resp.json()["new_path"]

        dl_resp = client.get("/api/sftp/slot-a/download", params={"path": renamed_path})
        assert dl_resp.status_code == 200
        assert dl_resp.content == b"OrcaDesk E2E File Content"

        relay_resp = client.post(
            "/api/sftp/relay",
            json={"src_slot": "slot-a", "src_path": renamed_path, "dst_slot": "slot-b", "dst_dir": str(work_b)},
        )
        assert relay_resp.status_code == 200
        assert (work_b / "hello_v2.txt").read_bytes() == b"OrcaDesk E2E File Content"

        assert client.post("/api/sftp/slot-a/delete", json={"path": renamed_path}).status_code == 200

        # 7. Live Windows Telemetry Endpoint
        tel_resp = client.get("/api/sessions/slot-a/telemetry")
        assert tel_resp.status_code == 200
        tel_data = tel_resp.json()["telemetry"]
        assert tel_data["os"] in ("windows", "linux")
        assert tel_data["mem_total_mb"] > 0
        assert isinstance(tel_data["top_processes"], list)

        # 8. Screen Stream WebSocket (ready + JPEG frame + ping/pong + pause + blocked Win+L safety check)
        with client.websocket_connect("/ws/screen/slot-a") as ws_scr:
            ready_msg = ws_scr.receive_json()
            assert ready_msg["type"] == "ready"
            assert ready_msg["transport"] == "local_direct"

            # First frame should arrive as binary JPEG
            first_frame = ws_scr.receive_bytes()
            assert first_frame[:2] == b"\xff\xd8"  # JPEG SOI marker

            # Ping/Pong latency check
            ws_scr.send_text(json.dumps({"type": "ping", "ts": 123456}))
            ws_scr.send_text(json.dumps({"type": "config", "paused": True}))

            # Test safety lock blocking Win+L over WebSocket
            ws_scr.send_text(
                json.dumps(
                    {
                        "type": "input",
                        "event": {"kind": "key", "action": "hotkey", "combo": "win+l", "allow_unsafe": False},
                    }
                )
            )
            got_blocked = False
            got_pong = False
            for _ in range(15):
                pkt = ws_scr.receive()
                if pkt.get("text"):
                    parsed = json.loads(pkt["text"])
                    if parsed.get("type") == "pong" and parsed.get("ts") == 123456:
                        got_pong = True
                    elif parsed.get("type") == "input_blocked":
                        got_blocked = True
                    if got_blocked and got_pong:
                        break
            assert got_pong is True
            assert got_blocked is True

        # 9. Disconnect sessions cleanly
        assert client.post("/api/sessions/slot-a/disconnect").status_code == 200
        assert client.post("/api/sessions/slot-b/disconnect").status_code == 200


async def test_linux_x11_probe_and_frame_resize() -> None:
    mgr = SSHSessionManager()
    engine = LocalDesktopEngine()
    coord = ScreenStreamCoordinator(mgr, engine)

    # Generate a synthetic 1600x900 JPEG to simulate remote scrot/imagemagick output
    buf = io.BytesIO()
    Image.new("RGB", (1600, 900), (30, 80, 140)).save(buf, format="JPEG", quality=75)
    sample_jpeg = buf.getvalue()

    class _X11SSHConn:
        def start_sftp_client(self) -> Any:
            raise RuntimeError("no companion")

        async def run(self, cmd: str, encoding: Any = "utf-8", check: bool = False) -> Any:
            if "command -v" in cmd:
                return MagicMock(exit_status=0, stdout="imagemagick\n", stderr="")
            return MagicMock(exit_status=0, stdout=sample_jpeg, stderr=b"")

    mgr.sessions["slot-x11"] = ManagedSession(
        slot_id="slot-x11",
        config=ConnectRequestData(slot_id="slot-x11", name="UbuntuDesktop", mode="ssh", host="10.0.0.22"),
        remote_os="linux",
        remote_hostname="ubuntu-ws",
        has_display=True,
        ssh_conn=_X11SSHConn(),  # type: ignore[arg-type]
    )

    try:
        prep = await coord.prepare_screen_target("slot-x11")
        assert prep["transport"] == "linux_x11"

        frame = await coord.grab_frame("slot-x11", quality=65, max_width=800)
        assert frame is not None
        resized_bytes, orig_w, orig_h, mon_count = frame
        assert (orig_w, orig_h, mon_count) == (1600, 900, 1)
        with Image.open(io.BytesIO(resized_bytes)) as im:
            assert im.width == 800
            assert im.height == 450
    finally:
        await coord.aclose()
