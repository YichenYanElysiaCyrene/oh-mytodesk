<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/hero-dark.svg" />
  <source media="(prefers-color-scheme: light)" srcset="assets/hero-light.svg" />
  <img alt="oh-mytodesk — Dual-SSH Collaborative Terminal & Visual Remote Desktop" src="assets/hero-dark.svg" width="100%" />
</picture>

<br /><br />

<p>
  <a href="https://github.com/YichenYanElysiaCyrene/oh-mytodesk/releases/tag/v0.2.0">
    <img src="https://img.shields.io/badge/Release-v0.2.0-111318?style=for-the-badge&logo=github&logoColor=white" alt="Release v0.2.0" />
  </a>
  <a href="https://github.com/YichenYanElysiaCyrene/oh-mytodesk/releases">
    <img src="https://img.shields.io/badge/Windows_x64-Portable_EXE-2563eb?style=for-the-badge&logo=windows&logoColor=white" alt="Windows x64" />
  </a>
  <img src="https://img.shields.io/badge/Python-3.11%2B-18181b?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/UI-Dark_%2F_Light_%C2%B7_EN_%2F_%E4%B8%AD%E6%96%87-3f3f46?style=for-the-badge" alt="Dual Theme & Bilingual" />
  <a href="LICENSE">
    <img src="https://img.shields.io/badge/License-MIT-16a34a?style=for-the-badge" alt="MIT License" />
  </a>
</p>

<p>
  <a href="https://github.com/YichenYanElysiaCyrene/oh-mytodesk/releases/latest"><strong>⬇ Download Windows Release (v0.2.0)</strong></a>
  &nbsp;&nbsp;·&nbsp;&nbsp;
  <a href="#english"><strong>English</strong></a>
  &nbsp;&nbsp;·&nbsp;&nbsp;
  <a href="#简体中文"><strong>简体中文</strong></a>
  &nbsp;&nbsp;·&nbsp;&nbsp;
  <a href="#architecture"><strong>Architecture</strong></a>
  &nbsp;&nbsp;·&nbsp;&nbsp;
  <a href="frontend/guide.html"><strong>Interactive Playbook</strong></a>
</p>

</div>

---

<a id="english"></a>

## English

> **One precision desktop client for Dual-SSH collaborative terminals, zero-hop `A ⇄ B` SFTP streaming, encrypted SSH-tunneled Windows screen control, and live Linux NVIDIA GPU telemetry.**

### Core Capabilities

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>⌘ Dual-SSH Collaborative Terminals</h3>
      <p>Orca-inspired side-by-side <code>xterm.js</code> workspace supporting both remote SSH PTY and native Windows ConPTY.</p>
      <ul>
        <li><strong>Synchronized Broadcast Input</strong> — type once to run and diff commands on Host A &amp; Host B live.</li>
        <li><strong>Smart Terminal Shortcuts</strong> — <code>Ctrl+C</code> copies on selection (otherwise sends <code>SIGINT</code>), <code>Ctrl+Shift+V</code> pastes, plus <code>↑/↓</code> command bar history.</li>
        <li><strong>Native OpenSSH Support</strong> — auto-parses <code>~/.ssh/config</code> (<code>Host *</code>, <code>Include</code>, <code>Key=Value</code>) and Windows <code>ssh-agent</code>.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>⇄ SFTP Explorer &amp; Cross-Host Relay</h3>
      <p>Fast remote file management with direct host-to-host streaming transfers.</p>
      <ul>
        <li><strong>Single-RTT Listing</strong> — uses SFTP <code>readdir</code> for instant directory loads on high-latency links.</li>
        <li><strong>256KB Chunked <code>A ⇄ B</code> Relay</strong> — stream datasets or weights directly from Host A to Host B without local disk staging.</li>
        <li><strong>Full File Ops</strong> — multi-file drag-and-drop upload, New Folder, Rename, Delete (with root/home safety guards).</li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>🖥️ SSH-Tunneled Remote Desktop</h3>
      <p>ToDesk-style visual desktop control over encrypted SSH port forwarding — no public ports or Windows Pro RDP required.</p>
      <ul>
        <li><strong>Win32 Native Engine</strong> — sub-millisecond native clipboard sync and <code>SendInput</code> Unicode CJK typing (clipboard untouched).</li>
        <li><strong>Safe Hotkey Lock</strong> — blocks <code>Win+L</code> and <code>Alt+F4</code> by default to prevent accidental lockouts.</li>
        <li><strong>Adaptive Streaming</strong> — Smooth/Balanced/HD presets, static-frame deduplication, live latency (<code>ms</code>), Pause, PNG capture, Fullscreen, and <code>SSH → 3389</code> RDP tunnel.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>📊 GPU Telemetry &amp; Native Desktop Chrome</h3>
      <p>Industrial-minimalist workspace built for daily engineering work.</p>
      <ul>
        <li><strong>Auto Linux GPU HUD</strong> — headless Linux servers automatically display CPU, RAM, Disk, Uptime, per-card <code>nvidia-smi</code> VRAM/Temp/Power, and Top Processes.</li>
        <li><strong>Dual Themes (<code>Ctrl+Shift+T</code>)</strong> — instant switch between <strong>Obsidian Dark</strong> &amp; <strong>Alabaster Light</strong> (terminals included).</li>
        <li><strong>Bilingual &amp; Dockable</strong> — live <code>EN / 中文</code> toggle, collapsible resizable sidebar (<code>Ctrl+B</code>), and draggable Split View (<code>Ctrl+1/2/3</code>).</li>
      </ul>
    </td>
  </tr>
