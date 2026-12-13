function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

const SVG_ICONS = {
  folder: `<svg class="ico ico-sm" viewBox="0 0 24 24"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path></svg>`,
  file: `<svg class="ico ico-sm" viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline></svg>`,
  download: `<svg class="ico ico-sm" viewBox="0 0 24 24"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg>`,
  relay: `<svg class="ico ico-sm" viewBox="0 0 24 24"><polyline points="17 1 21 5 17 9"></polyline><path d="M3 11V9a4 4 0 0 1 4-4h14"></path><polyline points="7 23 3 19 7 15"></polyline><path d="M21 13v2a4 4 0 0 1-4 4H3"></path></svg>`,
  edit: `<svg class="ico ico-sm" viewBox="0 0 24 24"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"></path><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"></path></svg>`,
  trash: `<svg class="ico ico-sm" viewBox="0 0 24 24"><polyline points="3 6 5 6 21 6"></polyline><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"></path></svg>`,
};

const TERMINAL_THEMES = {
  dark: {
    background: "#090a0d",
    foreground: "#eef0f4",
    cursor: "#f2f4f8",
    cursorAccent: "#090a0d",
    selectionBackground: "rgba(59, 130, 246, 0.30)",
    black: "#1e222b",
    red: "#f87171",
    green: "#4ade80",
    yellow: "#facc15",
    blue: "#60a5fa",
    magenta: "#c084fc",
    cyan: "#22d3ee",
    white: "#eef0f4",
  },
  light: {
    background: "#ffffff",
    foreground: "#18181b",
    cursor: "#111318",
    cursorAccent: "#ffffff",
    selectionBackground: "rgba(37, 99, 235, 0.22)",
    black: "#18181b",
    red: "#dc2626",
    green: "#16a34a",
    yellow: "#b45309",
    blue: "#2563eb",
    magenta: "#9333ea",
    cyan: "#0891b2",
    white: "#f4f4f5",
  },
};

class OhMyToDeskApp {
  constructor() {
    this.theme = localStorage.getItem("ohmytodesk.theme") || "dark";
    this.lang = localStorage.getItem("ohmytodesk.lang") || "zh";
    this.sidebarCollapsed = false;
    this.activeSidebarTab = "hosts";

    this.hosts = [];
    this.hostFilter = "";
    this.localInfo = {};
    this.agentInfo = { available: false, key_count: 0 };
    this.sessions = {};
    this.terms = {};
    this.sftpPaths = { "slot-a": "", "slot-b": "" };
    this.sftpParentPaths = { "slot-a": "", "slot-b": "" };

    this.cmdHistory = [];
    this.cmdHistoryIdx = -1;

    this.screenWs = null;
    this.screenActiveSlot = "slot-a";
    this.screenPaused = false;
    this.hudTimer = null;
    this.lastMouseMoveTs = 0;
    this._frameDecoding = false;
    this._pendingFrameBlob = null;
    this._dialogResolver = null;

    this.init();
  }

  // ---------------------------------------------------------------------------
  // i18n & Theme Controllers
  // ---------------------------------------------------------------------------
  t(key, vars = null) {
    const dict = (window.OH_I18N && window.OH_I18N[this.lang]) || (window.OH_I18N && window.OH_I18N.zh) || {};
    let str = dict[key] ?? (window.OH_I18N?.zh?.[key] ?? key);
    if (vars) {
      for (const [k, v] of Object.entries(vars)) {
        str = str.replaceAll(`{${k}}`, String(v));
      }
    }
    return str;
  }

