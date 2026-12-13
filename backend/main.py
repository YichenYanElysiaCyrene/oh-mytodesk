from __future__ import annotations

import argparse
import asyncio
from contextlib import asynccontextmanager
import json
import secrets
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI, File, Form, Header, HTTPException, Query, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import uvicorn

from .screen_controller import LocalDesktopEngine, ScreenStreamCoordinator
from .sftp_bridge import SFTPBridge
from .ssh_config_loader import delete_custom_host, get_all_host_presets, save_custom_host
from .ssh_manager import ConnectRequestData, SSHSessionManager


def _resolve_bundle_root() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parent.parent


BUNDLE_ROOT = _resolve_bundle_root()
FRONTEND_DIR = BUNDLE_ROOT / "frontend"
ASSETS_DIR = BUNDLE_ROOT / "assets"

ssh_manager = SSHSessionManager()
sftp_bridge = SFTPBridge(ssh_manager)
local_desktop = LocalDesktopEngine()
screen_coord = ScreenStreamCoordinator(ssh_manager, local_desktop)

SERVER_PORT: int = 18790
COMPANION_TOKEN: str = secrets.token_hex(24)


@asynccontextmanager
async def lifespan(app: FastAPI):
    screen_coord.register_local_companion(SERVER_PORT, COMPANION_TOKEN)
    try:
        yield
    finally:
        screen_coord.cleanup_companion_file()
        await screen_coord.aclose()
        await ssh_manager.shutdown_all()


app = FastAPI(title="oh-mytodesk API", version="0.2.0", lifespan=lifespan)


# ---------------------------------------------------------------------------
# Pydantic Models
# ---------------------------------------------------------------------------

class HostPresetPayload(BaseModel):
    id: str | None = None
    name: str
    mode: str = "ssh"
    host: str = ""
    port: int = 22
    username: str = ""
    identity_file: str = ""
    use_agent: bool = True
    tag: str = "自定义主机"
    os_hint: str = "auto"


class SessionConnectPayload(BaseModel):
    slot_id: str
    name: str
    mode: str = "ssh"
    host: str = "127.0.0.1"
    port: int = 22
    username: str = ""
    password: str = ""
    identity_file: str = ""
    passphrase: str = ""
    use_agent: bool = True
    cols: int = 100
    rows: int = 30


class BroadcastPayload(BaseModel):
    data: str
    slots: list[str] | None = None


class RelayPayload(BaseModel):
    src_slot: str
    src_path: str
    dst_slot: str
    dst_dir: str


class SftpMkdirPayload(BaseModel):
    parent_dir: str = "."
    name: str


class SftpRenamePayload(BaseModel):
    path: str
    new_name: str


class SftpDeletePayload(BaseModel):
    path: str


class AllowControlPayload(BaseModel):
    allow: bool


class ClipboardPayload(BaseModel):
    text: str


# ---------------------------------------------------------------------------
# Host & Settings Endpoints
# ---------------------------------------------------------------------------

@app.get("/api/health")
async def api_health() -> dict[str, Any]:
    return {"ok": True, "version": app.version, "active_sessions": len(ssh_manager.list_sessions())}


@app.get("/api/hosts")
async def api_get_hosts() -> dict[str, Any]:
    data = get_all_host_presets()
    data["allow_remote_control"] = local_desktop.allow_remote_control
    data["active_sessions"] = ssh_manager.list_sessions()
    return data


@app.post("/api/hosts")
async def api_save_host(payload: HostPresetPayload) -> dict[str, Any]:
    saved = save_custom_host(payload.model_dump())
    return {"ok": True, "host": saved}


@app.delete("/api/hosts/{host_id:path}")
async def api_delete_host(host_id: str) -> dict[str, Any]:
    removed = delete_custom_host(host_id)
    return {"ok": removed}


@app.post("/api/settings/allow-control")
async def api_set_allow_control(payload: AllowControlPayload) -> dict[str, Any]:
    local_desktop.allow_remote_control = payload.allow
    return {"ok": True, "allow": local_desktop.allow_remote_control}


# ---------------------------------------------------------------------------
# SSH / PTY Session Endpoints
# ---------------------------------------------------------------------------

