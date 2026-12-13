<p align="center">
  <img src="assets/oh-mytodesk.png" width="96" alt="oh-mytodesk Logo" />
</p>

<h1 align="center">oh-mytodesk</h1>

<p align="center">
  <strong>Dual-SSH Collaborative Terminal Workspace &amp; Visual Remote Desktop Client</strong><br />
  <strong>双路 SSH 协同终端工作台 &amp; 可视化屏幕远控桌面软件</strong>
</p>

<p align="center">
  <a href="#english">English</a> ·
  <a href="#简体中文">简体中文</a> ·
  <a href="https://github.com/YichenYanElysiaCyrene/oh-mytodesk/releases">Download Windows Release</a> ·
  <a href="frontend/guide.html">Interactive Playbook (HTML)</a>
</p>

---

<a id="english"></a>

## English

### What is `oh-mytodesk`?

**oh-mytodesk** is a standalone desktop application that combines an **Orca-style multi-pane Dual-SSH collaborative terminal** with a **ToDesk-style visual remote desktop & GPU telemetry monitor**. Built with a precision industrial-minimalist desktop UI, it lets developers, researchers, and sysadmins manage two remote machines simultaneously, stream files directly between hosts (`A ⇄ B`), control remote Windows desktops over encrypted SSH tunnels without exposing public ports, and monitor headless Linux GPU servers in real time.

### Key Features & Capabilities

1. **Native Desktop-Grade Interface**
   - **Obsidian Dark / Alabaster Light Theme Toggle** (`Ctrl+Shift+T`): Instantly switches the entire chrome and both `xterm.js` terminal palettes.
   - **Live Bilingual UI (`EN` / `中文`)**: Switch language on the fly without disconnecting active SSH or screen sessions.
   - **Dockable Workspace Controls**: 42px left Activity Rail, collapsible & draggable-width sidebar (`Ctrl+B`), draggable Split View divider, edge-to-edge 1px hairline panes, and a 24px desktop status bar (`Ctrl+1/2/3`).

2. **Dual-SSH Collaborative Terminals (Orca Style)**
   - Side-by-side high-FPS `xterm.js` terminals supporting both remote SSH PTY and local Windows ConPTY.
   - **Synchronized Broadcast Input**: Type once to execute commands simultaneously on both Host A and Host B for live diffing and parallel ops.
   - **Smart Clipboard & Command History**: `Ctrl+C` copies when text is selected (otherwise sends `SIGINT`), `Ctrl+Shift+V` pastes, plus `↑/↓` history recall in the bottom broadcast command bar.
   - **OpenSSH Config & Agent Native Support**: Automatically parses `~/.ssh/config` (`Host *`, `Include`, `Key=Value`) and integrates with Windows OpenSSH `ssh-agent`.

3. **High-Speed SFTP Explorer & Streaming Peer Relay (`A ⇄ B`)**
   - Single-roundtrip `readdir` directory listing for fast browsing on remote links.
   - Multi-file **drag-and-drop upload**, New Folder, Rename, Delete (with root/home safety guards), and Download.
   - **Zero-Hop Cross-Host Transfer (`A ⇄ B`)**: Stream files directly from Host A to Host B in 256KB chunks without staging to local disk.

4. **Visual Remote Desktop & GPU Telemetry (ToDesk Style)**
   - **Encrypted SSH-Tunneled Screen Control**: Run `oh-mytodesk` on a remote Windows PC (works even on Windows Home Edition without RDP Server) to stream live video and forward mouse/wheel/keyboard input over SSH local port forwarding—no public ports required.
   - **Win32 Native Input & Clipboard**: Sub-millisecond native clipboard sync and `SendInput` Unicode text injection (types CJK/multiline text without overwriting remote clipboard).
   - **Safe Hotkey Lock**: Blocks `Win+L` (lock screen) and `Alt+F4` by default to prevent accidental remote lockouts.
   - **Adaptive Quality & Bandwidth Saving**: Smooth / Balanced / HD presets, static-frame deduplication, live FPS & latency (`ms`) readout, Pause, PNG Capture, Fullscreen, and one-click `SSH → 3389` RDP tunnel / external ToDesk launcher.
   - **Headless Linux GPU Telemetry HUD**: Automatically switches to a live dashboard displaying CPU, Memory, System Disk, Uptime, per-card **NVIDIA GPU (`nvidia-smi`) utilization / VRAM / temperature / power**, and Top Active Processes.