</table>

### Dual-Theme Showcase

<table>
  <tr>
    <td width="50%" align="center">
      <img src="assets/hero-dark.svg" alt="Obsidian Dark Theme" width="100%" /><br />
      <sub><strong>Obsidian Dark</strong> — Low-glare graphite workspace for night sessions</sub>
    </td>
    <td width="50%" align="center">
      <img src="assets/hero-light.svg" alt="Alabaster Light Theme" width="100%" /><br />
      <sub><strong>Alabaster Light</strong> — Crisp high-contrast daylight workspace</sub>
    </td>
  </tr>
</table>

### Quick Start &amp; SSH Key Setup

<table>
  <tr>
    <td width="33%" valign="top">
      <strong>1. Download Portable EXE</strong><br />
      Grab <code>oh-mytodesk-Windows-x64.zip</code> from <a href="https://github.com/YichenYanElysiaCyrene/oh-mytodesk/releases">Releases</a>, extract, and double-click <code>oh-mytodesk.exe</code>.
    </td>
    <td width="33%" valign="top">
      <strong>2. Connect Dual Channels</strong><br />
      Pick hosts from <code>~/.ssh/config</code>, enter credentials/keys, or click <em>Instant Local Dual Demo</em> for zero-setup exploration.
    </td>
    <td width="33%" valign="top">
      <strong>3. Switch Views &amp; Themes</strong><br />
      Press <kbd>Ctrl</kbd>+<kbd>1</kbd>/<kbd>2</kbd>/<kbd>3</kbd> for Terminal, Screen, or Split View; <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>T</kbd> for Dark/Light.
    </td>
  </tr>
</table>

<details>
<summary><strong>🔑 How to connect with an SSH Private Key (3 Ways)</strong></summary>
<br />

> Use the **private key** (no `.pub` suffix) locally; the matching `.pub` public key must be added to the remote `~/.ssh/authorized_keys` (or `C:\ProgramData\ssh\administrators_authorized_keys` for Windows Admin accounts).

1. **Direct Path**: Enter Host IP, Port (`22`), Username, leave Password blank, and fill `IdentityFile` with your private key path (plus `Passphrase` if encrypted).
2. **`ssh-agent` (Recommended)**: Run `ssh-add C:\path\to\id_ed25519`. Once the status bar shows `Agent: N key(s)`, leave both `IdentityFile` and Password blank.
3. **`~/.ssh/config`**: Define a `Host` block with `HostName`, `User`, and `IdentityFile` — `oh-mytodesk` auto-loads it into the preset selector.

</details>

<details>
<summary><strong>💻 Multi-OS Compatibility Matrix (Windows / Linux / macOS)</strong></summary>
<br />

