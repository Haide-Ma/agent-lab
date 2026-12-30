/* Design Production Agent Platform — V0.3.1 desktop / LAN workbench (vanilla JS). */
(function () {
  "use strict";

  const app = document.getElementById("app");
  const header = document.getElementById("site-header");
  const toastEl = document.getElementById("toast");
  const ACTOR_KEY = "design-platform.actor";
  const state = {
    meta: null,
    actorId: localStorage.getItem(ACTOR_KEY) || "u_owner",
    project: null,
    standards: null,
    toastTimer: null,
  };

  const ROLE_LABEL = {
    project_owner: "项目负责人",
    discipline_reviewer: "专业校审",
    qty_lead: "算量负责人",
    cost_lead: "造价负责人",
    standards_admin: "标准管理员",
    admin: "平台管理员",
  };
  const STATUS_LABEL = {
    pending: "待开始",
    waiting_gate: "待人工审核",
    approved: "已批准",
    changes_requested: "需修改",
    invalidated: "已失效",
    blocked: "前置阻断",
    candidate: "候选",
    superseded: "已被替代",
    active: "进行中",
    waiting_human: "待人工审核",
    waiting_dependency: "等待依赖",
    delivered: "已交付",
    kickoff_draft: "启动卡草稿",
    draft: "草案",
    published: "已发布",
    cancelled: "已取消",
  };
  const STEP_DESC = {
    S1_DWG: "按冻结设计方案做到完整施工图深度",
    S2_QTO: "只读 G-DWG 批准施工图",
    S3_COST: "只读 G-QTO 批准工程量",
    S4_TEXT: "只读批准图/量/价 + 你的模板",
    S5_PACKAGE: "按模板打包，人工终审",
    ER_RENDER: "从批准施工图分出，不阻塞主线",
  };
  const STEP_CLASS = {
    S1_DWG: "s1",
    S2_QTO: "s2",
    S3_COST: "s3",
    S4_TEXT: "s4",
    S5_PACKAGE: "s5",
  };
  const GAP_ERROR = "施工图未达完整深度";

  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtTime(value) {
    if (!value) return "—";
    const d = new Date(value);
    if (Number.isNaN(d.getTime())) return String(value);
    return d.toLocaleString("zh-CN", {
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    });
  }

  function fmtFull(value) {
    if (!value) return "—";
    const d = new Date(value);
    if (Number.isNaN(d.getTime())) return String(value);
    return d.toLocaleString("zh-CN", { hour12: false });
  }

  function shortHash(value) {
    if (!value) return "—";
    return String(value).slice(0, 12) + "…";
  }

  function roleLabel(role) {
    return ROLE_LABEL[role] || role;
  }

  function actor() {
    return (state.meta.users || []).find((u) => u.id === state.actorId) || state.meta.users[0];
  }

  function identityLabel() {
    return state.meta.auth_required ? "演示身份" : "当前操作人";
  }

  function badge(status, override) {
    const label = override || STATUS_LABEL[status] || status;
    return `<span class="badge st-${esc(status)}">${esc(label)}</span>`;
  }

  function gateRoleHint(gateCode) {
    const roles = (state.meta.gate_roles || {})[gateCode] || [];
    return roles.map(roleLabel).join(" / ");
  }

  function effectModeLabel(mode) {
    const found = (state.meta.effect_modes || []).find((m) => m.value === mode);
    return found ? found.label : mode;
  }

  function showToast(message, type) {
    if (!toastEl) return;
    clearTimeout(state.toastTimer);
    toastEl.textContent = message;
    toastEl.className = "toast show " + (type || "success");
    state.toastTimer = setTimeout(() => {
      toastEl.className = "toast";
    }, type === "error" ? 5200 : 3300);
  }

  async function api(path, options) {
    const opts = options || {};
    const headers = { Accept: "application/json" };
    if (opts.body !== undefined) headers["Content-Type"] = "application/json";
    if (opts.actor !== false) headers["X-Actor-Id"] = state.actorId;
    const res = await fetch(path, {
      method: opts.method || "GET",
      headers,
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
    });
    let data = null;
    const contentType = res.headers.get("content-type") || "";
    if (contentType.includes("application/json")) {
      data = await res.json();
    } else {
      data = await res.text();
    }
    if (res.status === 401 && data && data.code === "auth_required") {
      window.location.replace("/login");
      const authError = new Error("登录已失效，请重新输入访问口令。");
      authError.code = "auth_required";
      authError.status = 401;
      throw authError;
    }
    if (!res.ok) {
      const error = new Error((data && data.error) || `请求失败（HTTP ${res.status}）`);
      error.code = data && data.code;
      error.status = res.status;
      throw error;
    }
    return data;
  }

  function showFatal(error) {
    app.innerHTML = `<div class="wrap"><div class="page"><div class="error-state">
      <h2>页面加载失败</h2>
      <pre>${esc(error && error.message ? error.message : String(error))}</pre>
      <p class="muted">请确认本地服务仍在运行，或返回首页重试。</p>
      <p><a class="btn primary" href="#/">返回项目工作台</a></p>
    </div></div></div>`;
  }

  // ------------------------------------------------------------------
  // Header & routing
  // ------------------------------------------------------------------
  function currentNav(route) {
    if (route.startsWith("#/standards")) return "#/standards";
    if (route.startsWith("#/projects/new")) return "#/projects/new";
    if (route.startsWith("#/about")) return "#/about";
    return "#/";
  }

  function setNavActive(route) {
    const active = currentNav(route);
    header.querySelectorAll(".topnav a").forEach((a) => {
      a.classList.toggle("active", a.getAttribute("href") === active);
    });
  }

  function renderHeader() {
    const users = state.meta.users || [];
    const authRequired = !!state.meta.auth_required;
    const options = users
      .map((u) => `<option value="${esc(u.id)}" ${u.id === state.actorId ? "selected" : ""}>${esc(u.name)} · ${esc(u.title)}</option>`)
      .join("");
    header.innerHTML = `<div class="wrap topbar-inner">
      <a class="brand" href="#/" aria-label="回到项目工作台">
        <span class="brand-mark" aria-hidden="true">
          <svg viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg">
            <rect x="8" y="6" width="16" height="20" stroke="#f7f1e4" stroke-width="1.4"/>
            <path d="M8 13H24M8 19H24M13 6V26M19 6V26" stroke="#f7f1e4" stroke-width="1.1" opacity=".8"/>
            <path d="M4 27L28 5" stroke="#e8b35b" stroke-width="1.4"/>
          </svg>
        </span>
        <span class="brand-text"><b>设计生产智能体平台</b><small>Design Production Agent Platform</small></span>
      </a>
      <span class="version-tag">V${esc(state.meta.version)} · 桌面版</span>
      <span class="topbar-spacer"></span>
      <nav class="topnav" aria-label="主要导航">
        <a href="#/">项目工作台</a>
        <a href="#/projects/new">新建项目</a>
        <a href="#/standards">标准中心</a>
        <a href="#/about">MVP 说明</a>
      </nav>
      <div class="actor-box">
        <label for="actor-select" title="${authRequired ? "访问口令只验证设备访问；演示身份仍是本地切换，不是真实账号。" : "本地演示身份切换"}">${identityLabel()}</label>
        <select id="actor-select" aria-label="${authRequired ? "切换演示身份（不是真实账号）" : "切换当前操作人"}">${options}</select>
        ${authRequired ? '<button class="btn ghost small logout-btn" type="button" id="logout-btn" title="退出当前访问会话">退出登录</button>' : ""}
      </div>
    </div>`;
    const select = header.querySelector("#actor-select");
    select.addEventListener("change", () => {
      state.actorId = select.value;
      localStorage.setItem(ACTOR_KEY, state.actorId);
      const a = actor();
      showToast(`${identityLabel()}：${a.name}（${a.title}）`, "success");
      renderRoute();
    });
    const logoutBtn = header.querySelector("#logout-btn");
    if (logoutBtn) {
      logoutBtn.addEventListener("click", async () => {
        logoutBtn.disabled = true;
        try {
          await api("/api/logout", { method: "POST", body: {}, actor: false });
        } catch (error) {
          if (error.code !== "auth_required") showToast(error.message || "退出失败", "error");
        } finally {
          window.location.replace("/login");
        }
      });
    }
  }

  async function renderRoute() {
    const route = location.hash || "#/";
    setNavActive(route);
    app.innerHTML = `<div class="loading-state">正在加载工作台…</div>`;
    try {
      if (route.startsWith("#/projects/new")) {
        renderNewProject();
      } else if (route.startsWith("#/projects/")) {
        const id = decodeURIComponent(route.slice("#/projects/".length));
        await loadProject(id);
      } else if (route.startsWith("#/standards")) {
        await loadStandards();
      } else if (route.startsWith("#/about")) {
        renderAbout();
      } else {
        await loadHome();
      }
      window.scrollTo({ top: 0, behavior: "auto" });
    } catch (error) {
      showFatal(error);
    }
  }

  // ------------------------------------------------------------------
  // Home / projects
  // ------------------------------------------------------------------
  async function loadHome() {
    const data = await api("/api/projects");
    const projects = data.projects || [];
    const cards = projects.length
      ? projects
          .map((p) => {
            const statusText = p.status === "kickoff_draft" ? "待确认启动卡" : STATUS_LABEL[p.status] || p.status;
            return `<a class="project-card" href="#/projects/${encodeURIComponent(p.id)}">
              <div class="project-card-top">
                <span class="project-code">${esc(p.code)}</span>
                ${badge(p.status, statusText)}
              </div>
              <h3>${esc(p.name)}</h3>
              <p class="desc">${esc(p.description || "尚未填写项目说明")}</p>
              <div class="project-meta">
                <span>负责人 <b>${esc(p.owner_name)}</b></span>
                <span>效果图 <b>${esc(effectModeLabel(p.effect_mode))}</b></span>
                <span>待审 <b>${esc(p.pending_gates)}</b> 个闸门</span>
              </div>
              <div class="project-card-foot">
                <span>${p.delivered_at ? "交付于 " + esc(fmtTime(p.delivered_at)) : "最近更新 " + esc(fmtTime(p.updated_at))}</span>
                <span>打开项目 →</span>
              </div>
            </a>`;
          })
          .join("")
      : `<div class="empty-state" style="grid-column:1/-1">
          <h3>还没有项目</h3>
          <p>先新建一个演示项目，拿到项目启动卡，再由项目负责人确认并启动主线。<br>不需要 CAD、Office 或 GPU；当前成果由演示适配器生成，用于验证流程。</p>
          <a class="btn primary" href="#/projects/new">新建第一个演示项目</a>
        </div>`;
    app.innerHTML = `<div class="wrap"><div class="page">
      <div class="home-intro">
        <div class="home-intro-main">
          <div class="eyebrow">V${esc(state.meta.version)} · DESKTOP / LAN WORKBENCH · DEMO ADAPTERS</div>
          <h1>从设计方案，到一份按模板交付的完整实施方案。</h1>
          <p>这里是 V0.3 总调度主线的可运行 MVP：先做完整施工图并通过 G-DWG，再做工程算量、造价、文本和打包。效果图从已批准施工图分出，可并行或单独交付。每一步都由真人审核，批准版本才交接到下一步。</p>
          <div class="page-actions">
            <a class="btn accent" href="#/projects/new">新建项目</a>
            <a class="btn" href="#/standards">标准中心</a>
            <a class="btn ghost" href="#/about">MVP 说明与边界</a>
          </div>
        </div>
        <aside class="home-intro-aside">
          <div class="eyebrow">MAINLINE · 一期实现</div>
          <h2>先有施工图，<br>再谈算量、造价和文本。</h2>
          <div class="flow-mini">
            <span>启动卡 + 方案</span><i>→</i><span class="hot">施工图完整</span><i>→</i><span>工程算量</span><i>→</i><span>造价</span><i>→</i><span>文本</span><i>→</i><span>完整包</span>
            <small>效果图：从 G-DWG 之后分出，不阻塞主线。每一步均有人工闸门，审批绑定版本哈希。</small>
          </div>
          <div style="margin-top:14px"><span class="stamp">演示适配器 · 非正式工程文件</span></div>
        </aside>
      </div>
      <div class="home-helper">
        <b>试玩方式：</b>
        <span>① 新建项目 → ② 切到<code>张工 · 项目负责人</code>确认启动卡 → ③ 审核并通过 G-DWG → ④ 按提示走过 G-QTO、G-COST、G-TEXT、G-RENDER、G-FINAL。</span>
        <span>要测试“施工图不完整”，新建时勾选一个缺项即可看到 G-DWG 阻断；或在终审选择“要求修改”测试下游版本失效。</span>
      </div>
      <div class="section-title"><h2>项目工作台</h2><span>${projects.length} 个项目 · ${identityLabel()} ${esc(actor().name)}</span></div>
      <div class="project-grid">${cards}</div>
      <div class="section-title"><h2>公司级业务线（后续入口）</h2><span>ENTRY RESERVED · NOT IMPLEMENTED IN THIS MVP</span></div>
      <div class="future-lines">
        <div class="future-line"><code>FUTURE-01</code><b>施工资料</b><span>流程、模板与模块待业务确认</span></div>
        <div class="future-line"><code>FUTURE-02</code><b>标书</b><span>技术/商务范围待确认</span></div>
        <div class="future-line"><code>FUTURE-03</code><b>水利项目设计</b><span>D-WAT 领域包与专门工具后续接入</span></div>
        <div class="future-line"><code>FUTURE-04</code><b>公路项目设计</b><span>D-HWY 领域包与专门工具后续接入</span></div>
      </div>
    </div></div>`;
  }

  // ------------------------------------------------------------------
  // New project
  // ------------------------------------------------------------------
  function renderNewProject() {
    const schema = state.meta.default_scheme || {};
    const modes = state.meta.effect_modes || [];
    const modeOptions = modes
      .map((m, idx) => `<label class="radio-option"><input type="radio" name="effect_mode" value="${esc(m.value)}" ${idx === 0 ? "checked" : ""}><span><b>${esc(m.label)}</b><small>${
        m.value === "parallel_in_package"
          ? "主线算量、造价、文本不等待；打包阶段等待 G-RENDER 通过后纳入成果包。"
          : m.value === "separate_deliverable"
            ? "效果图单独交付；主线成果包不包含效果图，可独立审核。"
            : "不启动效果图；最终包 manifest 记录 skipped。"
      }</small></span></label>`)
      .join("");
    const gapOptions = (state.meta.gap_options || [])
      .map((g) => `<label class="checkbox"><input type="checkbox" name="gaps" value="${esc(g)}"><span>${esc(g)}</span></label>`)
      .join("");
    const protectedChips = (state.meta.protected_elements || [])
      .map((e) => `<span class="chip locked">${esc(e.label)} <code>${esc(e.key)}</code></span>`)
      .join("");
    app.innerHTML = `<div class="wrap"><div class="page">
      <a class="back-link" href="#/">← 返回项目工作台</a>
      <div class="page-head">
        <div>
          <div class="eyebrow">New project · kickoff draft</div>
          <h1>新建项目与启动卡</h1>
          <p class="lede">先登记设计方案和交付边界，生成启动卡草稿；创建后由<strong>项目负责人</strong>确认启动卡，才会启动主线。当前是演示适配器，表单里的设计方案参数用于生成演示成果；正式项目会接入方案文件与真实出图。</p>
        </div>
      </div>
      <div class="notice gold" style="margin-bottom:14px"><b>模板边界：</b>真实实施方案模板尚未提供，但必须先填写模板引用/占位版本。当前文本演示稿不把章节结构写成公司标准。</div>
      <form id="new-project-form" class="form-panel">
        <div class="form-section">
          <h3>项目与启动卡 <span>scope &amp; ownership</span></h3>
          <div class="form-grid">
            <div class="field"><label for="p-name">项目名称 *</label><input id="p-name" name="name" type="text" required value="滨河示范楼（演示）"></div>
            <div class="field"><label for="p-desc">项目说明</label><input id="p-desc" name="description" type="text" value="V0.3.1 桌面 / 内网首轮试点"></div>
            <div class="field full"><label for="p-scope">工作范围 / 启动卡范围说明</label><textarea id="p-scope" name="scope" rows="2">从冻结设计方案完成施工图、工程算量、造价、文本和成果打包，最终形成按用户模板交付的完整实施方案（演示）。</textarea></div>
            <div class="field full"><label for="p-template">实施方案模板引用 *</label><input id="p-template" name="template_ref" type="text" required value="实施方案模板（待提供）"><span class="hint">章节、字段、版式后续提供；这里记录版本/占位引用，不预写死模板结构。</span></div>
          </div>
        </div>
        <div class="form-section">
          <h3>冻结设计方案 <span>design scheme · input</span></h3>
          <div class="form-grid three">
            <div class="field"><label for="s-name">设计方案名称 *</label><input id="s-name" name="scheme_name" type="text" required value="${esc(schema.scheme_name || "")}"></div>
            <div class="field"><label for="s-org">设计团队</label><input id="s-org" name="design_org" type="text" value="${esc(schema.design_org || "演示设计团队")}"></div>
            <div class="field"><label for="s-structure">结构形式</label><input id="s-structure" name="structure_type" type="text" value="${esc(schema.structure_type || "框架结构")}"></div>
            <div class="field"><label for="s-floors">地上层数 *</label><input id="s-floors" name="floors" type="number" min="1" max="200" step="1" required value="${esc(schema.floors || 6)}"></div>
            <div class="field"><label for="s-footprint">基底面积（m²）*</label><input id="s-footprint" name="footprint_area" type="number" min="1" step="0.01" required value="${esc(schema.footprint_area || 1260)}"></div>
            <div class="field"><label for="s-gfa">总建筑面积（m²）*</label><input id="s-gfa" name="gfa" type="number" min="1" step="0.01" required value="${esc(schema.gfa || 7560)}"></div>
            <div class="field full"><label for="s-summary">方案说明</label><textarea id="s-summary" name="scheme_summary" rows="2">${esc(schema.scheme_summary || "")}</textarea></div>
          </div>
          <div class="check-strip"><b>受保护要素 · 冻结不可改：</b>${protectedChips}</div>
        </div>
        <div class="form-section">
          <h3>效果图交付模式 <span>parallel branch</span></h3>
          <div class="radio-row">${modeOptions}</div>
        </div>
        <div class="form-section">
          <h3>演示测试场景 <span>optional · for testing gates</span></h3>
          <p class="hint" style="margin:0 0 9px">正常不勾选，施工图会按演示清单“完整”生成。勾选缺口后，首次启动会被 G-DWG 前置校验阻断，算量任务不会创建；项目页可演示补齐缺口后重新送审。</p>
          <div class="check-grid">${gapOptions}</div>
        </div>
        <div class="form-actions">
          <div class="hint">创建后生成启动卡草稿；确认启动卡需要项目负责人。创建人若不是项目负责人，项目负责人会记为“张工”。</div>
          <div class="buttons">
            <a class="btn ghost" href="#/">取消</a>
            <button class="btn accent" type="submit" id="create-project-btn">创建项目并生成启动卡</button>
          </div>
        </div>
      </form>
    </div></div>`;

    const form = document.getElementById("new-project-form");
    const submitBtn = document.getElementById("create-project-btn");
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const fd = new FormData(form);
      const payload = {
        name: String(fd.get("name") || "").trim(),
        description: String(fd.get("description") || "").trim(),
        scope: String(fd.get("scope") || "").trim(),
        template_ref: String(fd.get("template_ref") || "").trim(),
        effect_mode: String(fd.get("effect_mode") || "parallel_in_package"),
        scheme: {
          scheme_name: String(fd.get("scheme_name") || "").trim(),
          design_org: String(fd.get("design_org") || "").trim(),
          scheme_summary: String(fd.get("scheme_summary") || "").trim(),
          structure_type: String(fd.get("structure_type") || "").trim(),
          floors: Number(fd.get("floors")),
          footprint_area: Number(fd.get("footprint_area")),
          gfa: Number(fd.get("gfa")),
          gaps: fd.getAll("gaps").map(String),
        },
      };
      if (!payload.name) return showToast("请填写项目名称。", "error");
      if (!payload.template_ref) return showToast("请填写模板引用（可先写“待提供”）。", "error");
      submitBtn.disabled = true;
      submitBtn.textContent = "创建中…";
      try {
        const detail = await api("/api/projects", { method: "POST", body: payload });
        showToast("项目已创建，启动卡等待项目负责人确认。", "success");
        location.hash = `#/projects/${encodeURIComponent(detail.project.id)}`;
      } catch (error) {
        showToast(error.message, "error");
        submitBtn.disabled = false;
        submitBtn.textContent = "创建项目并生成启动卡";
      }
    });
  }

  // ------------------------------------------------------------------
  // Project detail
  // ------------------------------------------------------------------
  async function loadProject(id) {
    const data = await api(`/api/projects/${encodeURIComponent(id)}`);
    state.project = data;
    renderProjectView(data);
  }

  function actionForStep(step) {
    if (!step) return false;
    return (step.status === "waiting_gate" && step.pending_gate) || step.status === "changes_requested" || step.status === "blocked";
  }

  function stepStatusText(step) {
    if (!step) return "未到达";
    if (step.status === "waiting_gate") return "待人工审核";
    if (step.status === "blocked") return "G-DWG 前置阻断";
    return STATUS_LABEL[step.status] || step.status;
  }

  function renderPipeline(data) {
    const byKey = {};
    (data.steps || []).forEach((s) => (byKey[s.step_key] = s));
    const mainline = (state.meta.mainline || []).map((m) => {
      const step = byKey[m.step_key];
      const cls = ["pipe-step", STEP_CLASS[m.step_key] || "", step ? "" : "placeholder", actionForStep(step) ? "current" : ""].join(" ").trim();
      let pStatus = "未到达";
      let pClass = "wait";
      if (step) {
        pStatus = stepStatusText(step);
        pClass = step.status === "approved" ? "ok" : (step.status === "changes_requested" || step.status === "blocked") ? "bad" : "wait";
      }
      const foot = step
        ? `v${esc(step.attempt_no)} · ${esc(step.gate_code)}${step.status === "waiting_gate" ? " 待审" : ""}`
        : "等待前置批准";
      return `<div class="${cls}">
        <div class="p-top"><span class="p-code">${esc(m.step_key.split("_")[0])} · ${esc(step ? step.title.replace(/^S\d\s*/, "") : (m.title || "").replace(/^S\d\s*/, ""))}</span><span class="p-status ${pClass}">${esc(pStatus)}</span></div>
        <h3>${esc((m.title || "").replace(/^S\d\s*/, ""))}</h3>
        <p>${esc(STEP_DESC[m.step_key] || "")}</p>
        <div class="p-foot"><b>${foot}</b></div>
      </div>`;
    }).join("");

    const mode = data.kickoff.effect_mode;
    const effectStep = byKey["ER_RENDER"];
    let effectHtml = "";
    if (mode === "disabled") {
      effectHtml = `<span class="ep-label">Effect branch</span><span class="ep-chip">不启用</span><span class="ep-note">按启动卡未启用；最终成果包会显式记录 skipped，不伪装已生成。</span>`;
    } else if (!effectStep) {
      effectHtml = `<span class="ep-label">Effect branch</span><span class="ep-chip">${esc(effectModeLabel(mode))}</span><span class="ep-chip wait">等待 G-DWG</span><span class="ep-note">从已批准施工图分出；不阻塞主线算量、造价、文本。</span>`;
    } else {
      const pStatus = effectStep.status === "approved" ? "已批准" : effectStep.status === "waiting_gate" ? "待 G-RENDER 审核" : effectStep.status === "invalidated" ? "已失效，等待重新生成" : effectStep.status === "changes_requested" ? "需修改" : STATUS_LABEL[effectStep.status] || effectStep.status;
      const cls = effectStep.status === "approved" ? "ok" : (effectStep.status === "changes_requested" || effectStep.status === "blocked") ? "bad" : "wait";
      effectHtml = `<span class="ep-label">Effect branch</span><span class="ep-chip">${esc(effectModeLabel(mode))}</span><span class="ep-chip ${cls}">v${esc(effectStep.attempt_no)} · ${esc(pStatus)}</span><span class="ep-note">只从 G-DWG 已批准施工图/冻结场景出发；${mode === "parallel_in_package" ? "并行制作，打包时等待 G-RENDER 通过后入包。" : "单独交付，不并入主线成果包。"}</span>`;
    }

    return `<section class="pipeline-panel" aria-label="总调度主线">
      <div class="pipeline-head"><h2>总调度主线</h2><span>START CARD → DRAWINGS → QTO → COST → TEXT → PACKAGE</span></div>
      <div class="pipe-grid">${mainline}</div>
      <div class="effect-pipe">${effectHtml}</div>
    </section>`;
  }

  function renderCandidate(art) {
    if (!art) return "";
    return `<div class="candidate-box">
      <div class="cand-top"><b>候选成果 v${esc(art.version)} · ${esc(art.file_name)}</b>${badge(art.status)}</div>
      <p>${esc(art.summary)}</p>
      <div class="cand-meta"><span>SHA-256 ${esc(shortHash(art.sha256))}</span><span>${esc(art.produced_by)}</span><a href="${esc(art.download_url)}" target="_blank" rel="noopener">下载候选成果</a></div>
    </div>`;
  }

  function renderReviews(step) {
    if (!step || step.step_key !== "S1_DWG" || !step.reviews || !step.reviews.length) return "";
    const cards = step.reviews.map((r) => {
      const fail = r.verdict !== "pass";
      const findings = (r.findings || [])
        .map((f) => `<p class="finding"><b>${f.severity === "blocker" ? "阻断：" : ""}</b>${esc(f.title)}<br>${esc(f.detail)}</p>`)
        .join("");
      return `<div class="review-card ${fail ? "fail" : ""}">
        <div class="review-top"><b>${esc(r.discipline)} · ${esc(r.expert_name)}</b><code>${esc(r.expert_code)}</code></div>
        <p>${badge(fail ? "changes_requested" : "approved", fail ? "需补图" : "演示校核通过")} ${esc(r.summary)}</p>
        ${findings}
      </div>`;
    }).join("");
    return `<div class="gate-box">
      <div class="gate-title"><span><code>专业评审 panel · 演示规则校核</code>　不是正式专家意见，不替代人工签审</span><span>${step.reviews.length} 位专家</span></div>
      <div class="review-grid">${cards}</div>
    </div>`;
  }

  function renderGateAction(data, step) {
    const gate = step.pending_gate;
    const art = step.artifact;
    const pid = data.project.id;
    const isFinal = gate.gate_code === "G-FINAL";
    const targetOptions = ["S1_DWG", "S2_QTO", "S3_COST", "S4_TEXT"]
      .map((key) => {
        const m = (state.meta.mainline || []).find((x) => x.step_key === key);
        return `<option value="${key}">${esc(m ? m.title : key)}</option>`;
      })
      .join("");
    const targetField = isFinal
      ? `<div class="target-field"><label for="target-${esc(gate.id)}">若“要求修改”，回退到</label><select id="target-${esc(gate.id)}">${targetOptions}</select></div>`
      : "";
    return `<div class="action-card waiting" data-gate-card="${esc(gate.id)}" data-step-id="${esc(step.id)}">
      <div class="action-head">
        <div><span class="kicker">${esc(step.branch === "effect" ? "EFFECT BRANCH · GATE" : "MAINLINE · GATE")}</span><h3>${esc(step.title)} · 等待人工审核</h3></div>
        <div class="right">${badge("waiting_gate", "待人工审核")}<span class="inline-code">${esc(gate.gate_code)}</span></div>
      </div>
      <div class="action-body">
        <p>${esc(step.gate_code === "G-FINAL" ? "请确认整包内容、批准链、manifest、哈希和效果图纳入/跳过项。未通过前不发布。" : "请审核候选成果。通过后将生成下一步候选；要求修改则退回当前步骤，旧候选保留但需要重新生成。")}</p>
      </div>
      ${renderCandidate(art)}
      ${renderReviews(step)}
      <div class="gate-form">
        <label for="comment-${esc(gate.id)}">审核意见（“要求修改”时必填）</label>
        <textarea id="comment-${esc(gate.id)}" placeholder="${isFinal ? "例如：造价成果需重新计量，回退到工程算量；或说明通过依据…" : "说明通过/修改的依据，例如：施工图深度清单已核对…"}"></textarea>
        <div class="form-row">
          ${targetField}
          <div class="buttons">
            <button class="btn accent" type="button" data-gate-action="approve">${isFinal ? "通过并发布" : (step.branch === "effect" && data.kickoff.effect_mode === "separate_deliverable" ? "通过并单独交付" : "通过并继续")}</button>
            <button class="btn danger-ghost" type="button" data-gate-action="changes_requested">要求修改</button>
          </div>
        </div>
      </div>
      <div class="action-foot">审批角色要求：${esc(gateRoleHint(gate.gate_code))}；${identityLabel()}：${esc(actor().name)}（${esc(actor().title)}）。审批会绑定该候选版本 SHA-256；对象变化后旧签批失效。</div>
    </div>`;
  }

  function renderRegenerateAction(data, step) {
    const isBlocked = step.status === "blocked";
    const oldArt = step.artifact;
    const reason = step.blocked_reason || (step.last_gate && step.last_gate.comment) || "等待按审核意见修改。";
    return `<div class="action-card ${isBlocked ? "blocked" : "changes"}" data-regenerate-card="${esc(step.id)}">
      <div class="action-head">
        <div><span class="kicker">${isBlocked ? "HARD GATE · PRECONDITION BLOCKED" : "REWORK REQUESTED"}</span><h3>${esc(step.title)} · ${isBlocked ? "未达到施工图完整性前置，暂不能送审" : "需要按审核意见重新生成"}</h3></div>
        <div class="right">${badge(step.status)}<span class="inline-code">${esc(step.gate_code || "")}</span></div>
      </div>
      <div class="action-body"><p><strong>${isBlocked ? "阻断原因：" : "上轮意见："}</strong>${esc(reason)}</p></div>
      ${oldArt ? renderCandidate(oldArt) : ""}
      ${isBlocked ? `<div class="notice red">施工图未达到完整深度，总调度<strong>没有创建</strong> S2 工程算量、S3 造价、S4 文本任务。现实中应补充/修改施工图再重新送审；本 MVP 用下方按钮演示“补齐缺口后重新送审”。</div>` : `<div class="notice">重新生成会创建新的候选版本；旧候选与旧审批保留在记录中，但不再作为当前候选。</div>`}
      <div class="form-row" style="margin-top:12px">
        <div class="buttons">
          <button class="btn ${isBlocked ? "teal" : "accent"}" type="button" data-regenerate-step="${esc(step.id)}">${isBlocked ? "演示：补齐缺口并重新送审" : "按意见重新生成候选（新版本）"}</button>
        </div>
      </div>
      <div class="action-foot">此操作需要对应审核角色：${esc(gateRoleHint(step.gate_code || "G-DWG"))}；${identityLabel()}：${esc(actor().name)}。</div>
    </div>`;
  }

  function renderDelivered(data) {
    const step = (data.steps || []).find((s) => s.step_key === "S5_PACKAGE" && s.status === "approved");
    if (!step || !step.artifact) return "";
    const art = step.artifact;
    const manifest = (art.data || {});
    const effect = manifest.effect || {};
    return `<div class="delivered-box">
      <span class="d-kicker">G-FINAL APPROVED · DELIVERED</span>
      <h3>完整实施方案包已发布（演示包）</h3>
      <p>最终包只包含已批准的主线成果；模板引用为 <code>${esc(data.kickoff.template_ref)}</code>（真实模板待提供）。效果图：${esc(effectModeLabel(effect.mode || data.kickoff.effect_mode))} · ${esc(effect.inclusion || "")}。所有签批、版本与文件哈希都保留在审批与成果记录里。</p>
      <div class="page-actions"><a class="btn teal" href="${esc(art.download_url)}" target="_blank" rel="noopener">下载完整实施方案包 v${esc(art.version)}</a><span class="muted" style="font-size:11px">${esc(art.file_name)}</span></div>
    </div>`;
  }

  function renderArtifacts(data) {
    const artifacts = (data.artifacts || []).slice().reverse();
    if (!artifacts.length) return `<div class="empty-state"><h3>暂无成果</h3><p>确认启动卡并生成第一步候选后，成果记录会出现在这里。</p></div>`;
    return `<div class="artifact-list">${artifacts.map((a) => {
      const step = (data.steps || []).find((s) => s.step_key === a.step_key);
      return `<div class="artifact-row">
        <div class="a-step">${esc(a.step_key.split("_")[0])} · ${esc(a.branch === "effect" ? "分支" : "主线")}</div>
        <div class="a-main"><b>${esc(step ? step.title : a.step_key)} · v${esc(a.version)} ${badge(a.status)}</b><p>${esc(a.summary)}</p></div>
        <div class="a-side"><span class="fname">${esc(a.file_name)}</span><a href="${esc(a.download_url)}" target="_blank" rel="noopener">下载</a></div>
      </div>`;
    }).join("")}</div>`;
  }

  function renderEvents(data) {
    const events = (data.events || []).slice().reverse().slice(0, 28);
    if (!events.length) return `<p class="muted">暂无记录。</p>`;
    return `<div class="timeline">${events.map((e) => `<div class="timeline-item">
      <time>${esc(fmtTime(e.created_at))}</time>
      <div><b>${esc(e.message)}</b><small><span class="who">${esc(e.actor_name || "系统")}</span> · ${esc(e.event_type)}</small></div>
    </div>`).join("")}</div>`;
  }

  function renderKickoffFold(data) {
    const k = data.kickoff;
    const s = k.scheme || {};
    const chips = (k.protected_elements || []).map((e) => `<span class="chip locked">${esc(e.label || e.key)}</span>`).join("");
    return `<details class="fold">
      <summary>启动卡、冻结设计方案与受保护要素</summary>
      <div class="fold-body">
        <div class="kv-grid">
          <div class="kv"><dt>方案名称</dt><dd>${esc(s.scheme_name || "—")}</dd></div>
          <div class="kv"><dt>设计团队</dt><dd>${esc(s.design_org || "—")}</dd></div>
          <div class="kv"><dt>层数 / 结构</dt><dd>${esc(s.floors)} 层 · ${esc(s.structure_type || "—")}</dd></div>
          <div class="kv"><dt>基底面积</dt><dd>${esc(s.footprint_area)} m²</dd></div>
          <div class="kv"><dt>总建筑面积</dt><dd>${esc(s.gfa)} m²</dd></div>
          <div class="kv"><dt>启动卡状态 / 哈希</dt><dd>${esc(k.status)}${k.content_hash ? " · " + esc(shortHash(k.content_hash)) : ""}</dd></div>
          <div class="kv"><dt>模板引用</dt><dd>${esc(k.template_ref)}</dd></div>
          <div class="kv"><dt>效果图模式</dt><dd>${esc(k.effect_mode_label)}</dd></div>
          <div class="kv"><dt>确认人 / 时间</dt><dd>${esc(k.confirmed_by || "待确认")} · ${k.confirmed_at ? esc(fmtFull(k.confirmed_at)) : "—"}</dd></div>
        </div>
        <div style="margin-top:10px"><p style="margin:0 0 6px;font-size:11.5px"><b>方案说明：</b>${esc(s.scheme_summary || "—")}</p><p style="margin:0 0 6px;font-size:11.5px"><b>工作范围：</b>${esc(k.scope)}</p><div class="chips">${chips}</div></div>
      </div>
    </details>`;
  }

  function renderProjectView(data) {
    const p = data.project;
    const actions = [];
    const startAvailable = !data.run;
    if (startAvailable) actions.push("start");
    (data.steps || []).forEach((s) => {
      if (s.status === "waiting_gate" && s.pending_gate) actions.push(renderGateAction(data, s));
      else if (s.status === "changes_requested" || s.status === "blocked") actions.push(renderRegenerateAction(data, s));
    });
    let actionArea = "";
    if (startAvailable) {
      actionArea = `<div class="action-card start">
        <div class="action-head"><div><span class="kicker">KICKOFF · HUMAN CONFIRMATION</span><h3>启动卡草稿已生成，等待项目负责人确认</h3></div><div class="right">${badge("kickoff_draft")}</div></div>
        <div class="action-body"><p>确认启动卡即冻结工作范围、模板引用、设计方案和受保护要素，然后由总调度启动 <strong>S1 施工图设计</strong>。${identityLabel()}：<strong>${esc(actor().name)}（${esc(actor().title)}）</strong>；需要角色：项目负责人。</p></div>
        <div class="check-strip"><b>提示：</b>如果当前不是项目负责人，请在页头切换为“张工 · 项目负责人”。</div>
        <div class="form-row" style="margin-top:12px"><div class="buttons"><button class="btn accent" type="button" data-start-project>确认启动卡并开始主线</button></div></div>
      </div>`;
    }
    const actionCards = actions.filter((a) => a !== "start").join("");
    const delivered = data.run && data.run.status === "delivered" ? renderDelivered(data) : "";
    let waitingNote = "";
    if (data.run && data.run.status === "waiting_dependency" && !data.steps.some((s) => s.status === "waiting_gate" && s.pending_gate)) {
      waitingNote = `<div class="notice blue" style="margin-top:14px"><b>等待依赖：</b>主线的施工图、工程算量、造价和文本均已批准；按启动卡效果图为并行入包，正在等待 G-RENDER 通过后打包。算量、造价、文本没有被效果图阻塞。</div>`;
    }
    const noAction = data.run && !actions.length && !delivered && !waitingNote ? `<div class="notice" style="margin-top:14px">当前没有待人工处理事项。下次操作会由流程推进或刷新状态后出现。</div>` : "";
    app.innerHTML = `<div class="wrap"><div class="page">
      <a class="back-link" href="#/">← 返回项目工作台</a>
      <div class="project-head">
        <div>
          <h1>${esc(p.name)}</h1>
          <div class="subline"><code>${esc(p.code)}</code>${badge(p.status)}<span>负责人 ${esc(data.owner_name)}</span><span>效果图 ${esc(data.kickoff.effect_mode_label)}</span><span>模板 <code>${esc(data.kickoff.template_ref)}</code></span></div>
        </div>
        <div class="project-head-actions"><button class="btn ghost small" type="button" id="refresh-project">刷新状态</button></div>
      </div>
      <div class="demo-banner"><b>演示包：</b>当前施工图、算量、造价、文本与效果图由离线演示适配器生成；它们用于验证 V0.3 总调度主线、人工闸门、版本与交接，<strong>不是正式工程文件</strong>。真实模板、定额/价格期、CAD 与模型尚未接入。</div>
      ${renderPipeline(data)}
      ${waitingNote}
      ${delivered}
      <div class="action-zone">${startAvailable ? actionArea : actionCards}${noAction}</div>
      <div class="lower-grid">
        <section class="panel soft"><div class="panel-title"><div><span class="kicker">Artifacts · 版本与下载</span><h3>成果记录</h3></div><span class="mono muted" style="font-size:9px">${data.artifacts ? data.artifacts.length : 0} 个版本</span></div>${renderArtifacts(data)}</section>
        <section class="panel soft"><div class="panel-title"><div><span class="kicker">Audit trail · 台账</span><h3>操作与审批记录</h3></div><span class="mono muted" style="font-size:9px">NEWEST FIRST</span></div>${renderEvents(data)}</section>
      </div>
      ${renderKickoffFold(data)}
    </div></div>`;
    const refresh = document.getElementById("refresh-project");
    if (refresh) refresh.addEventListener("click", () => loadProject(p.id).catch(showFatal));
    bindProjectActions(data);
  }

  function setBusy(container, busy) {
    container.querySelectorAll("button").forEach((btn) => {
      btn.disabled = busy;
    });
  }

  function bindProjectActions(data) {
    const pid = data.project.id;
    const startBtn = document.querySelector("[data-start-project]");
    if (startBtn) {
      startBtn.addEventListener("click", async () => {
        startBtn.disabled = true;
        startBtn.textContent = "正在启动…";
        try {
          const res = await api(`/api/projects/${encodeURIComponent(pid)}/start`, { method: "POST", body: {} });
          state.project = res;
          renderProjectView(res);
          showToast("启动卡已确认，S1 施工图候选已生成，等待 G-DWG 审核。", "success");
        } catch (error) {
          showToast(error.message, "error");
          startBtn.disabled = false;
          startBtn.textContent = "确认启动卡并开始主线";
        }
      });
    }

    document.querySelectorAll("[data-gate-card]").forEach((card) => {
      const gateId = card.getAttribute("data-gate-card");
      const stepId = card.getAttribute("data-step-id");
      card.querySelectorAll("[data-gate-action]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const decision = btn.getAttribute("data-gate-action");
          const commentEl = card.querySelector("textarea");
          const targetEl = card.querySelector("select");
          const comment = commentEl ? commentEl.value.trim() : "";
          const targetStep = targetEl ? targetEl.value : null;
          if (decision === "changes_requested" && !comment) {
            showToast("要求修改时必须填写审核意见。", "error");
            if (commentEl) commentEl.focus();
            return;
          }
          setBusy(card, true);
          try {
            const res = await api(`/api/projects/${encodeURIComponent(pid)}/gates/${encodeURIComponent(gateId)}/decision`, {
              method: "POST",
              body: { decision, comment, target_step: targetStep },
            });
            state.project = res;
            renderProjectView(res);
            showToast(decision === "approve" ? "审批已通过，流程按规则推进。" : "已要求修改，当前步骤需重新生成候选。", "success");
          } catch (error) {
            setBusy(card, false);
            showToast(error.message, "error");
          }
        });
      });
    });

    document.querySelectorAll("[data-regenerate-step]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const stepId = btn.getAttribute("data-regenerate-step");
        const card = btn.closest("[data-regenerate-card]") || btn.closest(".action-card");
        if (card) setBusy(card, true);
        try {
          const res = await api(`/api/projects/${encodeURIComponent(pid)}/steps/${encodeURIComponent(stepId)}/regenerate`, { method: "POST", body: {} });
          state.project = res;
          renderProjectView(res);
          showToast("已生成新的候选版本，请重新审核。", "success");
        } catch (error) {
          if (card) setBusy(card, false);
          showToast(error.message, "error");
        }
      });
    });
  }

  // ------------------------------------------------------------------
  // Standards centre
  // ------------------------------------------------------------------
  async function loadStandards() {
    const data = await api("/api/standards");
    state.standards = data.standards || [];
    renderStandardsView();
  }

  function renderStandardsView() {
    const items = state.standards || [];
    const cards = items.length
      ? items.map((s) => {
          const canPublish = s.status === "draft";
          return `<article class="std-card ${esc(s.status)}">
            <div class="std-top"><span class="std-code">${esc(s.code)} · ${esc(s.version)}</span>${badge(s.status)}</div>
            <h3>${esc(s.title)}</h3>
            <div class="std-meta"><span>类别 ${esc(s.category)}</span><span>创建 ${esc(s.created_by_name || "—")}</span><span>${s.published_at ? "发布 " + esc(fmtTime(s.published_at)) : "尚未发布"}</span></div>
            <p class="std-body">${esc(s.content_md || "")}</p>
            <div class="std-foot"><span>${s.effective_date ? "生效 " + esc(s.effective_date) : "草案，不生效"}${s.published_by_name ? " · 发布人 " + esc(s.published_by_name) : ""}</span><div class="btns">${canPublish ? `<button class="btn teal small" type="button" data-publish-standard="${esc(s.id)}">发布（需标准管理员）</button>` : ""}</div></div>
          </article>`;
        }).join("")
      : `<div class="empty-state" style="grid-column:1/-1"><h3>暂无标准</h3><p>可由页面下方提交第一条草案。</p></div>`;
    const categories = ["图纸深度清单", "算量规则", "计价口径", "评审清单", "实施方案模板", "审查要点", "企业标准", "其他"];
    app.innerHTML = `<div class="wrap"><div class="page">
      <div class="page-head">
        <div><div class="eyebrow">Standards &amp; templates centre</div><h1>标准与模板中心</h1><p class="lede">把项目里的问题沉淀成可版本化的公司规则。任何操作人可提交草案；只有<strong>标准管理员</strong>可以发布。发布新版本后，同一编号的旧发布版自动变为“已被替代”。当前仍为单机 MVP，发布生效范围只体现在后续项目的演示成果引用版本中。</p></div>
        <div class="page-actions"><a class="btn primary" href="#/">返回项目工作台</a></div>
      </div>
      <div class="notice gold" style="margin-bottom:14px"><b>模板边界：</b>“实施方案模板（待提供）”保持草案状态。真实模板需要你提供章节、字段、版式、签字页和文件格式后，再由标准管理员发布；MVP 不会自行编造模板标准。</div>
      <div class="std-grid">${cards}</div>
      <div class="section-title"><h2>提交新草案</h2><span>DRAFT → PUBLISH → SUPERSEDES OLD VERSION</span></div>
      <form id="new-standard-form" class="form-panel">
        <div class="form-grid three">
          <div class="field"><label for="std-code">标准/模板编号 *</label><input id="std-code" name="code" type="text" placeholder="例如 STD-DWG-DEPTH" required></div>
          <div class="field"><label for="std-title">标题 *</label><input id="std-title" name="title" type="text" placeholder="例如 施工图深度清单" required></div>
          <div class="field"><label for="std-version">版本 *</label><input id="std-version" name="version" type="text" value="v0.1-draft" required></div>
          <div class="field"><label for="std-category">类别</label><select id="std-category" name="category">${categories.map((c) => `<option>${esc(c)}</option>`).join("")}</select></div>
          <div class="field full" style="grid-column:2 / -1"><label for="std-content">内容摘要 / 规则正文（MVP 纯文本）</label><textarea id="std-content" name="content_md" rows="3" placeholder="写清适用范围、规则要点、版本变化…" required></textarea></div>
        </div>
        <div class="form-actions"><div class="hint">提交后状态为“草案”，不立即生效。${identityLabel()}：${esc(actor().name)}（${esc(actor().title)}）。</div><div class="buttons"><button class="btn primary" type="submit">提交草案</button></div></div>
      </form>
    </div></div>`;

    document.querySelectorAll("[data-publish-standard]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const sid = btn.getAttribute("data-publish-standard");
        btn.disabled = true;
        btn.textContent = "发布中…";
        try {
          await api(`/api/standards/${encodeURIComponent(sid)}/publish`, { method: "POST", body: {} });
          const data = await api("/api/standards");
          state.standards = data.standards || [];
          renderStandardsView();
          showToast("标准/模板已发布；旧发布版本已被替代。", "success");
        } catch (error) {
          btn.disabled = false;
          btn.textContent = "发布（需标准管理员）";
          showToast(error.message, "error");
        }
      });
    });

    const form = document.getElementById("new-standard-form");
    if (form) {
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const fd = new FormData(form);
        const submit = form.querySelector("button[type=submit]");
        submit.disabled = true;
        try {
          await api("/api/standards", {
            method: "POST",
            body: {
              code: String(fd.get("code") || "").trim(),
              title: String(fd.get("title") || "").trim(),
              category: String(fd.get("category") || "其他"),
              version: String(fd.get("version") || "").trim(),
              content_md: String(fd.get("content_md") || "").trim(),
            },
          });
          const data = await api("/api/standards");
          state.standards = data.standards || [];
          renderStandardsView();
          showToast("草案已提交，等待标准管理员发布。", "success");
        } catch (error) {
          submit.disabled = false;
          showToast(error.message, "error");
        }
      });
    }
  }

  // ------------------------------------------------------------------
  // About
  // ------------------------------------------------------------------
  function renderAbout() {
    app.innerHTML = `<div class="wrap"><div class="page">
      <div class="page-head"><div><div class="eyebrow">About this MVP</div><h1>V${esc(state.meta.version)} · 桌面 / 内网可运行版本</h1><p class="lede">这是 V0.3 总调度主线的可运行实现。它把“先完整施工图，再算量、造价、文本、打包”的顺序、人工闸门、效果图分支和版本失效做成状态机，并增加了桌面启动器与内网访问口令；当前专业成果仍由<strong>离线演示适配器</strong>生成。</p></div><div class="page-actions"><a class="btn primary" href="#/">回到项目工作台</a></div></div>
      <div class="about-grid">
        <section class="about-panel">
          <div class="about-stamp">MVP · DEMO ADAPTERS · NOT PRODUCTION</div>
          <h2>已经实现</h2>
          <ul>
            <li>项目登记、启动卡草稿/确认、设计方案与受保护要素冻结。</li>
            <li>总调度主线：S1 施工图设计 → G-DWG → S2 工程算量 → G-QTO → S3 造价 → G-COST → S4 文本 → G-TEXT → S5 成果打包 → G-FINAL。</li>
            <li>G-DWG 硬门槛：施工图缺项阻断，不创建算量/造价/文本任务；可在项目页演示补齐缺口后重新送审。</li>
            <li>效果图分支：并行入包、单独交付、不启用三种模式；不阻塞主线；打包按启动卡处理入包或跳过。</li>
            <li>人工闸门角色校验、审批绑定版本 SHA-256、闸门被重复处理保护。</li>
            <li>修改/返工产生新候选版本；终审可回退到 S1–S4，上游版本与签批失效后必须重新过门。</li>
            <li>成果版本、下载、manifest/哈希；评审 panel 的演示规则校核记录；操作审计。</li>
            <li>标准中心：草案提交、标准管理员发布、旧发布版自动替代。</li>
            <li>桌面前台：独立 Windows EXE 和启动器；本机模式只绑定 127.0.0.1、免口令；内网共享强制口令登录，可退出登录、更换口令。</li>
          </ul>
          <h2 style="margin-top:20px">尚未实现 / 明确边界</h2>
          <ul>
            <li><strong>不生成正式施工图/工程量/造价/实施方案。</strong>现有成果是演示数据，不能用于报审、施工、计价或结算。</li>
            <li>未接入 DeepSeek/其他模型、CAD/天正 MCP、Blender、Office/WPS 转换或真实定额/价格库；不调用外部网络。</li>
            <li>没有方案文件上传与解析；新建项目用表单填写方案关键参数。真实模板/正式定额/价格期待你后续提供。</li>
            <li>单机 SQLite、单进程锁；尚未做多租户/高并发/高可用/备份恢复。内网共享只有访问口令，不是独立账号、SSO 或 MFA；不能把端口直接暴露到公网，外网必须经 VPN 或 HTTPS 反向代理。</li>
            <li>操作人是页头切换的<strong>本地演示身份</strong>，不是安全登录；审批角色校验能演示职责分离，但不能当作真实电子签章/身份认证。</li>
            <li>后续业务线（施工资料、标书、水利项目设计、公路项目设计）只保留入口与规划，未实现。</li>
          </ul>
        </section>
        <section class="about-panel">
          <h2>怎么试</h2>
          <div class="about-steps">
            <div class="about-step"><b>建项目</b>：点“新建项目”，先保留默认演示设计方案，选择效果图模式，提交后生成启动卡草稿。</div>
            <div class="about-step"><b>确认启动卡</b>：切到“张工 · 项目负责人”，点“确认启动卡并开始主线”，生成 S1 候选并停在 G-DWG。</div>
            <div class="about-step"><b>走主线</b>：切到合适审核人，分别通过 G-DWG、G-QTO、G-COST、G-TEXT；同时可在效果图分支通过或不通过 G-RENDER，观察是否阻塞主线/打包。</div>
            <div class="about-step"><b>试缺图阻断</b>：新建一个项目时勾选“结构计算书缺失”等缺口；启动后会被 G-DWG 前置阻断，算量不启动；点“演示：补齐缺口并重新送审”观察新版本与 6 位评审结果。</div>
            <div class="about-step"><b>试返工</b>：在 G-QTO 或 G-FINAL 填意见并点“要求修改”；中间闸门会要求重新生成当前步骤；G-FINAL 可选择回退到 S1–S4，观察下游版本和签批失效后再重新过门。</div>
            <div class="about-step"><b>试标准中心</b>：切到“陈工 · 标准管理员”发布一条草案；切回其他人发布会被角色校验拒绝。</div>
          </div>
          <h3>当前实现口径</h3>
          <ul>
            <li>EXE 运行时数据库与成果文件在 <code>%LOCALAPPDATA%\\DesignProductionPlatform\\data</code>；源码运行在 <code>platform/data/</code>（可用环境变量 <code>PLATFORM_DATA_DIR</code> 改位置）。</li>
            <li>启动：桌面快捷方式或 EXE；源码可运行 <code>python desktop.py</code>；<code>python run.py</code> 仍是命令行本机服务。</li>
            <li>内网共享：启动器选择“内网共享”，其他设备用显示的口令登录；外网经公司 VPN 或 IT 管理的 HTTPS 反向代理。</li>
            <li>测试：<code>python -m pytest -q</code>；构建 EXE 见 <code>platform/scripts/build_exe.ps1</code>，网络说明见 <code>platform/docs/NETWORK_DEPLOYMENT.md</code>。</li>
            <li>当前唯一实现版本为 v${esc(state.meta.version)}；后续真实适配器应替换演示适配器，不绕过 G-DWG、人工闸门和审批哈希约束。</li>
          </ul>
        </section>
      </div>
    </div></div>`;
  }

  // ------------------------------------------------------------------
  // Boot
  // ------------------------------------------------------------------
  async function init() {
    try {
      state.meta = await api("/api/meta", { actor: false });
      const users = state.meta.users || [];
      if (!users.some((u) => u.id === state.actorId)) {
        state.actorId = users.length ? users[0].id : "u_owner";
        localStorage.setItem(ACTOR_KEY, state.actorId);
      }
      renderHeader();
      window.addEventListener("hashchange", renderRoute);
      await renderRoute();
    } catch (error) {
      showFatal(error);
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
