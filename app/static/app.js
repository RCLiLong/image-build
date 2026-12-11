/* Wolfi 镜像构建平台 · 前端 SPA（原生 JS，无构建依赖） */
"use strict";

/* ============================ 全局状态 ============================ */
const state = {
  token: localStorage.getItem("wib_token") || "",
  me: null,
  cfg: null,
  poll: null,          // 定时器句柄
  pkgCache: null,      // 推荐包缓存
};

/* ============================ 基础工具 ============================ */
const $ = (sel, root) => (root || document).querySelector(sel);
const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

function esc(s) {
  return String(s === null || s === undefined ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function toast(msg, kind) {
  kind = kind || "info";
  const box = document.createElement("div");
  box.className = "toast " + kind;
  box.textContent = msg;
  $("#toast-box").appendChild(box);
  setTimeout(() => box.classList.add("gone"), 2600);
  setTimeout(() => box.remove(), 3100);
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    toast("已复制到剪贴板");
  } catch (_e) {
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); toast("已复制到剪贴板"); }
    catch (_e2) { toast("复制失败，请手动复制", "err"); }
    ta.remove();
  }
}

function stopPoll() {
  if (state.poll) { clearInterval(state.poll); state.poll = null; }
}

async function api(path, opts) {
  opts = opts || {};
  const headers = Object.assign({ "Content-Type": "application/json" }, opts.headers || {});
  if (state.token) headers["Authorization"] = "Bearer " + state.token;
  const res = await fetch(path, Object.assign({}, opts, { headers }));
  let data = {};
  try { data = await res.json(); } catch (_e) { /* 空响应体 */ }
  if (res.status === 401) {
    doLogout(true);
    throw new Error(typeof data.detail === "string" ? data.detail : "登录已过期，请重新登录");
  }
  if (!res.ok) {
    let msg = data.detail || ("HTTP " + res.status);
    if (Array.isArray(msg)) {
      msg = msg.map(e => ((e.loc || []).slice(1).join(".") || "") + ": " + (e.msg || ""))
        .filter(Boolean).join("；");
    }
    throw new Error(String(msg));
  }
  return data;
}

function doLogout(silent) {
  state.token = "";
  state.me = null;
  state.cfg = null;
  localStorage.removeItem("wib_token");
  if (!silent) toast("已退出登录");
  if (location.hash !== "#/login") location.hash = "#/login";
}

async function loadMe() {
  state.me = await api("/api/auth/me");
  if (!state.cfg) state.cfg = await api("/api/config");
}

function pushAddr() {
  const c = state.cfg || {};
  return c.registry_addr || c.registry_push_addr || "localhost";
}

function registryUiUrl() {
  const c = state.cfg || {};
  if (c.registry_ui_url) return c.registry_ui_url;
  if (c.platform_url) return c.platform_url + "/ui/";
  return window.location.origin + "/ui/";
}

function fullTag(repo, tag, withHost) {
  const host = withHost === false ? "" : pushAddr() + "/";
  return host + repo + ":" + tag;
}

/* ============================ 状态徽章 ============================ */
const STATUS_META = {
  queued:   { text: "排队中", cls: "st-queued" },
  running:  { text: "构建中", cls: "st-running" },
  success:  { text: "成功",   cls: "st-ok" },
  failed:   { text: "失败",   cls: "st-fail" },
  canceled: { text: "已取消", cls: "st-muted" },
};
const PUSH_META = {
  "":       { text: "—",       cls: "st-muted" },
  waiting:  { text: "待推送",  cls: "st-queued" },
  pushing:  { text: "推送中",  cls: "st-running" },
  ok:       { text: "已推送",  cls: "st-ok" },
  skipped:  { text: "未推送",  cls: "st-muted" },
  failed:   { text: "推送失败", cls: "st-fail" },
};

function statusBadge(st) {
  const m = STATUS_META[st] || { text: st, cls: "st-muted" };
  return `<span class="badge ${m.cls}">${esc(m.text)}</span>`;
}
function pushBadge(ps) {
  const m = PUSH_META[ps] || { text: ps, cls: "st-muted" };
  return `<span class="badge ${m.cls}">${esc(m.text)}</span>`;
}

/* ============================ 品牌（可定制） ============================ */
const BRAND_FALLBACK = {
  brand_title: "Wolfi 镜像构建平台",
  brand_logo: "",
  brand_background: "",
  brand_contact_email: "",
};

function brand() {
  return Object.assign({}, BRAND_FALLBACK, state.brand || {});
}

function brandLogoHtml(cls) {
  const b = brand();
  const klass = cls || "brand-logo";
  if (b.brand_logo) {
    return `<img class="${klass} img" src="${esc(b.brand_logo)}" alt="logo">`;
  }
  return `<span class="${klass}">🐺</span>`;
}

async function loadBranding() {
  try {
    state.brand = await api("/api/branding");
  } catch (_e) {
    state.brand = Object.assign({}, BRAND_FALLBACK);
  }
}

/* ============================ 登录视图 ============================ */
async function viewLogin(root) {
  stopPoll();
  if (!state.brand) await loadBranding();
  const b = brand();
  const bgStyle = b.brand_background
    ? `background-image:linear-gradient(rgba(244,245,248,.72),rgba(244,245,248,.86)),url('${esc(b.brand_background)}');background-size:cover;background-position:center;`
    : "";
  root.innerHTML = `
  <div class="login-bg" style="${bgStyle}">
    <div class="login-card">
      ${brandLogoHtml("brand-logo big")}
      <h1 class="login-title">${esc(b.brand_title)}</h1>
      <p class="login-sub">选择系统组件 · 一键 docker build · 推送私有 Registry</p>
      <form id="login-form" autocomplete="off">
        <label class="fld">
          <span>用户名</span>
          <input id="login-user" type="text" required autofocus placeholder="用户名">
        </label>
        <label class="fld">
          <span>密码</span>
          <input id="login-pass" type="password" required placeholder="密码">
        </label>
        <button class="btn primary block" type="submit" id="login-btn">登 录</button>
        <div class="login-err" id="login-err"></div>
      </form>
      <p class="login-tip">账号由管理员在「用户管理」中分配${
        b.brand_contact_email
          ? ` · 联系：<a href="mailto:${esc(b.brand_contact_email)}">${esc(b.brand_contact_email)}</a>`
          : " · 首次部署的默认账号见 README"
      }</p>
    </div>
  </div>`;

  $("#login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = $("#login-btn");
    btn.disabled = true;
    btn.textContent = "登录中…";
    $("#login-err").textContent = "";
    try {
      const r = await api("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({
          username: $("#login-user").value.trim(),
          password: $("#login-pass").value,
        }),
      });
      state.token = r.token;
      state.me = r.user;
      localStorage.setItem("wib_token", r.token);
      state.cfg = await api("/api/config");
      location.hash = "#/build";
      render();
    } catch (err) {
      $("#login-err").textContent = err.message;
      btn.disabled = false;
      btn.textContent = "登 录";
    }
  });
}

/* ============================ 框架布局 ============================ */
function renderShell(root, active, crumb, contentHtml) {
  const isAdmin = state.me && state.me.role === "admin";
  const navItems = [
    ["build", "🛠", "镜像构建"],
    ["convert", "🔁", "镜像转换"],
    ["builds", "📜", "构建历史"],
    ["images", "📦", "镜像仓库"],
    ...(isAdmin ? [["users", "👥", "用户管理"], ["settings", "⚙️", "平台设置"]] : []),
  ];
  const nav = navItems.map(([key, icon, label]) =>
    `<a class="nav-item ${active === key ? "active" : ""}" href="#/${key}">
       <span class="nav-ico">${icon}</span><span>${label}</span></a>`).join("");

  root.innerHTML = `
  <div class="layout">
    <aside class="sidebar">
      <div class="brand-mini">${brandLogoHtml("brand-logo")} ${esc(brand().brand_title)}</div>
      <nav class="nav">${nav}</nav>
      <div class="sidebar-foot">
        ${state.cfg && state.cfg.ui_available
          ? `<a href="${esc(registryUiUrl())}" target="_blank" rel="noopener">🪟 Registry UI</a>`
          : `<span class="ui-off muted">🪟 Registry UI 未启用</span>`}
        ${brand().brand_contact_email
          ? `<div class="foot-mail"><a href="mailto:${esc(brand().brand_contact_email)}">${esc(brand().brand_contact_email)}</a></div>`
          : ""}
      </div>
    </aside>
    <div class="main">
      <header class="topbar">
        <div class="crumb">${esc(crumb)}</div>
        <div class="user-area">
          <span class="badge ${isAdmin ? "st-admin" : "st-user"}">
            ${isAdmin ? "管理员" : "普通用户"}</span>
          <span class="uname">${esc(state.me ? state.me.username : "")}</span>
          <button class="btn ghost small" id="btn-passwd">改密码</button>
          <button class="btn ghost small" id="btn-logout">退出</button>
        </div>
      </header>
      <div class="content" id="view">${contentHtml}</div>
    </div>
  </div>
  <div id="toast-box"></div>`;

  $("#btn-logout").addEventListener("click", () => { doLogout(); render(); });
  $("#btn-passwd").addEventListener("click", showPasswdDialog);
  return $("#view");
}

function showPasswdDialog() {
  const overlay = document.createElement("div");
  overlay.className = "modal-overlay";
  overlay.innerHTML = `
  <div class="modal">
    <h3>修改我的密码</h3>
    <label class="fld"><span>旧密码</span>
      <input id="pw-old" type="password" autocomplete="current-password"></label>
    <label class="fld"><span>新密码（至少 6 位）</span>
      <input id="pw-new" type="password" autocomplete="new-password"></label>
    <label class="fld"><span>确认新密码</span>
      <input id="pw-new2" type="password" autocomplete="new-password"></label>
    <div class="modal-actions">
      <button class="btn ghost" id="pw-cancel">取消</button>
      <button class="btn primary" id="pw-save">保存</button>
    </div>
  </div>`;
  document.body.appendChild(overlay);
  $("#pw-cancel", overlay).addEventListener("click", () => overlay.remove());
  $("#pw-save", overlay).addEventListener("click", async () => {
    const oldPw = $("#pw-old", overlay).value;
    const newPw = $("#pw-new", overlay).value;
    const newPw2 = $("#pw-new2", overlay).value;
    if (!newPw) return toast("请输入新密码", "err");
    if (newPw !== newPw2) return toast("两次输入的新密码不一致", "err");
    try {
      await api("/api/auth/password", {
        method: "POST",
        body: JSON.stringify({ old_password: oldPw, new_password: newPw }),
      });
      toast("密码已修改");
      overlay.remove();
    } catch (err) { toast(err.message, "err"); }
  });
}

