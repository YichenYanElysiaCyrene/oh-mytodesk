from __future__ import annotations

from pathlib import Path
import pytest

from backend import ssh_config_loader
from backend.ssh_manager import ConnectRequestData, ManagedSession, SSHSessionManager


def test_parse_openssh_config_wildcards_include_and_equals(tmp_path: Path) -> None:
    ssh_dir = tmp_path / ".ssh"
    conf_d = ssh_dir / "conf.d"
    conf_d.mkdir(parents=True)

    sub_cfg = conf_d / "gpu.conf"
    sub_cfg.write_text(
        """
        # Included GPU cluster host with Key=Value syntax
        Host gpu-3090
            HostName=10.20.30.40
            Port = 22022
            User = researcher
        """,
        encoding="utf-8",
    )

    # Cyclic self-include should be safely ignored
    cycle_cfg = conf_d / "cycle.conf"
    cycle_cfg.write_text(f'Include "{cycle_cfg.as_posix()}"\n', encoding="utf-8")

    main_cfg = ssh_dir / "config"
    key_file = ssh_dir / "my key ed25519"
    key_file.write_text("dummy", encoding="utf-8")

    main_cfg.write_text(
        f"""
        Include conf.d/*.conf

        Host laptop-peer
            HostName <请替换成对方IP>
            User alice

        # Duplicate block tests OpenSSH first-match-wins semantics
        Host gpu-3090
            User ignored_second_user
            IdentityFile "{key_file.as_posix()}"

        Host *
            User global_fallback_user
            Port 2222
        """,
        encoding="utf-8",
    )

    hosts = ssh_config_loader.parse_openssh_config(main_cfg)
    by_name = {h["name"]: h for h in hosts}

    assert "gpu-3090" in by_name
    gpu = by_name["gpu-3090"]
    assert gpu["host"] == "10.20.30.40"
    assert gpu["port"] == 22022
    assert gpu["username"] == "researcher"  # First-match-wins over duplicate and Host *
    assert gpu["identity_file"] == key_file.as_posix()
    assert gpu["os_hint"] == "linux"
    assert gpu["needs_ip"] is False

    assert "laptop-peer" in by_name
    peer = by_name["laptop-peer"]
    assert peer["needs_ip"] is True
    assert peer["host"] == ""
    assert peer["host_placeholder"] == "<请替换成对方IP>"
    assert peer["username"] == "alice"
    assert peer["port"] == 2222  # Inherited from Host *


def test_custom_host_crud_isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app_dir = tmp_path / ".orcadesk"
    saved_file = app_dir / "saved_hosts.json"
    monkeypatch.setattr(ssh_config_loader, "USER_APP_DIR", app_dir)
    monkeypatch.setattr(ssh_config_loader, "SAVED_HOSTS_FILE", saved_file)

    assert ssh_config_loader.load_saved_hosts() == []

    saved = ssh_config_loader.save_custom_host(
        {
            "name": "Lab Node",
            "mode": "ssh",
            "host": " 192.168.1.88 ",
            "port": 99999,  # Clamped to 65535
            "username": "ubuntu",
            "password": "should_never_be_persisted",
        }
    )
    assert saved["id"] == "custom:Lab Node"
    assert saved["host"] == "192.168.1.88"
    assert saved["port"] == 65535
    assert "password" not in saved

    loaded = ssh_config_loader.load_saved_hosts()
    assert len(loaded) == 1
    assert "should_never_be_persisted" not in saved_file.read_text(encoding="utf-8")

    assert ssh_config_loader.delete_custom_host("custom:Lab Node") is True
    assert ssh_config_loader.load_saved_hosts() == []
    assert ssh_config_loader.delete_custom_host("custom:Lab Node") is False


def test_scrollback_utf8_multibyte_boundary_safety() -> None:
    sess = ManagedSession(
        slot_id="slot-a",
        config=ConnectRequestData(slot_id="slot-a", name="Test"),
    )
    # 3-byte UTF-8 CJK characters + 4-byte emoji ensuring 65536 cut lands mid-codepoint
    payload = ("中文终端测试🚀OrcaDesk协同" * 4000).encode("utf-8")
    assert len(payload) > 90000

    sess.append_scrollback(payload[:50000])
    sess.append_scrollback(payload[50000:65537])  # Cuts 1 byte into multi-byte char
    sess.append_scrollback(payload[65537:])

    assert len(sess.scrollback) <= 65536
    # Must decode cleanly from byte 0 with strict UTF-8 (no orphan continuation byte)
    decoded = bytes(sess.scrollback).decode("utf-8", errors="strict")
    assert "中文终端测试" in decoded