  applyTheme(theme) {
    this.theme = theme === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", this.theme);
    localStorage.setItem("ohmytodesk.theme", this.theme);

    document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
      const sun = btn.querySelector(".ico-sun");
      const moon = btn.querySelector(".ico-moon");
      if (sun) sun.classList.toggle("hidden", this.theme !== "dark");
      if (moon) moon.classList.toggle("hidden", this.theme === "dark");
    });

    const termTheme = TERMINAL_THEMES[this.theme];
    for (const slotId of ["slot-a", "slot-b"]) {
      const term = this.terms[slotId]?.term;
      if (term) {
        term.options.theme = termTheme;
      }
    }
  }

  toggleTheme() {
    this.applyTheme(this.theme === "dark" ? "light" : "dark");
  }

  applyLanguage(lang) {
    this.lang = lang === "en" ? "en" : "zh";
    localStorage.setItem("ohmytodesk.lang", this.lang);
    document.documentElement.lang = this.lang === "en" ? "en" : "zh-CN";
    document.title = this.t("page_title");

    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const key = el.getAttribute("data-i18n");
      if (key) el.textContent = this.t(key);
    });
    document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
      const key = el.getAttribute("data-i18n-placeholder");
      if (key) el.setAttribute("placeholder", this.t(key));
    });
    document.querySelectorAll("[data-i18n-title]").forEach((el) => {
      const key = el.getAttribute("data-i18n-title");
      if (key) el.setAttribute("title", this.t(key));
    });
    document.querySelectorAll("[data-lang-toggle]").forEach((btn) => {
      btn.textContent = this.lang === "zh" ? "EN" : "中文";
    });

    // Re-sync dynamic UI strings without disturbing active connections
    this.renderAgentBadges();
    this.renderLocalIpHint();
    this.renderHostList();
    this.populateLaunchpadPresets();
    this.updateStatusBar();
    this._updatePauseButtonUI();
    if (this.lastTelemetryData) {
      this.renderTelemetryHud(this.lastTelemetryData);
    }
    for (const slotId of ["slot-a", "slot-b"]) {
      if (this.sessions[slotId]) {
        this.applySessionConnectedUI(this.sessions[slotId]);
      } else {
        this.applySessionDisconnectedUI(slotId);
      }
    }
  }

  toggleLanguage() {
    this.applyLanguage(this.lang === "zh" ? "en" : "zh");
  }

  async init() {
    this.initTerminals();
    this.applyTheme(this.theme);
    this.applyLanguage(this.lang);
    this.initDialogModal();
    this.initPaneResizers();
    this.bindGlobalShortcuts();
    this.bindUIEvents();
    this.bindLaunchpadEvents();
    this.bindCanvasEvents();
    await this.refreshHosts(true);
  }

  // ---------------------------------------------------------------------------
  // Native Desktop Controls (Resizers, Sidebar, Shortcuts, Status Bar)
  // ---------------------------------------------------------------------------
  toggleSidebar(forceState = null) {
    this.sidebarCollapsed = forceState !== null ? !forceState : !this.sidebarCollapsed;
    document.getElementById("workspace").classList.toggle("sidebar-collapsed", this.sidebarCollapsed);
    document.querySelectorAll("[data-rail-tab]").forEach((b) => {
      b.classList.toggle("active", !this.sidebarCollapsed && b.dataset.railTab === this.activeSidebarTab);
    });
    setTimeout(() => this.fitAllTerminals(), 70);
  }

  switchSidebarTab(tabName) {
    this.activeSidebarTab = tabName;
    if (this.sidebarCollapsed) {
      this.toggleSidebar(true);
    }
    document.querySelectorAll(".sidebar-tab").forEach((t) =>
      t.classList.toggle("active", t.dataset.tab === tabName)
    );
    document.querySelectorAll(".sidebar-panel").forEach((p) =>
      p.classList.toggle("active", p.id === `tab-${tabName}`)
    );
    document.querySelectorAll("[data-rail-tab]").forEach((b) =>
      b.classList.toggle("active", !this.sidebarCollapsed && b.dataset.railTab === tabName)
    );
    if (tabName === "sftp") {
      const s = document.getElementById("sftpSlotSelect").value;
      this.loadSftpDirectory(s, this.sftpPaths[s] || null);
    }
  }

  initPaneResizers() {
    const sbResizer = document.getElementById("sidebarResizer");
    const sidebar = document.getElementById("sidebar");
    if (sbResizer && sidebar) {
      sbResizer.addEventListener("mousedown", (e) => {
        e.preventDefault();
        sbResizer.classList.add("dragging");
        const startX = e.clientX;
        const startW = sidebar.getBoundingClientRect().width;
        const onMove = (ev) => {
          const nextW = Math.max(200, Math.min(440, startW + (ev.clientX - startX)));
          sidebar.style.width = `${nextW}px`;
        };
        const onUp = () => {
          sbResizer.classList.remove("dragging");
          window.removeEventListener("mousemove", onMove);
          window.removeEventListener("mouseup", onUp);
          this.fitAllTerminals();
        };
        window.addEventListener("mousemove", onMove);
        window.addEventListener("mouseup", onUp);
      });
    }

    const hybResizer = document.getElementById("hybridResizer");
    const termCol = document.getElementById("terminalsColumn");
    const screenCol = document.getElementById("screenColumn");
    if (hybResizer && termCol && screenCol) {
      hybResizer.addEventListener("mousedown", (e) => {
        e.preventDefault();
        hybResizer.classList.add("dragging");
        const stage = termCol.parentElement;
        const totalW = stage.getBoundingClientRect().width;
        const startX = e.clientX;
        const startTermW = termCol.getBoundingClientRect().width;
        const onMove = (ev) => {
          const nextW = Math.max(320, Math.min(totalW - 340, startTermW + (ev.clientX - startX)));
          termCol.style.flex = `0 0 ${nextW}px`;
          screenCol.style.flex = "1 1 0%";
        };
        const onUp = () => {
          hybResizer.classList.remove("dragging");
          window.removeEventListener("mousemove", onMove);
          window.removeEventListener("mouseup", onUp);
          this.fitAllTerminals();
        };
        window.addEventListener("mousemove", onMove);
        window.addEventListener("mouseup", onUp);
      });
    }
  }

  bindGlobalShortcuts() {
    document.addEventListener("keydown", (e) => {
      if (!e.ctrlKey || e.altKey || e.metaKey) return;
      const tag = document.activeElement?.tagName;
      const isTextInput = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
      if (isTextInput) return;

      const k = e.key.toLowerCase();
      if (!e.shiftKey && k === "b") {
        e.preventDefault();
        this.toggleSidebar();
      } else if (!e.shiftKey && k === "1") {
        e.preventDefault();
        this.setWorkspaceLayout("dual-ssh");
      } else if (!e.shiftKey && k === "2") {
        e.preventDefault();
        this.setWorkspaceLayout("screen-focus");
      } else if (!e.shiftKey && k === "3") {
        e.preventDefault();
        this.setWorkspaceLayout("hybrid");
      } else if (e.shiftKey && k === "t") {
        e.preventDefault();
        this.toggleTheme();
      }
    });
  }

  updateStatusBar() {
    const count = Object.keys(this.sessions).length;
    const sbDot = document.getElementById("sbSessionsDot");
    const sbTxt = document.getElementById("sbSessionsText");
    if (sbDot) sbDot.classList.toggle("ok", count > 0);
    if (sbTxt) sbTxt.textContent = this.t("status_sessions", { n: count });

    const bcast = document.getElementById("broadcastToggle")?.checked;
    const sbBcast = document.getElementById("sbBroadcastText");
    if (sbBcast) sbBcast.textContent = this.t(bcast ? "status_sync_on" : "status_sync_off");
  }

  renderAgentBadges() {
    const ok = this.agentInfo.available && this.agentInfo.key_count > 0;
    const txt = ok
      ? this.t("status_agent_ok", { n: this.agentInfo.key_count })
      : this.t("status_agent_none");

    const lpBadge = document.getElementById("lpAgentBadge");
    const lpDot = document.getElementById("lpAgentDot");
    const lpTxt = document.getElementById("lpAgentText");
    if (lpBadge) lpBadge.className = ok ? "pill pill-ok" : "pill";
    if (lpDot) lpDot.className = ok ? "sb-dot ok" : "sb-dot";
    if (lpTxt) lpTxt.textContent = txt;

    const sbDot = document.getElementById("sbAgentDot");
    const sbTxt = document.getElementById("sbAgentText");
    if (sbDot) sbDot.className = ok ? "sb-dot ok" : "sb-dot";
    if (sbTxt) sbTxt.textContent = txt;
  }

  renderLocalIpHint() {
    const el = document.getElementById("localIpHint");
    if (!el) return;
    el.textContent = `${this.t("local_prefix")}: ${this.localInfo.hostname || "Local"} (${this.localInfo.lan_ip || "127.0.0.1"})`;
  }

  // ---------------------------------------------------------------------------
  // Toast & Non-Blocking Dialog Modal
  // ---------------------------------------------------------------------------
  toast(msg, type = "info") {
    const box = document.getElementById("toastContainer");
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = msg;
    box.appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      setTimeout(() => el.remove(), 220);
    }, 3200);
  }

  initDialogModal() {
    const modal = document.getElementById("dialogModal");
    const form = document.getElementById("dialogForm");
    const closeFn = () => this._resolveDialog(null);

    document.getElementById("dialogCloseBtn").onclick = closeFn;
    document.getElementById("dialogCancelBtn").onclick = closeFn;
    modal.addEventListener("mousedown", (e) => {
      if (e.target === modal) closeFn();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !modal.classList.contains("hidden")) {
        closeFn();
      }
    });

    form.onsubmit = (e) => {
      e.preventDefault();
      const mode = modal.dataset.mode || "confirm";
      if (mode === "confirm") {
        this._resolveDialog(true);
      } else if (mode === "textarea") {
        this._resolveDialog(document.getElementById("dialogTextarea").value);
      } else {
        this._resolveDialog(document.getElementById("dialogInput").value);
      }
    };
  }

  _resolveDialog(result) {
    const modal = document.getElementById("dialogModal");
    modal.classList.add("hidden");
    if (this._dialogResolver) {
      const resolve = this._dialogResolver;
      this._dialogResolver = null;
      resolve(result);
    }
  }

  openDialog({
    title = "",
    message = "",
    mode = "input",
    defaultValue = "",
    placeholder = "",
    confirmText = "",
    danger = false,
  }) {
    if (this._dialogResolver) {
      this._resolveDialog(null);
    }
    const modal = document.getElementById("dialogModal");
    const inputEl = document.getElementById("dialogInput");
    const areaEl = document.getElementById("dialogTextarea");
    const confirmBtn = document.getElementById("dialogConfirmBtn");

    modal.dataset.mode = mode;
    document.getElementById("dialogTitle").textContent = title || this.t("modal_confirm");
    document.getElementById("dialogMessage").textContent = message;
    confirmBtn.textContent = confirmText || this.t("modal_confirm");
    confirmBtn.className = danger ? "btn btn-danger" : "btn btn-primary";

    inputEl.classList.toggle("hidden", mode !== "input");
    areaEl.classList.toggle("hidden", mode !== "textarea");

    if (mode === "input") {
      inputEl.value = defaultValue;
      inputEl.placeholder = placeholder;
    } else if (mode === "textarea") {
      areaEl.value = defaultValue;
      areaEl.placeholder = placeholder;
    }

    modal.classList.remove("hidden");
    setTimeout(() => {
      if (mode === "input") {
        inputEl.focus();
        inputEl.select();
      } else if (mode === "textarea") {
        areaEl.focus();
      } else {
        confirmBtn.focus();
      }
    }, 30);

    return new Promise((resolve) => {
      this._dialogResolver = resolve;
    });
  }

  // ---------------------------------------------------------------------------
  // Launchpad (Startup Dual-SSH + Mode Selection)
  // ---------------------------------------------------------------------------
  showLaunchpad() {
    document.getElementById("launchpadScreen").classList.remove("hidden");
  }

  hideLaunchpad() {
    document.getElementById("launchpadScreen").classList.add("hidden");
    setTimeout(() => this.fitAllTerminals(), 80);
  }

  setWorkspaceLayout(layoutName) {
    document.querySelectorAll(".layout-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.layout === layoutName);
    });
    const ws = document.getElementById("workspace");
    ws.classList.remove("layout-dual-ssh", "layout-screen-focus", "layout-hybrid");
    ws.classList.add(`layout-${layoutName}`);
    // Reset custom hybrid split widths when leaving hybrid
    if (layoutName !== "hybrid") {
      document.getElementById("terminalsColumn").style.flex = "";
      document.getElementById("screenColumn").style.flex = "";
    }
    setTimeout(() => this.fitAllTerminals(), 80);
  }

  populateLaunchpadPresets() {
    for (const suffix of ["A", "B"]) {
      const sel = document.getElementById(`lpPreset${suffix}`);
      const prevVal = sel.value;
      sel.innerHTML = `<option value="">${escapeHtml(this.t("lp_manual_opt"))}</option>` +
        this.hosts.map((h) => {
          const desc = h.mode === "local"
            ? `${h.name} [Local]`
            : `${h.name} (${h.host || "IP?"}:${h.port})`;
          return `<option value="${escapeHtml(h.id)}">${escapeHtml(desc)}</option>`;
        }).join("");
      if (prevVal) sel.value = prevVal;
    }

    if (!this._launchpadInitialized && this.hosts.length > 0) {
      this._launchpadInitialized = true;
      const sshHosts = this.hosts.filter((h) => h.source === "~/.ssh/config" || h.source === "saved");
      const firstChoice = sshHosts[0] || this.hosts.find((h) => h.id === "builtin:local-ssh") || this.hosts[0];
      const secondChoice = sshHosts[1] || this.hosts.find((h) => h.id === "builtin:local-shell") || this.hosts[0];

      if (firstChoice) {
        document.getElementById("lpPresetA").value = firstChoice.id;
        this.applyPresetToLaunchpadCard("A", firstChoice);
      }
      if (secondChoice) {
        document.getElementById("lpPresetB").value = secondChoice.id;
        this.applyPresetToLaunchpadCard("B", secondChoice);
      }
    }
  }

  applyPresetToLaunchpadCard(suffix, hostObj) {
    if (!hostObj) return;
    document.getElementById(`lpMode${suffix}`).value = hostObj.mode || "ssh";
    document.getElementById(`lpName${suffix}`).value = hostObj.name || `Host ${suffix}`;
    document.getElementById(`lpHost${suffix}`).value = hostObj.host || "";
    document.getElementById(`lpPort${suffix}`).value = hostObj.port || 22;
    document.getElementById(`lpUser${suffix}`).value = hostObj.username || this.localInfo.username || "";
    document.getElementById(`lpKey${suffix}`).value = hostObj.identity_file || "";
    document.getElementById(`lpPass${suffix}`).value = "";
    document.getElementById(`lpPhrase${suffix}`).value = "";
    this.syncLaunchpadCardVisibility(suffix);
  }

  syncLaunchpadCardVisibility(suffix) {
    const enabled = document.getElementById(`lpEnable${suffix}`).checked;
    const mode = document.getElementById(`lpMode${suffix}`).value;
    document.getElementById(`lpCard${suffix}`).classList.toggle("disabled-card", !enabled);
    document.getElementById(`lpSshBox${suffix}`).classList.toggle("hidden", mode === "local");
  }

  collectLaunchpadCardPayload(suffix, slotId) {
    if (!document.getElementById(`lpEnable${suffix}`).checked) return null;
    const mode = document.getElementById(`lpMode${suffix}`).value;
    const name = document.getElementById(`lpName${suffix}`).value.trim() || `Host ${suffix}`;
    const host = document.getElementById(`lpHost${suffix}`).value.trim();
    const port = parseInt(document.getElementById(`lpPort${suffix}`).value || "22", 10);
    const username = document.getElementById(`lpUser${suffix}`).value.trim();
    const password = document.getElementById(`lpPass${suffix}`).value;
    const identity_file = document.getElementById(`lpKey${suffix}`).value.trim();
    const passphrase = document.getElementById(`lpPhrase${suffix}`).value;
    const presetId = document.getElementById(`lpPreset${suffix}`).value;

    return {
      presetId,
      slot_id: slotId,
      name,
      mode,
      host: mode === "local" ? "localhost" : host,
      port: mode === "local" ? 0 : port,
      username,
      password,
      identity_file,
      passphrase,
      use_agent: true,
      cols: 110,
      rows: 32,
    };
  }

  bindLaunchpadEvents() {
    for (const suffix of ["A", "B"]) {
      document.getElementById(`lpEnable${suffix}`).onchange = () =>
        this.syncLaunchpadCardVisibility(suffix);
      document.getElementById(`lpMode${suffix}`).onchange = () =>
        this.syncLaunchpadCardVisibility(suffix);
      document.getElementById(`lpPreset${suffix}`).onchange = (e) => {
        const h = this.hosts.find((item) => item.id === e.target.value);
        if (h) this.applyPresetToLaunchpadCard(suffix, h);
      };
    }

    document.querySelectorAll(".lp-mode-card").forEach((card) => {
      card.onclick = () => {
        document.querySelectorAll(".lp-mode-card").forEach((c) => c.classList.remove("selected"));
        card.classList.add("selected");
        const radio = card.querySelector('input[type="radio"]');
        if (radio) radio.checked = true;
      };
    });

    document.getElementById("btnQuickDemoBoth").onclick = async () => {
      const localPreset = this.hosts.find((h) => h.id === "builtin:local-shell");
      if (localPreset) {
        this.applyPresetToLaunchpadCard("A", { ...localPreset, name: this.lang === "en" ? "Local Shell A" : "本机终端 A" });
        this.applyPresetToLaunchpadCard("B", { ...localPreset, name: this.lang === "en" ? "Local Shell B" : "本机终端 B" });
        document.getElementById("lpEnableA").checked = true;
        document.getElementById("lpEnableB").checked = true;
      }
      await this.executeLaunchpadConnect();
    };

    document.getElementById("btnLaunchNow").onclick = () => this.executeLaunchpadConnect();
  }

  async executeLaunchpadConnect() {
    const reqA = this.collectLaunchpadCardPayload("A", "slot-a");
    const reqB = this.collectLaunchpadCardPayload("B", "slot-b");
    if (!reqA && !reqB) {
      this.toast(this.t("toast_need_one_slot"), "error");
      return;
    }

    for (const r of [reqA, reqB]) {
      if (r && r.mode === "ssh" && !r.host) {
        this.toast(this.t("toast_need_host", { name: r.name }), "error");
        return;
      }
    }

    const chosenMode = document.querySelector('input[name="startupMode"]:checked')?.value || "dual-ssh";
    const savePresets = document.getElementById("lpSaveHosts").checked;
    const launchBtn = document.getElementById("btnLaunchNow");
    const launchTxt = document.getElementById("btnLaunchNowText");
    launchBtn.disabled = true;
    if (launchTxt) launchTxt.textContent = this.t("lp_launching");

    try {
      if (savePresets) {
        for (const r of [reqA, reqB]) {
          if (r && r.mode === "ssh" && r.host && !String(r.presetId).startsWith("builtin:")) {
            await fetch("/api/hosts", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                id: r.presetId || `custom:${r.name}`,
                name: r.name,
                mode: "ssh",
                host: r.host,
                port: r.port,
                username: r.username,
                identity_file: r.identity_file,
                use_agent: true,
                tag: "SSH",
              }),
            });
          }
        }
        await this.refreshHosts(false);
      }

      const tasks = [];
      if (reqA) tasks.push(this.performConnect(reqA, null, true));
      if (reqB) tasks.push(this.performConnect(reqB, null, true));
      const results = await Promise.all(tasks);
      const anySuccess = results.some(Boolean);

      if (anySuccess) {
        this.setWorkspaceLayout(chosenMode);
        this.hideLaunchpad();

        if (chosenMode === "screen-focus") {
          const firstConnected = this.sessions["slot-a"] ? "slot-a" : "slot-b";
          this.switchScreenSlot(firstConnected);
        }
      }
    } finally {
      launchBtn.disabled = false;
      if (launchTxt) launchTxt.textContent = this.t("lp_launch_btn");
    }
  }

  // ---------------------------------------------------------------------------
  // Dual xterm.js Initialization
  // ---------------------------------------------------------------------------
  initTerminals() {
    const FitCtor = window.FitAddon?.FitAddon || window.FitAddon;
    const LinksCtor = window.WebLinksAddon?.WebLinksAddon || window.WebLinksAddon;

    for (const slotId of ["slot-a", "slot-b"]) {
      const container = document.getElementById(`xterm-${slotId}`);
      const term = new window.Terminal({
        cursorBlink: true,
        fontSize: 13,
        lineHeight: 1.25,
        fontFamily: '"Cascadia Code", "JetBrains Mono", "Cascadia Mono", Consolas, monospace',
        scrollback: 5000,
        convertEol: true,
        theme: TERMINAL_THEMES[this.theme] || TERMINAL_THEMES.dark,
      });

      const fit = FitCtor ? new FitCtor() : null;
      if (fit) term.loadAddon(fit);
      if (LinksCtor) term.loadAddon(new LinksCtor());

      term.open(container);
      if (fit) {
        try { fit.fit(); } catch (_) {}
      }

      term.attachCustomKeyEventHandler((ev) => {
        if (ev.type !== "keydown") return true;
        const keyLow = ev.key.toLowerCase();
        if (ev.ctrlKey && !ev.altKey && keyLow === "c") {
          if (ev.shiftKey || term.hasSelection()) {
            const sel = term.getSelection();
            if (sel && navigator.clipboard) {
              navigator.clipboard.writeText(sel).catch(() => {});
              term.clearSelection();
              this.toast(this.t("toast_copied"), "info");
            }
            return false;
          }
        }
        if (ev.ctrlKey && ev.shiftKey && !ev.altKey && keyLow === "v") {
          if (navigator.clipboard) {
            navigator.clipboard.readText().then((txt) => {
              if (txt) this.dispatchTerminalInput(slotId, txt);
            }).catch(() => {});
          }
          return false;
        }
        return true;
      });

      term.onData((data) => {
        this.dispatchTerminalInput(slotId, data);
      });

      container.addEventListener("mousedown", () => {
        document.querySelectorAll(".term-card").forEach((c) => c.classList.remove("focused"));
        document.getElementById(`card-${slotId}`).classList.add("focused");
      });

      this.terms[slotId] = { term, fit, ws: null };
    }

    const resizeObs = new ResizeObserver(() => {
      clearTimeout(this._fitTimer);
      this._fitTimer = setTimeout(() => this.fitAllTerminals(), 65);
    });
    resizeObs.observe(document.getElementById("workspace"));
  }

  dispatchTerminalInput(slotId, data) {
    const broadcast = document.getElementById("broadcastToggle").checked;
    if (broadcast) {
      this.sendTerminalInput("slot-a", data);
      this.sendTerminalInput("slot-b", data);
    } else {
      this.sendTerminalInput(slotId, data);
    }
  }

  fitAllTerminals() {
    for (const slotId of ["slot-a", "slot-b"]) {
      const entry = this.terms[slotId];
      if (!entry || !entry.fit) continue;
      const container = document.getElementById(`xterm-${slotId}`);
      if (!container || container.offsetParent === null) continue;
      try {
        entry.fit.fit();
        if (entry.ws && entry.ws.readyState === WebSocket.OPEN) {
          entry.ws.send(JSON.stringify({
            type: "resize",
            cols: entry.term.cols,
            rows: entry.term.rows,
          }));
        }
      } catch (_) {}
    }
  }

  sendTerminalInput(slotId, data) {
    const ws = this.terms[slotId]?.ws;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: "input", data }));
    }
  }

  // ---------------------------------------------------------------------------
  // Host Discovery & Presets
  // ---------------------------------------------------------------------------
  async refreshHosts(checkAutoSkipLaunchpad = false) {
    try {
      const res = await fetch("/api/hosts");
      const data = await res.json();
      this.hosts = data.hosts || [];
      this.localInfo = data.local_info || {};
      this.agentInfo = data.ssh_agent || { available: false, key_count: 0 };

      this.renderAgentBadges();
      this.renderLocalIpHint();
      document.getElementById("allowLocalControlToggle").checked = !!data.allow_remote_control;

      this.renderHostList();
      this.populateLaunchpadPresets();

      const active = data.active_sessions || [];
      for (const sess of active) {
        this.applySessionConnectedUI(sess);
        this.attachTerminalWebSocket(sess.slot_id);
      }
      this.updateStatusBar();
      if (checkAutoSkipLaunchpad && active.length > 0) {
        this.hideLaunchpad();
      }
    } catch (err) {
      this.toast(this.t("toast_hosts_fail", { err: err.message }), "error");
    }
  }

  renderHostList() {
    const listEl = document.getElementById("hostList");
    listEl.innerHTML = "";

    const q = this.hostFilter.trim().toLowerCase();
    const visibleHosts = q
      ? this.hosts.filter((h) =>
          [h.name, h.host, h.tag, h.username].some((v) => String(v || "").toLowerCase().includes(q))
        )
      : this.hosts;

    if (visibleHosts.length === 0) {
      listEl.innerHTML = `<div class="empty-hint">${escapeHtml(this.t("hosts_empty"))}</div>`;
      return;
    }

    for (const h of visibleHosts) {
      const card = document.createElement("div");
      card.className = "host-card";

      const addrStr = h.mode === "local"
        ? this.t("hosts_local_desc")
        : h.needs_ip
          ? `${h.username}@<IP>:${h.port}`
          : `${h.username}@${h.host}:${h.port}`;

      const tagClass = h.needs_ip ? "host-tag warn" : "host-tag";
      const tagText = h.needs_ip ? this.t("hosts_need_ip_tag") : (h.tag || "SSH");
      const canDelete = h.source === "saved";

      card.innerHTML = `
        <div class="host-card-top">
          <span class="host-name" title="${escapeHtml(h.name)}">${escapeHtml(h.name)}</span>
          <span class="${tagClass}">${escapeHtml(tagText)}</span>
        </div>
        <div class="host-addr" title="${escapeHtml(addrStr)}">${escapeHtml(addrStr)}</div>
        <div class="host-card-btns">
          <button class="btn btn-primary btn-xs" data-act="conn-a">${escapeHtml(this.t("hosts_conn_a"))}</button>
          <button class="btn btn-ghost btn-xs" data-act="conn-b">${escapeHtml(this.t("hosts_conn_b"))}</button>
          <button class="btn btn-ghost btn-icon" data-act="edit" title="${escapeHtml(this.t("hosts_edit_tip"))}">${SVG_ICONS.edit}</button>
          ${canDelete ? `<button class="btn btn-ghost btn-icon" data-act="del" title="${escapeHtml(this.t("hosts_del_tip"))}">${SVG_ICONS.trash}</button>` : ""}
        </div>
      `;

      card.querySelector('[data-act="conn-a"]').onclick = () => this.connectFromPreset(h, "slot-a");
      card.querySelector('[data-act="conn-b"]').onclick = () => this.connectFromPreset(h, "slot-b");
      card.querySelector('[data-act="edit"]').onclick = () => this.openConnectModal("slot-a", h);
      const delBtn = card.querySelector('[data-act="del"]');
      if (delBtn) delBtn.onclick = () => this.deleteSavedHost(h);
      listEl.appendChild(card);
    }
  }

  async deleteSavedHost(hostObj) {
    const ok = await this.openDialog({
      title: this.t("toast_del_host_title"),
      message: this.t("toast_del_host_msg", { name: hostObj.name }),
      mode: "confirm",
      confirmText: this.t("toast_del_btn"),
      danger: true,
    });
    if (!ok) return;
    try {
      const r = await fetch(`/api/hosts/${encodeURIComponent(hostObj.id)}`, { method: "DELETE" });
      if (r.ok) {
        this.toast(this.t("toast_deleted_host", { name: hostObj.name }), "info");
        await this.refreshHosts(false);
      }
    } catch (err) {
      this.toast(err.message, "error");
    }
  }

  async quickConnectLocal(slotId, mode) {
    const targetId = mode === "local" ? "builtin:local-shell" : "builtin:local-ssh";
    const preset = this.hosts.find((h) => h.id === targetId);
    if (preset) {
      await this.connectFromPreset(preset, slotId);
    } else {
      this.openConnectModal(slotId);
    }
  }

  async connectFromPreset(hostObj, slotId) {
    if (hostObj.needs_ip || (hostObj.mode === "ssh" && !hostObj.host)) {
      this.toast(this.t("toast_need_ip_fill", { name: hostObj.name }), "info");
      this.openConnectModal(slotId, hostObj);
      return;
    }

    const entry = this.terms[slotId];
    this.fitAllTerminals();
    const cols = entry?.term?.cols || 100;
    const rows = entry?.term?.rows || 30;

    await this.performConnect({
      slot_id: slotId,
      name: hostObj.name,
      mode: hostObj.mode || "ssh",
      host: hostObj.host || "127.0.0.1",
      port: hostObj.port || 22,
      username: hostObj.username || "",
      password: "",
      identity_file: hostObj.identity_file || "",
      passphrase: "",
      use_agent: hostObj.use_agent !== false,
      cols,
      rows,
    }, hostObj);
  }

  async performConnect(payload, fallbackPreset = null, fromLaunchpad = false) {
    const slotId = payload.slot_id;
    const btn = document.getElementById(`connBtn-${slotId}`);
    if (btn) {
      btn.disabled = true;
      btn.textContent = this.t("term_connecting");
    }

    try {
      const res = await fetch("/api/sessions/connect", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || "SSH handshake failed");
      }

      this.applySessionConnectedUI(data.session);
      this.attachTerminalWebSocket(slotId);
      this.updateStatusBar();
      this.toast(this.t("toast_connected", { name: data.session.name, slot: slotId.toUpperCase() }), "success");
      if (!fromLaunchpad) this.closeModal();
      return true;
    } catch (err) {
      this.toast(this.t("toast_conn_fail", { name: payload.name, err: err.message }), "error");
      if (btn) {
        btn.disabled = false;
        btn.textContent = this.t("term_connect");
      }
      if (fallbackPreset && !fromLaunchpad) {
        this.openConnectModal(slotId, fallbackPreset);
        setTimeout(() => document.getElementById("formPassword")?.focus(), 100);
      }
      return false;
    }
  }

  applySessionConnectedUI(sess) {
    const slotId = sess.slot_id;
    this.sessions[slotId] = sess;
    document.getElementById(`empty-${slotId}`).classList.add("hidden");
    document.getElementById(`dot-${slotId}`).classList.add("online");
    document.getElementById(`title-${slotId}`).textContent =
      sess.mode === "local"
        ? `${sess.name}`
        : `${sess.name} (${sess.username}@${sess.host})`;

    const osEl = document.getElementById(`os-${slotId}`);
    osEl.textContent = `${sess.remote_os.toUpperCase()} · ${sess.remote_hostname}`;
    osEl.classList.remove("hidden");

    const btn = document.getElementById(`connBtn-${slotId}`);
    btn.disabled = false;
    btn.textContent = this.t("term_disconnect");
    btn.className = "btn btn-danger btn-xs";

    const pillEl = document.getElementById(slotId === "slot-a" ? "screenTabA" : "screenTabB");
    if (pillEl) {
      const prefix = slotId === "slot-a" ? this.t("screen_host_a") : this.t("screen_host_b");
      pillEl.textContent = `${prefix}: ${sess.name}`;
    }
  }

  applySessionDisconnectedUI(slotId) {
    delete this.sessions[slotId];
    document.getElementById(`empty-${slotId}`).classList.remove("hidden");
    document.getElementById(`dot-${slotId}`).classList.remove("online");
    document.getElementById(`title-${slotId}`).textContent = this.t("term_unconnected");
    document.getElementById(`os-${slotId}`).classList.add("hidden");

    const btn = document.getElementById(`connBtn-${slotId}`);
    btn.disabled = false;
    btn.textContent = this.t("term_connect");
    btn.className = "btn btn-primary btn-xs";

    const pillEl = document.getElementById(slotId === "slot-a" ? "screenTabA" : "screenTabB");
    if (pillEl) {
      pillEl.textContent = slotId === "slot-a" ? this.t("screen_host_a") : this.t("screen_host_b");
    }
    this.updateStatusBar();
  }

  attachTerminalWebSocket(slotId) {
    const entry = this.terms[slotId];
    if (!entry) return;
    if (entry.ws) {
      try { entry.ws.close(); } catch (_) {}
    }

    entry.term.clear();
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${location.host}/ws/terminal/${slotId}`);
    ws.binaryType = "arraybuffer";

    ws.onopen = () => {
      this.fitAllTerminals();
      entry.term.focus();
    };

    ws.onmessage = (ev) => {
      if (ev.data instanceof ArrayBuffer) {
        entry.term.write(new Uint8Array(ev.data));
      } else if (typeof ev.data === "string") {
        try {
          const msg = JSON.parse(ev.data);
          if (msg.type === "closed") {
            entry.term.writeln(`\r\n\x1b[33m${this.t("toast_session_closed")}\x1b[0m`);
            this.applySessionDisconnectedUI(slotId);
          } else if (msg.type === "error") {
            entry.term.writeln(`\r\n\x1b[31m[Error] ${msg.message}\x1b[0m`);
          }
        } catch (_) {
          entry.term.write(ev.data);
        }
      }
    };

    ws.onclose = () => {
      if (entry.ws === ws) entry.ws = null;
    };

    entry.ws = ws;
  }

  async disconnectSlot(slotId) {
    if (this.screenWs && this.screenActiveSlot === slotId) {
      this.stopScreenStream();
    }
    try {
      await fetch(`/api/sessions/${slotId}/disconnect`, { method: "POST" });
    } catch (_) {}
    if (this.terms[slotId]?.ws) {
      try { this.terms[slotId].ws.close(); } catch (_) {}
    }
    this.applySessionDisconnectedUI(slotId);
    this.toast(this.t("toast_disconnected", { slot: slotId.toUpperCase() }), "info");
  }

  // ---------------------------------------------------------------------------
  // Modal Management
  // ---------------------------------------------------------------------------
  openConnectModal(slotId = "slot-a", preset = null) {
    document.getElementById("connectModal").classList.remove("hidden");
    document.getElementById("formSlotId").value = slotId;
    document.getElementById("formHostId").value = preset?.id || "";
    document.getElementById("formMode").value = preset?.mode || "ssh";
    document.getElementById("formName").value = preset?.name || "";
    document.getElementById("formTag").value = preset?.tag || "SSH";
    document.getElementById("formHost").value = preset?.host || "";
    document.getElementById("formPort").value = preset?.port || 22;
    document.getElementById("formUser").value = preset?.username || this.localInfo.username || "";
    document.getElementById("formPassword").value = "";
    document.getElementById("formKeyFile").value = preset?.identity_file || "";
    document.getElementById("formPassphrase").value = "";
    document.getElementById("formUseAgent").checked = preset ? preset.use_agent !== false : true;
    this.toggleSshFormFields();
  }

  closeModal() {
    document.getElementById("connectModal").classList.add("hidden");
  }

  toggleSshFormFields() {
    const isLocal = document.getElementById("formMode").value === "local";
    document.getElementById("sshFieldsGroup").classList.toggle("hidden", isLocal);
  }

  // ---------------------------------------------------------------------------
  // SFTP Browser, File Management & Peer Relay
  // ---------------------------------------------------------------------------
  async loadSftpDirectory(slotId, path = null) {
    if (!this.sessions[slotId]) {
      document.getElementById("sftpList").innerHTML =
        `<div class="empty-hint">${escapeHtml(this.t("sftp_slot_unconn", { slot: slotId.toUpperCase() }))}</div>`;
      return;
    }

    const q = path ? `?path=${encodeURIComponent(path)}` : "";
    try {
      const res = await fetch(`/api/sftp/${slotId}/list${q}`);
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to list directory");

      this.sftpPaths[slotId] = data.current_path;
      this.sftpParentPaths[slotId] = data.parent_path;
      document.getElementById("sftpPathInput").value = data.current_path;

      const listEl = document.getElementById("sftpList");
      listEl.innerHTML = "";
      const otherSlot = slotId === "slot-a" ? "slot-b" : "slot-a";

      if (!data.entries || data.entries.length === 0) {
        listEl.innerHTML = `<div class="empty-hint">${escapeHtml(this.t("sftp_empty_dir"))}</div>`;
        return;
      }

      for (const item of data.entries) {
        const row = document.createElement("div");
        row.className = "sftp-item";
        const iconSvg = item.is_dir ? SVG_ICONS.folder : SVG_ICONS.file;
        const sizeTxt = item.is_dir ? "" : this.formatBytes(item.size);

        row.innerHTML = `
          <span class="sftp-name" title="${escapeHtml(item.path)}">
            ${iconSvg}
            <span class="sftp-name-text">${escapeHtml(item.name)}</span>
            ${sizeTxt ? `<span class="sftp-size">${escapeHtml(sizeTxt)}</span>` : ""}
          </span>
          <div class="sftp-ops"></div>
        `;

        const nameSpan = row.querySelector(".sftp-name");
        const ops = row.querySelector(".sftp-ops");

        if (item.is_dir) {
          nameSpan.onclick = () => this.loadSftpDirectory(slotId, item.path);
        } else {
          const dlBtn = document.createElement("button");
          dlBtn.className = "btn btn-subtle btn-icon";
          dlBtn.innerHTML = SVG_ICONS.download;
          dlBtn.title = this.t("sftp_dl_tip");
          dlBtn.onclick = () => {
            window.open(`/api/sftp/${slotId}/download?path=${encodeURIComponent(item.path)}`, "_blank");
          };
          ops.appendChild(dlBtn);

          const relayBtn = document.createElement("button");
          relayBtn.className = "btn btn-subtle btn-icon";
          relayBtn.innerHTML = SVG_ICONS.relay;
          relayBtn.title = this.t("sftp_relay_tip", { slot: otherSlot.toUpperCase() });
          relayBtn.onclick = () => this.relayFileToOtherSlot(slotId, item.path, otherSlot);
          ops.appendChild(relayBtn);
        }

        const renBtn = document.createElement("button");
        renBtn.className = "btn btn-subtle btn-icon";
        renBtn.innerHTML = SVG_ICONS.edit;
        renBtn.title = this.t("sftp_rename_tip");
        renBtn.onclick = () => this.renameSftpItem(slotId, item);
        ops.appendChild(renBtn);

        const delBtn = document.createElement("button");
        delBtn.className = "btn btn-subtle btn-icon";
        delBtn.innerHTML = SVG_ICONS.trash;
        delBtn.title = this.t("sftp_delete_tip");
        delBtn.onclick = () => this.deleteSftpItem(slotId, item);
        ops.appendChild(delBtn);

        listEl.appendChild(row);
      }
    } catch (err) {
      this.toast(err.message, "error");
    }
  }

  async createSftpFolder() {
    const slot = document.getElementById("sftpSlotSelect").value;
    if (!this.sessions[slot]) {
      this.toast(this.t("sftp_slot_unconn", { slot: slot.toUpperCase() }), "error");
      return;
    }
    const folderName = await this.openDialog({
      title: this.t("toast_mkdir_title"),
      message: this.t("toast_mkdir_msg", { dir: this.sftpPaths[slot] || "." }),
      mode: "input",
      placeholder: this.t("toast_mkdir_ph"),
      confirmText: this.t("toast_mkdir_btn"),
    });
    if (!folderName || !folderName.trim()) return;

    try {
      const dir = this.sftpPaths[slot] || ".";
      const r = await fetch(`/api/sftp/${slot}/mkdir`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ parent_dir: dir, name: folderName.trim() }),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d.detail || "mkdir failed");
      this.toast(this.t("toast_mkdir_ok", { name: folderName.trim() }), "success");
      await this.loadSftpDirectory(slot, dir);
    } catch (err) {
      this.toast(err.message, "error");
    }
  }

  async renameSftpItem(slotId, item) {
    const newName = await this.openDialog({
      title: this.t("toast_rename_title"),
      message: this.t("toast_rename_msg", { name: item.name }),
      mode: "input",
      defaultValue: item.name,
      confirmText: this.t("toast_rename_btn"),
    });
    if (!newName || !newName.trim() || newName.trim() === item.name) return;

    try {
      const r = await fetch(`/api/sftp/${slotId}/rename`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: item.path, new_name: newName.trim() }),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d.detail || "rename failed");
      this.toast(this.t("toast_rename_ok", { name: newName.trim() }), "success");
      await this.loadSftpDirectory(slotId, this.sftpPaths[slotId] || null);
    } catch (err) {
      this.toast(err.message, "error");
    }
  }

  async deleteSftpItem(slotId, item) {
    const ok = await this.openDialog({
      title: this.t("toast_del_item_title"),
      message: this.t("toast_del_item_msg", {
        kind: this.t(item.is_dir ? "toast_kind_dir" : "toast_kind_file"),
        name: item.name,
      }),
      mode: "confirm",
      confirmText: this.t("toast_del_perm_btn"),
      danger: true,
    });
    if (!ok) return;

    try {
      const r = await fetch(`/api/sftp/${slotId}/delete`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: item.path }),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d.detail || "delete failed");
      this.toast(this.t("toast_del_item_ok", { name: item.name }), "info");
      await this.loadSftpDirectory(slotId, this.sftpPaths[slotId] || null);
    } catch (err) {
      this.toast(err.message, "error");
    }
  }

  async uploadFilesToSftp(fileList) {
    const files = Array.from(fileList || []);
    if (!files.length) return;
    const s = document.getElementById("sftpSlotSelect").value;
    if (!this.sessions[s]) {
      this.toast(this.t("sftp_slot_unconn", { slot: s.toUpperCase() }), "error");
      return;
    }
    const dir = this.sftpPaths[s] || ".";
    let successCount = 0;
    for (const file of files) {
      const fd = new FormData();
      fd.append("remote_dir", dir);
      fd.append("file", file);
      try {
        const r = await fetch(`/api/sftp/${s}/upload`, { method: "POST", body: fd });
        const d = await r.json();
        if (!r.ok) throw new Error(d.detail || "upload failed");
        successCount += 1;
      } catch (err) {
        this.toast(`${file.name}: ${err.message}`, "error");
      }
    }
    if (successCount > 0) {
      this.toast(
        successCount === 1
          ? this.t("toast_upload_ok_one", { name: files[0].name })
          : this.t("toast_upload_ok_many", { n: successCount }),
        "success"
      );
      await this.loadSftpDirectory(s, dir);
    }
  }

  async relayFileToOtherSlot(srcSlot, srcPath, dstSlot) {
    if (!this.sessions[dstSlot]) {
      this.toast(this.t("toast_relay_need_dst", { slot: dstSlot.toUpperCase() }), "error");
      return;
    }
    const dstDir = this.sftpPaths[dstSlot] || ".";
    try {
      this.toast(this.t("toast_relay_start", { src: srcSlot.toUpperCase(), dst: dstSlot.toUpperCase() }), "info");
      const res = await fetch("/api/sftp/relay", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          src_slot: srcSlot,
          src_path: srcPath,
          dst_slot: dstSlot,
          dst_dir: dstDir,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "relay failed");
      this.toast(this.t("toast_relay_ok", { file: data.filename, dest: data.dest_path }), "success");
    } catch (err) {
      this.toast(err.message, "error");
    }
  }

  formatBytes(bytes) {
    if (bytes < 1024) return `${bytes}B`;
    if (bytes < 1048576) return `${(bytes / 1024).toFixed(1)}K`;
    if (bytes < 1073741824) return `${(bytes / 1048576).toFixed(1)}M`;
    return `${(bytes / 1073741824).toFixed(2)}G`;
  }

  // ---------------------------------------------------------------------------
  // ToDesk-Style Visual Screen Control & GPU Telemetry HUD
  // ---------------------------------------------------------------------------
  switchScreenSlot(slotId) {
    document.getElementById("screenSlotSelect").value = slotId;
    document.getElementById("screenTabA").classList.toggle("active", slotId === "slot-a");
    document.getElementById("screenTabB").classList.toggle("active", slotId === "slot-b");
    if (this.sessions[slotId]) {
      this.startScreenStream(slotId);
    } else {
      this.stopScreenStream();
      this.toast(this.t("toast_screen_unconn", { slot: slotId.toUpperCase() }), "info");
    }
  }

  async demoInstantScreen() {
    const slotId = document.getElementById("screenSlotSelect").value;
    if (!this.sessions[slotId]) {
      await this.quickConnectLocal(slotId, "local");
    }
    await this.startScreenStream(slotId);
  }

  async startScreenStream(slotId = null) {
    const targetSlot = slotId || document.getElementById("screenSlotSelect").value;
    document.getElementById("screenSlotSelect").value = targetSlot;
    document.getElementById("screenTabA").classList.toggle("active", targetSlot === "slot-a");
    document.getElementById("screenTabB").classList.toggle("active", targetSlot === "slot-b");

    if (!this.sessions[targetSlot]) {
      this.toast(this.t("toast_screen_unconn", { slot: targetSlot.toUpperCase() }), "error");
      return;
    }

    this.stopScreenStream();
    this.screenActiveSlot = targetSlot;
    this.screenPaused = false;
    this._updatePauseButtonUI();

    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${location.host}/ws/screen/${targetSlot}`);
    ws.binaryType = "blob";
    this.screenWs = ws;

    const canvas = document.getElementById("remoteCanvas");
    const ctx = canvas.getContext("2d", { alpha: false });
    const metaEl = document.getElementById("screenMetaText");

    document.getElementById("btnStartScreen").classList.add("hidden");
    document.getElementById("btnStopScreen").classList.remove("hidden");
    metaEl.textContent = this.t("screen_connecting_meta");
    metaEl.classList.remove("live");

    ws.onopen = () => {
      this.pushQualityConfig();
    };

    const renderNextBlob = async (blob) => {
      if (this._frameDecoding) {
        this._pendingFrameBlob = blob;
        return;
      }
      this._frameDecoding = true;
      let current = blob;
      try {
        while (current) {
          this._pendingFrameBlob = null;
          const bmp = await createImageBitmap(current);
          if (canvas.width !== bmp.width || canvas.height !== bmp.height) {
            canvas.width = bmp.width;
            canvas.height = bmp.height;
          }
          ctx.drawImage(bmp, 0, 0);
          bmp.close();
          current = this._pendingFrameBlob;
        }
      } catch (_) {
      } finally {
        this._frameDecoding = false;
      }
    };

    ws.onmessage = (ev) => {
      if (ev.data instanceof Blob) {
        renderNextBlob(ev.data);
        return;
      }

      try {
        const msg = JSON.parse(ev.data);
        if (msg.type === "ready") {
          if (msg.transport === "telemetry_hud") {
            canvas.classList.add("hidden");
            document.getElementById("screenIdleOverlay").classList.add("hidden");
            document.getElementById("telemetryHud").classList.remove("hidden");
            document.getElementById("hudBannerHint").textContent = msg.hint || this.t("hud_default_banner");
            metaEl.textContent = `${msg.hostname} · ${this.t("screen_via_hud")}`;
          } else {
            document.getElementById("screenIdleOverlay").classList.add("hidden");
            document.getElementById("telemetryHud").classList.add("hidden");
            canvas.classList.remove("hidden");
            this.populateMonitors(msg.monitors || []);
            const via = msg.transport === "ssh_companion_tunnel"
              ? this.t("screen_via_tunnel")
              : (msg.transport === "linux_x11" ? this.t("screen_via_x11") : this.t("screen_via_local"));
            metaEl.textContent = `${msg.hostname} · ${via}`;
            metaEl.classList.add("live");
            canvas.focus();
          }
        } else if (msg.type === "meta") {
          const lat = msg.latency_ms !== undefined ? ` · ${msg.latency_ms}ms` : "";
          metaEl.textContent = `${msg.width}×${msg.height} · ${msg.fps} FPS · ${msg.kb} KB${lat}`;
          metaEl.classList.add("live");
          this.populateMonitorCount(msg.monitors || 1);
        } else if (msg.type === "telemetry") {
          this.renderTelemetryHud(msg.data);
        } else if (msg.type === "input_blocked") {
          this.toast(msg.error || "Hotkey blocked by Safe Lock", "error");
        } else if (msg.type === "error") {
          this.toast(msg.message, "error");
        }
      } catch (_) {}
    };

    ws.onclose = () => {
      if (this.screenWs === ws) {
        this.screenWs = null;
        document.getElementById("btnStartScreen").classList.remove("hidden");
        document.getElementById("btnStopScreen").classList.add("hidden");
        metaEl.classList.remove("live");
      }
    };
  }

  stopScreenStream() {
    if (this.hudTimer) {
      clearInterval(this.hudTimer);
      this.hudTimer = null;
    }
    this._pendingFrameBlob = null;
    this.screenPaused = false;
    this._updatePauseButtonUI();
    if (this.screenWs) {
      try { this.screenWs.close(); } catch (_) {}
      this.screenWs = null;
    }
    document.getElementById("remoteCanvas").classList.add("hidden");
    document.getElementById("telemetryHud").classList.add("hidden");
    document.getElementById("screenIdleOverlay").classList.remove("hidden");
    document.getElementById("btnStartScreen").classList.remove("hidden");
    document.getElementById("btnStopScreen").classList.add("hidden");
    const metaEl = document.getElementById("screenMetaText");
    metaEl.textContent = this.t("screen_idle_meta");
    metaEl.classList.remove("live");
  }

  togglePauseScreen() {
    if (!this.screenWs || this.screenWs.readyState !== WebSocket.OPEN) {
      this.toast(this.t("toast_screen_pause_need"), "info");
      return;
    }
    this.screenPaused = !this.screenPaused;
    this._updatePauseButtonUI();
    this.screenWs.send(JSON.stringify({ type: "config", paused: this.screenPaused }));
  }

  _updatePauseButtonUI() {
    const btn = document.getElementById("btnPauseScreen");
    if (!btn) return;
    btn.textContent = this.t(this.screenPaused ? "screen_resume" : "screen_pause");
    btn.classList.toggle("active", this.screenPaused);
  }

  async toggleFullscreenScreen() {
    const stage = document.getElementById("viewportStage");
    try {
      if (!document.fullscreenElement) {
        await stage.requestFullscreen();
      } else {
        await document.exitFullscreen();
      }
    } catch (err) {
      this.toast(err.message, "error");
    }
  }

  populateMonitors(monitors) {
    const sel = document.getElementById("monitorSelect");
    if (!monitors.length) return;
    const label = this.t("screen_monitor");
    sel.innerHTML = monitors
      .map((m) => `<option value="${Number(m.index)}">${escapeHtml(label)} ${Number(m.index)} (${Number(m.width)}×${Number(m.height)})</option>`)
      .join("");
  }

  populateMonitorCount(count) {
    const sel = document.getElementById("monitorSelect");
    if (sel.options.length !== count && count > 0) {
      const cur = sel.value || "1";
      const label = this.t("screen_monitor");
      sel.innerHTML = Array.from({ length: count }, (_, i) =>
        `<option value="${i + 1}">${escapeHtml(label)} ${i + 1}</option>`
      ).join("");
      sel.value = cur;
    }
  }

  pushQualityConfig() {
    if (!this.screenWs || this.screenWs.readyState !== WebSocket.OPEN) return;
    const preset = document.getElementById("qualitySelect").value;
    const monitor = parseInt(document.getElementById("monitorSelect").value || "1", 10);
    const map = {
      smooth: { fps: 20, quality: 45, max_width: 1280 },
      balanced: { fps: 12, quality: 65, max_width: 1600 },
      hd: { fps: 10, quality: 85, max_width: 2560 },
    };
    const cfg = map[preset] || map.balanced;
    this.screenWs.send(JSON.stringify({ type: "config", monitor, paused: this.screenPaused, ...cfg }));
  }

  sendScreenInput(eventObj) {
    if (!document.getElementById("interactiveMouseToggle").checked) return;
    if (!this.screenWs || this.screenWs.readyState !== WebSocket.OPEN) return;
    const monitor = parseInt(document.getElementById("monitorSelect").value || "1", 10);
    const allow_unsafe = !document.getElementById("safeShortcutLock").checked;
    this.screenWs.send(JSON.stringify({
      type: "input",
      event: { monitor, allow_unsafe, ...eventObj },
    }));
  }

  bindCanvasEvents() {
    const canvas = document.getElementById("remoteCanvas");
    const getNormCoords = (e) => {
      const rect = canvas.getBoundingClientRect();
      const x = Math.max(0, Math.min(1, (e.clientX - rect.left) / Math.max(1, rect.width)));
      const y = Math.max(0, Math.min(1, (e.clientY - rect.top) / Math.max(1, rect.height)));
      return { x, y };
    };
    const btnName = (b) => (b === 2 ? "right" : b === 1 ? "middle" : "left");

    canvas.addEventListener("contextmenu", (e) => e.preventDefault());

    canvas.addEventListener("mousemove", (e) => {
      const now = performance.now();
      if (now - this.lastMouseMoveTs < 36) return;
      this.lastMouseMoveTs = now;
      const { x, y } = getNormCoords(e);
      this.sendScreenInput({ kind: "mouse", action: "move", x, y });
    });

    canvas.addEventListener("mousedown", (e) => {
      canvas.focus();
      const { x, y } = getNormCoords(e);
      this.sendScreenInput({ kind: "mouse", action: "down", button: btnName(e.button), x, y });
    });

    canvas.addEventListener("mouseup", (e) => {
      const { x, y } = getNormCoords(e);
      this.sendScreenInput({ kind: "mouse", action: "up", button: btnName(e.button), x, y });
    });

    canvas.addEventListener("dblclick", (e) => {
      const { x, y } = getNormCoords(e);
      this.sendScreenInput({ kind: "mouse", action: "dblclick", button: "left", x, y });
    });

    canvas.addEventListener("wheel", (e) => {
      e.preventDefault();
      const { x, y } = getNormCoords(e);
      const delta = e.deltaY < 0 ? 120 : -120;
      this.sendScreenInput({ kind: "mouse", action: "wheel", x, y, delta });
    }, { passive: false });

    canvas.addEventListener("keydown", (e) => {
      if (!document.getElementById("interactiveMouseToggle").checked) return;
      e.preventDefault();
      e.stopPropagation();

      const keyLower = e.key.toLowerCase();
      if (["control", "alt", "shift", "meta"].includes(keyLower)) return;

      const hasSystemMod = e.ctrlKey || e.altKey || e.metaKey;
      if (hasSystemMod) {
        const mods = [];
        if (e.ctrlKey) mods.push("ctrl");
        if (e.altKey) mods.push("alt");
        if (e.shiftKey) mods.push("shift");
        if (e.metaKey) mods.push("win");
        this.sendScreenInput({
          kind: "key",
          action: "hotkey",
          combo: [...mods, keyLower].join("+"),
        });
      } else if (e.shiftKey && e.key.length > 1) {
        this.sendScreenInput({
          kind: "key",
          action: "hotkey",
          combo: `shift+${keyLower}`,
        });
      } else {
        this.sendScreenInput({
          kind: "key",
          action: "press",
          key: e.key,
        });
      }
    });
  }

  renderTelemetryHud(data) {
    if (!data) return;
    this.lastTelemetryData = data;
    const cpu = Number(data.cpu_percent || 0);
    document.getElementById("hudCpu").textContent = `${cpu.toFixed(1)}%`;
    document.getElementById("hudCpuBar").style.width = `${Math.min(100, cpu)}%`;

    const memUsed = Number(data.mem_used_mb || 0);
    const memTot = Math.max(1, Number(data.mem_total_mb || 1));
    const memPct = Math.min(100, (memUsed / memTot) * 100);
    document.getElementById("hudMem").textContent = `${memUsed} / ${memTot} MB`;
    document.getElementById("hudMemBar").style.width = `${memPct.toFixed(1)}%`;

    const diskEl = document.getElementById("hudDisk");
    if (diskEl) diskEl.textContent = data.disk || "--";
    const upEl = document.getElementById("hudUptime");
    if (upEl) upEl.textContent = data.uptime || "--";

    const gpuBox = document.getElementById("hudGpuList");
    if (data.gpus && data.gpus.length > 0) {
      gpuBox.innerHTML = data.gpus.map((g) => {
        const vramPct = Math.min(100, (Number(g.mem_used) / Math.max(1, Number(g.mem_total))) * 100);
        const pwr = g.power ? ` · ${escapeHtml(g.power)}W` : "";
        return `
          <div class="gpu-card">
            <div class="gpu-header">
              <span>GPU #${escapeHtml(g.index)}: ${escapeHtml(g.name)}</span>
              <span class="mono" style="color:var(--ok)">${escapeHtml(g.util)}% · ${escapeHtml(g.temp)}°C${pwr}</span>
            </div>
            <div class="kpi-label">${escapeHtml(this.t("hud_vram"))}: ${escapeHtml(g.mem_used)} / ${escapeHtml(g.mem_total)} MiB (${vramPct.toFixed(0)}%)</div>
            <div class="progress-bar" style="margin-top:6px;">
              <div class="progress-fill" style="width:${vramPct}%"></div>
            </div>
          </div>
        `;
      }).join("");
    } else {
      gpuBox.innerHTML = `<div class="empty-hint">${escapeHtml(this.t("hud_no_gpu"))}</div>`;
    }

    const procBox = document.getElementById("hudProcList");
    if (data.top_processes && data.top_processes.length > 0) {
      procBox.innerHTML = data.top_processes.map((p) => `
        <div class="proc-row">
          <span>PID ${escapeHtml(p.pid)}</span>
          <span title="${escapeHtml(p.name)}">${escapeHtml(p.name)}</span>
          <span>CPU ${escapeHtml(p.cpu)}</span>
          <span>MEM ${escapeHtml(p.mem)}</span>
        </div>
      `).join("");
    } else {
      procBox.innerHTML = `<div class="empty-hint">${escapeHtml(this.t("hud_proc_ok", { host: data.hostname || "" }))}</div>`;
    }
  }

  async toggleManualHud() {
    const slotId = document.getElementById("screenSlotSelect").value;
    if (!this.sessions[slotId]) {
      this.toast(this.t("toast_screen_unconn", { slot: slotId.toUpperCase() }), "error");
      return;
    }
    const hud = document.getElementById("telemetryHud");
    if (!hud.classList.contains("hidden") && this.hudTimer) {
      clearInterval(this.hudTimer);
      this.hudTimer = null;
      hud.classList.add("hidden");
      document.getElementById("screenIdleOverlay").classList.remove("hidden");
      return;
    }
    this.stopScreenStream();
    document.getElementById("screenIdleOverlay").classList.add("hidden");
    hud.classList.remove("hidden");
    document.getElementById("hudBannerHint").textContent =
      this.t("hud_polling_banner", { name: this.sessions[slotId].name });

    const pull = async () => {
      try {
        const r = await fetch(`/api/sessions/${slotId}/telemetry`);
        const d = await r.json();
        if (r.ok) this.renderTelemetryHud(d.telemetry);
      } catch (_) {}
    };
    await pull();
    this.hudTimer = setInterval(pull, 2500);
  }

  async launchExternalToDesk() {
    try {
      const r = await fetch("/api/external/todesk", { method: "POST" });
      const d = await r.json();
      if (d.ok) {
        this.toast(this.t("toast_todesk_ok"), "success");
      } else {
        this.toast(d.error || "ToDesk not found", "error");
      }
    } catch (err) {
      this.toast(err.message, "error");
    }
  }

  // ---------------------------------------------------------------------------
  // Event Bindings
  // ---------------------------------------------------------------------------
  bindUIEvents() {
    document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
      btn.onclick = () => this.toggleTheme();
    });
    document.querySelectorAll("[data-lang-toggle]").forEach((btn) => {
      btn.onclick = () => this.toggleLanguage();
    });

    document.getElementById("btnToggleSidebar").onclick = () => this.toggleSidebar();

    // Activity Rail Tabs
    document.querySelectorAll("[data-rail-tab]").forEach((btn) => {
      btn.onclick = () => {
        const tab = btn.dataset.railTab;
        if (!this.sidebarCollapsed && this.activeSidebarTab === tab) {
          this.toggleSidebar(false);
        } else {
          this.switchSidebarTab(tab);
        }
      };
    });

    // Top Mode Switcher
    document.querySelectorAll(".layout-btn").forEach((btn) => {
      btn.onclick = () => {
        const mode = btn.dataset.layout;
        this.setWorkspaceLayout(mode);
        if (mode === "screen-focus" && !this.screenWs) {
          const activeSlot = this.sessions[this.screenActiveSlot]
            ? this.screenActiveSlot
            : (this.sessions["slot-a"] ? "slot-a" : (this.sessions["slot-b"] ? "slot-b" : null));
          if (activeSlot) this.switchScreenSlot(activeSlot);
        }
      };
    });

    // Sidebar Tabs
    document.querySelectorAll(".sidebar-tab").forEach((tab) => {
      tab.onclick = () => this.switchSidebarTab(tab.dataset.tab);
    });

    document.getElementById("hostFilterInput").addEventListener("input", (e) => {
      this.hostFilter = e.target.value;
      this.renderHostList();
    });

    document.getElementById("broadcastToggle").onchange = () => this.updateStatusBar();

    document.getElementById("allowLocalControlToggle").onchange = async (e) => {
      await fetch("/api/settings/allow-control", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ allow: e.target.checked }),
      });
      this.toast(this.t(e.target.checked ? "toast_allow_ctrl_on" : "toast_allow_ctrl_off"), "info");
    };

    document.getElementById("btnLaunchToDesk").onclick = () => this.launchExternalToDesk();
    document.getElementById("btnNewHost").onclick = () => this.openConnectModal("slot-a");
    document.getElementById("formMode").onchange = () => this.toggleSshFormFields();

    // Terminal Header Action Buttons
    document.querySelectorAll(".term-actions button").forEach((btn) => {
      btn.onclick = () => {
        const slot = btn.dataset.slot;
        const act = btn.dataset.action;
        if (act === "connect") {
          if (this.sessions[slot]) {
            this.disconnectSlot(slot);
          } else {
            this.openConnectModal(slot);
          }
        } else if (act === "clear") {
          this.terms[slot]?.term.clear();
        } else if (act === "screen") {
          if (document.getElementById("workspace").classList.contains("layout-dual-ssh")) {
            this.setWorkspaceLayout("screen-focus");
          }
          this.switchScreenSlot(slot);
        } else if (act === "sftp") {
          document.getElementById("sftpSlotSelect").value = slot;
          this.switchSidebarTab("sftp");
        }
      };
    });

    // Connect Modal Submit
    document.getElementById("connectForm").onsubmit = async (e) => {
      e.preventDefault();
      const slotId = document.getElementById("formSlotId").value;
      const mode = document.getElementById("formMode").value;
      const name = document.getElementById("formName").value.trim() || "SSH Host";
      const tag = document.getElementById("formTag").value.trim() || "SSH";
      const host = document.getElementById("formHost").value.trim();
      const port = parseInt(document.getElementById("formPort").value || "22", 10);
      const username = document.getElementById("formUser").value.trim();
      const password = document.getElementById("formPassword").value;
      const identity_file = document.getElementById("formKeyFile").value.trim();
      const passphrase = document.getElementById("formPassphrase").value;
      const use_agent = document.getElementById("formUseAgent").checked;
      const hostId = document.getElementById("formHostId").value;

      if (document.getElementById("formSavePreset").checked && mode === "ssh") {
        await fetch("/api/hosts", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            id: hostId || `custom:${name}`,
            name,
            mode,
            host,
            port,
            username,
            identity_file,
            use_agent,
            tag,
          }),
        });
        await this.refreshHosts(false);
      }

      const entry = this.terms[slotId];
      await this.performConnect({
        slot_id: slotId,
        name,
        mode,
        host,
        port,
        username,
        password,
        identity_file,
        passphrase,
        use_agent,
        cols: entry?.term?.cols || 100,
        rows: entry?.term?.rows || 30,
      });
    };

    // Quick Command & Snippet Bar with Up/Down History
    const dispatchQuickCmd = (cmdStr) => {
      if (!cmdStr) return;
      if (this.cmdHistory[this.cmdHistory.length - 1] !== cmdStr) {
        this.cmdHistory.push(cmdStr);
        if (this.cmdHistory.length > 50) this.cmdHistory.shift();
      }
      this.cmdHistoryIdx = this.cmdHistory.length;

      const target = document.getElementById("cmdTargetSelect").value;
      const payload = cmdStr + "\r";
      if (target === "both") {
        this.sendTerminalInput("slot-a", payload);
        this.sendTerminalInput("slot-b", payload);
      } else {
        this.sendTerminalInput(target, payload);
      }
    };

    const quickInput = document.getElementById("quickCmdInput");
    quickInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        dispatchQuickCmd(e.target.value);
        e.target.value = "";
      } else if (e.key === "ArrowUp" && this.cmdHistory.length > 0) {
        e.preventDefault();
        this.cmdHistoryIdx = Math.max(0, this.cmdHistoryIdx - 1);
        quickInput.value = this.cmdHistory[this.cmdHistoryIdx] || "";
      } else if (e.key === "ArrowDown" && this.cmdHistory.length > 0) {
        e.preventDefault();
        this.cmdHistoryIdx = Math.min(this.cmdHistory.length, this.cmdHistoryIdx + 1);
        quickInput.value = this.cmdHistory[this.cmdHistoryIdx] || "";
      }
    });

    document.querySelectorAll(".snippet-chips .chip").forEach((chip) => {
      chip.onclick = () => dispatchQuickCmd(chip.dataset.cmd);
    });

    // SFTP Controls & Drag-and-Drop Upload
    document.getElementById("sftpSlotSelect").onchange = (e) => {
      this.loadSftpDirectory(e.target.value, this.sftpPaths[e.target.value] || null);
    };
    document.getElementById("btnSftpRefresh").onclick = () => {
      const s = document.getElementById("sftpSlotSelect").value;
      this.loadSftpDirectory(s, document.getElementById("sftpPathInput").value.trim() || null);
    };
    document.getElementById("btnSftpUp").onclick = () => {
      const s = document.getElementById("sftpSlotSelect").value;
      const parent = this.sftpParentPaths[s];
      if (parent) this.loadSftpDirectory(s, parent);
    };
    document.getElementById("btnSftpMkdir").onclick = () => this.createSftpFolder();
    document.getElementById("sftpPathInput").addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        const s = document.getElementById("sftpSlotSelect").value;
        this.loadSftpDirectory(s, e.target.value.trim());
      }
    });
    document.getElementById("sftpUploadInput").onchange = async (e) => {
      await this.uploadFilesToSftp(e.target.files);
      e.target.value = "";
    };

    const sftpListEl = document.getElementById("sftpList");
    sftpListEl.addEventListener("dragover", (e) => {
      e.preventDefault();
      sftpListEl.classList.add("drag-over");
    });
    sftpListEl.addEventListener("dragleave", (e) => {
      if (!sftpListEl.contains(e.relatedTarget)) {
        sftpListEl.classList.remove("drag-over");
      }
    });
    sftpListEl.addEventListener("drop", async (e) => {
      e.preventDefault();
      sftpListEl.classList.remove("drag-over");
      if (e.dataTransfer?.files?.length) {
        await this.uploadFilesToSftp(e.dataTransfer.files);
      }
    });

    // Screen Control Toolbar
    document.getElementById("btnStartScreen").onclick = () => this.startScreenStream();
    document.getElementById("btnStopScreen").onclick = () => this.stopScreenStream();
    document.getElementById("btnToggleHud").onclick = () => this.toggleManualHud();
    document.getElementById("btnPauseScreen").onclick = () => this.togglePauseScreen();
    document.getElementById("btnFullscreenScreen").onclick = () => this.toggleFullscreenScreen();
    document.getElementById("qualitySelect").onchange = () => this.pushQualityConfig();
    document.getElementById("monitorSelect").onchange = () => this.pushQualityConfig();

    document.querySelectorAll(".todesk-toolbar [data-hotkey]").forEach((btn) => {
      btn.onclick = () => {
        this.sendScreenInput({ kind: "key", action: "hotkey", combo: btn.dataset.hotkey });
        this.toast(this.t("toast_hotkey_sent", { hk: btn.dataset.hotkey }), "info");
      };
    });

    document.getElementById("btnSendTextPop").onclick = async () => {
      const txt = await this.openDialog({
        title: this.t("toast_send_text_title"),
        message: this.t("toast_send_text_msg"),
        mode: "textarea",
        placeholder: this.t("toast_send_text_ph"),
        confirmText: this.t("toast_send_text_btn"),
      });
      if (txt) {
        this.sendScreenInput({ kind: "key", action: "text", text: txt });
        this.toast(this.t("toast_send_text_ok"), "success");
      }
    };

    document.getElementById("btnSyncClipboard").onclick = async () => {
      const slot = document.getElementById("screenSlotSelect").value;
      const r = await fetch(`/api/screen/${slot}/clipboard`);
      const d = await r.json();
      if (!d.ok) {
        this.toast(d.error || "Clipboard unavailable", "error");
        return;
      }
      const edited = await this.openDialog({
        title: this.t("toast_clip_title"),
        message: this.t("toast_clip_msg"),
        mode: "textarea",
        defaultValue: d.text || "",
        confirmText: this.t("toast_clip_btn"),
      });
      if (edited !== null && edited !== d.text) {
        await fetch(`/api/screen/${slot}/clipboard`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text: edited }),
        });
        this.toast(this.t("toast_clip_ok"), "success");
      }
    };

    document.getElementById("btnSaveScreenshot").onclick = () => {
      const canvas = document.getElementById("remoteCanvas");
      if (canvas.classList.contains("hidden")) {
        this.toast(this.t("toast_shot_need"), "error");
        return;
      }
      const a = document.createElement("a");
      a.download = `oh-mytodesk_capture_${Date.now()}.png`;
      a.href = canvas.toDataURL("image/png");
      a.click();
      this.toast(this.t("toast_shot_ok"), "success");
    };

    document.getElementById("btnRdpTunnel").onclick = async () => {
      const slot = document.getElementById("screenSlotSelect").value;
      try {
        const r = await fetch(`/api/external/rdp/${slot}`, { method: "POST" });
        const d = await r.json();
        if (!r.ok) throw new Error(d.detail || "RDP tunnel failed");
        this.toast(this.t("toast_rdp_ok", { port: d.local_port }), "success");
      } catch (err) {
        this.toast(err.message, "error");
      }
    };
  }
}

window.app = new OhMyToDeskApp();