/* ============================ 镜像构建视图 ============================ */
const BASE_PRESETS = [
  ["cgr.dev/chainguard/wolfi-base:latest", "Wolfi 官方源（cgr.dev，推荐）"],
  ["chainguard/wolfi-base:latest", "Wolfi · Docker Hub 源（国内拉取更稳）"],
  ["__custom__", "自定义基础镜像…"],
];

async function viewBuild(root, presetMode) {
  const content = `
  <section class="card">
    <h2 class="card-title">🎯 构建目标（两种模式共用）</h2>
    <div class="row">
      <label class="fld grow"><span>镜像仓库（名称）</span>
        <input id="f-repo" type="text" placeholder="例如 myapp / team/toolbox" value="">
      </label>
      <label class="fld" style="width:150px"><span>Tag</span>
        <input id="f-tag" type="text" value="latest">
      </label>
      <div class="fld" style="width:auto"><span>&nbsp;</span>
        <label class="check-line"><input type="checkbox" id="f-push" checked>
          <span>构建后推送</span></label>
      </div>
    </div>
    <div class="hint preview">
      构建产物：<code id="f-preview"></code>
      <span class="muted" id="f-push-note"></span>
    </div>
  </section>

  <div class="mode-tabs">
    <button class="mode-tab ${presetMode === "dockerfile" ? "" : "active"}" data-mode="form">🧱 表单生成</button>
    <button class="mode-tab ${presetMode === "dockerfile" ? "active" : ""}" data-mode="dockerfile">📝 自定义 Dockerfile</button>
  </div>

  <div id="form-pane">
  <div class="grid-2">
    <section class="card">
      <h2 class="card-title">🧱 基础镜像</h2>
      <label class="fld"><span>基础镜像（Wolfi）</span>
        <select id="f-base">
          ${BASE_PRESETS.map(([v, t]) => `<option value="${esc(v)}">${esc(t)}</option>`).join("")}
        </select>
        <input id="f-base-custom" type="text" class="hidden"
               placeholder="完整镜像地址，例如 registry.local/base/wolfi:latest">
      </label>
      <p class="muted small-tip" style="margin:0">
        从第三方私有仓库拉取基础镜像，请先在「平台设置 → 第三方镜像仓库凭据」里配置。
      </p>
    </section>

    <section class="card">
      <h2 class="card-title">📦 Wolfi 系统组件</h2>
      <div class="sel-head">
        <span class="muted" id="sel-count">已选 0 个组件</span>
        <button class="btn ghost small" id="sel-clear">清空</button>
      </div>
      <div class="chips" id="sel-chips"><span class="muted empty-sel">尚未选择组件</span></div>

      <details class="pkg-sec" open>
        <summary>⭐ 常用组件推荐（点击添加 / 移除）</summary>
        <div id="curated-box" class="curated-box"><div class="muted">加载中…</div></div>
      </details>

      <div class="pkg-sec">
        <div class="search-line">
          <input id="pkg-search" type="text"
                 placeholder="搜索 Wolfi 全部 16,000+ 软件包（名称/描述）…">
        </div>
        <div class="pkg-results" id="pkg-results"></div>
        <div class="add-custom">
          <input id="pkg-custom" type="text" placeholder="直接输入包名，例如 python-3.12">
          <button class="btn small" id="pkg-custom-add">添加</button>
        </div>
      </div>
    </section>
  </div>

  <details class="card adv">
    <summary>⚙️ 运行配置（入口命令 / 端口 / 环境变量 / 用户）</summary>
    <div class="adv-body">
      <div class="row">
        <label class="fld grow"><span>入口命令 ENTRYPOINT（空格分隔，可留空）</span>
          <input id="f-entry" type="text" placeholder="例如 /usr/bin/redis-server">
        </label>
        <label class="fld grow"><span>默认参数 CMD（空格分隔）</span>
          <input id="f-cmd" type="text" placeholder="例如 --port 6379">
        </label>
      </div>
      <div class="row">
        <label class="fld" style="width:200px"><span>暴露端口（逗号分隔）</span>
          <input id="f-ports" type="text" placeholder="例如 8080, 9090">
        </label>
        <label class="fld grow"><span>工作目录 WORKDIR</span>
          <input id="f-workdir" type="text" placeholder="例如 /app（留空则不设置）">
        </label>
        <label class="fld" style="width:240px"><span>运行用户 USER</span>
          <select id="f-user">
            <option value="">继承基础镜像（默认）</option>
            <option value="65532:65532">非特权 65532:65532</option>
            <option value="__custom__">自定义…</option>
          </select>
          <input id="f-user-custom" type="text" class="hidden" placeholder="例如 1000:1000">
        </label>
      </div>
      <div class="fld"><span>环境变量 ENV</span>
        <div id="env-rows"></div>
        <button class="btn ghost small" id="env-add">＋ 添加变量</button>
      </div>
    </div>
  </details>
  </div>

  <div id="df-pane" class="hidden">
    <section class="card">
      <h2 class="card-title">📝 自定义 Dockerfile</h2>
      <p class="muted small-tip">
        直接编写 Dockerfile（第一条指令必须是 <code>FROM</code>）。适合多阶段构建、
        复制文件、复杂 RUN 的场景。仓库名 / Tag / 推送沿用上方「构建目标」。
        每次构建后会自动存入你的历史，下次可一键载入。
      </p>

      <details class="pkg-sec" id="df-history-box" open>
        <summary>🕘 我的历史 Dockerfile（点击载入）</summary>
        <div id="df-history" class="curated-box"><div class="muted">加载中…</div></div>
      </details>

      <textarea id="f-dockerfile" class="code-input" spellcheck="false"
        placeholder="FROM cgr.dev/chainguard/wolfi-base:latest&#10;RUN apk add --no-cache curl git&#10;COPY --from=... /app /app&#10;ENTRYPOINT [&quot;/app&quot;]"></textarea>
      <div class="submit-bar" style="margin-top:10px">
        <button class="btn ghost small" id="df-save">💾 存入历史</button>
        <span class="muted" id="df-msg"></span>
      </div>
    </section>
  </div>

  <div class="submit-bar">
    <button class="btn primary big" id="btn-build">🚀 开始构建</button>
    <span class="muted" id="build-hint">将自动生成 Dockerfile → docker build → 推送 Registry</span>
  </div>`;

  const view = renderShell(root, "build", "镜像构建", content);
  const sel = [];
  const envRows = [];
  let mode = presetMode === "dockerfile" ? "dockerfile" : "form";

  /* ---- 模式切换 ---- */
  let dfHistoryLoaded = false;

  function applyMode(next) {
    mode = next;
    $$(".mode-tab").forEach(b => b.classList.toggle("active", b.dataset.mode === next));
    $("#form-pane").classList.toggle("hidden", next === "dockerfile");
    $("#df-pane").classList.toggle("hidden", next !== "dockerfile");
    $("#build-hint").textContent = next === "dockerfile"
      ? "将直接使用你编写的 Dockerfile → docker build → 推送 Registry"
      : "将自动生成 Dockerfile → docker build → 推送 Registry";
    if (next === "dockerfile" && !dfHistoryLoaded) {
      dfHistoryLoaded = true;
      loadDfHistory();
    }
  }

  /* ---- 自定义 Dockerfile 历史 ---- */
  async function loadDfHistory() {
    try {
      const data = await api("/api/dockerfiles/history?limit=20");
      const items = data.items || [];
      $("#df-history").innerHTML = items.length ? items.map(it => `
        <div class="tag-line">
          <code>${esc((it.repo || "?") + ":" + (it.tag || "latest"))}</code>
          <span class="muted">${esc(it.created_at || "")} · ${it.lines} 行</span>
          <span class="muted mono">${esc(it.first_from || "")}</span>
          <button class="btn ghost small df-load" data-id="${it.id}">载入</button>
          <button class="btn ghost small danger df-del" data-id="${it.id}">删除</button>
        </div>`).join("")
        : '<span class="muted">还没有历史（构建过自定义 Dockerfile 会自动记录）</span>';

      $$(".df-load").forEach(b => b.addEventListener("click", async () => {
        try {
          const it = await api(`/api/dockerfiles/history/${b.dataset.id}`);
          $("#f-dockerfile").value = it.content || "";
          if (it.repo) $("#f-repo").value = it.repo;
          if (it.tag) $("#f-tag").value = it.tag;
          refreshPreview();
          toast("已载入历史 Dockerfile");
        } catch (err) { toast(err.message, "err"); }
      }));
      $$(".df-del").forEach(b => b.addEventListener("click", async () => {
        if (!confirm("确定删除这条历史 Dockerfile？")) return;
        try {
          await api(`/api/dockerfiles/history/${b.dataset.id}`, { method: "DELETE" });
          loadDfHistory();
          toast("已删除");
        } catch (err) { toast(err.message, "err"); }
      }));
    } catch (err) {
      $("#df-history").innerHTML = `<span class="muted">⚠ ${esc(err.message)}</span>`;
    }
  }

  $("#df-save").addEventListener("click", async () => {
    const content = $("#f-dockerfile").value;
    if (!content.trim()) return toast("Dockerfile 为空", "err");
    try {
      await api("/api/dockerfiles/history", {
        method: "POST",
        body: JSON.stringify({
          content,
          repo: $("#f-repo").value.trim(),
          tag: $("#f-tag").value.trim(),
        }),
      });
      $("#df-msg").textContent = "✓ 已存入历史";
      setTimeout(() => { $("#df-msg").textContent = ""; }, 3000);
      loadDfHistory();
    } catch (err) { toast(err.message, "err"); }
  });
  $$(".mode-tab").forEach(btn => btn.addEventListener("click", () => applyMode(btn.dataset.mode)));
  applyMode(mode);

  /* ---- 预览 ---- */
  function refreshPreview() {
    const repo = $("#f-repo").value.trim() || "myapp";
    const tag = $("#f-tag").value.trim() || "latest";
    const push = $("#f-push").checked;
    $("#f-preview").textContent = fullTag(repo, tag, push);
    $("#f-push-note").textContent = push ? "" : "（不推送，仅保留在构建机本地）";
  }
  $("#f-repo").addEventListener("input", refreshPreview);
  $("#f-tag").addEventListener("input", refreshPreview);
  $("#f-push").addEventListener("change", refreshPreview);
  refreshPreview();

  /* ---- 基础镜像 ---- */
  $("#f-base").addEventListener("change", () => {
    const custom = $("#f-base").value === "__custom__";
    $("#f-base-custom").classList.toggle("hidden", !custom);
  });

  /* ---- 组件选择 ---- */
  function renderSel() {
    $("#sel-count").textContent = `已选 ${sel.length} 个组件`;
    const box = $("#sel-chips");
    if (!sel.length) {
      box.innerHTML = '<span class="muted empty-sel">尚未选择组件</span>';
      return;
    }
    box.innerHTML = sel.map(n =>
      `<span class="chip sel-chip">${esc(n)}<b class="chip-x" data-name="${esc(n)}">×</b></span>`
    ).join("");
    $$(".chip-x", box).forEach(x => x.addEventListener("click", () => {
      const i = sel.indexOf(x.dataset.name);
      if (i >= 0) sel.splice(i, 1);
      renderSel(); renderCuratedMarks();
    }));
  }
  function togglePkg(name) {
    const i = sel.indexOf(name);
    if (i >= 0) sel.splice(i, 1); else sel.push(name);
    renderSel(); renderCuratedMarks(); renderSearchMarks();
  }
  function renderCuratedMarks() {
    $$("#curated-box .cur-chip").forEach(el => {
      el.classList.toggle("picked", sel.includes(el.dataset.name));
    });
  }
  function renderSearchMarks() {
    $$("#pkg-results .pkg-row").forEach(el => {
      const on = sel.includes(el.dataset.name);
      el.classList.toggle("picked", on);
      const btn = $(".pkg-add", el);
      if (btn) btn.textContent = on ? "✓ 已选" : "＋ 添加";
    });
  }

  /* ---- 推荐组件 ---- */
  async function loadCurated() {
    try {
      const data = await api("/api/packages/curated");
      const groups = {};
      (data.items || []).forEach(it => {
        (groups[it.cat_zh] = groups[it.cat_zh] || []).push(it);
      });
      $("#curated-box").innerHTML = Object.entries(groups).map(([cat, items]) => `
        <div class="cur-group">
          <div class="cur-cat">${esc(cat)}</div>
          <div class="chips">
            ${items.map(it => `
              <span class="chip cur-chip" data-name="${esc(it.name)}"
                    title="${esc(it.name)} — ${esc(it.desc || "")}">
                <b>${esc(it.zh || it.name)}</b><i>${esc(it.name)}</i>
              </span>`).join("")}
          </div>
        </div>`).join("");
      $$("#curated-box .cur-chip").forEach(el =>
        el.addEventListener("click", () => togglePkg(el.dataset.name)));
      renderCuratedMarks();
    } catch (err) { toast(err.message, "err"); }
  }
  loadCurated();

  /* ---- 全量搜索 ---- */
  let searchTimer = null;
  $("#pkg-search").addEventListener("input", () => {
    clearTimeout(searchTimer);
    const q = $("#pkg-search").value.trim();
    if (!q) { $("#pkg-results").innerHTML = ""; return; }
    searchTimer = setTimeout(async () => {
      try {
        const data = await api(`/api/packages?q=${encodeURIComponent(q)}&limit=50`);
        $("#pkg-results").innerHTML = (data.items || []).map(it => `
          <div class="pkg-row" data-name="${esc(it.name)}">
            <div class="pkg-info">
              <code>${esc(it.name)}</code>
              ${it.zh ? `<span class="chip mini static">${esc(it.zh)}</span>` : ""}
              <div class="pkg-desc">${esc(it.desc || "（官方源未提供描述）")}</div>
            </div>
            <button class="btn small pkg-add">＋ 添加</button>
          </div>`).join("") || '<div class="muted pad">没有匹配的包</div>';
        $$("#pkg-results .pkg-row").forEach(row => {
          const on = sel.includes(row.dataset.name);
          row.classList.toggle("picked", on);
          $(".pkg-add", row).textContent = on ? "✓ 已选" : "＋ 添加";
          $(".pkg-add", row).addEventListener("click", () => togglePkg(row.dataset.name));
        });
      } catch (err) { toast(err.message, "err"); }
    }, 260);
  });

  /* ---- 自定义包名 ---- */
  function addCustomPkg() {
    const inp = $("#pkg-custom");
    const name = inp.value.trim();
    if (!name) return;
    if (!/^[a-zA-Z0-9][a-zA-Z0-9._+-]{0,99}$/.test(name))
      return toast("包名格式不正确：字母数字开头，可含 . _ + -", "err");
    if (!sel.includes(name)) sel.push(name);
    renderSel();
    inp.value = "";
    toast(`已添加自定义包：${name}`);
  }
  $("#pkg-custom-add").addEventListener("click", addCustomPkg);
  $("#pkg-custom").addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); addCustomPkg(); } });

  $("#sel-clear").addEventListener("click", () => { sel.length = 0; renderSel(); renderCuratedMarks(); renderSearchMarks(); });
  renderSel();

  /* ---- 环境变量行 ---- */
  function renderEnvRows() {
    const box = $("#env-rows");
    box.innerHTML = envRows.length ? envRows.map((r, i) => `
      <div class="env-row">
        <input type="text" placeholder="变量名" class="env-k" data-i="${i}" value="${esc(r.k)}">
        <input type="text" placeholder="值" class="env-v" data-i="${i}" value="${esc(r.v)}">
        <button class="btn ghost small env-del" data-i="${i}">×</button>
      </div>`).join("")
      : '<span class="muted">（无环境变量）</span>';
    $$(".env-k", box).forEach(el => el.addEventListener("input", () => envRows[+el.dataset.i].k = el.value));
    $$(".env-v", box).forEach(el => el.addEventListener("input", () => envRows[+el.dataset.i].v = el.value));
    $$(".env-del", box).forEach(el => el.addEventListener("click", () => {
      envRows.splice(+el.dataset.i, 1); renderEnvRows();
    }));
  }
  $("#env-add").addEventListener("click", () => { envRows.push({ k: "", v: "" }); renderEnvRows(); });
  renderEnvRows();

  $("#f-user").addEventListener("change", () => {
    const custom = $("#f-user").value === "__custom__";
    $("#f-user-custom").classList.toggle("hidden", !custom);
  });

  /* ---- 提交 ---- */
  $("#btn-build").addEventListener("click", async () => {
    const repo = $("#f-repo").value.trim();
    const tag = $("#f-tag").value.trim() || "latest";
    if (!repo) return toast("请填写镜像仓库名称", "err");
    if (!/^[a-z0-9]+([._/-][a-z0-9]+)*$/.test(repo))
      return toast("仓库名格式不正确（小写字母/数字 + . _ / -）", "err");
    if (!/^[A-Za-z0-9_][A-Za-z0-9._-]{0,127}$/.test(tag))
      return toast("Tag 格式不正确", "err");

    const btn = $("#btn-build");
    let payload;

    if (mode === "dockerfile") {
      const text = $("#f-dockerfile").value.replace(/\r\n/g, "\n");
      if (!text.trim()) return toast("请填写 Dockerfile 内容", "err");
      const firstInstr = text.split("\n").map(l => l.trim())
        .filter(l => l && !l.startsWith("#"))[0] || "";
      if (!firstInstr.toUpperCase().startsWith("FROM"))
        return toast("Dockerfile 第一条指令必须是 FROM", "err");
      payload = {
        mode: "dockerfile", dockerfile: text, repo, tag,
        push: $("#f-push").checked,
      };
    } else {
      let base = $("#f-base").value;
      if (base === "__custom__") {
        base = $("#f-base-custom").value.trim();
        if (!base) return toast("请填写自定义基础镜像地址", "err");
      }

      const env = {};
      for (const r of envRows) {
        const k = r.k.trim();
        if (!k && !r.v.trim()) continue;
        if (!k) return toast("存在未填写变量名的环境变量", "err");
        if (!/^[A-Za-z_][A-Za-z0-9_]{0,63}$/.test(k)) return toast(`环境变量名不合法：${k}`, "err");
        env[k] = r.v;
      }

      const ports = $("#f-ports").value.split(/[,，\s]+/).map(s => parseInt(s, 10))
        .filter(n => Number.isInteger(n) && n > 0 && n <= 65535);

      let user = $("#f-user").value;
      if (user === "__custom__") {
        user = $("#f-user-custom").value.trim();
        if (!user) user = "";
      }

      payload = {
        mode: "form",
        repo, tag, base_image: base,
        packages: sel.slice(), env, ports,
        entrypoint: $("#f-entry").value.trim().split(/\s+/).filter(Boolean),
        cmd: $("#f-cmd").value.trim().split(/\s+/).filter(Boolean),
        workdir: $("#f-workdir").value.trim(),
        user, labels: {},
        push: $("#f-push").checked,
      };
    }

    btn.disabled = true;
    btn.textContent = "提交构建请求…";
    try {
      const r = await api("/api/builds", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      toast("构建任务已创建");
      location.hash = `#/builds/${r.id}`;
    } catch (err) {
      toast(err.message, "err");
      btn.disabled = false;
      btn.textContent = "🚀 开始构建";
    }
  });
}

