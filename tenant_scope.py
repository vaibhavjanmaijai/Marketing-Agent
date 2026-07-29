<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Engine Control — Admin</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap" rel="stylesheet">
<style>
  :root{
    --ink:#14171F;
    --ink-soft:#1C2030;
    --paper:#F7F5F0;
    --paper-dim:#EAE7DF;
    --slate:#5C6370;
    --slate-dim:#8A8F9C;
    --signal:#D98E3D;
    --signal-soft:#D98E3D26;
    --danger:#C0392B;
    --danger-soft:#C0392B1f;
    --ok:#3E8E5A;
    --ok-soft:#3E8E5A22;
    --border:#2A2F40;
    --radius:6px;
  }
  *{box-sizing:border-box;}
  body{
    margin:0; background:var(--ink); color:var(--paper);
    font-family:'Inter',system-ui,sans-serif;
    font-size:14px; line-height:1.5;
  }
  .mono{font-family:'JetBrains Mono',monospace;}
  a{color:inherit;}

  /* ---- shell layout ---- */
  .shell{display:grid; grid-template-columns:240px 1fr; min-height:100vh;}
  .rail{
    background:var(--ink-soft); border-right:1px solid var(--border);
    padding:20px 16px; display:flex; flex-direction:column; gap:24px;
  }
  .brand{display:flex; align-items:baseline; gap:8px;}
  .brand-mark{
    width:10px; height:10px; border-radius:2px; background:var(--signal);
    display:inline-block; flex:none;
  }
  .brand-name{font-weight:700; font-size:15px; letter-spacing:0.01em;}
  .brand-sub{font-family:'JetBrains Mono',monospace; font-size:11px; color:var(--slate-dim);}

  .field-label{
    font-family:'JetBrains Mono',monospace; font-size:10px; letter-spacing:0.08em;
    text-transform:uppercase; color:var(--slate-dim); margin-bottom:6px; display:block;
  }
  select, input, textarea{
    width:100%; background:var(--ink); border:1px solid var(--border); color:var(--paper);
    border-radius:var(--radius); padding:8px 10px; font-family:inherit; font-size:13px;
  }
  select:focus, input:focus, textarea:focus{outline:2px solid var(--signal); outline-offset:1px;}

  nav.tabs{display:flex; flex-direction:column; gap:2px; margin-top:8px;}
  nav.tabs button{
    all:unset; cursor:pointer; padding:9px 10px; border-radius:var(--radius);
    color:var(--slate-dim); font-size:13px; font-weight:500; display:flex;
    align-items:center; gap:10px; transition:background .12s, color .12s;
  }
  nav.tabs button .dot{width:5px; height:5px; border-radius:50%; background:var(--border); flex:none;}
  nav.tabs button:hover{background:#FFFFFF08; color:var(--paper);}
  nav.tabs button.active{background:var(--signal-soft); color:var(--signal);}
  nav.tabs button.active .dot{background:var(--signal);}

  .session-foot{margin-top:auto; padding-top:16px; border-top:1px solid var(--border);}
  .session-foot button{
    all:unset; cursor:pointer; font-size:12px; color:var(--slate-dim);
    font-family:'JetBrains Mono',monospace;
  }
  .session-foot button:hover{color:var(--danger);}

  main{padding:28px 36px; max-width:1180px;}
  .page-head{display:flex; justify-content:space-between; align-items:baseline; margin-bottom:22px;}
  .page-title{font-size:20px; font-weight:700; margin:0;}
  .page-meta{font-family:'JetBrains Mono',monospace; font-size:12px; color:var(--slate-dim);}

  /* ---- pulse strip (signature element) ---- */
  .pulse-strip{
    background:var(--ink-soft); border:1px solid var(--border); border-radius:var(--radius);
    padding:12px 16px; margin-bottom:24px; overflow:hidden; position:relative;
  }
  .pulse-strip .pulse-label{
    font-family:'JetBrains Mono',monospace; font-size:10px; letter-spacing:0.08em;
    text-transform:uppercase; color:var(--slate-dim); margin-bottom:8px; display:block;
  }
  .pulse-row{display:flex; gap:10px; align-items:center; padding:4px 0; font-size:12px;
    border-top:1px solid var(--border);}
  .pulse-row:first-of-type{border-top:none;}
  .pulse-time{font-family:'JetBrains Mono',monospace; color:var(--slate-dim); flex:none; width:64px;}
  .pulse-type{
    font-family:'JetBrains Mono',monospace; flex:none; padding:1px 6px; border-radius:4px;
    background:var(--signal-soft); color:var(--signal); font-size:11px;
  }
  .pulse-detail{color:var(--slate-dim); overflow:hidden; text-overflow:ellipsis; white-space:nowrap;}
  .pulse-empty{color:var(--slate-dim); font-size:12px; font-style:italic;}

  /* ---- stat cards ---- */
  .stat-grid{display:grid; grid-template-columns:repeat(4, 1fr); gap:12px; margin-bottom:28px;}
  .stat-card{
    background:var(--ink-soft); border:1px solid var(--border); border-radius:var(--radius);
    padding:16px;
  }
  .stat-value{font-family:'JetBrains Mono',monospace; font-size:26px; font-weight:600; line-height:1;}
  .stat-label{font-size:12px; color:var(--slate-dim); margin-top:6px;}

  /* ---- generic panel / table ---- */
  .panel{
    background:var(--ink-soft); border:1px solid var(--border); border-radius:var(--radius);
    margin-bottom:20px; overflow:hidden;
  }
  .panel-head{
    padding:13px 16px; border-bottom:1px solid var(--border); display:flex;
    justify-content:space-between; align-items:center;
  }
  .panel-head h3{margin:0; font-size:13px; font-weight:600;}
  table{width:100%; border-collapse:collapse;}
  th{
    text-align:left; font-family:'JetBrains Mono',monospace; font-size:10px;
    letter-spacing:0.06em; text-transform:uppercase; color:var(--slate-dim);
    padding:10px 16px; border-bottom:1px solid var(--border); font-weight:500;
  }
  td{padding:11px 16px; border-bottom:1px solid var(--border); font-size:13px;}
  tr:last-child td{border-bottom:none;}
  tr:hover td{background:#FFFFFF05;}
  .badge{
    font-family:'JetBrains Mono',monospace; font-size:11px; padding:2px 7px;
    border-radius:4px; display:inline-block;
  }
  .badge-new{background:var(--signal-soft); color:var(--signal);}
  .badge-qualified, .badge-active, .badge-converted, .badge-indexed{background:var(--ok-soft); color:var(--ok);}
  .badge-lost, .badge-disqualified, .badge-failed{background:var(--danger-soft); color:var(--danger);}
  .badge-default{background:#FFFFFF10; color:var(--slate-dim);}

  button.btn{
    all:unset; cursor:pointer; background:var(--signal); color:#1A1300; font-weight:600;
    font-size:12px; padding:8px 14px; border-radius:var(--radius); display:inline-flex;
    align-items:center; gap:6px;
  }
  button.btn:hover{filter:brightness(1.08);}
  button.btn.secondary{background:transparent; color:var(--paper); border:1px solid var(--border);}
  button.btn.secondary:hover{border-color:var(--slate-dim);}
  button.btn.danger{background:var(--danger); color:white;}

  .empty-state{padding:40px 16px; text-align:center; color:var(--slate-dim); font-size:13px;}

  .toast-wrap{position:fixed; bottom:20px; right:20px; display:flex; flex-direction:column; gap:8px; z-index:50;}
  .toast{
    background:var(--ink-soft); border:1px solid var(--border); border-radius:var(--radius);
    padding:11px 16px; font-size:13px; min-width:240px; box-shadow:0 4px 16px #00000060;
    animation:slidein .18s ease-out;
  }
  .toast.err{border-color:var(--danger);}
  .toast.ok{border-color:var(--ok);}
  @keyframes slidein{from{opacity:0; transform:translateY(6px);} to{opacity:1; transform:translateY(0);}}

  /* ---- login screen ---- */
  .login-wrap{min-height:100vh; display:flex; align-items:center; justify-content:center;}
  .login-card{
    width:340px; background:var(--ink-soft); border:1px solid var(--border);
    border-radius:8px; padding:28px;
  }
  .login-card h1{font-size:16px; margin:0 0 4px;}
  .login-card .sub{color:var(--slate-dim); font-size:12px; margin-bottom:20px;}
  .login-field{margin-bottom:14px;}
  .login-err{color:var(--danger); font-size:12px; margin-top:10px; min-height:16px;}

  .hidden{display:none !important;}
  ::selection{background:var(--signal-soft);}

  @media (prefers-reduced-motion: reduce){ *{animation:none !important; transition:none !important;} }
  @media (max-width: 860px){
    .shell{grid-template-columns:1fr;}
    .rail{display:none;}
    .stat-grid{grid-template-columns:repeat(2,1fr);}
  }
</style>
</head>
<body>

<!-- ============ LOGIN ============ -->
<div id="loginScreen" class="login-wrap">
  <div class="login-card">
    <h1>Engine Control</h1>
    <div class="sub mono">sign in to manage tenants &amp; agents</div>
    <form id="loginForm">
      <div class="login-field">
        <span class="field-label">Email</span>
        <input type="email" id="loginEmail" required autocomplete="username" />
      </div>
      <div class="login-field">
        <span class="field-label">Password</span>
        <input type="password" id="loginPassword" required autocomplete="current-password" />
      </div>
      <div class="login-field">
        <span class="field-label">Tenant slug <span style="opacity:.6">(blank for super admin)</span></span>
        <input type="text" id="loginTenantSlug" placeholder="apna-mestri" />
      </div>
      <button type="submit" class="btn" style="width:100%; justify-content:center;">Sign in</button>
      <div class="login-err" id="loginErr"></div>
    </form>
  </div>
</div>

<!-- ============ APP SHELL ============ -->
<div id="appShell" class="shell hidden">
  <aside class="rail">
    <div class="brand">
      <span class="brand-mark"></span>
      <span class="brand-name">Engine Control</span>
    </div>
    <div>
      <span class="field-label">Agent</span>
      <select id="agentSelect"></select>
    </div>
    <nav class="tabs" id="tabNav">
      <button data-tab="overview" class="active"><span class="dot"></span>Overview</button>
      <button data-tab="leads"><span class="dot"></span>Leads</button>
      <button data-tab="knowledge"><span class="dot"></span>Knowledge Base</button>
      <button data-tab="report"><span class="dot"></span>Reports</button>
    </nav>
    <div class="session-foot">
      <div class="mono" id="sessionWho" style="font-size:11px; color:var(--slate-dim); margin-bottom:8px;"></div>
      <button id="logoutBtn">sign out →</button>
    </div>
  </aside>

  <main>
    <!-- ---------- OVERVIEW ---------- -->
    <section id="tab-overview">
      <div class="page-head">
        <h1 class="page-title">Overview</h1>
        <span class="page-meta" id="overviewMeta">last 30 days</span>
      </div>

      <div class="pulse-strip">
        <span class="pulse-label">activity pulse</span>
        <div id="pulseList"><div class="pulse-empty">No recent events to show yet.</div></div>
      </div>

      <div class="stat-grid" id="statGrid">
        <div class="stat-card"><div class="stat-value mono" data-stat="total_conversations">—</div><div class="stat-label">Conversations</div></div>
        <div class="stat-card"><div class="stat-value mono" data-stat="total_messages">—</div><div class="stat-label">Messages</div></div>
        <div class="stat-card"><div class="stat-value mono" data-stat="total_leads_captured">—</div><div class="stat-label">Leads captured</div></div>
        <div class="stat-card"><div class="stat-value mono" data-stat="total_escalations">—</div><div class="stat-label">Escalations</div></div>
      </div>

      <div class="panel">
        <div class="panel-head"><h3>Knowledge gaps</h3></div>
        <div style="padding:16px;">
          <div style="display:flex; justify-content:space-between; margin-bottom:6px; font-size:12px;">
            <span style="color:var(--slate-dim)">Knowledge query miss rate</span>
            <span class="mono" id="missRateValue">—</span>
          </div>
          <div style="display:flex; justify-content:space-between; font-size:12px;">
            <span style="color:var(--slate-dim)">Fallback model usage rate</span>
            <span class="mono" id="fallbackRateValue">—</span>
          </div>
        </div>
      </div>
    </section>

    <!-- ---------- LEADS ---------- -->
    <section id="tab-leads" class="hidden">
      <div class="page-head">
        <h1 class="page-title">Leads</h1>
        <select id="leadStatusFilter" style="width:auto;">
          <option value="">all statuses</option>
          <option value="new">new</option>
          <option value="qualifying">qualifying</option>
          <option value="qualified">qualified</option>
          <option value="contacted">contacted</option>
          <option value="converted">converted</option>
          <option value="lost">lost</option>
          <option value="disqualified">disqualified</option>
        </select>
      </div>
      <div class="panel">
        <table>
          <thead><tr><th>Contact</th><th>Source</th><th>Status</th><th>Captured</th><th></th></tr></thead>
          <tbody id="leadsTableBody"></tbody>
        </table>
        <div id="leadsEmpty" class="empty-state hidden">No leads yet for this agent.</div>
      </div>
    </section>

    <!-- ---------- KNOWLEDGE ---------- -->
    <section id="tab-knowledge" class="hidden">
      <div class="page-head">
        <h1 class="page-title">Knowledge Base</h1>
        <button class="btn" id="uploadDocBtn">+ Add document</button>
      </div>

      <div class="panel hidden" id="uploadPanel">
        <div class="panel-head"><h3>New document</h3></div>
        <div style="padding:16px; display:grid; gap:12px;">
          <div><span class="field-label">Title</span><input id="docTitle" /></div>
          <div><span class="field-label">Domain</span>
            <select id="docDomain">
              <option value="construction">construction</option>
              <option value="pricing">pricing</option>
              <option value="policies">policies</option>
              <option value="company_services">company_services</option>
              <option value="vendor_info">vendor_info</option>
              <option value="city_services">city_services</option>
              <option value="relationship_education">relationship_education</option>
              <option value="membership_plans">membership_plans</option>
              <option value="safety">safety</option>
              <option value="privacy">privacy</option>
              <option value="faq">faq</option>
              <option value="general">general</option>
            </select>
          </div>
          <div><span class="field-label">Content</span><textarea id="docContent" rows="6"></textarea></div>
          <div style="display:flex; gap:8px;">
            <button class="btn" id="submitDocBtn">Upload &amp; index</button>
            <button class="btn secondary" id="cancelDocBtn">Cancel</button>
          </div>
        </div>
      </div>

      <div class="panel">
        <table>
          <thead><tr><th>Title</th><th>Domain</th><th>Status</th><th>Chunks</th><th>Added</th><th></th></tr></thead>
          <tbody id="docsTableBody"></tbody>
        </table>
        <div id="docsEmpty" class="empty-state hidden">No documents indexed yet.</div>
      </div>
    </section>

    <!-- ---------- REPORTS ---------- -->
    <section id="tab-report" class="hidden">
      <div class="page-head">
        <h1 class="page-title">Reports</h1>
        <select id="reportPeriod" style="width:auto;">
          <option value="daily">daily</option>
          <option value="weekly" selected>weekly</option>
          <option value="monthly">monthly</option>
        </select>
      </div>
      <div class="panel">
        <div class="panel-head"><h3>Digest</h3></div>
        <div style="padding:18px;">
          <p id="reportNarrative" style="margin:0 0 16px; color:var(--paper);"></p>
          <div class="page-meta" id="reportGeneratedAt"></div>
        </div>
      </div>
      <div class="panel">
        <div class="panel-head"><h3>Top qualified leads</h3></div>
        <table>
          <thead><tr><th>Name</th><th>Contact</th><th>Tags</th></tr></thead>
          <tbody id="reportLeadsBody"></tbody>
        </table>
        <div id="reportLeadsEmpty" class="empty-state hidden">No qualified leads in this period.</div>
      </div>
    </section>
  </main>
</div>

<div class="toast-wrap" id="toastWrap"></div>

<script>
/* ====================================================================
   Engine Control — single-file admin dashboard.
   No build step: talks directly to the FastAPI backend via fetch().
   Auth: stores the JWT pair in sessionStorage (cleared on tab close) -
   deliberately not localStorage, so a stolen/shared machine doesn't
   leave a long-lived admin session behind.
   ==================================================================== */

const API_BASE = window.ENGINE_API_BASE || "/api/v1";

const state = {
  accessToken: sessionStorage.getItem("engine_access_token") || null,
  refreshToken: sessionStorage.getItem("engine_refresh_token") || null,
  tenantId: sessionStorage.getItem("engine_tenant_id") || null,
  role: sessionStorage.getItem("engine_role") || null,
  agents: [],              // populated by loadAgentList() from GET /agents
  currentAgentSlug: sessionStorage.getItem("engine_agent_slug") || "",
};

function toast(message, kind = "ok") {
  const wrap = document.getElementById("toastWrap");
  const el = document.createElement("div");
  el.className = `toast ${kind === "err" ? "err" : "ok"}`;
  el.textContent = message;
  wrap.appendChild(el);
  setTimeout(() => el.remove(), 4200);
}

async function api(path, { method = "GET", body = null, auth = true } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (auth && state.accessToken) headers["Authorization"] = `Bearer ${state.accessToken}`;

  const res = await fetch(`${API_BASE}${path}`, {
    method, headers, body: body ? JSON.stringify(body) : undefined,
  });

  if (res.status === 401 && auth) {
    // One silent refresh attempt before forcing re-login - mirrors how a
    // real frontend should treat access-token expiry as routine, not exceptional.
    const refreshed = await tryRefresh();
    if (refreshed) return api(path, { method, body, auth });
    doLogout();
    throw new Error("Session expired. Please sign in again.");
  }

  const text = await res.text();
  const data = text ? JSON.parse(text) : null;
  if (!res.ok) {
    throw new Error(data?.message || `Request failed (${res.status})`);
  }
  return data;
}

async function tryRefresh() {
  if (!state.refreshToken) return false;
  try {
    const res = await fetch(`${API_BASE}/auth/refresh`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: state.refreshToken }),
    });
    if (!res.ok) return false;
    const data = await res.json();
    setSession(data);
    return true;
  } catch {
    return false;
  }
}

