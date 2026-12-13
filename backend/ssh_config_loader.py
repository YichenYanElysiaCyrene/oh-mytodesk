from __future__ import annotations

import fnmatch
import getpass
import glob
import json
import os
import re
import shlex
import socket
import subprocess
import time
from pathlib import Path
from typing import Any

USER_APP_DIR = Path.home() / ".oh-mytodesk"
LEGACY_APP_DIR = Path.home() / ".orcadesk"
SAVED_HOSTS_FILE = USER_APP_DIR / "saved_hosts.json"
WINDOWS_SSH_AGENT_PIPE = r"\\.\pipe\openssh-ssh-agent"

_AGENT_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}
_AGENT_CACHE_TTL = 4.0


def get_local_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


def get_ssh_agent_status(force_refresh: bool = False) -> dict[str, Any]:
    """Inspect Windows/POSIX OpenSSH Agent pipe/socket and loaded keys with short TTL cache."""
    now = time.monotonic()
    if not force_refresh and _AGENT_CACHE["data"] is not None and (now - _AGENT_CACHE["ts"]) < _AGENT_CACHE_TTL:
        return _AGENT_CACHE["data"]

    pipe_exists = (
        os.path.exists(WINDOWS_SSH_AGENT_PIPE)
        if os.name == "nt"
        else bool(os.environ.get("SSH_AUTH_SOCK") and os.path.exists(os.environ.get("SSH_AUTH_SOCK", "")))
    )
    keys: list[dict[str, str]] = []
    ssh_add_candidates = (
        [
            r"C:\Program Files\OpenSSH\ssh-add.exe",
            r"C:\Windows\System32\OpenSSH\ssh-add.exe",
            "ssh-add",
        ]
        if os.name == "nt"
        else ["ssh-add"]
    )
    for exe in ssh_add_candidates:
        if exe != "ssh-add" and not os.path.exists(exe):
            continue
        try:
            proc = subprocess.run(
                [exe, "-l"],
                capture_output=True,
                text=True,
                timeout=2.5,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if proc.returncode == 0 and proc.stdout.strip():
                for line in proc.stdout.strip().splitlines():
                    line = line.strip()
                    if not line or "no identities" in line.lower():
                        continue
                    parts = line.split(" ", 2)
                    if len(parts) >= 3:
                        keys.append(
                            {
                                "bits": parts[0],
                                "fingerprint": parts[1],
                                "comment": parts[2],
                            }
                        )
                pipe_exists = True
            break
        except Exception:
            continue

    result = {
        "available": pipe_exists,
        "pipe": WINDOWS_SSH_AGENT_PIPE if os.name == "nt" else os.environ.get("SSH_AUTH_SOCK", ""),
        "keys": keys,
        "key_count": len(keys),
    }
    _AGENT_CACHE["ts"] = now
    _AGENT_CACHE["data"] = result
    return result


def _split_ssh_tokens(raw_val: str) -> list[str]:
    try:
        tokens = shlex.split(raw_val, posix=False)
        return [t.strip('"').strip("'") for t in tokens if t.strip('"').strip("'")]
    except ValueError:
        return [t.strip('"').strip("'") for t in raw_val.split() if t.strip('"').strip("'")]


def _host_patterns_match(alias: str, patterns: list[str]) -> bool:
    matched_positive = False
    for pat in patterns:
        if pat.startswith("!"):
            if fnmatch.fnmatchcase(alias, pat[1:]):
                return False
        elif fnmatch.fnmatchcase(alias, pat):
            matched_positive = True
    return matched_positive


def _collect_ssh_config_blocks(
    config_path: Path, visited: set[Path]
) -> list[tuple[list[str], dict[str, str]]]:
    try:
        resolved = config_path.expanduser().resolve()
    except Exception:
        resolved = config_path
    if resolved in visited or not config_path.exists() or not config_path.is_file():
        return []
    visited.add(resolved)

    blocks: list[tuple[list[str], dict[str, str]]] = []
    current_patterns: list[str] = ["*"]
    current_opts: dict[str, str] = {}

    raw_text = config_path.read_text(encoding="utf-8", errors="replace")
    ssh_base_dir = config_path.parent

    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        # Strip inline comments outside quotes
        if " #" in line and '"' not in line and "'" not in line:
            line = line.split(" #", 1)[0].strip()

        match = re.match(r"^([A-Za-z0-9]+)(?:\s*=\s*|\s+)(.+)$", line)
        if not match:
            continue
        key = match.group(1).lower()
        val_raw = match.group(2).strip()

        if key == "include":
            if current_opts:
                blocks.append((current_patterns, current_opts))
                current_opts = {}
            for inc_pat in _split_ssh_tokens(val_raw):
                expanded = os.path.expanduser(inc_pat)
                if not os.path.isabs(expanded):
                    expanded = str(ssh_base_dir / expanded)
                for matched_file in sorted(glob.glob(expanded)):
                    blocks.extend(_collect_ssh_config_blocks(Path(matched_file), visited))
            continue

        if key == "host":
            if current_opts:
                blocks.append((current_patterns, current_opts))
                current_opts = {}
            current_patterns = _split_ssh_tokens(val_raw)
            blocks.append((current_patterns, current_opts))
        elif key == "match":
            # Stop applying options under unsupported conditional Match blocks to universal scope
            if current_opts:
                blocks.append((current_patterns, current_opts))
            current_patterns = []
            current_opts = {}
        elif current_patterns:
            tokens = _split_ssh_tokens(val_raw)
            clean_val = tokens[0] if len(tokens) == 1 else val_raw.strip('"').strip("'")
            if key not in current_opts:
                current_opts[key] = clean_val

    if current_opts and (not blocks or blocks[-1][1] is not current_opts):
        blocks.append((current_patterns, current_opts))
    return blocks


def parse_openssh_config(config_path: Path | None = None) -> list[dict[str, Any]]:
    """Parse ~/.ssh/config using OpenSSH first-match-wins semantics, Include directives, and Host wildcards."""
    if config_path is None:
        config_path = Path.home() / ".ssh" / "config"
    if not config_path.exists():
        return []

    blocks = _collect_ssh_config_blocks(config_path, set())
    order: list[str] = []
    seen_aliases: set[str] = set()

    for patterns, _ in blocks:
        for pat in patterns:
            if not pat or pat.startswith("!") or any(ch in pat for ch in "*?[]"):
                continue
            if pat not in seen_aliases:
                seen_aliases.add(pat)
                order.append(pat)

    results: list[dict[str, Any]] = []
    for alias in order:
        opts: dict[str, str] = {}
        for patterns, block_opts in blocks:
            if patterns and _host_patterns_match(alias, patterns):
                for k, v in block_opts.items():
                    if k not in opts:
                        opts[k] = v

        hostname = opts.get("hostname", alias)
        # Expand OpenSSH %h token if present
        hostname = hostname.replace("%h", alias)
        needs_ip = "<" in hostname or ">" in hostname or "替换" in hostname
        port_str = opts.get("port", "22")
        try:
            port = max(1, min(65535, int(port_str)))
        except ValueError:
            port = 22
        identity_file = opts.get("identityfile", "")
        if identity_file.startswith("~"):
            identity_file = str(Path(identity_file).expanduser())

        # Friendly tag inference
        tag = "SSH 主机"
        os_hint = "auto"
        alias_low = alias.lower()
        if any(kw in alias_low for kw in ("3090", "4090", "a100", "gpu", "cloud", "linux", "server")) or port != 22:
            tag = "Linux 算力机"
            os_hint = "linux"
        elif any(kw in alias_low for kw in ("laptop", "peer", "win", "desktop", "pc")):
            tag = "Windows 主机"
            os_hint = "windows"

        results.append(
            {
                "id": f"sshcfg:{alias}",
                "name": alias,
                "mode": "ssh",
                "host": "" if needs_ip else hostname,
                "host_placeholder": hostname if needs_ip else "",
                "needs_ip": needs_ip,
                "port": port,
                "username": opts.get("user", getpass.getuser()),
                "identity_file": identity_file,
                "use_agent": opts.get("identitiesonly", "no").lower() != "yes" or not identity_file,
                "tag": tag,
                "os_hint": os_hint,
                "source": "~/.ssh/config",
            }
        )
    return results


def load_saved_hosts() -> list[dict[str, Any]]:
    USER_APP_DIR.mkdir(parents=True, exist_ok=True)
    if not SAVED_HOSTS_FILE.exists():
        legacy_file = LEGACY_APP_DIR / "saved_hosts.json"
        if legacy_file.exists():
            try:
                SAVED_HOSTS_FILE.write_text(legacy_file.read_text(encoding="utf-8"), encoding="utf-8")
            except Exception:
                pass
    if not SAVED_HOSTS_FILE.exists():
        return []
    try:
        data = json.loads(SAVED_HOSTS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_custom_host(host_entry: dict[str, Any]) -> dict[str, Any]:
    USER_APP_DIR.mkdir(parents=True, exist_ok=True)
    saved = load_saved_hosts()
    mode = str(host_entry.get("mode", "ssh"))
    try:
        raw_port = int(host_entry.get("port", 22))
    except (TypeError, ValueError):
        raw_port = 22
    port = 0 if mode == "local" else max(1, min(65535, raw_port or 22))
    name_clean = str(host_entry.get("name", "Custom Host")).strip() or "Custom Host"

    # Never persist plaintext passwords unless explicitly requested; strip transient secret fields
    clean_entry = {
        "id": host_entry.get("id") or f"custom:{name_clean}",
        "name": name_clean,
        "mode": mode,
        "host": str(host_entry.get("host", "")).strip(),
        "port": port,
        "username": str(host_entry.get("username", "")).strip(),
        "identity_file": str(host_entry.get("identity_file", "")).strip(),
        "use_agent": bool(host_entry.get("use_agent", True)),
        "tag": str(host_entry.get("tag", "自定义主机")).strip() or "自定义主机",
        "os_hint": str(host_entry.get("os_hint", "auto")),
        "source": "saved",
    }
    updated = False
    for idx, item in enumerate(saved):
        if item.get("id") == clean_entry["id"]:
            saved[idx] = clean_entry
            updated = True
            break
    if not updated:
        saved.append(clean_entry)
    SAVED_HOSTS_FILE.write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8")
    return clean_entry


def delete_custom_host(host_id: str) -> bool:
    saved = load_saved_hosts()
    filtered = [h for h in saved if h.get("id") != host_id]
    if len(filtered) != len(saved):
        SAVED_HOSTS_FILE.write_text(json.dumps(filtered, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    return False


def _find_default_private_key() -> str:
    ssh_dir = Path.home() / ".ssh"
    for name in ("id_ed25519_to_peer", "id_ed25519", "id_ecdsa", "id_rsa"):
        candidate = ssh_dir / name
        if candidate.exists():
            return str(candidate)
    return ""


def get_all_host_presets() -> dict[str, Any]:
    """Return merged list of ~/.ssh/config hosts, saved custom overrides, and local loopback presets."""
    user = getpass.getuser()
    hostname = socket.gethostname()
    lan_ip = get_local_lan_ip()
    default_key = _find_default_private_key()

    ssh_cfg_hosts = parse_openssh_config()
    saved_hosts = load_saved_hosts()
    saved_by_id = {h["id"]: h for h in saved_hosts if "id" in h}

    merged_hosts: list[dict[str, Any]] = []
    for h in ssh_cfg_hosts:
        if h["id"] in saved_by_id:
            override = dict(h)
            override.update(saved_by_id.pop(h["id"]))
            override["needs_ip"] = not bool(override.get("host"))
            merged_hosts.append(override)
        else:
            merged_hosts.append(h)

    # Built-in local SSH loopback & native local shell presets for instant dual-session / screen demo
    builtins = [
        {
            "id": "builtin:local-ssh",
            "name": f"本机 SSH ({hostname})",
            "mode": "ssh",
            "host": "127.0.0.1",
            "needs_ip": False,
            "port": 22,
            "username": user,
            "identity_file": default_key,
            "use_agent": True,
            "tag": f"本机 OpenSSH ({lan_ip})",
            "os_hint": "windows" if os.name == "nt" else "linux",
            "source": "builtin",
        },
        {
            "id": "builtin:local-shell",
            "name": f"本机直连工作台 ({hostname})",
            "mode": "local",
            "host": "localhost",
            "needs_ip": False,
            "port": 0,
            "username": user,
            "identity_file": "",
            "use_agent": False,
            "tag": "免密直连 + 桌面演练",
            "os_hint": "windows" if os.name == "nt" else "linux",
            "source": "builtin",
        },
    ]

    merged_hosts.extend(builtins)
    merged_hosts.extend(saved_by_id.values())

    return {
        "local_info": {
            "hostname": hostname,
            "username": user,
            "lan_ip": lan_ip,
            "os": os.name,
            "todesk_installed": os.path.exists(r"C:\Program Files\ToDesk\ToDesk.exe"),
        },
        "ssh_agent": get_ssh_agent_status(),
        "hosts": merged_hosts,
    }