@app.get("/api/sessions")
async def api_list_sessions() -> dict[str, Any]:
    return {"sessions": ssh_manager.list_sessions()}


@app.post("/api/sessions/connect")
async def api_connect_session(payload: SessionConnectPayload) -> dict[str, Any]:
    req = ConnectRequestData(
        slot_id=payload.slot_id,
        name=payload.name,
        mode=payload.mode,
        host=payload.host,
        port=payload.port,
        username=payload.username,
        password=payload.password,
        identity_file=payload.identity_file,
        passphrase=payload.passphrase,
        use_agent=payload.use_agent,
    )
    try:
        sess = await ssh_manager.connect_session(req, cols=payload.cols, rows=payload.rows)
        return {"ok": True, "session": sess.to_summary()}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/sessions/{slot_id}/disconnect")
async def api_disconnect_session(slot_id: str) -> dict[str, Any]:
    await ssh_manager.close_session(slot_id)
    return {"ok": True}


@app.post("/api/sessions/broadcast")
async def api_broadcast(payload: BroadcastPayload) -> dict[str, Any]:
    sent = await ssh_manager.broadcast_input(payload.data, payload.slots)
    return {"ok": True, "sent_to": sent}


@app.get("/api/sessions/{slot_id}/telemetry")
async def api_session_telemetry(slot_id: str) -> dict[str, Any]:
    try:
        metrics = await ssh_manager.get_telemetry(slot_id)
        return {"ok": True, "telemetry": metrics}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.websocket("/ws/terminal/{slot_id}")
async def ws_terminal(websocket: WebSocket, slot_id: str) -> None:
    await websocket.accept()
    sess = ssh_manager.get_session(slot_id)
    if not sess:
        await websocket.send_json({"type": "error", "message": "会话尚未连接"})
        await websocket.close()
        return

    queue: asyncio.Queue[bytes | None] = asyncio.Queue(maxsize=512)
    sess.ws_subscribers.add(queue)

    # Replay recent scrollback so switching layouts keeps terminal history intact
    if sess.scrollback:
        await websocket.send_bytes(bytes(sess.scrollback))

    async def sender_loop() -> None:
        while True:
            chunk = await queue.get()
            if chunk is None:
                try:
                    await websocket.send_json({"type": "closed"})
                except Exception:
                    pass
                break
            await websocket.send_bytes(chunk)

    sender_task = asyncio.create_task(sender_loop())
    try:
        while True:
            msg = await websocket.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            if "bytes" in msg and msg["bytes"]:
                await ssh_manager.write_input(slot_id, msg["bytes"])
            elif "text" in msg and msg["text"]:
                try:
                    obj = json.loads(msg["text"])
                    mtype = obj.get("type")
                    if mtype == "input":
                        await ssh_manager.write_input(slot_id, obj.get("data", ""))
                    elif mtype == "resize":
                        await ssh_manager.resize_terminal(
                            slot_id, int(obj.get("cols", 100)), int(obj.get("rows", 30))
                        )
                except json.JSONDecodeError:
                    await ssh_manager.write_input(slot_id, msg["text"])
    except WebSocketDisconnect:
        pass
    finally:
        sess.ws_subscribers.discard(queue)
        sender_task.cancel()


# ---------------------------------------------------------------------------
# SFTP & Cross-Host File Relay Endpoints
# ---------------------------------------------------------------------------

@app.get("/api/sftp/{slot_id}/list")
async def api_sftp_list(slot_id: str, path: str | None = Query(default=None)) -> dict[str, Any]:
    try:
        listing = await sftp_bridge.list_directory(slot_id, path)
        return {"ok": True, **listing}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/sftp/{slot_id}/download")