function setSession(loginResponse) {
  state.accessToken = loginResponse.access_token;
  state.refreshToken = loginResponse.refresh_token;
  state.tenantId = loginResponse.tenant_id;
  state.role = loginResponse.role;
  sessionStorage.setItem("engine_access_token", state.accessToken);
  sessionStorage.setItem("engine_refresh_token", state.refreshToken);
  sessionStorage.setItem("engine_tenant_id", state.tenantId || "");
  sessionStorage.setItem("engine_role", state.role || "");
}

function doLogout() {
  sessionStorage.clear();
  state.accessToken = null;
  state.refreshToken = null;
  document.getElementById("appShell").classList.add("hidden");
  document.getElementById("loginScreen").classList.remove("hidden");
}

/* ---------------- login ---------------- */

document.getElementById("loginForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const email = document.getElementById("loginEmail").value.trim();
  const password = document.getElementById("loginPassword").value;
  const tenantSlug = document.getElementById("loginTenantSlug").value.trim() || null;
  const errEl = document.getElementById("loginErr");
  errEl.textContent = "";

  try {
    const data = await api("/auth/login", {
      method: "POST", auth: false,
      body: { email, password, tenant_slug: tenantSlug },
    });
    setSession(data);
    enterApp();
  } catch (err) {
    errEl.textContent = err.message;
  }
});