| Target OS (Remote) | SSH Terminal &amp; Sync | SFTP &amp; `A ⇄ B` Relay | Visual Remote Screen | Hardware / GPU HUD |
| :--- | :---: | :---: | :---: | :---: |
| **Windows** | ✅ Full | ✅ Full | ✅ **Full** (SSH companion tunnel + Win32 input + RDP tunnel) | ✅ **Full** (CPU / RAM / Disk / GPU / Procs) |
| **Linux** | ✅ Full | ✅ Full | ⚠️ **Partial** (X11 live view via `scrot`/`import`/`ffmpeg`) | ✅ **Full** (Auto NVIDIA GPU Telemetry HUD) |
| **macOS** | ✅ Full | ✅ Full | ⏳ Planned (input/clipboard currently Win32) | ⏳ Planned (probes target Linux/Windows) |

- **Controller Host**: Windows runs the standalone `oh-mytodesk.exe`; macOS &amp; Linux can run from source via `uv run python oh_mytodesk_entry.py --mode web`.

</details>

<details>
<summary><strong>⌨️ Keyboard Shortcuts &amp; Source Build Commands</strong></summary>
<br />

| Shortcut | Scope | Action |
| :--- | :--- | :--- |
| <kbd>Ctrl</kbd>+<kbd>B</kbd> | Global | Collapse / expand left Hosts &amp; SFTP sidebar |
| <kbd>Ctrl</kbd>+<kbd>1</kbd> / <kbd>2</kbd> / <kbd>3</kbd> | Global | Switch Terminal / Remote Screen / Split View |
| <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>T</kbd> | Global | Toggle Obsidian Dark / Alabaster Light theme |
| <kbd>Ctrl</kbd>+<kbd>C</kbd> | Terminal | Copy selection if highlighted; otherwise send `SIGINT` |
| <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>V</kbd> | Terminal | Paste clipboard into terminal (respects Sync Input) |
| <kbd>↑</kbd> / <kbd>↓</kbd> | Command Bar | Recall previous broadcast/quick command history |

```powershell
# Run from source (Python 3.11+ & uv)
uv sync --dev
uv run pytest -v                                                # 12 unit & E2E tests
uv run python oh_mytodesk_entry.py --mode desktop               # Native desktop window
powershell -ExecutionPolicy Bypass -File .\scripts\build_exe.ps1 # Build Windows EXE
```

</details>

---

<a id="architecture"></a>

### System Architecture

```mermaid
flowchart LR
  UI["oh-mytodesk Desktop UI<br/>(WebView2 / Browser · Dark & Light · EN / 中文)"]
  API["FastAPI Local Engine<br/>(HTTP + WebSockets)"]
  UI <--> API

  API -->|"SSH PTY / ConPTY<br/>Sync Broadcast"| TERM["Host A & Host B<br/>Dual Terminals"]
  API -->|"Single-RTT readdir<br/>256KB Chunk Stream"| SFTP["SFTP Cross-Host Relay<br/>(Host A ⇄ Host B)"]
  API -->|"SSH Local Port Forward<br/>HTTP Keep-Alive Pool"| SCR["Remote Windows Companion<br/>(MSS + Win32 SendInput)"]
  API -->|"SSH Probe (2.5s)<br/>nvidia-smi / CIM"| HUD["GPU & System Telemetry HUD<br/>(Linux & Windows)"]
```

---

<a id="简体中文"></a>

## 简体中文

> **将 Orca 风格的双路 SSH 协同终端、免中转 SFTP 跨机直传、免公网 SSH 加密隧道桌面远控与 Linux GPU 算力监控融为一体的原生桌面客户端。**