def test_telemetry_parsers_linux_and_windows() -> None:
    mgr = SSHSessionManager()
    linux_sess = ManagedSession(
        slot_id="slot-a",
        config=ConnectRequestData(slot_id="slot-a", name="LinuxBox"),
        remote_os="linux",
        remote_hostname="gpu-node-01",
        has_display=False,
    )
    linux_out = """===CPU===
cpu  1000 0 500 8500 0 0 0 0 0 0
cpu  1050 0 550 8600 0 0 0 0 0 0
===MEM===
64200 18450
===UP===
up 12 days, 4 hours
===DISK===
915G 412G 48%
===GPU===
0, NVIDIA GeForce RTX 3090, 87, 21400, 24576, 71, 328.5
===PROC===
  PID COMMAND         %CPU %MEM
 4120 python3         98.4 12.1
 1099 <defunct>        2.1  0.0
"""
    l_metrics = mgr._parse_linux_telemetry(linux_sess, linux_out)
    assert l_metrics["cpu_percent"] == 50.0
    assert l_metrics["mem_total_mb"] == 64200
    assert l_metrics["mem_used_mb"] == 18450
    assert l_metrics["disk"] == "915G 412G 48%"
    assert len(l_metrics["gpus"]) == 1
    assert l_metrics["gpus"][0]["name"] == "NVIDIA GeForce RTX 3090"
    assert l_metrics["top_processes"][1]["name"] == "<defunct>"

    win_sess = ManagedSession(
        slot_id="slot-b",
        config=ConnectRequestData(slot_id="slot-b", name="WinBox"),
        remote_os="windows",
        remote_hostname="WIN-WORKSTATION",
    )
    win_out = """CPU=24
MEM=32768,14200
UP=3d 7h 15m
DISK=476.2G 210.5G 44%
===GPU===
0, NVIDIA RTX 4080, 35, 6120, 16384, 54, 145.0
===PROC===
8812|python|42.5s|310MB
4410|explorer|12.1s|180MB
"""
    w_metrics = mgr._parse_windows_telemetry(win_sess, win_out)
    assert w_metrics["cpu_percent"] == 24.0
    assert w_metrics["mem_total_mb"] == 32768
    assert w_metrics["mem_used_mb"] == 14200
    assert w_metrics["uptime"] == "3d 7h 15m"
    assert w_metrics["disk"] == "476.2G 210.5G 44%"
    assert len(w_metrics["gpus"]) == 1
    assert len(w_metrics["top_processes"]) == 2
    assert w_metrics["top_processes"][0]["name"] == "python"


async def test_ssh_validation_and_local_pty_lifecycle() -> None:
    mgr = SSHSessionManager()
    closed_slots: list[str] = []
    mgr.register_close_callback(lambda sid: closed_slots.append(sid))

    # Empty host rejected
    with pytest.raises(ValueError, match="为空"):
        await mgr.connect_session(ConnectRequestData(slot_id="slot-a", name="Bad", mode="ssh", host=""))

    # Non-existent explicit private key rejected clearly
    with pytest.raises(ValueError, match="私钥文件不存在"):
        await mgr.connect_session(
            ConnectRequestData(
                slot_id="slot-a",
                name="BadKey",
                mode="ssh",
                host="127.0.0.1",
                identity_file="/nonexistent/orcadesk_missing_id_ed25519",
            )
        )

    # Local PTY session lifecycle & command execution
    sess = await mgr.connect_session(
        ConnectRequestData(slot_id="slot-local", name="LocalShell", mode="local"),
        cols=90,
        rows=25,
    )
    assert sess.slot_id == "slot-local"
    assert len(mgr.list_sessions()) == 1

    code, out, _ = await mgr.exec_command("slot-local", "echo ORCADESK_EXEC_OK")
    assert code == 0
    assert "ORCADESK_EXEC_OK" in out

    await mgr.resize_terminal("slot-local", 120, 36)
    sent = await mgr.broadcast_input("echo HELLO_PTY\r", ["slot-local"])
    assert sent == ["slot-local"]

    await mgr.close_session("slot-local")
    assert mgr.get_session("slot-local") is None
    assert "slot-local" in closed_slots
