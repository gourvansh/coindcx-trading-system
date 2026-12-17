/* Phase 10 ops dashboard - reads backend state only; never mutates risk limits. */
(function () {
  const state = {
    auth: localStorage.getItem("dash_auth") || "",
    control: localStorage.getItem("dash_control") || "",
    sse: null,
    sseStaleTimer: null,
    lastSseAt: null,
    pendingAction: null,
    confirmToken: null,
  };

  const $ = (id) => document.getElementById(id);
  const authHeaders = (elevated) => {
    const h = { Authorization: "Bearer " + state.auth, Accept: "application/json" };
    if (elevated && state.control) h["X-Control-Token"] = state.control;
    return h;
  };

  async function api(path, opts = {}) {
    const elevated = !!opts.elevated;
    const headers = { ...authHeaders(elevated), ...(opts.headers || {}) };
    if (opts.body && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
    const res = await fetch(path, {
      ...opts,
      headers,
    });
    const text = await res.text();
    let data;
    try { data = text ? JSON.parse(text) : {}; } catch { data = { raw: text }; }
    if (!res.ok) {
      const err = new Error((data.detail && (data.detail.message || data.detail.error)) || res.statusText);
      err.status = res.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  function setBadge(el, text, cls) {
    el.textContent = text;
    el.className = "badge " + cls;
  }

  function kv(obj, keys) {
    return keys.map(([k, label]) => {
      const v = obj[k];
      const shown = v === null || v === undefined ? "-" : (typeof v === "object" ? JSON.stringify(v) : String(v));
      return `<div><span>${label}</span><span>${escapeHtml(shown)}</span></div>`;
    }).join("");
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({ "&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;" }[c]));
  }

  function renderTable(table, headers, rows, rowClass) {
    const thead = table.querySelector("thead");
    const tbody = table.querySelector("tbody");
    thead.innerHTML = "<tr>" + headers.map((h) => `<th>${escapeHtml(h)}</th>`).join("") + "</tr>";
    if (!rows.length) {
      tbody.innerHTML = `<tr><td colspan="${headers.length}">No data</td></tr>`;
      return;
    }
    tbody.innerHTML = rows.map((r) => {
      const cls = rowClass ? rowClass(r) : "";
      return `<tr class="${cls}">` + r.map((c) => `<td>${escapeHtml(c ?? "-")}</td>`).join("") + "</tr>";
    }).join("");
  }

  function renderAlerts(alerts) {
    const box = $("alert-banners");
    if (!alerts || !alerts.length) { box.innerHTML = ""; return; }
    box.innerHTML = alerts.map((a) =>
      `<div class="alert ${escapeHtml(a.severity || "INFO")}"><strong>${escapeHtml(a.code)}</strong> - ${escapeHtml(a.message || "")}</div>`
    ).join("");
  }

  function renderCharts(charts) {
    const el = $("charts-body");
    if (!charts || charts.verified === false) {
      el.innerHTML = "<div>Charts STATE_UNVERIFIED / empty</div>";
      return;
    }
    const eq = charts.equity || [];
    const last = eq.length ? eq[eq.length - 1].value : null;
    const dd = charts.drawdown || [];
    const lastDd = dd.length ? dd[dd.length - 1].value : 0;
    const exp = (charts.exposure && charts.exposure[0]) || {};
    const attr = charts.strategy_attribution || [];
    const regimes = charts.regime_distribution || [];
    el.innerHTML = `
      <div>Equity points: ${eq.length} · last: ${last ?? "-"}</div>
      <div>Drawdown (last): ${(lastDd * 100).toFixed(2)}%<div class="chart-bar"><i style="width:${Math.min(100, lastDd * 100)}%"></i></div></div>
      <div>Exposure: ${exp.value ?? "-"} (peak ${exp.peak ?? "-"})</div>
      <div>Daily PnL: ${(charts.daily_pnl && charts.daily_pnl[0] && charts.daily_pnl[0].value) ?? "-"} · Weekly: ${(charts.weekly_pnl && charts.weekly_pnl[0] && charts.weekly_pnl[0].value) ?? "-"}</div>
      <div>Trade outcomes: ${(charts.trade_outcomes || []).length}</div>
      <div>Strategy attribution: ${attr.map((a) => a.strategy + " n=" + a.trades + " pnl=" + a.pnl).join("; ") || "-"}</div>
      <div>Regime distribution: ${regimes.map((r) => r.regime + "=" + r.count).join(", ") || "-"}</div>
    `;
  }


  function renderAiAdvisory(data) {
    const el = $("ai-advisory-body");
    if (!el) return;
    if (!data || !data.advisory) {
      el.innerHTML = '<div class="muted">No advisory yet · ADVISORY ONLY · cannot execute</div>';
      return;
    }
    const a = data.advisory;
    const ok = data.available && a.success !== false;
    const rows = [
      ["authority", data.authority || "ADVISORY_ONLY"],
      ["type", a.advisory_type || a.request_type || "-"],
      ["validation", a.validation_status || "-"],
      ["confidence", a.confidence == null ? "-" : a.confidence],
      ["model", (a.model_id || "") + "@" + (a.model_version || "")],
      ["may_override_risk", String(a.may_override_risk === true)],
      ["may_place_orders", String(a.may_place_orders === true)],
      ["explanation", a.explanation || "-"],
    ];
    el.innerHTML = rows.map(([k,v]) =>
      `<div><span>${k}</span><span class="${ok ? "" : "fail"}">${escapeHtml(String(v))}</span></div>`
    ).join("");
  }

  async function refreshAll() {
    const snap = await api("/api/v1/snapshot");
    try {
      const aiAdv = await api("/api/v1/ai/advisory");
      renderAiAdvisory(aiAdv);
    } catch (e) {
      renderAiAdvisory(null);
    }

    const sys = snap.system || {};
    setBadge($("mode-badge"), sys.paper_or_live || sys.mode || "?", "paper");
    setBadge($("live-lock-badge"), sys.live_order_lock === "LOCKED" ? "LIVE LOCKED" : "LIVE UNLOCKED", "lock");
    const overall = (sys.overall || "UNKNOWN").toLowerCase();
    setBadge($("overall-badge"), sys.overall || "UNKNOWN", overall);

    renderAlerts(sys.alerts || []);

    const kill = sys.kill_switch || {};
    const killEl = $("kill-body");
    killEl.textContent = kill.display || "UNKNOWN";
    killEl.className = "kill-status " + (kill.display || "UNKNOWN");
    $("resume-hint").textContent = sys.resume_policy || "RESUME REQUIRES AUTHORIZED BACKEND ACTION";

    $("health-body").innerHTML = kv(sys, [
      ["overall", "Overall"],
      ["verified", "Verified"],
      ["fsm", "FSM"],
      ["mode", "Mode"],
      ["enable_live_orders", "ENABLE_LIVE_ORDERS"],
      ["last_md_update_ts", "Last MD update"],
      ["last_candle_ts", "Last candle"],
    ]) + `<div><span>DB</span><span>${escapeHtml(JSON.stringify(sys.db))}</span></div>`
      + `<div><span>RiskEngine</span><span>${escapeHtml(JSON.stringify(sys.risk_engine))}</span></div>`
      + `<div><span>PaperBroker</span><span>${escapeHtml(JSON.stringify(sys.paper_broker))}</span></div>`;

    $("capital-body").innerHTML = kv(snap.capital || {}, [
      ["equity", "Equity"],
      ["trading_equity", "Trading equity"],
      ["protected_floor", "Protected floor"],
      ["operational_floor", "Operational floor"],
      ["hwm", "HWM"],
      ["drawdown", "Drawdown"],
      ["daily_realized_pnl", "Daily PnL"],
      ["weekly_realized_pnl", "Weekly PnL"],
      ["realized_pnl", "Realized"],
      ["unrealized_pnl", "Unrealized"],
    ]);

    const risk = snap.risk || {};
    $("risk-body").innerHTML = kv(risk, [
      ["state", "State"],
      ["per_trade_limit", "Per-trade limit"],
      ["exposure", "Exposure"],
      ["max_exposure", "Max exposure"],
      ["positions", "Positions"],
      ["max_positions", "Max positions"],
      ["consecutive_losses", "Consecutive losses"],
      ["daily_loss_utilization", "Daily util"],
      ["weekly_loss_utilization", "Weekly util"],
      ["drawdown_utilization", "DD util"],
      ["capital_protection_active", "Capital protection"],
      ["mutable_via_api", "Mutable via API"],
    ]);

    const pos = (snap.positions && snap.positions.positions) || [];
    renderTable($("positions-table"),
      ["symbol", "dir", "qty", "entry", "stop", "target", "strategy", "uPnL"],
      pos.map((p) => [p.symbol, p.direction, p.qty, p.entry_price, p.stop, p.target, p.strategy_name, p.unrealized_pnl])
    );

    const orders = (snap.orders && snap.orders.orders) || [];
    renderTable($("orders-table"),
      ["id", "symbol", "lifecycle", "qty", "filled", "strategy"],
      orders.map((o) => [o.order_id, o.symbol, o.lifecycle, o.qty, o.filled_qty, o.strategy_name])
    );

    const signals = (snap.signals && snap.signals.signals) || [];
    renderTable($("signals-table"),
      ["symbol", "status", "strategy", "score", "reason", "rejected"],
      signals.map((s) => [s.symbol, s.status, s.strategy, s.score, s.reason, s.rejected]),
      (r) => (String(r[5]) === "true" || String(r[1]).includes("REJECT") ? "reject" : "")
    );

    const pairs = (snap.market && snap.market.pairs) || [];
    renderTable($("market-table"),
      ["symbol", "price", "candle_ts", "stale", "tf"],
      pairs.map((p) => [p.symbol, p.last_price, p.last_candle_ts, p.stale, p.timeframe]),
      (r) => (r[3] === true || r[3] === "true" ? "stale" : "")
    );

    const audit = (snap.audit && snap.audit.events) || [];
    renderTable($("audit-table"),
      ["time", "type", "actor", "severity", "reason"],
      audit.slice().reverse().map((e) => [e.timestamp, e.event_type, e.actor, e.severity, e.reason])
    );

    renderCharts(snap.charts);
  }

  function markSse(live) {
    const el = $("sse-badge");
    if (live) {
      setBadge(el, "SSE: live", "sse live");
      state.lastSseAt = Date.now();
      clearTimeout(state.sseStaleTimer);
      state.sseStaleTimer = setTimeout(() => setBadge(el, "SSE: stale", "sse stale"), 20000);
    } else {
      setBadge(el, "SSE: stale", "sse stale");
    }
  }

  function connectSse() {
    if (state.sse) { state.sse.close(); state.sse = null; }
    // EventSource cannot set Authorization headers - use token query fallback via fetch stream when needed.
    // For simple SPA: poll snapshot gently + try SSE with token in cookie-less fetch ReadableStream.
    startSseFetch();
  }

  async function startSseFetch() {
    setBadge($("sse-badge"), "SSE: connecting", "sse stale");
    try {
      const res = await fetch("/api/v1/events", { headers: authHeaders(false) });
      if (!res.ok || !res.body) throw new Error("sse failed");
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buf = "";
      markSse(true);
      (async function pump() {
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buf += decoder.decode(value, { stream: true });
          const parts = buf.split("\n\n");
          buf = parts.pop() || "";
          for (const chunk of parts) {
            if (chunk.includes("data:")) markSse(true);
            if (chunk.includes("event: risk") || chunk.includes("event: health") || chunk.includes("event: connected")) {
              try { await refreshAll(); } catch (_) {}
            }
          }
        }
        markSse(false);
        setTimeout(startSseFetch, 3000); // reconnect

      })();
    } catch (e) {
      markSse(false);
      setTimeout(startSseFetch, 5000);
    }
  }


  async function beginControl(kind) {
    state.pendingAction = kind;
    const preparePath = kind === "emergency_stop"
      ? "/api/v1/control/emergency-stop/prepare"
      : "/api/v1/control/resume/prepare";
    const prep = await api(preparePath, { method: "POST", elevated: true });
    state.confirmToken = prep.confirm_token || prep.token;
    const dlg = $("confirm-dialog");
    $("confirm-title").textContent = kind === "emergency_stop" ? "Confirm EMERGENCY STOP" : "Confirm authorized resume";
    const ul = $("confirm-consequences");
    ul.innerHTML = "";
    (prep.consequences || prep.warnings || [
      "This action is audited",
      "AI cannot perform this action",
    ]).forEach((c) => {
      const li = document.createElement("li");
      li.textContent = c;
      ul.appendChild(li);
    });
    $("confirm-reason").value = "";
    $("confirm-ack").checked = false;
    if (dlg && dlg.showModal) dlg.showModal();
  }

  async function submitControl() {
    const kind = state.pendingAction;
    if (!kind) return;
    if (!$("confirm-ack").checked) {
      alert("Acknowledge consequences first");
      return;
    }
    const reason = ($("confirm-reason").value || "").trim();
    if (!reason) {
      alert("Reason required");
      return;
    }
    const path = kind === "emergency_stop"
      ? "/api/v1/control/emergency-stop"
      : "/api/v1/control/resume";
    const body = {
      confirm_token: state.confirmToken,
      reason,
      acknowledged: true,
    };
    if (kind === "resume") body.human_ack = true;
    await api(path, { method: "POST", elevated: true, body: JSON.stringify(body) });
    const dlg = $("confirm-dialog");
    if (dlg && dlg.close) dlg.close();
    state.pendingAction = null;
    state.confirmToken = null;
    await refreshAll();
  }

  function wire() {
    const authInput = $("auth-token");
    const controlInput = $("control-token");
    if (authInput) authInput.value = state.auth || "";
    if (controlInput) controlInput.value = state.control || "";

    $("btn-connect") && $("btn-connect").addEventListener("click", () => {
      state.auth = (authInput && authInput.value) || "";
      state.control = (controlInput && controlInput.value) || "";
      localStorage.setItem("dash_auth", state.auth);
      localStorage.setItem("dash_control", state.control);
      refreshAll().catch(console.error);
      connectSse();
    });
    $("btn-e-stop") && $("btn-e-stop").addEventListener("click", () => {
      beginControl("emergency_stop").catch((e) => alert(e.message || e));
    });
    $("btn-resume") && $("btn-resume").addEventListener("click", () => {
      beginControl("resume").catch((e) => alert(e.message || e));
    });
    $("confirm-cancel") && $("confirm-cancel").addEventListener("click", () => {
      const dlg = $("confirm-dialog");
      if (dlg && dlg.close) dlg.close();
    });
    $("confirm-ok") && $("confirm-ok").addEventListener("click", (ev) => {
      ev.preventDefault();
      submitControl().catch((e) => alert(e.message || e));
    });

    // Enable control buttons when tokens present
    const syncBtns = () => {
      const ready = !!(state.auth);
      if ($("btn-e-stop")) $("btn-e-stop").disabled = !ready;
      if ($("btn-resume")) $("btn-resume").disabled = !ready;
    };
    syncBtns();
    refreshAll().then(syncBtns).catch(console.error);
    connectSse();
    setInterval(() => refreshAll().catch(() => {}), 15000);
  }

  // Map localStorage keys used by authHeaders
  state.auth = localStorage.getItem("dash_auth") || state.auth || "";
  state.control = localStorage.getItem("dash_control") || state.control || "";

  wire();
})();