document.getElementById("logoutBtn").addEventListener("click", doLogout);

async function enterApp() {
  document.getElementById("loginScreen").classList.add("hidden");
  document.getElementById("appShell").classList.remove("hidden");
  document.getElementById("sessionWho").textContent =
    state.role + (state.tenantId ? ` · ${state.tenantId.slice(0, 8)}` : " · platform");
  await loadAgentList();
  refreshActiveTab();
}

/* ---------------- agent selector ---------------- */

async function loadAgentList() {
  const sel = document.getElementById("agentSelect");
  try {
    const agents = await api("/agents");
    state.agents = agents;
    sel.innerHTML = "";
    if (!agents.length) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "(no agents yet)";
      sel.appendChild(opt);
      return;
    }
    agents.forEach((agent) => {
      const opt = document.createElement("option");
      opt.value = agent.slug;
      opt.textContent = `${agent.name} (${agent.status})`;
      sel.appendChild(opt);
    });
    if (agents.some((a) => a.slug === state.currentAgentSlug)) {
      sel.value = state.currentAgentSlug;
    } else {
      state.currentAgentSlug = agents[0].slug;
      sessionStorage.setItem("engine_agent_slug", state.currentAgentSlug);
    }
  } catch (err) {
    toast(err.message, "err");
  }
}

