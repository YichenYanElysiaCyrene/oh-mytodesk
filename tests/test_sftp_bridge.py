from __future__ import annotations

import stat
from pathlib import Path
from types import SimpleNamespace
import pytest

from backend.sftp_bridge import SFTPBridge, _is_protected_path, _sanitize_leaf_name
from backend.ssh_manager import ConnectRequestData, ManagedSession, SSHSessionManager


def test_path_and_filename_safety_helpers() -> None:
    assert _sanitize_leaf_name("../../secret.txt") == "secret.txt"
    assert _sanitize_leaf_name(r"C:\temp\report.pdf") == "report.pdf"
    with pytest.raises(ValueError):
        _sanitize_leaf_name("")
    with pytest.raises(ValueError):
        _sanitize_leaf_name("..")

    assert _is_protected_path("/") is True
    assert _is_protected_path("C:\\") is True
    assert _is_protected_path("/C:/") is True
    assert _is_protected_path("/home/user/project") is False


async def test_sftp_bridge_local_crud_and_cross_slot_relay(tmp_path: Path) -> None:
    mgr = SSHSessionManager()
    bridge = SFTPBridge(mgr)

    mgr.sessions["slot-a"] = ManagedSession(
        slot_id="slot-a",
        config=ConnectRequestData(slot_id="slot-a", name="Local A", mode="local"),
    )
    mgr.sessions["slot-b"] = ManagedSession(
        slot_id="slot-b",
        config=ConnectRequestData(slot_id="slot-b", name="Local B", mode="local"),
    )

    dir_a = tmp_path / "workspace_a"
    dir_b = tmp_path / "workspace_b"
    dir_a.mkdir()
    dir_b.mkdir()

    # 1. Create subfolder
    sub_created = await bridge.create_directory("slot-a", str(dir_a), "datasets")
    assert Path(sub_created).is_dir()

    # 2. Write file (with path traversal attempt stripped safely)
    payload = b"OrcaDesk SFTP binary check \x00\xff\xfe" * 2048
    saved_p = await bridge.write_file_bytes("slot-a", str(dir_a), "../sample.bin", payload)
    assert Path(saved_p).parent == dir_a
    assert Path(saved_p).name == "sample.bin"

    # 3. List directory (folders sorted first)
    listing = await bridge.list_directory("slot-a", str(dir_a))
    names = [e["name"] for e in listing["entries"]]
    assert names == ["datasets", "sample.bin"]
    assert listing["entries"][0]["is_dir"] is True
    assert listing["entries"][1]["size"] == len(payload)

    # 4. Read file bytes
    read_data, fname = await bridge.read_file_bytes("slot-a", saved_p)
    assert fname == "sample.bin"
    assert read_data == payload

    # 5. Rename file
    renamed_p = await bridge.rename_entry("slot-a", saved_p, "renamed_sample.bin")
    assert Path(renamed_p).exists()
    assert not Path(saved_p).exists()

    # 6. Cross-slot relay (Slot A -> Slot B)
    relay_res = await bridge.transfer_between_slots("slot-a", renamed_p, "slot-b", str(dir_b))
    assert relay_res["filename"] == "renamed_sample.bin"
    assert relay_res["bytes"] == len(payload)
    assert (dir_b / "renamed_sample.bin").read_bytes() == payload

    # 7. Delete file and folder
    assert await bridge.delete_entry("slot-a", renamed_p) is True
    assert await bridge.delete_entry("slot-a", sub_created) is True
    assert (await bridge.list_directory("slot-a", str(dir_a)))["entries"] == []

    # 8. Refuse deleting root or user home directory
    with pytest.raises(ValueError):
        await bridge.delete_entry("slot-a", "/")
    with pytest.raises(ValueError):
        await bridge.delete_entry("slot-a", str(Path.home().resolve()))