/* ============================ 构建历史视图 ============================ */
async function viewBuilds(root) {
  const content = `
  <div class="card">
    <div class="list-head">
      <h2 class="card-title">📜 构建历史${state.me.role === "admin" ? "（全部用户）" : "（我的构建）"}</h2>
      <select id="bf-status" class="sel">
        <option value="">全部状态</option>
        <option value="running">构建中</option>
        <option value="queued">排队中</option>
        <option value="success">成功</option>
        <option value="failed">失败</option>
        <option value="canceled">已取消</option>
      </select>
      <button class="btn ghost small" id="bf-refresh">↻ 刷新</button>
    </div>
    <table class="tbl" id="builds-tbl">
      <thead><tr>
        <th>#</th><th>镜像</th><th>组件数</th><th>状态</th><th>推送</th>
        ${state.me.role === "admin" ? "<th>用户</th>" : ""}
        <th>创建时间</th><th>操作</th>
      </tr></thead>
      <tbody></tbody>
    </table>
  </div>`;
  const view = renderShell(root, "builds", "构建历史", content);
  const isAdmin = state.me.role === "admin";

  async function load() {
    const st = $("#bf-status").value;
    try {
      const data = await api(`/api/builds?limit=200${st ? "&status=" + st : ""}`);
      const tbody = $("#builds-tbl tbody");
      tbody.innerHTML = (data.items || []).map(b => `
        <tr data-id="${b.id}">
          <td class="mono">${b.id}</td>
          <td class="mono td-tag">${esc(fullTag(b.repo, b.tag))}</td>
          <td class="td-c">${(b.packages || []).length}</td>
          <td>${statusBadge(b.status)}</td>
          <td>${pushBadge(b.push_status)}</td>
          ${isAdmin ? `<td>${esc(b.username)}</td>` : ""}
          <td class="td-time">${esc(b.created_at || "")}</td>
          <td class="td-ops">
            <a class="btn ghost small" href="#/builds/${b.id}">详情</a>
            ${["success", "failed", "canceled"].includes(b.status)
              ? `<button class="btn ghost small danger act-del" data-id="${b.id}">删除</button>` : ""}
          </td>
        </tr>`).join("") || `
        <tr><td colspan="8" class="muted pad">还没有构建记录 —— 去「镜像构建」创建第一个镜像吧</td></tr>`;

      $$(".act-del", tbody).forEach(btn => btn.addEventListener("click", async () => {
        if (!confirm("确定删除这条构建记录？（不影响已生成的镜像）")) return;
        try {
          await api(`/api/builds/${btn.dataset.id}`, { method: "DELETE" });
          toast("记录已删除"); load();
        } catch (err) { toast(err.message, "err"); }
      }));
    } catch (err) { toast(err.message, "err"); }
  }

  $("#bf-status").addEventListener("change", load);
  $("#bf-refresh").addEventListener("click", load);
  load();

  stopPoll();
  state.poll = setInterval(() => {
    const hasActive = $$("#builds-tbl tbody tr").length === 0 ||
      $$("#builds-tbl .badge.st-running, #builds-tbl .badge.st-queued").length > 0;
    if (hasActive) load();
  }, 4000);
}