function currentAgentId() {
  const agent = state.agents.find((a) => a.slug === state.currentAgentSlug);
  return agent ? agent.id : null;
}

document.getElementById("agentSelect").addEventListener("change", (e) => {
  state.currentAgentSlug = e.target.value;
  sessionStorage.setItem("engine_agent_slug", state.currentAgentSlug);
  refreshActiveTab();
});

/* ---------------- tab switching ---------------- */

const tabs = ["overview", "leads", "knowledge", "report"];
document.getElementById("tabNav").addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-tab]");
  if (!btn) return;
  tabs.forEach((t) => {
    document.getElementById(`tab-${t}`).classList.toggle("hidden", t !== btn.dataset.tab);
  });
  document.querySelectorAll("#tabNav button").forEach((b) => b.classList.toggle("active", b === btn));
  refreshActiveTab(btn.dataset.tab);
});

function activeTab() {
  return tabs.find((t) => !document.getElementById(`tab-${t}`).classList.contains("hidden"));
}

function refreshActiveTab(tab = activeTab()) {
  if (tab === "overview") loadOverview();
  if (tab === "leads") loadLeads();
  if (tab === "knowledge") loadKnowledge();
  if (tab === "report") loadReport();
}

/* ---------------- overview ---------------- */

async function loadOverview() {
  const agentId = currentAgentId();
  const agentParam = agentId ? `&agent_id=${agentId}` : "";

  try {
    const summary = await api(`/analytics/summary?days=30${agentParam}`);
    Object.entries(summary).forEach(([key, value]) => {
      const el = document.querySelector(`[data-stat="${key}"]`);
      if (el) el.textContent = typeof value === "number" ? value.toLocaleString() : value;
    });
    document.getElementById("missRateValue").textContent = (summary.knowledge_query_miss_rate * 100).toFixed(1) + "%";
    document.getElementById("fallbackRateValue").textContent = (summary.fallback_model_usage_rate * 100).toFixed(1) + "%";
  } catch (err) {
    toast(err.message, "err");
  }

  try {
    const series = await api(`/analytics/timeseries?event_type=message_sent&days=7${agentParam}`);
    renderPulse(series);
  } catch {
    /* timeseries is a nice-to-have on this screen; a failure here
       shouldn't block the stat cards above from rendering. */
  }
}

