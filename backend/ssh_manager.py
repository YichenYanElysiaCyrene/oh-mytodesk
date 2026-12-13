from __future__ import annotations

import asyncio
import base64
import os
import platform
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import asyncssh

from .ssh_config_loader import WINDOWS_SSH_AGENT_PIPE

try:
    from winpty import PtyProcess as WinPtyProcess  # type: ignore
except Exception:
    WinPtyProcess = None


@dataclass
class ConnectRequestData:
    slot_id: str
    name: str
    mode: str = "ssh"  # "ssh" or "local"
    host: str = "127.0.0.1"
    port: int = 22
    username: str = ""
    password: str = ""
    identity_file: str = ""
    passphrase: str = ""
    use_agent: bool = True


@dataclass
class ManagedSession:
    slot_id: str
    config: ConnectRequestData
    connected_at: float = field(default_factory=time.time)
    remote_os: str = "unknown"  # "windows" | "linux" | "darwin"
    remote_hostname: str = ""
    remote_arch: str = ""
    has_display: bool = True
    ssh_conn: asyncssh.SSHClientConnection | None = None
    ssh_proc: asyncssh.SSHClientProcess | None = None
    local_pty: Any = None
    listeners: list[asyncssh.SSHListener] = field(default_factory=list)
    ws_subscribers: set[asyncio.Queue[bytes | None]] = field(default_factory=set)
    reader_task: asyncio.Task[Any] | None = None
    closed: bool = False
    scrollback: bytearray = field(default_factory=bytearray)

    def append_scrollback(self, chunk: bytes) -> None:
        self.scrollback.extend(chunk)
        max_bytes = 65536
        if len(self.scrollback) > max_bytes:
            del self.scrollback[:-max_bytes]
            # Avoid starting scrollback mid-character in multi-byte UTF-8 sequences
            trim = 0
            while trim < min(4, len(self.scrollback)) and (self.scrollback[trim] & 0xC0) == 0x80:
                trim += 1
            if trim:
                del self.scrollback[:trim]

    def to_summary(self) -> dict[str, Any]:
        return {
            "slot_id": self.slot_id,
            "name": self.config.name,
            "mode": self.config.mode,
            "host": self.config.host,
            "port": self.config.port,
            "username": self.config.username,
            "connected": not self.closed,
            "connected_at": self.connected_at,
            "remote_os": self.remote_os,
            "remote_hostname": self.remote_hostname,
            "remote_arch": self.remote_arch,
            "has_display": self.has_display,
        }