/* ============================ 构建详情视图 ============================ */
async function viewBuildDetail(root, buildId) {
  let b = null;
  try {
    b = await api(`/api/builds/${buildId}`);
  } catch (err) {
    renderShell(root, "builds", "构建详情",
      `<div class="card pad"><div class="empty">⚠️ ${esc(err.message)}</div>
       <a class="btn" href="#/builds">← 返回构建历史</a></div>`);
    return;
  }

  const isAdmin = state.me.role === "admin";
  const running = b.status === "queued" || b.status === "running";
  const pkgChips = (b.packages || []).map(n =>
    `<span class="chip mini static">${esc(n)}</span>`).join(" ");

  const head = `
  <div class="card">
    <div class="detail-head">
      <code class="detail-tag">${esc(fullTag(b.repo, b.tag))}</code>
      <span id="bd-status">${statusBadge(b.status)}</span>
      <span id="bd-push">${pushBadge(b.push_status)}</span>
    </div>
    <div class="detail-meta">
      <div><b>构建编号</b><span class="mono">#${b.id}</span></div>
      <div><b>创建者</b><span>${esc(b.username)}</span></div>
      <div><b>基础镜像</b><span class="mono">${esc(b.base_image)}</span></div>
      <div><b>创建时间</b><span>${esc(b.created_at || "")}</span></div>
      <div><b>结束时间</b><span id="bd-finish">${esc(b.finished_at || "—")}</span></div>
    </div>
    <div class="detail-pkgs"><b>系统组件</b>
      <div class="chips">${pkgChips || '<span class="muted">无</span>'}</div>
    </div>
    ${b.status === "failed" || b.status === "canceled"
      ? `<div class="alert fail">✖ ${esc(b.error || "构建失败")}</div>` : ""}
    ${b.status === "success"
      ? (b.push_status === "ok"
        ? `<div class="alert ok">✅ 构建成功并已推送。拉取：
             <code>${esc(`docker pull ${fullTag(b.repo, b.tag)}`)}</code>
             <button class="btn ghost small" id="bd-copy">复制</button></div>`
        : b.push_status === "failed"
        ? `<div class="alert warn">⚠ 构建成功但推送失败，可排查后手动执行
             <code>docker push ${esc(fullTag(b.repo, b.tag))}</code></div>`
        : `<div class="alert ok">✅ 构建成功（未推送）。本地运行：
             <code>docker run --rm ${esc(b.repo + ":" + b.tag)}</code></div>`)
      : ""}
    <div class="detail-actions">
      ${running ? `<button class="btn danger" id="bd-cancel">✖ 取消构建</button>` : ""}
      ${!running ? `<button class="btn ghost" id="bd-rebuild">↻ 重新构建</button>` : ""}
      ${!running ? `<button class="btn ghost danger" id="bd-delete">删除记录</button>` : ""}
      <button class="btn ghost" id="bd-download">⬇ 下载 Dockerfile</button>
      <a class="btn ghost" href="#/builds">← 返回列表</a>
    </div>
  </div>`;

  const content = `
  ${head}
  <div class="card">
    <h2 class="card-title">🖥 构建日志</h2>
    <pre class="log" id="bd-log">${esc(b.log || "…")}</pre>
  </div>
  <details class="card">
    <summary>📄 生成的 Dockerfile</summary>
    <pre class="log small" id="bd-df">${esc(b.dockerfile || "尚未生成")}</pre>
  </details>`;

  renderShell(root, "builds", `构建详情 #${b.id}`, content);

  function scrollLog(el) {
    const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 60;
    if (nearBottom) el.scrollTop = el.scrollHeight;
  }

  const logEl = $("#bd-log");
  if (running) {
    logEl.scrollTop = logEl.scrollHeight;
    state.poll = setInterval(async () => {
      try {
        const nb = await api(`/api/builds/${buildId}`);
        const el = $("#bd-log");
        if (!el) { stopPoll(); return; }
        scrollLog(el);
        el.textContent = nb.log || "";
        scrollLog(el);
        $("#bd-push").innerHTML = pushBadge(nb.push_status);
        if (nb.status !== "queued" && nb.status !== "running") {
          stopPoll();
          viewBuildDetail(root, buildId); /* 终态后整页刷新一次 */
        }
      } catch (_e) { stopPoll(); }
    }, 1500);
  }

  const copyBtn = $("#bd-copy");
  if (copyBtn) copyBtn.addEventListener("click",
    () => copyText(`docker pull ${fullTag(b.repo, b.tag)}`));

  const cancelBtn = $("#bd-cancel");
  if (cancelBtn) cancelBtn.addEventListener("click", async () => {
    if (!confirm("确定取消该构建？")) return;
    try {
      await api(`/api/builds/${buildId}/cancel`, { method: "POST" });
      toast("已取消");
      viewBuildDetail(root, buildId);
    } catch (err) { toast(err.message, "err"); }
  });

  const rebuildBtn = $("#bd-rebuild");
  if (rebuildBtn) rebuildBtn.addEventListener("click", async () => {
    const spec = b.spec || {};
    try {
      const r = await api("/api/builds", { method: "POST", body: JSON.stringify(spec) });
      toast("已按原规格重新创建构建");
      location.hash = `#/builds/${r.id}`;
    } catch (err) { toast(err.message, "err"); }
  });

  const delBtn = $("#bd-delete");
  if (delBtn) delBtn.addEventListener("click", async () => {
    if (!confirm("确定删除该构建记录？（不影响已生成的镜像）")) return;
    try {
      await api(`/api/builds/${buildId}`, { method: "DELETE" });
      toast("记录已删除");
      location.hash = "#/builds";
    } catch (err) { toast(err.message, "err"); }
  });

  $("#bd-download").addEventListener("click", async () => {
    try {
      const res = await fetch(`/api/builds/${buildId}/dockerfile`,
        { headers: { Authorization: "Bearer " + state.token } });
      if (!res.ok) throw new Error("下载失败（HTTP " + res.status + "）");
      const blob = await res.blob();
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `Dockerfile-${buildId}`;
      a.click();
      URL.revokeObjectURL(a.href);
    } catch (err) { toast(err.message, "err"); }
  });
}