function renderPulse(series) {
  const list = document.getElementById("pulseList");
  if (!series || series.length === 0) {
    list.innerHTML = '<div class="pulse-empty">No recent events to show yet.</div>';
    return;
  }
  list.innerHTML = series.slice(-8).reverse().map((point) => `
    <div class="pulse-row">
      <span class="pulse-time mono">${point.date.slice(5, 10)}</span>
      <span class="pulse-type">message_sent</span>
      <span class="pulse-detail">${point.count} message${point.count === 1 ? "" : "s"}</span>
    </div>
  `).join("");
}

/* ---------------- leads ---------------- */

async function loadLeads() {
  const statusFilter = document.getElementById("leadStatusFilter").value;
  const qs = statusFilter ? `?status=${statusFilter}` : "";
  try {
    const leads = await api(`/lead${qs}`);
    const body = document.getElementById("leadsTableBody");
    const empty = document.getElementById("leadsEmpty");
    if (!leads.length) {
      body.innerHTML = "";
      empty.classList.remove("hidden");
      return;
    }
    empty.classList.add("hidden");
    body.innerHTML = leads.map((lead) => `
      <tr>
        <td>
          <div>${lead.contact_name || "—"}</div>
          <div class="mono" style="color:var(--slate-dim); font-size:11px;">${lead.contact_email || lead.contact_phone || ""}</div>
        </td>
        <td class="mono" style="font-size:12px;">${lead.source}</td>
        <td><span class="badge ${badgeClassFor(lead.status)}">${lead.status}</span></td>
        <td class="mono" style="font-size:12px; color:var(--slate-dim);">${new Date(lead.created_at).toLocaleDateString()}</td>
        <td><button class="btn secondary" data-advance="${lead.id}" data-current="${lead.status}">advance →</button></td>
      </tr>
    `).join("");
    body.querySelectorAll("[data-advance]").forEach((btn) => {
      btn.addEventListener("click", () => advanceLead(btn.dataset.advance, btn.dataset.current));
    });
  } catch (err) {
    toast(err.message, "err");
  }
}

