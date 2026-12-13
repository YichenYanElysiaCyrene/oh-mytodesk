from __future__ import annotations

import asyncio
import os
import posixpath
import shutil
import stat
from pathlib import Path
from typing import Any

from .ssh_manager import ManagedSession, SSHSessionManager

MAX_IN_MEMORY_BYTES = 256 * 1024 * 1024  # 256 MiB safety cap for single HTTP download
RELAY_CHUNK_SIZE = 256 * 1024  # 256 KiB streaming chunk for A <-> B relay


def _sanitize_leaf_name(name: str) -> str:
    cleaned = os.path.basename(name.strip().replace("\\", "/"))
    if not cleaned or cleaned in (".", ".."):
        raise ValueError(f"无效的文件或目录名称: {name!r}")
    return cleaned


def _is_protected_path(target: str) -> bool:
    norm = target.strip().replace("\\", "/").rstrip("/")
    if norm in ("", "/"):
        return True
    # Windows drive root like C: or /C:
    if len(norm) in (2, 3) and norm.endswith(":"):
        return True
    return False


class SFTPBridge:
    """Unified file browser, upload/download, file management, and streaming cross-SSH relay (A <-> B)."""

    def __init__(self, manager: SSHSessionManager) -> None:
        self.manager = manager

    async def list_directory(self, slot_id: str, path: str | None = None) -> dict[str, Any]:
        sess = self._require_session(slot_id)
        if sess.config.mode == "local":
            return await asyncio.to_thread(self._list_local_dir, path)

        assert sess.ssh_conn is not None
        async with sess.ssh_conn.start_sftp_client() as sftp:
            target = path if (path and path != ".") else (await sftp.getcwd() or ".")
            real_target = await sftp.realpath(target)
            norm_target = real_target.replace("\\", "/")
            entries: list[dict[str, Any]] = []

            # Single round-trip directory listing with attributes via readdir()
            for item in await sftp.readdir(real_target):
                raw_name = item.filename
                name = raw_name if isinstance(raw_name, str) else raw_name.decode("utf-8", errors="replace")
                if name in (".", ".."):
                    continue
                full_p = posixpath.join(norm_target, name)
                attrs = item.attrs
                mode_val = (attrs.permissions or 0) if attrs else 0
                is_symlink = stat.S_ISLNK(mode_val)
                if is_symlink:
                    try:
                        resolved_attrs = await sftp.stat(full_p)
                        mode_val = resolved_attrs.permissions or 0
                        size = resolved_attrs.size or 0
                        mtime = resolved_attrs.mtime or 0
                    except Exception:
                        size = (attrs.size or 0) if attrs else 0
                        mtime = (attrs.mtime or 0) if attrs else 0
                else:
                    size = (attrs.size or 0) if attrs else 0
                    mtime = (attrs.mtime or 0) if attrs else 0

                is_dir = stat.S_ISDIR(mode_val)
                entries.append(
                    {
                        "name": name,
                        "path": full_p,
                        "is_dir": is_dir,
                        "is_symlink": is_symlink,
                        "size": 0 if is_dir else size,
                        "mtime": int(mtime),
                    }
                )

            entries.sort(key=lambda e: (not e["is_dir"], e["name"].lower()))
            stripped = norm_target.rstrip("/")
            parent = posixpath.dirname(stripped) if stripped else "/"
            if not parent:
                parent = "/"
            return {
                "current_path": real_target,
                "parent_path": parent,
                "entries": entries,
            }

    def _list_local_dir(self, path: str | None) -> dict[str, Any]:
        target = self._resolve_local_dir(path)
        if not target.exists():
            raise FileNotFoundError(f"本地目录不存在: {target}")
        if not target.is_dir():
            raise NotADirectoryError(f"目标路径不是目录: {target}")

        entries: list[dict[str, Any]] = []
        for child in target.iterdir():
            try:
                is_symlink = child.is_symlink()
                st = child.stat()
                is_dir = stat.S_ISDIR(st.st_mode)
                entries.append(
                    {
                        "name": child.name,
                        "path": str(child),
                        "is_dir": is_dir,
                        "is_symlink": is_symlink,
                        "size": 0 if is_dir else st.st_size,
                        "mtime": int(st.st_mtime),
                    }
                )
            except (PermissionError, OSError):
                continue
        entries.sort(key=lambda e: (not e["is_dir"], e["name"].lower()))
        return {
            "current_path": str(target),
            "parent_path": str(target.parent),
            "entries": entries,
        }

    @staticmethod
    def _resolve_local_dir(path: str | None) -> Path:
        if not path or path.strip() in ("", "."):
            return Path.home().resolve()
        return Path(path).expanduser().resolve()

    async def read_file_bytes(self, slot_id: str, remote_path: str) -> tuple[bytes, str]:
        sess = self._require_session(slot_id)
        filename = _sanitize_leaf_name(remote_path)
        if sess.config.mode == "local":
            p = Path(remote_path).expanduser().resolve()
            if not p.is_file():
                raise FileNotFoundError(f"文件不存在或不是普通文件: {p}")
            if p.stat().st_size > MAX_IN_MEMORY_BYTES:
                raise ValueError("文件超过 256MB 单次内存下载上限")
            data = await asyncio.to_thread(p.read_bytes)
            return (data, p.name)

        assert sess.ssh_conn is not None
        async with sess.ssh_conn.start_sftp_client() as sftp:
            attrs = await sftp.stat(remote_path)
            if attrs.permissions and stat.S_ISDIR(attrs.permissions):
                raise IsADirectoryError(f"无法将目录作为单个文件读取: {remote_path}")
            if (attrs.size or 0) > MAX_IN_MEMORY_BYTES:
                raise ValueError("文件超过 256MB 单次下载上限")
            async with sftp.open(remote_path, "rb") as f:
                data = await f.read()
                raw_bytes = data if isinstance(data, bytes) else data.encode("utf-8")
                return (raw_bytes, filename)

    async def write_file_bytes(
        self, slot_id: str, remote_dir: str, filename: str, content: bytes
    ) -> str:
        sess = self._require_session(slot_id)
        safe_name = _sanitize_leaf_name(filename)
        if sess.config.mode == "local":
            base_dir = self._resolve_local_dir(remote_dir)
            dest = base_dir / safe_name
            await asyncio.to_thread(dest.write_bytes, content)
            return str(dest)

        assert sess.ssh_conn is not None
        async with sess.ssh_conn.start_sftp_client() as sftp:
            target_dir = remote_dir if (remote_dir and remote_dir.strip() not in ("", ".")) else (await sftp.getcwd() or ".")
            real_dir = (await sftp.realpath(target_dir)).replace("\\", "/")
            dest_path = posixpath.join(real_dir, safe_name)
            async with sftp.open(dest_path, "wb") as f:
                await f.write(content)
        return dest_path

    async def create_directory(self, slot_id: str, parent_dir: str, folder_name: str) -> str:
        sess = self._require_session(slot_id)
        safe_name = _sanitize_leaf_name(folder_name)
        if sess.config.mode == "local":
            base = self._resolve_local_dir(parent_dir)
            target = base / safe_name
            await asyncio.to_thread(target.mkdir, parents=False, exist_ok=False)
            return str(target)

        assert sess.ssh_conn is not None
        async with sess.ssh_conn.start_sftp_client() as sftp:
            base = parent_dir if (parent_dir and parent_dir.strip() not in ("", ".")) else (await sftp.getcwd() or ".")
            real_base = (await sftp.realpath(base)).replace("\\", "/")
            new_dir = posixpath.join(real_base, safe_name)
            await sftp.mkdir(new_dir)
            return new_dir

    async def rename_entry(self, slot_id: str, target_path: str, new_name: str) -> str:
        sess = self._require_session(slot_id)
        if _is_protected_path(target_path):
            raise ValueError("禁止重命名根目录")
        safe_name = _sanitize_leaf_name(new_name)

        if sess.config.mode == "local":
            src = Path(target_path).expanduser().resolve()
            dst = src.parent / safe_name
            if dst.exists():
                raise FileExistsError(f"目标名称已存在: {safe_name}")
            await asyncio.to_thread(src.rename, dst)
            return str(dst)

        assert sess.ssh_conn is not None
        async with sess.ssh_conn.start_sftp_client() as sftp:
            norm_src = target_path.replace("\\", "/").rstrip("/")
            parent = posixpath.dirname(norm_src) or "."
            dst_path = posixpath.join(parent, safe_name)
            if await sftp.exists(dst_path):
                raise FileExistsError(f"目标名称已存在: {safe_name}")
            await sftp.rename(norm_src, dst_path)
            return dst_path

    async def delete_entry(self, slot_id: str, target_path: str) -> bool:
        sess = self._require_session(slot_id)
        if _is_protected_path(target_path):
            raise ValueError("安全策略禁止删除系统根目录")

        if sess.config.mode == "local":
            p = Path(target_path).expanduser().resolve()
            if _is_protected_path(str(p)) or p == Path.home().resolve():
                raise ValueError("安全策略禁止删除根目录或用户主目录本身")
            if not p.exists() and not p.is_symlink():
                raise FileNotFoundError(f"路径不存在: {p}")
            if p.is_dir() and not p.is_symlink():
                await asyncio.to_thread(shutil.rmtree, p)
            else:
                await asyncio.to_thread(p.unlink)
            return True

        assert sess.ssh_conn is not None
        async with sess.ssh_conn.start_sftp_client() as sftp:
            lstat_attrs = await sftp.lstat(target_path)
            mode_val = lstat_attrs.permissions or 0
            if stat.S_ISDIR(mode_val) and not stat.S_ISLNK(mode_val):
                await sftp.rmtree(target_path)
            else:
                await sftp.remove(target_path)
            return True

    async def transfer_between_slots(
        self, src_slot: str, src_path: str, dst_slot: str, dst_dir: str
    ) -> dict[str, Any]:
        """Stream a file directly from Session A to Session B in chunks without buffering whole file in RAM."""
        src_sess = self._require_session(src_slot)
        dst_sess = self._require_session(dst_slot)
        filename = _sanitize_leaf_name(src_path)

        # Resolve destination path and stream chunks across any combination of local <-> ssh
        total_bytes = 0

        if src_sess.config.mode == "local" and dst_sess.config.mode == "local":
            src_file = Path(src_path).expanduser().resolve()
            if not src_file.is_file():
                raise FileNotFoundError(f"源文件不存在: {src_file}")
            dst_file = self._resolve_local_dir(dst_dir) / src_file.name
            if src_file != dst_file:
                await asyncio.to_thread(shutil.copy2, src_file, dst_file)
            total_bytes = dst_file.stat().st_size
            return {"filename": src_file.name, "bytes": total_bytes, "dest_path": str(dst_file)}

        if src_sess.config.mode == "local" and dst_sess.config.mode != "local":
            src_file = Path(src_path).expanduser().resolve()
            if not src_file.is_file():
                raise FileNotFoundError(f"源文件不存在: {src_file}")
            assert dst_sess.ssh_conn is not None
            async with dst_sess.ssh_conn.start_sftp_client() as dst_sftp:
                tdir = dst_dir if (dst_dir and dst_dir.strip() not in ("", ".")) else (await dst_sftp.getcwd() or ".")
                real_dir = (await dst_sftp.realpath(tdir)).replace("\\", "/")
                dest_path = posixpath.join(real_dir, src_file.name)
                with src_file.open("rb") as rf:
                    async with dst_sftp.open(dest_path, "wb") as wf:
                        while True:
                            chunk = await asyncio.to_thread(rf.read, RELAY_CHUNK_SIZE)
                            if not chunk:
                                break
                            await wf.write(chunk)
                            total_bytes += len(chunk)
            return {"filename": src_file.name, "bytes": total_bytes, "dest_path": dest_path}

        if src_sess.config.mode != "local" and dst_sess.config.mode == "local":
            assert src_sess.ssh_conn is not None
            dst_file = self._resolve_local_dir(dst_dir) / filename
            async with src_sess.ssh_conn.start_sftp_client() as src_sftp:
                async with src_sftp.open(src_path, "rb") as rf:
                    with dst_file.open("wb") as wf:
                        while True:
                            chunk = await rf.read(RELAY_CHUNK_SIZE)
                            if not chunk:
                                break
                            b_chunk = chunk if isinstance(chunk, bytes) else chunk.encode("utf-8")
                            await asyncio.to_thread(wf.write, b_chunk)
                            total_bytes += len(b_chunk)
            return {"filename": filename, "bytes": total_bytes, "dest_path": str(dst_file)}

        # Both src and dst are SSH sessions
        assert src_sess.ssh_conn is not None and dst_sess.ssh_conn is not None
        async with src_sess.ssh_conn.start_sftp_client() as src_sftp:
            async with dst_sess.ssh_conn.start_sftp_client() as dst_sftp:
                tdir = dst_dir if (dst_dir and dst_dir.strip() not in ("", ".")) else (await dst_sftp.getcwd() or ".")
                real_dir = (await dst_sftp.realpath(tdir)).replace("\\", "/")
                dest_path = posixpath.join(real_dir, filename)
                async with src_sftp.open(src_path, "rb") as rf:
                    async with dst_sftp.open(dest_path, "wb") as wf:
                        while True:
                            chunk = await rf.read(RELAY_CHUNK_SIZE)
                            if not chunk:
                                break
                            b_chunk = chunk if isinstance(chunk, bytes) else chunk.encode("utf-8")
                            await wf.write(b_chunk)
                            total_bytes += len(b_chunk)
        return {
            "filename": filename,
            "bytes": total_bytes,
            "dest_path": dest_path,
        }

    def _require_session(self, slot_id: str) -> ManagedSession:
        sess = self.manager.get_session(slot_id)
        if not sess:
            raise RuntimeError(f"会话 {slot_id} 尚未连接")
        return sess