/* ============================ 镜像仓库视图 ============================ */
async function viewImages(root) {
  const content = `
  <div class="card">
    <div class="list-head">
      <h2 class="card-title">📦 私有 Registry</h2>
      <span class="muted mono" id="reg-addr"></span>
      <button class="btn ghost small" id="reg-refresh">↻ 刷新</button>
    </div>
    <div id="reg-banner"></div>
    <table class="tbl" id="reg-tbl">
      <thead><tr>
        <th>镜像仓库</th><th>访问</th><th>标签</th><th class="td-ops">操作</th>
      </tr></thead>
      <tbody></tbody>
    </table>
  </div>`;
  const view = renderShell(root, "images", "镜像仓库", content);
  const isAdmin = state.me.role === "admin";
  $("#reg-addr").textContent = pushAddr();

  const expanded = {};
  let accessMap = {};

  async function load() {
    let banner = "";
    try {
      const st = await api("/api/registry/status");
      if (!st.ok) {
        banner = `<div class="alert warn">⚠ ${esc(st.error || "Registry 暂不可用")}</div>`;
      }
    } catch (_e) { /* 忽略 */ }
    $("#reg-banner").innerHTML = banner;

    try {
      const ac = await api("/api/repos-access");
      accessMap = {};
      (ac.items || []).forEach(it => { accessMap[it.name] = !!it.public; });
    } catch (_e) { accessMap = {}; }

    let repos = [];
    try {
      const data = await api("/api/registry/repos");
      repos = data.repositories || [];
    } catch (err) {
      $("#reg-tbl tbody").innerHTML =
        `<tr><td colspan="4" class="muted pad">${esc(err.message)}</td></tr>`;
      return;
    }

    const tbody = $("#reg-tbl tbody");
    tbody.innerHTML = repos.length ? repos.map(r => `
      <tr class="repo-row" data-repo="${esc(r)}">
        <td><code>${esc(r)}</code></td>
        <td>
          ${accessMap[r]
            ? '<span class="badge st-ok">公开</span>'
            : '<span class="badge st-muted">私有</span>'}
          ${isAdmin
            ? `<button class="btn ghost small act-vis" data-repo="${esc(r)}"
                       data-on="${accessMap[r] ? 1 : 0}">${accessMap[r] ? "设为私有" : "设为公开"}</button>`
            : ""}
        </td>
        <td id="tags-${esc(r)}" class="td-tags">${expanded[r] ? '<span class="muted">加载中…</span>' : '<span class="muted">—</span>'}</td>
        <td class="td-ops"><button class="btn ghost small act-exp" data-repo="${esc(r)}">展开标签</button></td>
      </tr>`).join("") : `
      <tr><td colspan="4" class="muted pad">
        Registry 中还没有镜像 —— 去「镜像构建」构建第一个镜像吧</td></tr>`;

    $$(".act-exp", tbody).forEach(btn => btn.addEventListener("click", () => {
      const repo = btn.dataset.repo;
      if (expanded[repo]) { delete expanded[repo]; load(); return; }
      expanded[repo] = true;
      loadTags(repo);
    }));
    $$(".act-vis", tbody).forEach(btn => btn.addEventListener("click", async () => {
      const repo = btn.dataset.repo;
      const makePublic = btn.dataset.on !== "1";
      try {
        await api(`/api/repos-access/${repo}`, {
          method: "PUT", body: JSON.stringify({ public: makePublic }),
        });
        toast(makePublic ? `${repo} 已设为公开（匿名可拉取）` : `${repo} 已设为私有`);
        load();
      } catch (err) { toast(err.message, "err"); }
    }));
    Object.keys(expanded).forEach(r => { if (repos.includes(r)) loadTags(r); });
  }

  async function loadTags(repo) {
    const cell = $(`#tags-${CSS.escape(repo)}`);
    if (!cell) return;
    try {
      const data = await api(`/api/registry/repos/${repo}/tags`);
      const tags = data.tags || [];
      cell.innerHTML = tags.length ? tags.map(t => `
        <div class="tag-line">
          <span class="chip mini static">${esc(t)}</span>
          <code class="pull-cmd">docker pull ${esc(pushAddr() + "/" + repo + ":" + t)}</code>
          <button class="btn ghost small act-copy"
                  data-cmd="${esc(`docker pull ${pushAddr()}/${repo}:${t}`)}">复制</button>
          ${isAdmin
            ? `<button class="btn ghost small danger act-deltag"
                       data-repo="${esc(repo)}" data-tag="${esc(t)}">删除</button>` : ""}
        </div>`).join("")
        : '<span class="muted">（无标签）</span>';
      $$(".act-copy", cell).forEach(b => b.addEventListener("click", () => copyText(b.dataset.cmd)));
      $$(".act-deltag", cell).forEach(b => b.addEventListener("click", async () => {
        if (!confirm(`确定删除镜像 ${repo}:${b.dataset.tag}？（需定期 GC 才能释放磁盘）`)) return;
        try {
          await api(`/api/registry/repos/${repo}/tags/${b.dataset.tag}`, { method: "DELETE" });
          toast(`已删除 ${repo}:${b.dataset.tag}`);
          loadTags(repo);
        } catch (err) { toast(err.message, "err"); }
      }));
    } catch (err) {
      cell.innerHTML = `<span class="muted">⚠ ${esc(err.message)}</span>`;
    }
  }

  $("#reg-refresh").addEventListener("click", () => { Object.keys(expanded).forEach(k => delete expanded[k]); load(); });
  load();
}

/* ============================ 用户管理视图 ============================ */
async function viewUsers(root) {
  const content = `
  <div class="card">
    <h2 class="card-title">👥 用户管理（仅管理员）</h2>
    <div class="user-create">
      <input id="nu-name" type="text" placeholder="新用户名（字母数字 . _ -）">
      <input id="nu-pass" type="password" placeholder="初始密码（至少 6 位）">
      <select id="nu-role" class="sel">
        <option value="user">普通用户</option>
        <option value="admin">管理员</option>
      </select>
      <button class="btn primary" id="nu-create">＋ 创建用户</button>
    </div>
    <table class="tbl" id="users-tbl">
      <thead><tr>
        <th>用户名</th><th>角色</th><th>状态</th><th>创建时间</th><th>创建人</th><th>操作</th>
      </tr></thead>
      <tbody></tbody>
    </table>
  </div>`;
  const view = renderShell(root, "users", "用户管理", content);

  async function load() {
    try {
      const users = await api("/api/users");
      $("#users-tbl tbody").innerHTML = users.map(u => {
        const self = u.id === state.me.id;
        return `
        <tr data-id="${u.id}">
          <td><b>${esc(u.username)}</b>${self ? ' <span class="muted">(我)</span>' : ""}</td>
          <td>
            <select class="sel role-sel" data-id="${u.id}" ${self ? "disabled" : ""}>
              <option value="user" ${u.role === "user" ? "selected" : ""}>普通用户</option>
              <option value="admin" ${u.role === "admin" ? "selected" : ""}>管理员</option>
            </select>
          </td>
          <td>${u.enabled
            ? '<span class="badge st-ok">启用</span>'
            : '<span class="badge st-fail">禁用</span>'}</td>
          <td class="td-time">${esc(u.created_at || "")}</td>
          <td>${esc(u.created_by || "")}</td>
          <td class="td-ops">
            <button class="btn ghost small act-reset" data-id="${u.id}" data-name="${esc(u.username)}">重置密码</button>
            ${self
              ? ""
              : `<button class="btn ghost small act-toggle" data-id="${u.id}"
                         data-on="${u.enabled ? 1 : 0}">${u.enabled ? "禁用" : "启用"}</button>
                 <button class="btn ghost small danger act-del"
                         data-id="${u.id}" data-name="${esc(u.username)}">删除</button>`}
          </td>
        </tr>`;
      }).join("");

      $$(".role-sel").forEach(sel => sel.addEventListener("change", async () => {
        try {
          await api(`/api/users/${sel.dataset.id}`, {
            method: "PATCH",
            body: JSON.stringify({ role: sel.value }),
          });
          toast("角色已更新"); load();
        } catch (err) { toast(err.message, "err"); load(); }
      }));

      $$(".act-toggle").forEach(btn => btn.addEventListener("click", async () => {
        const on = btn.dataset.on === "1";
        if (!confirm(`确定${on ? "禁用" : "启用"}用户 ${btn.parentElement.parentElement.querySelector("b").textContent}？`)) return;
        try {
          await api(`/api/users/${btn.dataset.id}`, {
            method: "PATCH", body: JSON.stringify({ enabled: !on }),
          });
          toast("状态已更新"); load();
        } catch (err) { toast(err.message, "err"); }
      }));

      $$(".act-reset").forEach(btn => btn.addEventListener("click", () => {
        const pw = prompt(`为用户 ${btn.dataset.name} 设置新密码（至少 6 位）：`);
        if (pw === null) return;
        if (pw.length < 6) return toast("密码至少 6 位", "err");
        api(`/api/users/${btn.dataset.id}/reset-password`, {
          method: "POST", body: JSON.stringify({ new_password: pw }),
        }).then(() => toast(`已重置 ${btn.dataset.name} 的密码`))
          .catch(err => toast(err.message, "err"));
      }));

      $$(".act-del").forEach(btn => btn.addEventListener("click", async () => {
        if (!confirm(`确定删除用户 ${btn.dataset.name}？该操作不可恢复（其构建记录将保留）。`)) return;
        try {
          await api(`/api/users/${btn.dataset.id}`, { method: "DELETE" });
          toast("用户已删除"); load();
        } catch (err) { toast(err.message, "err"); }
      }));
    } catch (err) {
      $("#users-tbl tbody").innerHTML =
        `<tr><td colspan="6" class="muted pad">${esc(err.message)}</td></tr>`;
    }
  }

  $("#nu-create").addEventListener("click", async () => {
    const username = $("#nu-name").value.trim();
    const password = $("#nu-pass").value;
    const role = $("#nu-role").value;
    if (!/^[a-zA-Z0-9_.-]{2,32}$/.test(username))
      return toast("用户名格式不正确（2-32 位字母数字 . _ -）", "err");
    if (password.length < 6) return toast("密码至少 6 位", "err");
    try {
      await api("/api/users", {
        method: "POST", body: JSON.stringify({ username, password, role }),
      });
      toast(`用户 ${username} 已创建`);
      $("#nu-name").value = ""; $("#nu-pass").value = "";
      load();
    } catch (err) { toast(err.message, "err"); }
  });

  load();
}

/* ============================ 镜像转换（模仿 → Wolfi） ============================ */
const CONVERT_STRATEGIES = [
  ["packages", "📦 包映射（推荐）", "wolfi-base + apk 安装等价组件，再复制原镜像的运行配置"],
  ["copy", "📁 二进制拷贝", "多阶段：把原镜像里的程序文件 COPY 进 wolfi-base（适合单体二进制/静态程序）"],
];