async def api_sftp_download(slot_id: str, path: str = Query(...)) -> Response:
    try:
        data, filename = await sftp_bridge.read_file_bytes(slot_id, path)
        encoded = quote(filename)
        return Response(
            content=data,
            media_type="application/octet-stream",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded}"},
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/sftp/{slot_id}/upload")
async def api_sftp_upload(
    slot_id: str,
    remote_dir: str = Form(...),
    file: UploadFile = File(...),
) -> dict[str, Any]:
    try:
        content = await file.read()
        saved = await sftp_bridge.write_file_bytes(
            slot_id, remote_dir, file.filename or "upload.bin", content
        )
        return {"ok": True, "saved_path": saved, "bytes": len(content)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/sftp/{slot_id}/mkdir")
async def api_sftp_mkdir(slot_id: str, payload: SftpMkdirPayload) -> dict[str, Any]:
    try:
        created = await sftp_bridge.create_directory(slot_id, payload.parent_dir, payload.name)
        return {"ok": True, "created_path": created}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/sftp/{slot_id}/rename")
async def api_sftp_rename(slot_id: str, payload: SftpRenamePayload) -> dict[str, Any]:
    try:
        new_path = await sftp_bridge.rename_entry(slot_id, payload.path, payload.new_name)
        return {"ok": True, "new_path": new_path}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/sftp/{slot_id}/delete")
async def api_sftp_delete(slot_id: str, payload: SftpDeletePayload) -> dict[str, Any]:
    try:
        await sftp_bridge.delete_entry(slot_id, payload.path)
        return {"ok": True}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/sftp/relay")
async def api_sftp_relay(payload: RelayPayload) -> dict[str, Any]:
    try:
        res = await sftp_bridge.transfer_between_slots(
            payload.src_slot, payload.src_path, payload.dst_slot, payload.dst_dir
        )
        return {"ok": True, **res}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Companion Loopback Endpoints (Used via SSH Port-Forward Tunnel)
# ---------------------------------------------------------------------------

def _verify_companion_token(
    x_ohmytodesk_token: str | None = None,
    x_orcadesk_token: str | None = None,
) -> None:
    token = x_ohmytodesk_token or x_orcadesk_token
    if not token or not secrets.compare_digest(token, COMPANION_TOKEN):
        raise HTTPException(status_code=403, detail="Invalid companion token")


@app.get("/api/companion/ping")
async def api_companion_ping(
    x_ohmytodesk_token: str | None = Header(default=None),
    x_orcadesk_token: str | None = Header(default=None),
) -> dict[str, Any]:
    _verify_companion_token(x_ohmytodesk_token, x_orcadesk_token)
    return {"ok": True}


@app.get("/api/companion/info")
async def api_companion_info(
    x_ohmytodesk_token: str | None = Header(default=None),
    x_orcadesk_token: str | None = Header(default=None),
) -> dict[str, Any]:
    _verify_companion_token(x_ohmytodesk_token, x_orcadesk_token)
    monitors = await asyncio.to_thread(local_desktop.get_monitors)
    return {"ok": True, "monitors": monitors, "allow_control": local_desktop.allow_remote_control}


@app.get("/api/companion/frame")
async def api_companion_frame(
    monitor: int = 1,
    quality: int = 65,
    max_width: int = 1600,
    x_ohmytodesk_token: str | None = Header(default=None),
    x_orcadesk_token: str | None = Header(default=None),
) -> Response:
    _verify_companion_token(x_ohmytodesk_token, x_orcadesk_token)
    jpeg_bytes, orig_w, orig_h, mon_count = await asyncio.to_thread(
        local_desktop.capture_jpeg, monitor, quality, max_width
    )
    return Response(
        content=jpeg_bytes,
        media_type="image/jpeg",
        headers={
            "X-Orig-Width": str(orig_w),
            "X-Orig-Height": str(orig_h),
            "X-Monitor-Count": str(mon_count),
        },
    )


@app.post("/api/companion/input")
async def api_companion_input(
    event: dict[str, Any],
    x_ohmytodesk_token: str | None = Header(default=None),
    x_orcadesk_token: str | None = Header(default=None),
) -> dict[str, Any]:
    _verify_companion_token(x_ohmytodesk_token, x_orcadesk_token)
    return await asyncio.to_thread(local_desktop.dispatch_input, event)


@app.get("/api/companion/clipboard")
async def api_companion_get_clipboard(
    x_ohmytodesk_token: str | None = Header(default=None),
    x_orcadesk_token: str | None = Header(default=None),
) -> dict[str, Any]:
    _verify_companion_token(x_ohmytodesk_token, x_orcadesk_token)
    txt = await asyncio.to_thread(local_desktop.get_clipboard_text)
    return {"ok": True, "text": txt}


@app.post("/api/companion/clipboard")
async def api_companion_set_clipboard(
    payload: ClipboardPayload,
    x_ohmytodesk_token: str | None = Header(default=None),
    x_orcadesk_token: str | None = Header(default=None),
) -> dict[str, Any]:
    _verify_companion_token(x_ohmytodesk_token, x_orcadesk_token)
    await asyncio.to_thread(local_desktop._set_clipboard_text, payload.text)
    return {"ok": True}


# ---------------------------------------------------------------------------
# Remote Screen Control & External Tool Bridge Endpoints
# ---------------------------------------------------------------------------

@app.post("/api/screen/{slot_id}/prepare")
async def api_prepare_screen(slot_id: str) -> dict[str, Any]:
    try:
        info = await screen_coord.prepare_screen_target(slot_id)
        return {"ok": True, **info}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/screen/{slot_id}/clipboard")
async def api_get_remote_clipboard(slot_id: str) -> dict[str, Any]:
    return await screen_coord.sync_clipboard(slot_id, None)


@app.post("/api/screen/{slot_id}/clipboard")
async def api_set_remote_clipboard(slot_id: str, payload: ClipboardPayload) -> dict[str, Any]:
    return await screen_coord.sync_clipboard(slot_id, payload.text)


@app.post("/api/external/todesk")
async def api_launch_todesk() -> dict[str, Any]:
    return screen_coord.launch_external_todesk()


@app.post("/api/external/rdp/{slot_id}")
async def api_launch_rdp(slot_id: str, port: int = 3389) -> dict[str, Any]:
    try:
        return await screen_coord.launch_ssh_rdp_tunnel(slot_id, port)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.websocket("/ws/screen/{slot_id}")
async def ws_screen(websocket: WebSocket, slot_id: str) -> None:
    await websocket.accept()
    state: dict[str, Any] = {
        "fps": 12,
        "quality": 65,
        "max_width": 1600,
        "monitor": 1,
        "paused": False,
        "running": True,
        "force_keyframe": True,
    }

    try:
        prep = await screen_coord.prepare_screen_target(slot_id)
        await websocket.send_json({"type": "ready", **prep})
        if prep.get("transport") == "telemetry_hud":
            # Keep socket open for telemetry pushes until client closes or retries
            while state["running"]:
                try:
                    metrics = await ssh_manager.get_telemetry(slot_id)
                    await websocket.send_json({"type": "telemetry", "data": metrics})
                except (WebSocketDisconnect, RuntimeError):
                    break
                except Exception as exc:
                    try:
                        await websocket.send_json({"type": "error", "message": str(exc)})
                    except Exception:
                        break
                await asyncio.sleep(2.5)
            return
    except Exception as exc:
        await websocket.send_json({"type": "error", "message": str(exc)})
        await websocket.close()
        return

    async def frame_streamer() -> None:
        last_meta_ts = 0.0
        last_sent_ts = 0.0
        last_digest = ""
        last_kb = 0.0
        frame_counter = 0
        fps_window_start = time.perf_counter()
        while state["running"]:
            if state["paused"]:
                await asyncio.sleep(0.15)
                continue
            t0 = time.perf_counter()
            try:
                frame = await screen_coord.grab_frame(
                    slot_id,
                    monitor=state["monitor"],
                    quality=state["quality"],
                    max_width=state["max_width"],
                )
                capture_ms = (time.perf_counter() - t0) * 1000.0
                if frame is not None:
                    jpeg_bytes, orig_w, orig_h, mon_count = frame
                    now = time.perf_counter()
                    digest = screen_coord.compute_frame_digest(jpeg_bytes)
                    should_send = (
                        bool(state["force_keyframe"])
                        or digest != last_digest
                        or (now - last_sent_ts) >= 1.5
                    )
                    if should_send:
                        await websocket.send_bytes(jpeg_bytes)
                        last_digest = digest
                        last_sent_ts = now
                        last_kb = round(len(jpeg_bytes) / 1024, 1)
                        state["force_keyframe"] = False
                        frame_counter += 1

                    if now - last_meta_ts >= 1.0:
                        elapsed_w = max(0.001, now - fps_window_start)
                        actual_fps = round(frame_counter / elapsed_w, 1)
                        frame_counter = 0
                        fps_window_start = now
                        last_meta_ts = now
                        await websocket.send_json(
                            {
                                "type": "meta",
                                "width": orig_w,
                                "height": orig_h,
                                "monitors": mon_count,
                                "fps": actual_fps,
                                "kb": last_kb,
                                "latency_ms": round(capture_ms, 1),
                            }
                        )
            except Exception as exc:
                try:
                    await websocket.send_json({"type": "error", "message": f"抓屏异常: {exc}"})
                except Exception:
                    pass
                await asyncio.sleep(0.5)

            target_interval = 1.0 / max(1, min(30, int(state["fps"])))
            spent = time.perf_counter() - t0
            if spent < target_interval:
                await asyncio.sleep(target_interval - spent)
            else:
                await asyncio.sleep(0.005)

    streamer_task = asyncio.create_task(frame_streamer())
    try:
        while True:
            raw = await websocket.receive_text()
            msg = json.loads(raw)
            mtype = msg.get("type")
            if mtype == "config":
                for k in ("fps", "quality", "max_width", "monitor", "paused"):
                    if k in msg:
                        state[k] = msg[k]
                state["force_keyframe"] = True
            elif mtype == "ping":
                await websocket.send_json({"type": "pong", "ts": msg.get("ts", 0)})
            elif mtype == "input":
                ev = msg.get("event", {})
                ack = await screen_coord.send_remote_input(slot_id, ev)
                if not ack.get("ok"):
                    await websocket.send_json({"type": "input_blocked", **ack})
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        state["running"] = False
        streamer_task.cancel()


# ---------------------------------------------------------------------------
# Static Frontend Hosting
# ---------------------------------------------------------------------------

@app.get("/")
async def serve_index() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/guide")
async def serve_guide() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "guide.html")