function badgeClassFor(status) {
  const map = {
    // lead statuses
    new: "badge-new", qualifying: "badge-new", qualified: "badge-qualified",
    converted: "badge-converted", contacted: "badge-active",
    lost: "badge-lost", disqualified: "badge-disqualified",
    // knowledge document index statuses
    pending: "badge-new", chunking: "badge-new", embedding: "badge-new",
    indexed: "badge-indexed", failed: "badge-failed",
  };
  return map[status] || "badge-default";
}

const LEAD_NEXT_STATUS = {
  new: "qualifying", qualifying: "qualified", qualified: "contacted", contacted: "converted",
};

async function advanceLead(leadId, currentStatus) {
  const next = LEAD_NEXT_STATUS[currentStatus];
  if (!next) { toast("This lead is already at a terminal status.", "err"); return; }
  try {
    await api(`/lead/${leadId}/status`, { method: "PATCH", body: { new_status: next } });
    toast(`Lead moved to "${next}".`);
    loadLeads();
  } catch (err) {
    toast(err.message, "err");
  }
}

document.getElementById("leadStatusFilter").addEventListener("change", loadLeads);

/* ---------------- knowledge base ---------------- */

document.getElementById("uploadDocBtn").addEventListener("click", () => {
  document.getElementById("uploadPanel").classList.remove("hidden");
});
document.getElementById("cancelDocBtn").addEventListener("click", () => {
  document.getElementById("uploadPanel").classList.add("hidden");
});