### 核心功能矩阵

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>⌘ 双路 SSH 协同终端（Orca 风格）</h3>
      <p>左右并排双路高帧率 <code>xterm.js</code> 终端，同时支持远程 SSH PTY 与本机 Windows ConPTY。</p>
      <ul>
        <li><strong>双端同步广播输入</strong> — 勾选「同步输入」后敲一次命令即可在主机 A / B 同步执行并同屏对比。</li>
        <li><strong>顺手的快捷操作</strong> — 选中文字按 <code>Ctrl+C</code> 自动复制（未选中发送中断），<code>Ctrl+Shift+V</code> 粘贴，快捷命令栏支持 <code>↑/↓</code> 历史回溯。</li>
        <li><strong>原生配置与 Agent</strong> — 自动解析 <code>~/.ssh/config</code>（<code>Host *</code> / <code>Include</code> / <code>Key=Value</code>）并直连 Windows <code>ssh-agent</code>。</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>⇄ 极速 SFTP 与跨机流式直传</h3>
      <p>单次往返批量拉取目录，告别手动下载再上传的繁琐流程。</p>
      <ul>
        <li><strong>单次往返极速加载</strong> — 基于 <code>readdir</code> 批量获取文件属性，高延迟远程大目录依然秒开。</li>
        <li><strong>256KB 分块直传 (<code>A ⇄ B</code>)</strong> — 双机在线时一键流式直传数据集或模型权重，不占用本地磁盘中转。</li>
        <li><strong>完整文件管理</strong> — 支持多文件拖拽上传、新建目录、重命名、删除（内置根目录与主目录防误删保护）。</li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>🖥️ SSH 隧道穿透桌面远控（ToDesk 风格）</h3>
      <p>远端电脑打开 <code>oh-mytodesk</code> 即可走 SSH 加密隧道控屏，免公网端口、兼容 Windows 家庭版。</p>
      <ul>
        <li><strong>Win32 原生引擎</strong> — 微秒级剪贴板同步，<code>SendInput</code> Unicode 直接键入中文/多行文本且<strong>不覆盖远端剪贴板</strong>。</li>
        <li><strong>高危热键防误触锁</strong> — 默认拦截 <code>Win+L</code> 锁屏与 <code>Alt+F4</code>，防止远控误触锁死系统。</li>
        <li><strong>省流自适应推流</strong> — 流畅/均衡/原画多档画质、静止帧去重、实时延迟 (<code>ms</code>)、暂停、截屏、全屏与一键 <code>SSH → 3389</code> RDP 隧道。</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>📊 GPU 算力大屏与桌面级控制</h3>
      <p>精密工业极简桌面美学，拒绝杂乱网页感。</p>
      <ul>
        <li><strong>Linux GPU 遥测自适应</strong> — 连接无桌面 Linux 算力机自动切换为 CPU、内存、磁盘、<code>nvidia-smi</code> 显存温度功耗与 Top 进程监控大屏。</li>
        <li><strong>黑白双主题 (<code>Ctrl+Shift+T</code>)</strong> — <strong>深色黑曜石</strong> / <strong>浅色雪花石</strong> 实时切换，终端配色同步联动。</li>
        <li><strong>中英文与自由分屏</strong> — 顶栏一键切换 <code>中文 / EN</code>、可折叠拖拽侧边栏 (<code>Ctrl+B</code>) 与全景分屏 (<code>Ctrl+1/2/3</code>)。</li>
      </ul>
    </td>
  </tr>
</table>

### 三步快速上手

<table>
  <tr>
    <td width="33%" valign="top">
      <strong>1. 下载即用</strong><br />
      前往 <a href="https://github.com/YichenYanElysiaCyrene/oh-mytodesk/releases">Releases 页面</a> 下载 <code>oh-mytodesk-Windows-x64.zip</code>，解压后直接双击 <code>oh-mytodesk.exe</code>（无需 Python）。
    </td>
    <td width="33%" valign="top">
      <strong>2. 配置双通道</strong><br />
      首屏下拉一键套用 <code>~/.ssh/config</code> 或填账号/私钥；想零配置体验直接点「免配置本机双通道演练」。
    </td>
    <td width="33%" valign="top">
      <strong>3. 切换视图与主题</strong><br />
      按 <kbd>Ctrl</kbd>+<kbd>1</kbd>/<kbd>2</kbd>/<kbd>3</kbd> 秒切终端/控屏/全景分屏；按 <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>T</kbd> 切换黑白主题。
    </td>
  </tr>
</table>

<details>
<summary><strong>🔑 拿到 SSH 私钥后怎么连接？（3 种方式）</strong></summary>
<br />

> 注意：本地登录必须填写**不带 `.pub` 后缀的私钥文件**；对应的 `.pub` 公钥需提前写入目标机的 `~/.ssh/authorized_keys`（Windows 管理员账户为 `C:\ProgramData\ssh\administrators_authorized_keys`）。