### Quick Start (Windows Portable Package)

1. Download **`oh-mytodesk-Windows-x64.zip`** from the [Releases page](https://github.com/YichenYanElysiaCyrene/oh-mytodesk/releases).
2. Extract the archive and double-click **`oh-mytodesk.exe`** (no console window, runs as a native WebView2 desktop app).
3. On the Startup Launchpad, click **"Instant Local Dual Demo"** to explore with zero configuration, or connect two SSH hosts.

### Connecting with an SSH Private Key (3 Ways)

> Ensure you use the **private key** (without `.pub`) locally, while the matching `.pub` public key is installed in the remote machine's `~/.ssh/authorized_keys` (or `C:\ProgramData\ssh\administrators_authorized_keys` for Windows Admin accounts).

1. **Direct Path**: Enter Host IP, Port (`22`), and Username, leave Password blank, and enter the full key path in `IdentityFile` (plus `Passphrase` if encrypted).
2. **`ssh-agent` (Recommended)**: Run `ssh-add <path-to-private-key>` once; once the status bar shows `Agent: N key(s)`, leave both `IdentityFile` and Password blank.
3. **`~/.ssh/config`**: Add your `Host` block to `~/.ssh/config`; `oh-mytodesk` auto-loads it into the preset dropdown.

### Multi-OS Support Matrix

| Target OS (Remote) | SSH Terminal & Sync | SFTP & `A ⇄ B` Relay | Visual Remote Screen | Hardware / GPU HUD |
| :--- | :---: | :---: | :---: | :---: |
| **Windows** | Full | Full | **Full** (SSH companion tunnel + mouse/KB/Unicode + RDP tunnel) | **Full** (CPU / RAM / Disk / GPU / Procs) |
| **Linux** | Full | Full | **Partial** (X11 live view via `scrot`/`import`/`ffmpeg`; remote input Windows-only) | **Full** (Auto NVIDIA GPU Telemetry HUD) |
| **macOS** | Full | Full | Not yet supported (input/clipboard uses Win32 API) | Not yet supported (probes target Linux/Windows) |

- **Controller Host**: Windows ships with standalone `oh-mytodesk.exe`; macOS & Linux can run from source via `uv run python oh_mytodesk_entry.py --mode web`.

### Run from Source, Test & Package

```powershell
# Install dependencies (requires Python 3.11+ and uv)
uv sync --dev

# Run unit & end-to-end WebSocket tests
uv run pytest -v

# Launch native WebView2 desktop window (or --mode web for browser)
uv run python oh_mytodesk_entry.py --mode desktop

# Build standalone Windows executable (dist\oh-mytodesk\oh-mytodesk.exe)
powershell -ExecutionPolicy Bypass -File .\scripts\build_exe.ps1
```

---

<a id="简体中文"></a>

## 简体中文

### 软件简介与作用

**oh-mytodesk** 是一款融合 **Orca 多工作区 SSH 协同终端** 与 **ToDesk 可视化桌面远控及算力监控** 的独立桌面客户端软件。它面向需要同时管理多台服务器/电脑的开发者、科研人员与运维工程师，在一套精密极简的原生黑白桌面界面中提供：**双路并发 SSH 终端同步输入**、**SFTP 跨机免中转流式直传 (`A ⇄ B`)**、**免公网端口的 SSH 加密隧道桌面远控**以及 **Linux GPU 算力机实时遥测大屏**。

> 🌐 **交互式使用指南网页**：启动软件后点击左侧工具轨道底部的 **`?`（使用指南）**（或访问 `/guide`），也可直接双击打开 [frontend/guide.html](frontend/guide.html) 查看带黑白主题与中英文切换的 5 大实战情景图解。

### 核心功能一览

1. **原生桌面级控制与双主题 / 双语切换**
   - **黑白双主题切换（`Ctrl+Shift+T`）**：支持 **Obsidian Dark（深色黑曜石）** 与 **Alabaster Light（浅色雪花石）** 实时切换，`xterm.js` 终端配色同步联动并持久化保存。
   - **中英文双语无缝切换**：首屏与顶栏随时点击 `EN / 中文` 切换语言，不中断当前连接。
   - **桌面软件级工作区**：42px 左侧工具轨道（Activity Rail）、可折叠与拖拽调宽的侧边栏（`Ctrl+B`）、可拖拽全景分屏分割条、边到边 1px 精密切割线与底部 24px 实时状态栏（`Ctrl+1/2/3` 秒切视图）。

2. **双路并发 SSH 终端（Orca 风格）**
   - 左右并排双路高帧率 `xterm.js` 终端，支持远程 SSH PTY 与本机 Windows ConPTY。
   - **双端同步广播输入**：勾选顶栏「同步输入」后，敲击一次命令即可在主机 A 和主机 B 同步执行并同屏对比输出。
   - **顺手的复制粘贴与历史**：终端内有选中文字时按 `Ctrl+C` 自动复制（无选中时发送 `SIGINT` 中断），`Ctrl+Shift+V` 粘贴；底部快捷命令栏支持 `↑/↓` 历史回溯。
   - **原生读取 `~/.ssh/config` 与 `ssh-agent`**：支持 `Host *`、`Include`、`Key=Value` 语法，自动识别 Windows OpenSSH Agent 托管密钥。

3. **极速 SFTP 浏览与跨机流式直传 (`A ⇄ B`)**
   - 单次往返 `readdir` 批量拉取目录，远程大目录秒开。
   - 支持 **多文件拖拽上传**、新建文件夹、重命名、删除（内置根目录与主目录防误删保护）及本地下载。
   - **跨机免中转直传 (`⇄`)**：双机在线时，一键将主机 A 的文件通过 256KB 分块流式通道直接传往主机 B 当前目录，不占用本地磁盘中转。

4. **可视化屏幕远控 & GPU 算力监控（ToDesk 风格）**
   - **SSH 加密隧道穿透控屏**：在远端 Windows 电脑上同样打开 `oh-mytodesk`，无需公网暴露端口、无需 Windows 专业版 RDP 服务端，自动通过 SSH 本地端口转发建立加密画面流与键鼠同步。
   - **Win32 原生剪贴板与无损中文键入**：微秒级剪贴板双向同步，点「发送文本」通过底层 Unicode 事件直接键入中文/多行文本且**不覆盖远端剪贴板**。
   - **防误触安全锁**：默认拦截 `Win+L` 锁屏与 `Alt+F4`，防止远控误操作锁死远端系统。
   - **多档画质与省流优化**：流畅 / 均衡 / 原画动态切换、静止画面自动去重、实时分辨率/FPS/延迟（`ms`）显示、暂停/截屏/全屏，并支持一键建立 `SSH → 3389` RDP 隧道或唤起系统 ToDesk。
   - **无桌面 Linux GPU 算力遥测大屏**：连接无图形界面的 Linux 算力机时自动切换至可视化仪表盘，实时展示 CPU、内存、磁盘、在线时长、每张 **NVIDIA GPU (`nvidia-smi`) 利用率/显存/温度/功耗** 及 Top 5 高负载进程。

### 快速安装与使用

#### 方式 1：直接下载 Windows 便携安装包（推荐）
1. 前往本仓库 [Releases 页面](https://github.com/YichenYanElysiaCyrene/oh-mytodesk/releases) 下载 **`oh-mytodesk-Windows-x64.zip`**。
2. 解压后直接双击 **`oh-mytodesk.exe`** 即可打开独立原生桌面窗口（无黑框）。
3. 首次体验可直接点击首屏右下角 **「免配置本机双通道演练」** 快速熟悉全部功能。

#### 方式 2：源码运行与打包
```powershell
uv sync --dev
uv run pytest -v                                            # 运行 12 项自动化测试
uv run python oh_mytodesk_entry.py --mode desktop           # 启动独立桌面窗口
powershell -ExecutionPolicy Bypass -File .\scripts\build_exe.ps1  # 打包独立 exe
```

### 拿到 SSH 私钥后如何连接？（3 种方式）

> 注意：本地登录必须填写**不带 `.pub` 后缀的私钥文件**；对应的 `.pub` 公钥需已写入目标机的 `~/.ssh/authorized_keys`（Windows 管理员账户为 `C:\ProgramData\ssh\administrators_authorized_keys`）。

1. **直接填私钥路径**：填好 IP、端口（`22`）、用户名，**登录密码留空**，在「私钥路径 IdentityFile」填入私钥完整路径（如 `C:\Users\<用户名>\.ssh\id_ed25519`）；若私钥设了加密口令则填在「私钥口令」。
2. **托管到 `ssh-agent`（推荐）**：执行 `ssh-add <私钥路径>`，待状态栏显示 `Agent: N 密钥` 后，连接时**私钥路径与密码均可留空**，直接免密登录。
3. **写入 `~/.ssh/config`**：配置 `Host`、`HostName`、`User`、`IdentityFile` 后，启动软件即可在下拉框一键选用。

### 多系统支持矩阵

| 目标系统（被控端） | SSH 终端 & 广播 | SFTP & `A ⇄ B` 直传 | 可视化屏幕控制 | 硬件 / GPU 遥测面板 |
| :--- | :---: | :---: | :---: | :---: |
| **Windows** | 完整支持 | 完整支持 | **完整支持**（远端运行 `oh-mytodesk` 走 SSH 隧道；也支持 RDP 隧道） | **完整支持**（CPU / 内存 / 磁盘 / GPU / 进程） |
| **Linux** | 完整支持 | 完整支持 | **部分支持**（X11 装有 `scrot`/`import`/`ffmpeg` 可看画面；键鼠暂仅 Windows） | **完整支持**（无桌面自动切换 GPU 算力大屏） |
| **macOS** | 完整支持 | 完整支持 | 暂未支持（键鼠与剪贴板依赖 Win32 API） | 暂未支持（遥测针对 Linux / Windows） |

- **主控端**：Windows 提供独立 `oh-mytodesk.exe` 桌面软件；macOS / Linux 可通过 `uv run python oh_mytodesk_entry.py --mode web` 以网页模式运行并管理远程主机。

### 全局快捷键速查

| 快捷键 | 作用范围 | 功能说明 |
| :--- | :--- | :--- |
| `Ctrl + B` | 全局 | 折叠 / 展开左侧主机与 SFTP 侧边栏 |
| `Ctrl + 1` / `2` / `3` | 全局 | 一键切换 终端模式 / 屏幕控制 / 全景分屏 |
| `Ctrl + Shift + T` | 全局 | 切换 深色黑曜石 / 浅色雪花石（黑白）主题 |
| `Ctrl + C` | 终端内 | 有选中文本时复制；无选中文本时发送中断 (`SIGINT`) |
| `Ctrl + Shift + V` | 终端内 | 粘贴剪贴板文本至终端（支持同步广播） |
| `↑` / `↓` | 快捷命令栏 | 回溯历史执行过的快捷命令 |

---

## License

[MIT License](LICENSE)