async function viewConvert(root) {
  const content = `
  <div class="card">
    <h2 class="card-title">🔁 模仿现有镜像 → Wolfi 基础镜像</h2>
    <p class="muted small-tip">
      输入任意镜像（如 <code>nginx:1.27-alpine</code>、<code>ghcr.io/org/app:v1</code>），平台会拉取并分析运行时配置，
      生成一个以 <b>Wolfi</b> 为基础的等价 Dockerfile。私有仓库请先在「平台设置 → 第三方镜像仓库」配置凭据。
    </p>
    <div class="row">
      <label class="fld grow"><span>源镜像地址</span>
        <input id="cv-image" type="text" placeholder="例如 nginx:1.27-alpine 或 ghcr.io/org/app:v1">
      </label>
      <div class="fld" style="width:180px"><span>&nbsp;</span>
        <button class="btn primary block" id="cv-analyze">🔍 分析镜像</button>
      </div>
    </div>
    <div id="cv-status" class="muted"></div>
  </div>

  <div id="cv-result" class="hidden">
    <div class="card">
      <h2 class="card-title">📋 分析结果（可编辑后生成 Dockerfile）</h2>
      <div class="st-line" id="cv-summary"></div>
      <div class="row">
        <label class="fld grow"><span>入口命令 ENTRYPOINT（空格分隔）</span>
          <input id="cv-entry" type="text">
        </label>
        <label class="fld grow"><span>启动参数 CMD（空格分隔）</span>
          <input id="cv-cmd" type="text">
        </label>
      </div>
      <div class="row">
        <label class="fld" style="width:200px"><span>暴露端口（逗号分隔）</span>
          <input id="cv-ports" type="text">
        </label>
        <label class="fld grow"><span>工作目录</span>
          <input id="cv-workdir" type="text">
        </label>
        <label class="fld" style="width:200px"><span>运行用户</span>
          <input id="cv-user" type="text" placeholder="留空 = 继承">
        </label>
      </div>
      <label class="fld"><span>环境变量（每行 K=V，已自动过滤 PATH 等宿主相关变量）</span>
        <textarea id="cv-env" class="code-input small" spellcheck="false"></textarea>
      </label>

      <div class="fld"><span>生成策略</span>
        <div class="radio-grid">
          ${CONVERT_STRATEGIES.map(([v, label, desc], i) => `
            <label class="radio-card">
              <input type="radio" name="cv-strategy" value="${v}" ${i === 0 ? "checked" : ""}>
              <b>${label}</b><span class="muted">${desc}</span>
            </label>`).join("")}
        </div>
      </div>
      <div id="cv-copy-box" class="hidden">
        <label class="fld"><span>要拷贝的路径（每行一个，可带目标路径，如 <code>/usr/local/bin/app</code>）</span>
          <textarea id="cv-copy-paths" class="code-input small" spellcheck="false"
            placeholder="/usr/local/bin/app&#10;/etc/app/config.yaml"></textarea>
        </label>
      </div>

      <div class="fld"><span>Wolfi 组件（推荐已预选，可增删）</span>
        <div class="chips" id="cv-pkgs"></div>
        <div class="search-line" style="margin-top:8px">
          <input id="cv-pkg-search" type="text" placeholder="搜索 Wolfi 包后回车添加…">
        </div>
      </div>

      <div class="submit-bar">
        <button class="btn" id="cv-gen">🧾 生成 / 更新 Dockerfile</button>
        <span class="muted" id="cv-gen-hint"></span>
      </div>
    </div>

    <div class="card">
      <h2 class="card-title">🚀 构建这个 Wolfi 镜像</h2>
      <div class="row">
        <label class="fld grow"><span>镜像仓库</span>
          <input id="cv-repo" type="text" placeholder="例如 myapp">
        </label>
        <label class="fld" style="width:140px"><span>Tag</span>
          <input id="cv-tag" type="text" value="latest">
        </label>
        <div class="fld" style="width:auto"><span>&nbsp;</span>
          <label class="check-line"><input type="checkbox" id="cv-push" checked><span>构建后推送</span></label>
        </div>
      </div>
      <label class="fld"><span>Dockerfile（可继续手动编辑）</span>
        <textarea id="cv-dockerfile" class="code-input" spellcheck="false"></textarea>
      </label>
      <div class="submit-bar">
        <button class="btn primary big" id="cv-build">🚀 开始构建</button>
        <span class="muted">以「自定义 Dockerfile」方式提交</span>
      </div>
    </div>
  </div>`;

  const view = renderShell(root, "convert", "镜像转换", content);
  let srcImage = "";
  let pkgs = [];

  function renderPkgs() {
    const box = $("#cv-pkgs");
    box.innerHTML = pkgs.length
      ? pkgs.map(n => `<span class="chip sel-chip">${esc(n)}<b class="chip-x" data-name="${esc(n)}">×</b></span>`).join("")
      : '<span class="muted">（未选择组件）</span>';
    $$(".chip-x", box).forEach(x => x.addEventListener("click", () => {
      pkgs = pkgs.filter(p => p !== x.dataset.name);
      renderPkgs();
    }));
  }
  function addPkg(name) {
    if (!pkgs.includes(name)) pkgs.push(name);
    renderPkgs();
  }

  $("#cv-pkg-search").addEventListener("keydown", async (e) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    const q = e.target.value.trim();
    if (!q) return;
    try {
      const data = await api(`/api/packages?q=${encodeURIComponent(q)}&limit=1`);
      const first = (data.items || [])[0];
      if (first) { addPkg(first.name); e.target.value = ""; toast(`已添加 ${first.name}`); }
      else toast("没有匹配的 Wolfi 包", "err");
    } catch (err) { toast(err.message, "err"); }
  });

  $$('input[name="cv-strategy"]').forEach(r => r.addEventListener("change", () => {
    const copy = $('input[name="cv-strategy"]:checked').value === "copy";
    $("#cv-copy-box").classList.toggle("hidden", !copy);
  }));

  $("#cv-analyze").addEventListener("click", async () => {
    const image = $("#cv-image").value.trim();
    if (!image) return toast("请输入源镜像地址", "err");
    const btn = $("#cv-analyze");
    btn.disabled = true;
    btn.textContent = "分析中…（首次需拉取镜像）";
    $("#cv-status").textContent = "正在拉取并分析镜像，请稍候…";
    try {
      const r = await api("/api/inspect", { method: "POST", body: JSON.stringify({ image }) });
      srcImage = r.image;
      $("#cv-status").textContent = "";
      $("#cv-result").classList.remove("hidden");

      const c = r.config || {};
      const d = r.distro || {};
      const mb = (r.size / 1024 / 1024).toFixed(1);
      $("#cv-summary").innerHTML =
        `源镜像：<code>${esc(r.image)}</code> · ${esc(mb)} MB · ${esc(r.os)}/${esc(r.arch)}`
        + ` · 发行版探测：<b>${esc(d.family || "unknown")}</b>`
        + (d.evidence && d.evidence.length ? ` <span class="muted">（${esc(d.evidence[0])}）</span>` : "");

      $("#cv-entry").value = (c.entrypoint || []).join(" ");
      $("#cv-cmd").value = (c.cmd || []).join(" ");
      $("#cv-ports").value = (c.ports || []).join(", ");
      $("#cv-workdir").value = c.workdir || "";
      $("#cv-user").value = c.user || "";

      const skip = /^(PATH|HOME|HOSTNAME|LD_LIBRARY_PATH|PWD|TERM|SHLVL|_)$/;
      $("#cv-env").value = Object.entries(c.env || {})
        .filter(([k]) => !skip.test(k))
        .map(([k, v]) => `${k}=${v}`).join("\n");

      pkgs = (r.suggested_packages || []).map(p => p.name);
      renderPkgs();
      $("#cv-gen-hint").textContent = r.suggested_packages && r.suggested_packages.length
        ? `已按源镜像推荐 ${r.suggested_packages.length} 个组件`
        : "未自动识别组件，请手动添加";

      const first = (c.entrypoint || [])[0] || (c.cmd || [])[0] || "";
      if (first.startsWith("/")) $("#cv-copy-paths").value = first;
      $("#cv-dockerfile").value = "";
      toast("分析完成");
    } catch (err) {
      $("#cv-status").textContent = "";
      toast(err.message, "err");
    } finally {
      btn.disabled = false;
      btn.textContent = "🔍 分析镜像";
    }
  });

  $("#cv-gen").addEventListener("click", () => {
    const strategy = $('input[name="cv-strategy"]:checked').value;
    const df = buildConvertedDockerfile({
      srcImage, strategy,
      entry: $("#cv-entry").value,
      cmd: $("#cv-cmd").value,
      ports: $("#cv-ports").value,
      workdir: $("#cv-workdir").value.trim(),
      user: $("#cv-user").value.trim(),
      env: $("#cv-env").value,
      packages: pkgs,
      copyPaths: $("#cv-copy-paths").value,
    });
    $("#cv-dockerfile").value = df;
    toast("Dockerfile 已生成");
  });

  $("#cv-build").addEventListener("click", async () => {
    const repo = $("#cv-repo").value.trim();
    const tag = $("#cv-tag").value.trim() || "latest";
    const df = $("#cv-dockerfile").value;
    if (!repo) return toast("请填写镜像仓库名", "err");
    if (!/^[a-z0-9]+([._/-][a-z0-9]+)*$/.test(repo)) return toast("仓库名格式不正确", "err");
    if (!df.trim()) return toast("请先生成 Dockerfile", "err");
    try {
      const r = await api("/api/builds", {
        method: "POST",
        body: JSON.stringify({
          mode: "dockerfile", dockerfile: df, repo, tag, push: $("#cv-push").checked,
        }),
      });
      toast("构建任务已创建");
      location.hash = `#/builds/${r.id}`;
    } catch (err) { toast(err.message, "err"); }
  });

  renderPkgs();
}