1. **直接填私钥路径**：填好 IP、端口（`22`）、用户名，**登录密码留空**，在「私钥路径 IdentityFile」填入私钥完整路径（如 `C:\Users\<用户名>\.ssh\id_ed25519`）；若私钥有加密口令则填在右侧「私钥口令」。
2. **托管到系统 `ssh-agent`（推荐）**：执行 `ssh-add <私钥路径>`，待状态栏显示 `Agent: N 密钥` 后，连接时**私钥路径与密码均可留空**，直接免密登录。
3. **写入 `~/.ssh/config`**：配置 `Host`、`HostName`、`User`、`IdentityFile` 后，启动软件即可在下拉框一键选用。

</details>

<details>
<summary><strong>🎯 五大典型实战场景 &amp; 多系统支持矩阵</strong></summary>
<br />

- **双机同步运维**：同时连测试机与生产机，开「同步输入」一次执行 `git pull` / `docker ps` 同屏对比。
- **开发机 ⇄ 算力机跨机直传**：SFTP 中一键将数据集或模型权重从主机 A 流式直传至主机 B 当前目录。
- **SSH 隧道穿透控屏 Windows**：无需公网暴露端口、兼容 Windows 家庭版，远端运行 `oh-mytodesk` 即可加密控屏。
- **无桌面 Linux GPU 监控**：自动展示多张 RTX/A100 显存、温度、功耗与 Top 活跃进程。
- **全景分屏协同调试**：按 `Ctrl+3` 左文件 + 中双终端 + 右实时画面/GPU 监控同屏联动。

| 目标系统（被控端） | SSH 终端 &amp; 广播 | SFTP &amp; `A ⇄ B` 直传 | 可视化屏幕控制 | 硬件 / GPU 遥测 |
| :--- | :---: | :---: | :---: | :---: |
| **Windows** | ✅ 完整支持 | ✅ 完整支持 | ✅ **完整支持**（SSH 隧道 + Win32 输入 + RDP 隧道） | ✅ **完整支持** |
| **Linux** | ✅ 完整支持 | ✅ 完整支持 | ⚠️ **部分支持**（X11 装有 `scrot`/`import`/`ffmpeg` 可看画面） | ✅ **完整支持**（自动 GPU 监控） |
| **macOS** | ✅ 完整支持 | ✅ 完整支持 | ⏳ 计划中（当前键鼠基于 Win32） | ⏳ 计划中 |

> 主控端支持：Windows 提供独立 `oh-mytodesk.exe`；macOS / Linux 可通过 `uv run python oh_mytodesk_entry.py --mode web` 运行网页模式。更多图文教程请参阅内置交互页面 [frontend/guide.html](frontend/guide.html) 或 [docs/USAGE_GUIDE.md](docs/USAGE_GUIDE.md)。

</details>

<details>
<summary><strong>⌨️ 全局快捷键 &amp; 源码开发打包命令</strong></summary>
<br />

| 快捷键 | 作用范围 | 功能说明 |
| :--- | :--- | :--- |
| <kbd>Ctrl</kbd>+<kbd>B</kbd> | 全局 | 折叠 / 展开左侧主机与 SFTP 侧边栏 |
| <kbd>Ctrl</kbd>+<kbd>1</kbd> / <kbd>2</kbd> / <kbd>3</kbd> | 全局 | 一键切换 终端模式 / 屏幕控制 / 全景分屏 |
| <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>T</kbd> | 全局 | 实时切换 深色黑曜石 / 浅色雪花石（黑白）主题 |
| <kbd>Ctrl</kbd>+<kbd>C</kbd> | 终端内 | 有选中文本时复制；无选中文本时发送 `SIGINT` |
| <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>V</kbd> | 终端内 | 粘贴剪贴板文本至终端（同步输入开启时双端同步） |
| <kbd>↑</kbd> / <kbd>↓</kbd> | 快捷命令栏 | 回溯历史执行过的快捷命令 |

```powershell
uv sync --dev
uv run pytest -v                                                # 运行 12 项单元与端到端测试
uv run python oh_mytodesk_entry.py --mode desktop               # 源码启动独立桌面窗口
powershell -ExecutionPolicy Bypass -File .\scripts\build_exe.ps1 # 打包独立 oh-mytodesk.exe
```

</details>

---

<div align="center">
  <sub>Built with FastAPI · AsyncSSH · xterm.js · PyWebView · MSS — Licensed under <a href="LICENSE">MIT</a></sub>
</div>