if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


# ---------------------------------------------------------------------------
# Entrypoint (Native WebView2 Window / Browser / Headless Server)
# ---------------------------------------------------------------------------

def _find_free_port(preferred: int = 18790) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if s.connect_ex(("127.0.0.1", preferred)) != 0:
            return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_for_server(port: int, timeout: float = 8.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return True
        time.sleep(0.08)
    return False


def main() -> None:
    global SERVER_PORT
    parser = argparse.ArgumentParser(description="oh-mytodesk Dual-SSH Workspace & Visual Remote Control")
    parser.add_argument("--mode", choices=["desktop", "web", "server"], default="desktop")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()

    SERVER_PORT = args.port or _find_free_port(18790)
    url = f"http://127.0.0.1:{SERVER_PORT}"

    if args.mode == "server":
        uvicorn.run(app, host="127.0.0.1", port=SERVER_PORT, log_config=None)
        return

    server_cfg = uvicorn.Config(app, host="127.0.0.1", port=SERVER_PORT, log_config=None)
    server = uvicorn.Server(server_cfg)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    _wait_for_server(SERVER_PORT)

    if args.mode == "desktop":
        try:
            import webview  # type: ignore

            icon_path = ASSETS_DIR / "oh-mytodesk.ico"
            webview.create_window(
                title="oh-mytodesk — 双路 SSH 协同工作台 & 可视化远控软件",
                url=url,
                width=1520,
                height=930,
                min_size=(1060, 680),
                background_color="#0b0c0e",
            )
            start_kwargs: dict[str, Any] = {"gui": "edgechromium"}
            if icon_path.exists():
                start_kwargs["icon"] = str(icon_path)
            webview.start(**start_kwargs)
            server.should_exit = True
            return
        except Exception as exc:
            if sys.stdout is not None:
                print(f"[oh-mytodesk] WebView2 window fallback to browser ({exc})")

    webbrowser.open(url)
    try:
        while thread.is_alive():
            time.sleep(0.5)
    except KeyboardInterrupt:
        server.should_exit = True


if __name__ == "__main__":
    main()