function buildConvertedDockerfile(o) {
  const lines = [];
  lines.push(`# 由 Wolfi Image Builder 生成 · 模仿镜像 ${o.srcImage || "(未指定)"}`);
  lines.push("# 生成策略：" + (o.strategy === "copy" ? "二进制拷贝（多阶段）" : "包映射（apk 安装）"));
  lines.push("");
  if (o.strategy === "copy") {
    lines.push(`FROM ${o.srcImage} AS src`);
    lines.push("");
  }
  lines.push("FROM cgr.dev/chainguard/wolfi-base:latest");
  if (o.packages.length) {
    lines.push("");
    lines.push("# --- Wolfi 组件 ---");
    lines.push("RUN apk add --no-cache \\");
    lines.push(o.packages.map(p => `    ${p} \\`).join("\n").replace(/ \\$/, ""));
  }
  if (o.strategy === "copy") {
    const paths = (o.copyPaths || "").split("\n").map(s => s.trim()).filter(Boolean);
    lines.push("");
    lines.push("# --- 从源镜像拷贝程序文件 ---");
    if (!paths.length) {
      lines.push("# 注意：未填写拷贝路径，请补充，例如 COPY --from=src /usr/local/bin/app /usr/local/bin/app");
    }
    paths.forEach(p => {
      const parts = p.split(/\s+/);
      lines.push(parts.length > 1
        ? `COPY --from=src ${parts[0]} ${parts[1]}`
        : `COPY --from=src ${p} ${p}`);
    });
  }
  const envLines = (o.env || "").split("\n").map(s => s.trim()).filter(Boolean);
  if (envLines.length) {
    lines.push("");
    lines.push("# --- 环境变量 ---");
    envLines.forEach(l => {
      const i = l.indexOf("=");
      if (i > 0) {
        const k = l.slice(0, i).trim();
        const v = l.slice(i + 1);
        if (/^[A-Za-z_][A-Za-z0-9_]*$/.test(k)) {
          lines.push(`ENV ${k}="${v.replace(/\\/g, "\\\\").replace(/"/g, '\\"').replace(/\$/g, "\\$")}"`);
        }
      }
    });
  }
  if (o.workdir) { lines.push(""); lines.push(`WORKDIR ${o.workdir}`); }
  if (o.user) { lines.push(`USER ${o.user}`); }
  const ports = (o.ports || "").split(/[,，\s]+/).map(s => parseInt(s, 10))
    .filter(n => Number.isInteger(n) && n > 0 && n <= 65535);
  if (ports.length) { lines.push(""); lines.push(`EXPOSE ${ports.join(" ")}`); }
  const entry = (o.entry || "").split(/\s+/).filter(Boolean);
  const cmd = (o.cmd || "").split(/\s+/).filter(Boolean);
  if (entry.length) { lines.push(""); lines.push(`ENTRYPOINT ${JSON.stringify(entry)}`); }
  if (cmd.length) { lines.push(`CMD ${JSON.stringify(cmd)}`); }
  lines.push("");
  return lines.join("\n");
}