document.getElementById("submitDocBtn").addEventListener("click", async () => {
  if (!state.currentAgentSlug) { toast("Set an agent slug in the left rail first.", "err"); return; }
  const title = document.getElementById("docTitle").value.trim();
  const content = document.getElementById("docContent").value.trim();
  const domain = document.getElementById("docDomain").value;
  if (!title || !content) { toast("Title and content are required.", "err"); return; }

  try {
    await api("/knowledge", {
      method: "POST",
      body: {
        agent_slug: state.currentAgentSlug, title, domain,
        source_type: "manual_entry", raw_content: content,
      },
    });
    toast("Document uploaded and indexing started.");
    document.getElementById("uploadPanel").classList.add("hidden");
    document.getElementById("docTitle").value = "";
    document.getElementById("docContent").value = "";
    loadKnowledge();
  } catch (err) {
    toast(err.message, "err");
  }
});

async function loadKnowledge() {
  const body = document.getElementById("docsTableBody");
  const empty = document.getElementById("docsEmpty");

  if (!state.currentAgentSlug) {
    body.innerHTML = "";
    empty.classList.remove("hidden");
    empty.textContent = "Select an agent in the left rail first.";
    return;
  }

  try {
    const docs = await api(`/knowledge?agent_slug=${encodeURIComponent(state.currentAgentSlug)}`);
    if (!docs.length) {
      body.innerHTML = "";
      empty.classList.remove("hidden");
      empty.textContent = "No documents indexed yet.";
      return;
    }
    empty.classList.add("hidden");
    body.innerHTML = docs.map((doc) => `
      <tr>
        <td>${doc.title}</td>
        <td class="mono" style="font-size:12px;">${doc.domain}</td>
        <td><span class="badge ${badgeClassFor(doc.index_status)}">${doc.index_status}</span></td>
        <td class="mono">${doc.chunk_count}</td>
        <td class="mono" style="font-size:12px; color:var(--slate-dim);">${new Date(doc.created_at).toLocaleDateString()}</td>
        <td><button class="btn secondary" data-delete-doc="${doc.id}">delete</button></td>
      </tr>
    `).join("");
    body.querySelectorAll("[data-delete-doc]").forEach((btn) => {
      btn.addEventListener("click", () => deleteDocument(btn.dataset.deleteDoc));
    });
  } catch (err) {
    toast(err.message, "err");
  }
}