class _FakeAsyncFile:
    def __init__(self, store: dict[str, bytearray], path: str, mode: str) -> None:
        self._store = store
        self._path = path
        self._mode = mode
        self._pos = 0
        if "w" in mode:
            self._store[path] = bytearray()

    async def __aenter__(self) -> _FakeAsyncFile:
        return self

    async def __aexit__(self, *args: object) -> None:
        pass

    async def read(self, size: int = -1) -> bytes:
        buf = self._store[self._path]
        if size < 0:
            data = bytes(buf[self._pos :])
            self._pos = len(buf)
            return data
        data = bytes(buf[self._pos : self._pos + size])
        self._pos += len(data)
        return data

    async def write(self, data: bytes) -> None:
        self._store[self._path].extend(data)


class _FakeSFTPClient:
    def __init__(self, files: dict[str, bytearray]) -> None:
        self.files = files
        self.stat_calls = 0

    async def __aenter__(self) -> _FakeSFTPClient:
        return self

    async def __aexit__(self, *args: object) -> None:
        pass

    async def getcwd(self) -> str:
        return "/home/tester"

    async def realpath(self, p: str) -> str:
        return "/home/tester" if p in (".", "") else p

    async def readdir(self, p: str) -> list[SimpleNamespace]:
        return [
            SimpleNamespace(filename=".", attrs=SimpleNamespace(permissions=stat.S_IFDIR | 0o755, size=0, mtime=1)),
            SimpleNamespace(filename="logs", attrs=SimpleNamespace(permissions=stat.S_IFDIR | 0o755, size=4096, mtime=10)),
            SimpleNamespace(filename="weights.pt", attrs=SimpleNamespace(permissions=stat.S_IFREG | 0o644, size=1024, mtime=20)),
        ]

    async def stat(self, p: str) -> SimpleNamespace:
        self.stat_calls += 1
        return SimpleNamespace(permissions=stat.S_IFREG | 0o644, size=len(self.files.get(p, b"")), mtime=20)

    def open(self, p: str, mode: str) -> _FakeAsyncFile:
        return _FakeAsyncFile(self.files, p, mode)


class _FakeSSHConn:
    def __init__(self, sftp_client: _FakeSFTPClient) -> None:
        self._sftp = sftp_client

    def start_sftp_client(self) -> _FakeSFTPClient:
        return self._sftp


async def test_sftp_ssh_single_rtt_readdir_and_streaming_relay() -> None:
    mgr = SSHSessionManager()
    bridge = SFTPBridge(mgr)

    files_a = {"/home/tester/model.bin": bytearray(b"chunk-stream-" * 60000)}  # ~780 KB (> 3 chunks)
    files_b: dict[str, bytearray] = {}
    sftp_a = _FakeSFTPClient(files_a)
    sftp_b = _FakeSFTPClient(files_b)

    mgr.sessions["slot-a"] = ManagedSession(
        slot_id="slot-a",
        config=ConnectRequestData(slot_id="slot-a", name="SSH A", mode="ssh"),
        ssh_conn=_FakeSSHConn(sftp_a),  # type: ignore[arg-type]
    )
    mgr.sessions["slot-b"] = ManagedSession(
        slot_id="slot-b",
        config=ConnectRequestData(slot_id="slot-b", name="SSH B", mode="ssh"),
        ssh_conn=_FakeSSHConn(sftp_b),  # type: ignore[arg-type]
    )

    listing = await bridge.list_directory("slot-a", ".")
    # Non-symlink entries must NOT trigger per-file stat() network calls!
    assert sftp_a.stat_calls == 0
    assert [e["name"] for e in listing["entries"]] == ["logs", "weights.pt"]

    res = await bridge.transfer_between_slots("slot-a", "/home/tester/model.bin", "slot-b", ".")
    assert res["dest_path"] == "/home/tester/model.bin"
    assert res["bytes"] == len(files_a["/home/tester/model.bin"])
    assert files_b["/home/tester/model.bin"] == files_a["/home/tester/model.bin"]