/* ============================ 平台设置视图 ============================ */
async function viewSettings(root) {
  const content = `
  <div class="card">
    <h2 class="card-title">🎨 品牌设置（登录页 / 侧栏，保存后立即生效）</h2>
    <div class="row">
      <label class="fld grow"><span>品牌名称</span>
        <input id="b-title" type="text" maxlength="80" placeholder="Wolfi 镜像构建平台">
      </label>
      <label class="fld grow"><span>联系邮箱（显示在登录页与侧栏）</span>
        <input id="b-mail" type="text" placeholder="例如 ops@example.com">
      </label>
    </div>
    <label class="fld"><span>Logo 图片地址（留空用默认 🐺 图标；支持 http(s) 或 data:image/base64）</span>
      <input id="b-logo" type="text" placeholder="https://cdn.example.com/logo.png">
    </label>
    <label class="fld"><span>登录页背景图地址（留空用默认渐变）</span>
      <input id="b-bg" type="text" placeholder="https://cdn.example.com/bg.jpg">
    </label>
    <button class="btn primary" id="b-save">保存品牌设置</button>
    <span class="muted" id="b-saved"></span>
  </div>

  <div class="card">
    <h2 class="card-title">🔐 第三方镜像仓库凭据（拉取私有基础镜像）</h2>
    <p class="muted small-tip">
      配置后，构建与「镜像转换」拉取外部镜像前会自动 <code>docker login</code>。
      支持 Docker Hub、ghcr.io、quay.io、Harbor、ACR 等任意 registry（地址不带 <code>https://</code>）。
    </p>
    <div id="ext-list"></div>
    <div class="row" style="margin-top:10px">
      <label class="fld grow"><span>仓库地址</span>
        <input id="ext-host" type="text" placeholder="ghcr.io 或 harbor.example.com:443">
      </label>
      <label class="fld grow"><span>用户名</span>
        <input id="ext-user" type="text" autocomplete="off" placeholder="robot 账号或邮箱">
      </label>
      <label class="fld grow"><span>密码 / Token</span>
        <input id="ext-pass" type="password" autocomplete="off">
      </label>
      <div class="fld" style="width:auto"><span>&nbsp;</span>
        <button class="btn ghost" id="ext-test">测试登录</button>
        <button class="btn primary" id="ext-add">添加</button>
      </div>
    </div>
    <span class="muted" id="ext-msg"></span>
  </div>

  <div class="card">
    <h2 class="card-title">🌐 对外地址（保存后立即生效，无需重启）</h2>
    <p class="muted small-tip">
      配好你自己的域名/反向代理后，把对外的地址填到这里：
      所有 <code>docker push/pull</code> 命令、界面链接都会使用它。
    </p>
    <label class="fld"><span>Registry 对外地址（用于 push/pull 命令与推送目标）</span>
      <input id="s-reg-addr" type="text"
             placeholder="例如 registry.example.com 或 192.168.10.200:8080（留空用部署默认）">
      <div class="hint-line muted" id="s-reg-addr-eff"></div>
    </label>
    <label class="fld"><span>平台对外地址（用于生成 /ui/ 等链接，可留空）</span>
      <input id="s-platform" type="text" placeholder="例如 https://build.example.com">
    </label>
    <label class="fld"><span>Registry UI 地址（留空 = 平台地址 + /ui/）</span>
      <input id="s-ui" type="text" placeholder="例如 https://registry.example.com/ui/">
    </label>
    <button class="btn primary" id="s-save-addr">保存地址设置</button>
    <span class="muted" id="s-addr-saved"></span>
    <p class="muted small-tip" style="margin-top:14px">
      🔐 拉取鉴权：默认所有镜像<b>需要登录才能拉取</b>（用平台账号 <code>docker login</code>）；
      管理员可在「镜像仓库」页把某个仓库设为<b>公开</b>（匿名可拉，推送仍需登录）。
    </p>
    <p class="muted small-tip">
      🪟 Registry UI 为可选组件：当前
      <b>${state.cfg && state.cfg.ui_available ? "已启用" : "未启用"}</b>
      —— 启用命令：<code>docker compose --profile ui up -d registry-ui</code>
    </p>
  </div>

  <div class="card">
    <h2 class="card-title">💾 Registry 存储后端（应用后自动重启 registry 容器）</h2>
    <div class="st-line" id="st-current"></div>

    <div class="radio-grid">
      <label class="radio-card">
        <input type="radio" name="st-backend" value="filesystem" checked>
        <b>🗄 本地磁盘</b>
        <span class="muted">镜像存于宿主机 ./data/registry</span>
      </label>
      <label class="radio-card">
        <input type="radio" name="st-backend" value="s3">
        <b>☁️ S3 兼容对象存储</b>
        <span class="muted">AWS S3 / 阿里云 OSS / 腾讯云 COS / MinIO 等</span>
      </label>
    </div>

    <div id="st-transfer" class="hidden">
      <span class="fld-label">传输模式</span>
      <div class="radio-grid">
        <label class="radio-card">
          <input type="radio" name="st-transfer" value="relay" checked>
          <b>↔️ Registry 中转</b>
          <span class="muted">所有流量经 registry 容器转存对象存储（默认，最稳）</span>
        </label>
        <label class="radio-card">
          <input type="radio" name="st-transfer" value="direct">
          <b>⚡ 对象存储直连</b>
          <span class="muted">拉取重定向到存储端签名 URL 直出下载（上传仍经 registry）</span>
        </label>
      </div>
    </div>

    <div id="st-s3" class="hidden">
      <div class="row">
        <label class="fld grow"><span>S3 Endpoint（MinIO/OSS 等；AWS 官方可留空）</span>
          <input id="st-endpoint" type="text" placeholder="https://oss-cn-hangzhou.aliyuncs.com 或 minio:9000">
        </label>
        <label class="fld" style="width:160px"><span>Region</span>
          <input id="st-region" type="text" value="us-east-1">
        </label>
      </div>
      <div class="row">
        <label class="fld grow"><span>Bucket</span>
          <input id="st-bucket" type="text" placeholder="my-registry">
        </label>
        <label class="fld grow"><span>路径前缀（bucket 内）</span>
          <input id="st-prefix" type="text" value="/">
        </label>
      </div>
      <div class="row">
        <label class="fld grow"><span>AccessKey</span>
          <input id="st-ak" type="text" autocomplete="off">
        </label>
        <label class="fld grow"><span>SecretKey</span>
          <input id="st-sk" type="password" autocomplete="off">
        </label>
      </div>
      <div class="check-line fld">
        <input type="checkbox" id="st-pathstyle">
        <span>兼容 MinIO / OSS / COS（force-path-style 寻址）</span>
      </div>
      <div class="check-line fld">
        <input type="checkbox" id="st-secure" checked>
        <span>Endpoint 使用 HTTPS（内网 MinIO 可去掉勾选）</span>
      </div>
    </div>

    <div class="submit-bar">
      <button class="btn primary" id="st-apply">💾 应用并重启 Registry</button>
      <span class="muted">将在 ./data/registry-config.env 生成配置并重启容器</span>
    </div>
    <pre class="log small hidden" id="st-result"></pre>
  </div>`;

  const view = renderShell(root, "settings", "平台设置", content);

  async function refreshCurrent() {
    try {
      const s = await api("/api/settings");
      const st = s.storage || {};
      const rt = s.storage_runtime || {};
      $("#st-current").innerHTML =
        `当前：<b>${st.backend === "s3" ? "S3 对象存储" : "本地磁盘"}</b>` +
        ` · 传输模式：<b>${st.transfer === "direct" ? "对象存储直连" : "registry 中转"}</b>` +
        (st.s3 && st.s3.bucket ? ` · Bucket：<code>${esc(st.s3.bucket)}</code>` : "") +
        ` · 容器：<span class="mono">${esc(rt.container || "未知")}</span>` +
        (rt.ping && rt.ping.ok ? ' <span class="badge st-ok">/v2 探活正常</span>'
                                : ' <span class="badge st-fail">/v2 不可达</span>');
      // 回填表单
      $$('input[name="st-backend"]').forEach(r => {
        r.checked = r.value === (st.backend || "filesystem");
      });
      $$('input[name="st-transfer"]').forEach(r => {
        r.checked = r.value === (st.transfer || "relay");
      });
      const s3 = st.s3 || {};
      $("#st-endpoint").value = s3.endpoint || "";
      $("#st-region").value = s3.region || "us-east-1";
      $("#st-bucket").value = s3.bucket || "";
      $("#st-prefix").value = s3.prefix || "/";
      $("#st-ak").value = s3.accesskey || "";
      $("#st-sk").value = s3.secretkey || "";
      $("#st-pathstyle").checked = !!s3.pathstyle;
      $("#st-secure").checked = s3.secure !== false;
      syncVisibility();

      const a = s.addresses || {};
      $("#s-reg-addr").value = a.registry_addr || "";
      $("#s-platform").value = a.platform_url || "";
      $("#s-ui").value = a.ui_url || "";
      $("#s-reg-addr-eff").textContent =
        `当前生效：${(s.effective || {}).registry_addr || "（未设置）"}`;

      const b = brand();
      $("#b-title").value = b.brand_title || "";
      $("#b-mail").value = b.brand_contact_email || "";
      $("#b-logo").value = b.brand_logo || "";
      $("#b-bg").value = b.brand_background || "";
    } catch (err) {
      toast(err.message, "err");
    }
  }

  /* ---- 第三方镜像仓库凭据 ---- */
  let extItems = [];

  function renderExt() {
    const box = $("#ext-list");
    box.innerHTML = extItems.length ? extItems.map((it, i) => `
      <div class="tag-line">
        <code>${esc(it.host)}</code>
        <span class="muted">${esc(it.username)}</span>
        <span class="muted">${esc("•".repeat(Math.min(8, (it.password || "").length)))}</span>
        <button class="btn ghost small danger ext-del" data-i="${i}">移除</button>
      </div>`).join("")
      : '<span class="muted">尚未配置第三方仓库（拉取公开镜像无需配置）</span>';
    $$(".ext-del", box).forEach(b => b.addEventListener("click", async () => {
      const next = extItems.filter((_, j) => j !== +b.dataset.i);
      try {
        const r = await api("/api/settings/external-registries", {
          method: "PUT", body: JSON.stringify({ items: next }),
        });
        extItems = r.items || [];
        renderExt();
        toast("已移除");
      } catch (err) { toast(err.message, "err"); }
    }));
  }

  async function loadExt() {
    try {
      const r = await api("/api/settings/external-registries");
      extItems = r.items || [];
    } catch (_e) { extItems = []; }
    renderExt();
  }

  $("#ext-add").addEventListener("click", async () => {
    const host = $("#ext-host").value.trim().toLowerCase();
    const username = $("#ext-user").value.trim();
    const password = $("#ext-pass").value;
    if (!host || !username || !password) return toast("请填写仓库地址、用户名和密码", "err");
    try {
      const r = await api("/api/settings/external-registries", {
        method: "PUT",
        body: JSON.stringify({ items: [...extItems.filter(i => i.host !== host),
                                    { host, username, password }] }),
      });
      extItems = r.items || [];
      renderExt();
      $("#ext-host").value = ""; $("#ext-user").value = ""; $("#ext-pass").value = "";
      $("#ext-msg").textContent = "✓ 已保存";
      setTimeout(() => { $("#ext-msg").textContent = ""; }, 3000);
      toast(`已添加 ${host}`);
    } catch (err) { toast(err.message, "err"); }
  });

  $("#ext-test").addEventListener("click", async () => {
    const host = $("#ext-host").value.trim().toLowerCase();
    const username = $("#ext-user").value.trim();
    const password = $("#ext-pass").value;
    if (!host || !username || !password) return toast("请填写完整后再测试", "err");
    $("#ext-msg").textContent = "正在测试登录…";
    try {
      const r = await api("/api/settings/external-registries/test", {
        method: "POST", body: JSON.stringify({ host, username, password }),
      });
      $("#ext-msg").textContent = r.ok ? "✓ 登录成功" : "✗ " + (r.detail || "登录失败");
      toast(r.ok ? "登录成功" : "登录失败", r.ok ? "info" : "err");
    } catch (err) {
      $("#ext-msg").textContent = "✗ " + err.message;
      toast(err.message, "err");
    }
  });

  loadExt();

  $("#b-save").addEventListener("click", async () => {
    const btn = $("#b-save");
    btn.disabled = true;
    try {
      state.brand = await api("/api/branding", {
        method: "PUT",
        body: JSON.stringify({
          brand_title: $("#b-title").value.trim(),
          brand_contact_email: $("#b-mail").value.trim(),
          brand_logo: $("#b-logo").value.trim(),
          brand_background: $("#b-bg").value.trim(),
        }),
      });
      $("#b-saved").textContent = "✓ 已保存";
      setTimeout(() => { $("#b-saved").textContent = ""; }, 3000);
      toast("品牌设置已保存");
      render();  // 立即刷新侧栏品牌
    } catch (err) {
      toast(err.message, "err");
    } finally {
      btn.disabled = false;
    }
  });

  function syncVisibility() {
    const s3 = $('input[name="st-backend"]:checked').value === "s3";
    $("#st-s3").classList.toggle("hidden", !s3);
    $("#st-transfer").classList.toggle("hidden", !s3);
  }
  $$('input[name="st-backend"]').forEach(r => r.addEventListener("change", syncVisibility));

  $("#s-save-addr").addEventListener("click", async () => {
    const btn = $("#s-save-addr");
    btn.disabled = true;
    try {
      const r = await api("/api/settings", {
        method: "PUT",
        body: JSON.stringify({
          registry_addr: $("#s-reg-addr").value.trim(),
          platform_url: $("#s-platform").value.trim(),
          ui_url: $("#s-ui").value.trim(),
        }),
      });
      state.cfg = await api("/api/config");
      $("#s-reg-addr-eff").textContent = `当前生效：${r.registry_addr}`;
      $("#s-addr-saved").textContent = "✓ 已保存";
      setTimeout(() => { $("#s-addr-saved").textContent = ""; }, 3000);
      toast("地址设置已保存");
    } catch (err) {
      toast(err.message, "err");
    } finally {
      btn.disabled = false;
    }
  });

  $("#st-apply").addEventListener("click", async () => {
    const backend = $('input[name="st-backend"]:checked').value;
    const transfer = $('input[name="st-transfer"]:checked').value;
    if (backend === "s3") {
      if (!$("#st-bucket").value.trim() || !$("#st-ak").value.trim() || !$("#st-sk").value)
        return toast("S3 后端需要填写 Bucket / AccessKey / SecretKey", "err");
    }
    if (!confirm(`确定应用存储配置（backend=${backend}）并重启 Registry 容器？`)) return;
    const btn = $("#st-apply");
    btn.disabled = true;
    btn.textContent = "正在应用…";
    $("#st-result").classList.remove("hidden");
    $("#st-result").textContent = "正在写入配置并重启 registry…";
    try {
      const r = await api("/api/settings/registry-storage", {
        method: "POST",
        body: JSON.stringify({
          backend, transfer,
          s3: backend === "s3" ? {
            endpoint: $("#st-endpoint").value.trim(),
            region: $("#st-region").value.trim() || "us-east-1",
            bucket: $("#st-bucket").value.trim(),
            accesskey: $("#st-ak").value.trim(),
            secretkey: $("#st-sk").value,
            prefix: $("#st-prefix").value.trim() || "/",
            pathstyle: $("#st-pathstyle").checked,
            secure: $("#st-secure").checked,
          } : null,
        }),
      });
      const head = r.ok
        ? `[✓] Registry 已重启（${esc2(r.status)}）`
        : `[✗] 容器异常：${esc2(r.status)}`;
      $("#st-result").textContent =
        head + (r.hint ? "\n" + r.hint : "") + "\n--- 容器日志尾部 ---\n" + (r.logs || "");
      toast(r.ok ? "存储配置已应用" : "容器未正常运行，请查看日志", r.ok ? "info" : "err");
    } catch (err) {
      $("#st-result").textContent = "[✗] " + err.message;
      toast(err.message, "err");
    } finally {
      btn.disabled = false;
      btn.textContent = "💾 应用并重启 Registry";
      refreshCurrent();
    }
  });

  function esc2(s) { return String(s || ""); }
  refreshCurrent();
}

/* ============================ 路由 ============================ */
async function render() {
  stopPoll();
  const root = $("#app");
  if (!$("#toast-box")) {
    const tb = document.createElement("div");
    tb.id = "toast-box";
    document.body.appendChild(tb);
  }
  if (!state.token) return viewLogin(root);
  if (!state.me) {
    try { await loadMe(); }
    catch (_e) { return viewLogin(root); }
  }
  if (!state.cfg) {
    try { state.cfg = await api("/api/config"); }
    catch (_e) { /* 忽略，可稍后重试 */ }
  }

  const parts = (location.hash || "#/").replace(/^#\/?/, "").split("/");
  const page = parts[0] || "build";

  if (page === "build") return viewBuild(root);
  if (page === "convert") return viewConvert(root);
  if (page === "builds" && parts[1]) return viewBuildDetail(root, parseInt(parts[1], 10));
  if (page === "builds") return viewBuilds(root);
  if (page === "images") return viewImages(root);
  if (page === "settings") {
    if (state.me.role !== "admin") {
      return renderShell(root, "build", "平台设置",
        `<div class="card pad"><div class="empty">🚫 该页面仅管理员可见</div></div>`);
    }
    return viewSettings(root);
  }
  if (page === "users") {
    if (state.me.role !== "admin") {
      return renderShell(root, "build", "用户管理",
        `<div class="card pad"><div class="empty">🚫 该页面仅管理员可见</div></div>`);
    }
    return viewUsers(root);
  }
  location.hash = "#/build";
}

window.addEventListener("hashchange", render);

(async function boot() {
  await loadBranding();
  if (state.token) {
    try { await loadMe(); } catch (_e) { /* 401 已处理，token 已清除 */ }
  }
  render();
})();