async function deleteDocument(documentId) {
  try {
    await api(`/knowledge/${documentId}`, { method: "DELETE" });
    toast("Document deleted.");
    loadKnowledge();
  } catch (err) {
    toast(err.message, "err");
  }
}

/* ---------------- reports ---------------- */

document.getElementById("reportPeriod").addEventListener("change", loadReport);

async function loadReport() {
  const period = document.getElementById("reportPeriod").value;
  try {
    const report = await api(`/report?period=${period}`, { method: "POST" });
    document.getElementById("reportNarrative").textContent = report.narrative;
    document.getElementById("reportGeneratedAt").textContent =
      "generated " + new Date(report.generated_at).toLocaleString();

    const body = document.getElementById("reportLeadsBody");
    const empty = document.getElementById("reportLeadsEmpty");
    if (!report.top_leads || !report.top_leads.length) {
      body.innerHTML = "";
      empty.classList.remove("hidden");
      return;
    }
    empty.classList.add("hidden");
    body.innerHTML = report.top_leads.map((lead) => `
      <tr>
        <td>${lead.contact_name || "—"}</td>
        <td class="mono" style="font-size:12px;">${lead.contact_email || lead.contact_phone || "—"}</td>
        <td>${(lead.tags || []).join(", ") || "—"}</td>
      </tr>
    `).join("");
  } catch (err) {
    toast(err.message, "err");
  }
}

/* ---------------- boot ---------------- */

if (state.accessToken) {
  enterApp();
}
</script>
</body>
</html>