class SSHSessionManager:
    """Manages multiple concurrent SSH / Local PTY sessions, port forwards, and command execution."""

    def __init__(self) -> None:
        self.sessions: dict[str, ManagedSession] = {}
        self._lock = asyncio.Lock()
        self._close_callbacks: list[Callable[[str], None]] = []

    def register_close_callback(self, cb: Callable[[str], None]) -> None:
        self._close_callbacks.append(cb)

    def _notify_closed(self, slot_id: str) -> None:
        for cb in self._close_callbacks:
            try:
                cb(slot_id)
            except Exception:
                pass

    def list_sessions(self) -> list[dict[str, Any]]:
        return [s.to_summary() for s in self.sessions.values() if not s.closed]

    def get_session(self, slot_id: str) -> ManagedSession | None:
        sess = self.sessions.get(slot_id)
        if sess and not sess.closed:
            return sess
        return None

    async def connect_session(
        self, req: ConnectRequestData, cols: int = 100, rows: int = 30
    ) -> ManagedSession:
        async with self._lock:
            if req.slot_id in self.sessions:
                await self._close_session_unlocked(req.slot_id)

            if req.mode == "local":
                sess = await self._connect_local(req, cols=cols, rows=rows)
            else:
                sess = await self._connect_ssh(req, cols=cols, rows=rows)

            self.sessions[req.slot_id] = sess
            return sess

    async def _connect_local(
        self, req: ConnectRequestData, cols: int, rows: int
    ) -> ManagedSession:
        sess = ManagedSession(
            slot_id=req.slot_id,
            config=req,
            remote_os="windows" if os.name == "nt" else "linux",
            remote_hostname=platform.node(),
            remote_arch=platform.machine(),
            has_display=True,
        )

        shell_cmd = "powershell.exe -NoLogo" if os.name == "nt" else (shutil.which("bash") or "sh")
        if os.name == "nt" and WinPtyProcess is not None:
            pty = await asyncio.to_thread(
                WinPtyProcess.spawn, shell_cmd, dimensions=(rows, cols), cwd=str(Path.home())
            )
            sess.local_pty = pty
            sess.reader_task = asyncio.create_task(self._pump_winpty_output(sess))
        else:
            proc = await asyncio.create_subprocess_shell(
                shell_cmd,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                cwd=str(Path.home()),
            )
            sess.local_pty = proc
            sess.reader_task = asyncio.create_task(self._pump_subproc_output(sess, proc))

        return sess

    async def _connect_ssh(
        self, req: ConnectRequestData, cols: int, rows: int
    ) -> ManagedSession:
        if not req.host:
            raise ValueError("主机 IP/域名为空，请先填写有效的目标地址。")

        connect_kwargs: dict[str, Any] = {
            "host": req.host,
            "port": req.port or 22,
            "known_hosts": None,
            "keepalive_interval": 25,
            "login_timeout": 12,
        }
        if req.username:
            connect_kwargs["username"] = req.username

        # Agent setup on Windows / POSIX
        if req.use_agent and os.name == "nt" and os.path.exists(WINDOWS_SSH_AGENT_PIPE):
            connect_kwargs["agent_path"] = WINDOWS_SSH_AGENT_PIPE
        elif req.use_agent and os.name != "nt" and os.environ.get("SSH_AUTH_SOCK"):
            connect_kwargs["agent_path"] = os.environ["SSH_AUTH_SOCK"]
        elif not req.use_agent:
            connect_kwargs["agent_path"] = None

        #Explicit identity key & fallback passphrase from env if encrypted
        client_keys: list[str] = []
        if req.identity_file:
            key_path = Path(req.identity_file).expanduser()
            if not key_path.exists():
                raise ValueError(f"指定的私钥文件不存在：{key_path}")
            client_keys.append(str(key_path))
        if client_keys:
            connect_kwargs["client_keys"] = client_keys

        effective_passphrase = (
            req.passphrase
            or os.environ.get("OPENSSH_PASSWORD")
            or None
        )
        if effective_passphrase:
            connect_kwargs["passphrase"] = effective_passphrase

        if req.password:
            connect_kwargs["password"] = req.password

        try:
            conn = await asyncssh.connect(**connect_kwargs)
        except asyncssh.PermissionDenied as exc:
            raise RuntimeError(
                f"SSH 认证失败（用户名、密码或公钥未通过验证）：{exc}"
            ) from exc
        except asyncssh.KeyImportError as exc:
            raise RuntimeError(
                f"SSH 私钥读取失败（可能受口令加密，请填写私钥口令或加入 ssh-agent）：{exc}"
            ) from exc
        except asyncio.TimeoutError as exc:
            raise RuntimeError(
                f"连接 {req.host}:{req.port or 22} 超时，请检查 IP、端口及防火墙设置。"
            ) from exc
        except OSError as exc:
            raise RuntimeError(
                f"无法连接至 {req.host}:{req.port or 22}：{exc}"
            ) from exc

        # Detect remote OS, hostname, and display capability
        remote_os, remote_hostname, remote_arch, has_display = await self._probe_remote_host(conn)

        proc = await conn.create_process(
            term_type="xterm-256color",
            term_size=(cols, rows),
            encoding=None,
            stderr=asyncssh.STDOUT,
        )

        sess = ManagedSession(
            slot_id=req.slot_id,
            config=req,
            remote_os=remote_os,
            remote_hostname=remote_hostname,
            remote_arch=remote_arch,
            has_display=has_display,
            ssh_conn=conn,
            ssh_proc=proc,
        )
        sess.reader_task = asyncio.create_task(self._pump_ssh_output(sess))
        return sess

    async def _probe_remote_host(
        self, conn: asyncssh.SSHClientConnection
    ) -> tuple[str, str, str, bool]:
        try:
            res = await asyncio.wait_for(
                conn.run("uname -s -n -m 2>/dev/null || echo WIN_PROBE_%COMPUTERNAME%_%PROCESSOR_ARCHITECTURE%", check=False),
                timeout=5,
            )
            out = (res.stdout or "").strip()
            if "WIN_PROBE_" in out or "Windows" in out or not out.startswith(("Linux", "Darwin")):
                # Confirm via PowerShell / cmd
                wres = await asyncio.wait_for(
                    conn.run("hostname", check=False),
                    timeout=4,
                )
                host_str = (wres.stdout or "").strip().splitlines()[0] if wres.stdout else "WindowsHost"
                return ("windows", host_str, "x86_64", True)

            parts = out.split()
            sysname = parts[0].lower() if parts else "linux"
            nodename = parts[1] if len(parts) > 1 else "remote"
            arch = parts[2] if len(parts) > 2 else ""

            if "linux" in sysname:
                dres = await asyncio.wait_for(
                    conn.run(
                        "sh -c 'if [ -n \"$DISPLAY\" ] || [ -S /tmp/.X11-unix/X0 ] || [ -S /tmp/.X11-unix/X1 ]; then echo HAS_X; else echo NO_X; fi'",
                        check=False,
                    ),
                    timeout=4,
                )
                has_disp = "HAS_X" in (dres.stdout or "")
                return ("linux", nodename, arch, has_disp)
            if "darwin" in sysname:
                return ("darwin", nodename, arch, True)
        except Exception:
            pass
        return ("windows", "RemoteHost", "", True)

    async def _pump_ssh_output(self, sess: ManagedSession) -> None:
        assert sess.ssh_proc is not None
        try:
            while not sess.closed:
                data = await sess.ssh_proc.stdout.read(4096)
                if not data:
                    break
                chunk = data if isinstance(data, bytes) else data.encode("utf-8", errors="replace")
                sess.append_scrollback(chunk)
                for q in list(sess.ws_subscribers):
                    try:
                        q.put_nowait(chunk)
                    except asyncio.QueueFull:
                        pass
        except Exception:
            pass
        finally:
            sess.closed = True
            self._notify_closed(sess.slot_id)
            for q in list(sess.ws_subscribers):
                try:
                    q.put_nowait(None)
                except Exception:
                    pass

    async def _pump_winpty_output(self, sess: ManagedSession) -> None:
        pty = sess.local_pty
        try:
            while not sess.closed and pty.isalive():
                try:
                    text = await asyncio.to_thread(pty.read, 4096)
                except EOFError:
                    break
                if not text:
                    await asyncio.sleep(0.01)
                    continue
                chunk = text.encode("utf-8", errors="replace") if isinstance(text, str) else text
                sess.append_scrollback(chunk)
                for q in list(sess.ws_subscribers):
                    try:
                        q.put_nowait(chunk)
                    except asyncio.QueueFull:
                        pass
        except Exception:
            pass
        finally:
            sess.closed = True
            self._notify_closed(sess.slot_id)
            for q in list(sess.ws_subscribers):
                try:
                    q.put_nowait(None)
                except Exception:
                    pass

    async def _pump_subproc_output(
        self, sess: ManagedSession, proc: asyncio.subprocess.Process
    ) -> None:
        assert proc.stdout is not None
        try:
            while not sess.closed:
                chunk = await proc.stdout.read(4096)
                if not chunk:
                    break
                sess.append_scrollback(chunk)
                for q in list(sess.ws_subscribers):
                    try:
                        q.put_nowait(chunk)
                    except asyncio.QueueFull:
                        pass
        except Exception:
            pass
        finally:
            sess.closed = True
            self._notify_closed(sess.slot_id)
            for q in list(sess.ws_subscribers):
                try:
                    q.put_nowait(None)
                except Exception:
                    pass

    async def write_input(self, slot_id: str, data: bytes | str) -> bool:
        sess = self.get_session(slot_id)
        if not sess:
            return False
        raw_bytes = data.encode("utf-8") if isinstance(data, str) else data
        try:
            if sess.config.mode == "local":
                if WinPtyProcess is not None and isinstance(sess.local_pty, WinPtyProcess):
                    text = raw_bytes.decode("utf-8", errors="replace")
                    await asyncio.to_thread(sess.local_pty.write, text)
                elif sess.local_pty and sess.local_pty.stdin:
                    sess.local_pty.stdin.write(raw_bytes)
                    await sess.local_pty.stdin.drain()
            elif sess.ssh_proc and sess.ssh_proc.stdin:
                sess.ssh_proc.stdin.write(raw_bytes)
                await sess.ssh_proc.stdin.drain()
            return True
        except Exception:
            return False

    async def resize_terminal(self, slot_id: str, cols: int, rows: int) -> None:
        sess = self.get_session(slot_id)
        if not sess or cols <= 0 or rows <= 0:
            return
        try:
            if sess.config.mode == "local":
                if WinPtyProcess is not None and isinstance(sess.local_pty, WinPtyProcess):
                    await asyncio.to_thread(sess.local_pty.setwinsize, rows, cols)
            elif sess.ssh_proc:
                sess.ssh_proc.change_terminal_size(cols, rows)
        except Exception:
            pass

    async def broadcast_input(self, data: str, target_slots: list[str] | None = None) -> list[str]:
        sent_to: list[str] = []
        slots = target_slots or list(self.sessions.keys())
        for sid in slots:
            if await self.write_input(sid, data):
                sent_to.append(sid)
        return sent_to

    async def exec_command(self, slot_id: str, command: str, timeout: float = 12.0) -> tuple[int, str, str]:
        sess = self.get_session(slot_id)
        if not sess:
            raise RuntimeError(f"会话 {slot_id} 未连接")

        if sess.config.mode == "local":
            proc = await asyncio.create_subprocess_shell(
                command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            out_b, err_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            return (
                proc.returncode or 0,
                out_b.decode("utf-8", errors="replace"),
                err_b.decode("utf-8", errors="replace"),
            )

        assert sess.ssh_conn is not None
        res = await asyncio.wait_for(sess.ssh_conn.run(command, check=False), timeout=timeout)
        return (
            res.exit_status or 0,
            res.stdout if isinstance(res.stdout, str) else (res.stdout or b"").decode("utf-8", errors="replace"),
            res.stderr if isinstance(res.stderr, str) else (res.stderr or b"").decode("utf-8", errors="replace"),
        )

    async def create_local_port_forward(
        self, slot_id: str, remote_host: str, remote_port: int, local_port: int = 0
    ) -> int:
        sess = self.get_session(slot_id)
        if not sess or not sess.ssh_conn:
            raise RuntimeError("当前会话不支持 SSH 端口转发")
        listener = await sess.ssh_conn.forward_local_port(
            "127.0.0.1", local_port, remote_host, remote_port
        )
        sess.listeners.append(listener)
        return listener.get_port()

    async def get_telemetry(self, slot_id: str) -> dict[str, Any]:
        sess = self.get_session(slot_id)
        if not sess:
            raise RuntimeError("会话未连接")

        if sess.remote_os == "linux":
            cmd = (
                "sh -c '"
                "echo \"===CPU===\"; grep -m1 \"cpu \" /proc/stat; sleep 0.15; grep -m1 \"cpu \" /proc/stat; "
                "echo \"===MEM===\"; free -m | awk \"NR==2{print \\$2,\\$3}\"; "
                "echo \"===UP===\"; uptime -p 2>/dev/null || uptime; "
                "echo \"===DISK===\"; df -h / | awk \"NR==2{print \\$2,\\$3,\\$5}\"; "
                "echo \"===GPU===\"; nvidia-smi --query-gpu=index,name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw --format=csv,noheader,nounits 2>/dev/null || true; "
                "echo \"===PROC===\"; ps -eo pid,comm,%cpu,%mem --sort=-%cpu | head -n 6"
                "'"
            )
            _, out, _ = await self.exec_command(slot_id, cmd, timeout=8.0)
            return self._parse_linux_telemetry(sess, out)
        else:
            ps_script = (
                "$ProgressPreference = 'SilentlyContinue'\n"
                "$ErrorActionPreference = 'SilentlyContinue'\n"
                "$cpu = (Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average\n"
                "$os = Get-CimInstance Win32_OperatingSystem\n"
                "if ($os) {\n"
                "  $totalMem = [math]::Round($os.TotalVisibleMemorySize / 1024)\n"
                "  $freeMem = [math]::Round($os.FreePhysicalMemory / 1024)\n"
                "  $usedMem = $totalMem - $freeMem\n"
                "  $upSpan = (Get-Date) - $os.LastBootUpTime\n"
                "  $upStr = ('{0}d {1}h {2}m' -f $upSpan.Days, $upSpan.Hours, $upSpan.Minutes)\n"
                "  Write-Output ('MEM=' + $totalMem + ',' + $usedMem)\n"
                "  Write-Output ('UP=' + $upStr)\n"
                "}\n"
                "Write-Output ('CPU=' + [int]$cpu)\n"
                "$drv = Get-PSDrive -Name C\n"
                "if ($drv -and ($drv.Used + $drv.Free) -gt 0) {\n"
                "  $tot = $drv.Used + $drv.Free\n"
                "  $totG = [math]::Round($tot / 1GB, 1)\n"
                "  $usedG = [math]::Round($drv.Used / 1GB, 1)\n"
                "  $pct = [math]::Round(($drv.Used / $tot) * 100, 0)\n"
                "  Write-Output ('DISK=' + $totG + 'G ' + $usedG + 'G ' + $pct + '%')\n"
                "}\n"
                "$gpu = nvidia-smi --query-gpu=index,name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw --format=csv,noheader,nounits 2>$null\n"
                "if ($gpu) { Write-Output '===GPU==='; Write-Output $gpu }\n"
                "Write-Output '===PROC==='\n"
                "Get-Process | Sort-Object CPU -Descending | Select-Object -First 5 | ForEach-Object {\n"
                "  $memMb = [math]::Round($_.WorkingSet64 / 1MB, 0)\n"
                "  $cpuSec = [math]::Round([double]($_.CPU), 1)\n"
                "  Write-Output (\"{0}|{1}|{2}s|{3}MB\" -f $_.Id, $_.ProcessName, $cpuSec, $memMb)\n"
                "}\n"
            )
            encoded = base64.b64encode(ps_script.encode("utf-16-le")).decode("ascii")
            ps_cmd = f"powershell -NoProfile -NonInteractive -EncodedCommand {encoded}"
            _, out, _ = await self.exec_command(slot_id, ps_cmd, timeout=8.0)
            return self._parse_windows_telemetry(sess, out)

    def _parse_linux_telemetry(self, sess: ManagedSession, out: str) -> dict[str, Any]:
        sections: dict[str, list[str]] = {}
        cur = ""
        for line in out.splitlines():
            if line.startswith("===") and line.endswith("==="):
                cur = line.strip("=")
                sections[cur] = []
            elif cur:
                sections[cur].append(line.strip())

        cpu_pct = 0.0
        cpu_lines = [l for l in sections.get("CPU", []) if l.startswith("cpu ")]
        if len(cpu_lines) == 2:
            v1 = [int(x) for x in cpu_lines[0].split()[1:]]
            v2 = [int(x) for x in cpu_lines[1].split()[1:]]
            idle1 = v1[3] + (v1[4] if len(v1) > 4 else 0)
            idle2 = v2[3] + (v2[4] if len(v2) > 4 else 0)
            tot1, tot2 = sum(v1), sum(v2)
            if tot2 > tot1:
                cpu_pct = round((1.0 - (idle2 - idle1) / (tot2 - tot1)) * 100.0, 1)

        mem_total, mem_used = 0, 0
        if sections.get("MEM"):
            mp = sections["MEM"][0].split()
            if len(mp) >= 2:
                mem_total, mem_used = int(mp[0]), int(mp[1])

        gpus = self._parse_gpu_lines(sections.get("GPU", []))
        procs = []
        for pl in sections.get("PROC", [])[1:]:
            pp = pl.split(None, 3)
            if len(pp) == 4:
                cpu_val = pp[2] if pp[2].endswith("%") else f"{pp[2]}%"
                mem_val = pp[3] if pp[3].endswith("%") else f"{pp[3]}%"
                procs.append({"pid": pp[0], "name": pp[1], "cpu": cpu_val, "mem": mem_val})

        disk_str = sections.get("DISK", [""])[0] if sections.get("DISK") else ""
        uptime_str = sections.get("UP", [""])[0] if sections.get("UP") else ""

        return {
            "hostname": sess.remote_hostname,
            "os": "linux",
            "has_display": sess.has_display,
            "cpu_percent": cpu_pct,
            "mem_total_mb": mem_total,
            "mem_used_mb": mem_used,
            "disk": disk_str,
            "uptime": uptime_str,
            "gpus": gpus,
            "top_processes": procs,
        }

    def _parse_windows_telemetry(self, sess: ManagedSession, out: str) -> dict[str, Any]:
        cpu_pct = 0.0
        mem_total, mem_used = 0, 0
        uptime_str = ""
        disk_str = ""
        gpu_lines: list[str] = []
        proc_lines: list[str] = []
        section = ""
        for line in out.splitlines():
            s = line.strip()
            if not s:
                continue
            if s == "===GPU===":
                section = "GPU"
                continue
            if s == "===PROC===":
                section = "PROC"
                continue
            if section == "GPU":
                gpu_lines.append(s)
            elif section == "PROC":
                proc_lines.append(s)
            elif s.startswith("CPU="):
                try:
                    cpu_pct = float(s.split("=", 1)[1])
                except ValueError:
                    pass
            elif s.startswith("MEM="):
                parts = s.split("=", 1)[1].split(",")
                if len(parts) == 2:
                    try:
                        mem_total, mem_used = int(parts[0]), int(parts[1])
                    except ValueError:
                        pass
            elif s.startswith("UP="):
                uptime_str = s.split("=", 1)[1].strip()
            elif s.startswith("DISK="):
                disk_str = s.split("=", 1)[1].strip()

        procs: list[dict[str, str]] = []
        for pl in proc_lines:
            pp = pl.split("|")
            if len(pp) == 4:
                procs.append({"pid": pp[0], "name": pp[1], "cpu": pp[2], "mem": pp[3]})

        return {
            "hostname": sess.remote_hostname,
            "os": "windows",
            "has_display": True,
            "cpu_percent": cpu_pct,
            "mem_total_mb": mem_total,
            "mem_used_mb": mem_used,
            "disk": disk_str,
            "uptime": uptime_str,
            "gpus": self._parse_gpu_lines(gpu_lines),
            "top_processes": procs,
        }

    @staticmethod
    def _parse_gpu_lines(lines: list[str]) -> list[dict[str, Any]]:
        gpus = []
        for gl in lines:
            if not gl or "not found" in gl.lower() or "failed" in gl.lower():
                continue
            cols = [c.strip() for c in gl.split(",")]
            if len(cols) >= 6:
                gpus.append(
                    {
                        "index": cols[0],
                        "name": cols[1],
                        "util": cols[2],
                        "mem_used": cols[3],
                        "mem_total": cols[4],
                        "temp": cols[5],
                        "power": cols[6] if len(cols) > 6 else "",
                    }
                )
        return gpus

    async def close_session(self, slot_id: str) -> None:
        async with self._lock:
            await self._close_session_unlocked(slot_id)

    async def _close_session_unlocked(self, slot_id: str) -> None:
        sess = self.sessions.pop(slot_id, None)
        if not sess:
            self._notify_closed(slot_id)
            return
        sess.closed = True
        self._notify_closed(slot_id)
        for lst in sess.listeners:
            try:
                lst.close()
            except Exception:
                pass
        if sess.reader_task:
            sess.reader_task.cancel()
        if sess.ssh_proc:
            try:
                sess.ssh_proc.close()
            except Exception:
                pass
        if sess.ssh_conn:
            try:
                sess.ssh_conn.close()
            except Exception:
                pass
        if sess.local_pty is not None:
            try:
                if WinPtyProcess is not None and isinstance(sess.local_pty, WinPtyProcess):
                    sess.local_pty.close(force=True)
                elif hasattr(sess.local_pty, "terminate"):
                    sess.local_pty.terminate()
            except Exception:
                pass

    async def shutdown_all(self) -> None:
        async with self._lock:
            for sid in list(self.sessions.keys()):
                await self._close_session_unlocked(sid)
